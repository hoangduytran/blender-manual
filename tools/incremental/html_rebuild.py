"""MO compilation + HTML rebuild as a consumer of PO changes.

Registered with the server's :class:`common.po_changes.PoChangeWatcher` unless
``--no-search-html-rebuild`` is given (under liveall, sphinx-autobuild already
rebuilds HTML). It is independent of Find: ``make serve NO_FIND=1`` still
rebuilds pages after a PO edit.

One rebuild (:func:`rebuild_html`)
    English is the only writer of ``build/shared`` (Feature B). If English has
    not published it (``common.shared_resources.ensure_published``), English is
    built first, and nothing else runs if it fails or still has not published
    (stage ``shared``). The shard compiler runs next; only if it succeeds does a normal
    incremental ``sphinx-build`` run. Sphinx itself decides which pages to
    re-read (``i18n_shards`` marks the pages whose shard changed) and writes
    every page it re-read. A targeted build (``sphinx-build ... page.rst``)
    is not used: it re-reads every outdated page but writes only the named
    ones, leaving the others stale for good. The result is a
    :class:`RebuildResult`; it is ``ok`` only when both steps returned 0.

Many rebuilds (:class:`RebuildScheduler`)
    One worker runs every rebuild, for all languages, one at a time: two
    builds never overlap, whether of one language (same output) or of two
    (shared assets under ``build/shared``). Changes that arrive while a
    rebuild runs are merged per language into one pending request, which runs
    next and reads the PO as it is then: they are coalesced, never dropped.
    A failed request is kept and merged into the next change of its language,
    so its pages are rebuilt then; it is not retried on its own (a broken PO
    would otherwise loop). A PO save that cannot change a rendered page
    (:attr:`~common.po_changes.PoChange.renders_the_same`) starts no rebuild,
    unless a failed one is waiting: then that save is the retry.

Shutdown (:meth:`RebuildScheduler.close`)
    New changes are refused, pending requests are dropped (logged), the
    running build's whole process group (smart_mo or sphinx-build and its
    ``-j`` workers) is terminated, then killed if it lingers, and the worker
    is waited for. Nothing
    is lost for good: the shard cache is written only after a successful
    compile, and Sphinx rewrites any page whose doctree is newer than its HTML,
    so the next build of that language catches up.
"""

from __future__ import annotations

import os
import signal
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from sphinx.util.logging import getLogger

from common import build_commands, shared_resources  # type: ignore[import-not-found]
from common.build_config import MultiLanguageBuildConfig  # type: ignore[import-not-found]
from common.constants import SHARED_ASSETS_OWNER_LANGUAGE  # type: ignore[import-not-found]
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
    """Outcome of one rebuild: ``stage`` is where it ended (skipped, shared, mo, html, error)."""

    language: str
    ok: bool
    stage: str
    documents: frozenset[str]
    returncode: int | None = None
    detail: str = ""
    seconds: float = 0.0


Runner = Callable[..., subprocess.CompletedProcess]


def _shared_ready(cfg: MultiLanguageBuildConfig, lang: str, run: Runner) -> list[str]:
    """English's build/shared is published (building English first if not): [] means go on."""
    if lang == SHARED_ASSETS_OWNER_LANGUAGE or not shared_resources.shared_settings(cfg).enabled:
        return []
    owner = SHARED_ASSETS_OWNER_LANGUAGE

    def build_owner(problems: list[str]) -> bool:
        _logger.warning("[po_html] %s: %s; building %s first (the only writer of build/shared)",
                        lang, "; ".join(problems), owner)
        argv = build_commands.sphinx_build_argv(cfg, owner, quiet=True)
        env = build_commands.child_environment(cfg, owner)
        return run(argv, check=False, cwd=str(cfg.project_root), env=env).returncode == 0

    return shared_resources.ensure_published(shared_resources.shared_dir_for(cfg), build_owner)


def rebuild_html(request: RebuildRequest, run: Runner = subprocess.run) -> RebuildResult:
    """Compile the MO shards, then run a normal incremental Sphinx build of *request*'s language."""
    lang, cfg, docs = request.language, request.build_config, request.documents
    if not request.po_path.exists():
        return RebuildResult(lang, True, "skipped", docs, detail=f"PO missing: {request.po_path}")
    if cfg is None:
        return RebuildResult(lang, True, "skipped", docs, detail="language not in the build configuration")
    start = time.monotonic()
    problems = _shared_ready(cfg, lang, run)
    if problems:
        return RebuildResult(lang, False, "shared", docs, detail="; ".join(problems),
                             seconds=time.monotonic() - start)
    env = build_commands.child_environment(cfg, lang)
    for stage, argv in (("mo", build_commands.smart_mo_argv(cfg, lang)),
                        ("html", build_commands.sphinx_build_argv(cfg, lang, quiet=True))):
        code = run(argv, check=False, cwd=str(cfg.project_root), env=env).returncode
        if code != 0:
            return RebuildResult(lang, False, stage, docs, code, seconds=time.monotonic() - start)
    return RebuildResult(lang, True, "html", docs, 0, seconds=time.monotonic() - start)


def _signal_group(group: int | None, sig: int) -> None:
    """Send *sig* to every process left in a build's process group (its leader may have exited)."""
    if group is None:
        return
    try:
        os.killpg(group, sig)
    except ProcessLookupError:
        pass


class RebuildScheduler:
    """One worker for every language; changes arriving meanwhile are coalesced per language."""

    def __init__(self, rebuild: Callable[[RebuildRequest], RebuildResult] | None = None) -> None:
        self._rebuild = rebuild if rebuild is not None else self._rebuild_with_children
        self._cond = threading.Condition()
        self._pending: dict[str, RebuildRequest] = {}      # insertion order = run order
        self._failed: dict[str, RebuildRequest] = {}
        self._busy = False
        self._closed = False
        self._child: subprocess.Popen | None = None
        self.results: list[RebuildResult] = []

    def submit(self, change: PoChange) -> None:
        request = RebuildRequest.from_change(change)
        lang = request.language
        with self._cond:
            if self._closed:
                _logger.debug("[po_html] closed; ignoring the %s change", lang)
                return
            if change.renders_the_same and lang not in self._failed:
                _logger.debug("[po_html] %s: no rendered change; no rebuild", lang)
                return
            for earlier in (self._failed.pop(lang, None), self._pending.pop(lang, None)):
                if earlier is not None:
                    request = earlier.merge(request)
            self._pending[lang] = request
            if self._busy:
                return
            self._busy = True
        threading.Thread(target=self._work, name="po-html-rebuild", daemon=True).start()

    def wait_idle(self, timeout: float | None = None) -> bool:
        """Block until no rebuild is running or pending; False on timeout."""
        with self._cond:
            return self._cond.wait_for(lambda: not self._busy, timeout)

    def close(self, timeout: float = 30.0) -> bool:
        """Refuse new changes, drop pending ones, stop the running child; True once idle."""
        with self._cond:
            self._closed = True
            dropped = sorted(self._pending)
            self._pending.clear()
            group = self._child.pid if self._child is not None else None   # started as a session leader
        if dropped:
            _logger.info("[po_html] shutdown: pending rebuild(s) dropped for %s; the next build catches up",
                         ", ".join(dropped))
        _signal_group(group, signal.SIGTERM)
        idle = self.wait_idle(timeout)
        if not idle:
            _signal_group(group, signal.SIGKILL)
            idle = self.wait_idle(timeout)
        _signal_group(group, signal.SIGKILL)   # workers still exiting must not overlap the next server's build
        return idle

    def _rebuild_with_children(self, request: RebuildRequest) -> RebuildResult:
        return rebuild_html(request, run=self._run_child)

    def _run_child(self, argv, **kwargs) -> subprocess.CompletedProcess:
        """``subprocess.run`` whose child :meth:`close` can terminate; none starts once closed."""
        kwargs.pop("check", None)
        with self._cond:
            if self._closed:
                return subprocess.CompletedProcess(argv, -signal.SIGTERM)
            # Own process group: close() reaches sphinx-build's -j workers too.
            child = self._child = subprocess.Popen(argv, start_new_session=True, **kwargs)
        try:
            return subprocess.CompletedProcess(argv, child.wait())
        finally:
            with self._cond:
                self._child = None

    def _work(self) -> None:
        while True:
            with self._cond:
                if not self._pending:
                    self._busy = False
                    self._cond.notify_all()
                    return
                lang = next(iter(self._pending))
                request = self._pending.pop(lang)
            result = self._run_one(request)
            with self._cond:
                self.results.append(result)
                if not result.ok and not self._closed:
                    later = self._pending.pop(lang, None)
                    if later is None:
                        self._failed[lang] = request
                    else:
                        self._pending[lang] = request.merge(later)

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

    def close(self, timeout: float = 30.0) -> bool:
        return self.scheduler.close(timeout)
