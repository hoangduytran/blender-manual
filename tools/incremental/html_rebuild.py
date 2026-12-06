"""MO compilation + HTML rebuild as a consumer of PO changes.

Registered with the server's :class:`common.po_changes.PoChangeWatcher` unless
``--no-search-html-rebuild`` is given (under liveall, sphinx-autobuild already
rebuilds HTML). It is independent of Find: ``make serve NO_FIND=1`` still
rebuilds pages after a PO edit.

One rebuild (:func:`rebuild_html`)
    The shard compiler runs first; only if it succeeds does a normal
    incremental ``sphinx-build`` run. Sphinx itself decides which pages to
    re-read (``i18n_shards`` marks the pages whose shard changed) and writes
    every page it re-read. A targeted build (``sphinx-build ... page.rst``)
    is not used: it re-reads every outdated page but writes only the named
    ones, leaving the others stale for good. The result is a
    :class:`RebuildResult`; it is ``ok`` only when both steps returned 0.

Many rebuilds (:class:`RebuildScheduler`)
    At most one rebuild per language runs at a time. Changes that arrive
    while it runs are merged into one pending request, which runs as soon as
    the current one ends: they are coalesced, never dropped and never run
    concurrently on the same output. A failed request is kept and merged into
    the next change, so its pages are rebuilt then; it is not retried on its
    own (a broken PO would otherwise loop).
"""

from __future__ import annotations

import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from sphinx.util.logging import getLogger

from common import build_commands  # type: ignore[import-not-found]
from common.build_config import MultiLanguageBuildConfig  # type: ignore[import-not-found]
from common.po_changes import PoChange  # type: ignore[import-not-found]

_logger = getLogger(__name__)


@dataclass(frozen=True)
class RebuildRequest:
    """What one rebuild of one language must cover."""

    language: str
    po_path: Path
    build_config: MultiLanguageBuildConfig | None
    documents: frozenset[str]          # docnames reported by the PO changes (informational)

    @classmethod
    def from_change(cls, change: PoChange) -> RebuildRequest:
        return cls(change.language, change.po_path, change.build_config, change.affected_documents)

    def merge(self, later: RebuildRequest) -> RebuildRequest:
        """*later*'s PO and configuration, with the pages of both."""
        return RebuildRequest(later.language, later.po_path, later.build_config, self.documents | later.documents)


@dataclass(frozen=True)
class RebuildResult:
    """Outcome of one rebuild: ``stage`` is where it ended (skipped, mo, html, error)."""

    language: str
    ok: bool
    stage: str
    documents: frozenset[str]
    returncode: int | None = None
    detail: str = ""
    seconds: float = 0.0


Runner = Callable[..., subprocess.CompletedProcess]


def rebuild_html(request: RebuildRequest, run: Runner = subprocess.run) -> RebuildResult:
    """Compile the MO shards, then run a normal incremental Sphinx build of *request*'s language."""
    lang, cfg, docs = request.language, request.build_config, request.documents
    if not request.po_path.exists():
        return RebuildResult(lang, True, "skipped", docs, detail=f"PO missing: {request.po_path}")
    if cfg is None:
        return RebuildResult(lang, True, "skipped", docs, detail="language not in the build configuration")
    start = time.monotonic()
    env = build_commands.child_environment(cfg, lang)
    for stage, argv in (("mo", build_commands.smart_mo_argv(cfg, lang)),
                        ("html", build_commands.sphinx_build_argv(cfg, lang, quiet=True))):
        code = run(argv, check=False, cwd=str(cfg.project_root), env=env).returncode
        if code != 0:
            return RebuildResult(lang, False, stage, docs, code, seconds=time.monotonic() - start)
    return RebuildResult(lang, True, "html", docs, 0, seconds=time.monotonic() - start)


class RebuildScheduler:
    """One worker per language at a time; changes arriving meanwhile are coalesced."""

    def __init__(self, rebuild: Callable[[RebuildRequest], RebuildResult] = rebuild_html) -> None:
        self._rebuild = rebuild
        self._cond = threading.Condition()
        self._pending: dict[str, RebuildRequest] = {}
        self._failed: dict[str, RebuildRequest] = {}
        self._running: set[str] = set()
        self.results: list[RebuildResult] = []

    def submit(self, change: PoChange) -> None:
        request = RebuildRequest.from_change(change)
        lang = request.language
        with self._cond:
            for earlier in (self._failed.pop(lang, None), self._pending.get(lang)):
                if earlier is not None:
                    request = earlier.merge(request)
            self._pending[lang] = request
            if lang in self._running:
                return
            self._running.add(lang)
        threading.Thread(target=self._work, args=(lang,), name=f"po-html-{lang}", daemon=True).start()

    def wait_idle(self, timeout: float | None = None) -> bool:
        """Block until no rebuild is running or pending; False on timeout."""
        with self._cond:
            return self._cond.wait_for(lambda: not self._running, timeout)

    def _work(self, lang: str) -> None:
        while True:
            with self._cond:
                request = self._pending.pop(lang, None)
                if request is None:
                    self._running.discard(lang)
                    self._cond.notify_all()
                    return
            result = self._run_one(request)
            with self._cond:
                self.results.append(result)
                if not result.ok and lang not in self._pending:
                    self._failed[lang] = request
                elif not result.ok:
                    self._pending[lang] = request.merge(self._pending[lang])

    def _run_one(self, request: RebuildRequest) -> RebuildResult:
        try:
            result = self._rebuild(request)
        except Exception as exc:  # noqa: BLE001 - a crashed rebuild is a failed rebuild, not a dead worker
            result = RebuildResult(request.language, False, "error", request.documents, detail=repr(exc))
        if result.ok:
            _logger.debug("[po_html] %s: %s (%.1fs)", request.language, result.stage, result.seconds)
        else:
            _logger.warning("[po_html] %s: HTML rebuild FAILED at %s (code %s) %s",
                            request.language, result.stage, result.returncode, result.detail)
        return result


class PoHtmlRebuilder:
    """Hand each PO change to a :class:`RebuildScheduler`."""

    def __init__(self, scheduler: RebuildScheduler | None = None) -> None:
        self.scheduler = scheduler if scheduler is not None else RebuildScheduler()

    def needs_initial_refresh(self, language: str, po_path: Path) -> bool:
        return False   # smart_mo_compile decides staleness on the next build

    def on_po_change(self, change: PoChange) -> None:
        self.scheduler.submit(change)
