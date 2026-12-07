"""PO change notifications: one watcher, independent consumers.

The docs server watches every ``locale/<lang>/LC_MESSAGES/blender_manual.po``
once, works out what changed, and hands a :class:`PoChange` to each
:class:`PoChangeListener` it was given. Consumers never see each other:

    Find                 refreshes the language's search index
                         (search.index_refresh.SearchIndexRefresher)
    MO + HTML rebuild    compiles MO shards and rebuilds the changed pages
                         (incremental.html_rebuild.PoHtmlRebuilder, part of
                         the optional Incremental LiveHTML)

A listener decides what to do with a change and must return quickly: long
work runs on its own thread. Listeners are called in the order given; one
that raises is logged and skipped, and the others still get the change.

Which entries changed and which pages they are on come from
:mod:`common.page_mapping`, the same rules the shard compiler uses (fuzzy and
empty translations are not installed, so removing ``fuzzy`` is a change and
editing a fuzzy entry is not).
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from sphinx.util.logging import getLogger

from sphinx_intl.catalog import load_po

from common.build_config import BuildConfigError, MultiLanguageBuildConfig  # type: ignore[import-not-found]
from common.constants import LC_MESSAGES, LOCALE_DIR, PO_FILENAME, RST_SOURCE_DIR  # type: ignore[import-not-found]
from common.page_mapping import (  # type: ignore[import-not-found]
    CatalogEntries,
    affected_documents,
    catalog_entries,
    changed_entries,
)

_logger = getLogger(__name__)


@dataclass(frozen=True)
class PoChange:
    """One detected change of one language's PO catalogue."""

    language: str
    po_path: Path
    changed_entries: frozenset[str]      # entry keys (common.page_mapping); empty: no baseline
    affected_documents: frozenset[str]   # Sphinx docnames, before or after the change; empty: unknown
    build_config: MultiLanguageBuildConfig | None   # None: language not in the configuration
    initial: bool = False              # startup catch-up rather than an edit
    compared: bool = False             # two readable versions were compared: changed_entries is exact

    @property
    def renders_the_same(self) -> bool:
        """True when the edit cannot change a rendered page (e.g. a fuzzy entry edited, or a save)."""
        return self.compared and not self.initial and not self.changed_entries


class PoChangeListener(Protocol):
    """A consumer of PO changes."""

    def needs_initial_refresh(self, language: str, po_path: Path) -> bool:
        """At startup: is this consumer's output older than the PO?"""
        ...

    def on_po_change(self, change: PoChange) -> None:
        """React to *change*; return quickly (start a thread for long work)."""
        ...


def load_po_entries(po_path: Path, srcdir: Path) -> CatalogEntries | None:
    """Read *po_path*; None when it cannot be parsed (a half-written PO must not stop the watcher)."""
    try:
        return catalog_entries(load_po(str(po_path)), srcdir, po_path.parent)
    except Exception as exc:
        _logger.debug("[po_changes] PO load failed for %s: %s", po_path.name, exc)
        return None


def diff_entries(old: CatalogEntries | None,
                 new: CatalogEntries | None) -> tuple[frozenset[str], frozenset[str]]:
    """Changed entries and the docnames they affect; both empty without two readable versions."""
    if old is None or new is None:
        return frozenset(), frozenset()
    keys = changed_entries(old, new)
    return keys, affected_documents(keys, old, new)


_RESOLVED: dict[Path, MultiLanguageBuildConfig] = {}


def config_for(project_root: Path, language: str,
               build_config: MultiLanguageBuildConfig | None = None) -> MultiLanguageBuildConfig | None:
    """The build configuration covering *language*, or None.

    Prefers the record the server was started with; standalone, the resolver
    reads the environment once per project. None when *language* is not part of
    the configuration (a language added to locale/ after startup).
    """
    cfg = build_config
    if cfg is None:
        cfg = _RESOLVED.get(project_root)
        if cfg is None:
            try:
                cfg = MultiLanguageBuildConfig.from_environment(os.environ, project_root)
            except BuildConfigError as exc:
                _logger.debug("[po_changes] cannot resolve the build configuration: %s", exc)
                return None
            _RESOLVED[project_root] = cfg
    try:
        cfg.for_language(language)
    except BuildConfigError:
        return None
    return cfg


class _LangState:
    __slots__ = ("po_path", "last_mtime", "entries")

    def __init__(self, po_path: Path, last_mtime: float, entries: CatalogEntries | None) -> None:
        self.po_path = po_path
        self.last_mtime = last_mtime
        self.entries = entries


class PoChangeWatcher(threading.Thread):
    """One daemon thread polling every language's PO and notifying listeners.

    Languages added to ``locale/`` after startup are picked up on the next
    poll. At startup a language whose PO is newer than some listener's output
    (``needs_initial_refresh``) is notified immediately, to every listener.
    """

    daemon = True

    def __init__(self, project_root: Path, listeners: Sequence[PoChangeListener],
                 build_config: MultiLanguageBuildConfig | None = None, interval: int = 5) -> None:
        super().__init__(name="PoChangeWatcher")
        self.project_root = project_root
        self.listeners = tuple(listeners)
        self.build_config = build_config
        self.interval = interval
        self.source_dir = (build_config.source_dir if build_config is not None
                           else project_root / RST_SOURCE_DIR).resolve()
        self._langs: dict[str, _LangState] = {}
        self._sync_langs()

    def _discover_po_files(self) -> dict[str, Path]:
        found: dict[str, Path] = {}
        locale_root = self.project_root / LOCALE_DIR
        if not locale_root.is_dir():
            return found
        for entry in sorted(locale_root.iterdir()):
            po = entry / LC_MESSAGES / PO_FILENAME
            if entry.is_dir() and po.is_file():
                found[entry.name] = po
        return found

    def _sync_langs(self) -> None:
        for lang, po_path in self._discover_po_files().items():
            if lang in self._langs:
                continue
            try:
                po_mtime = po_path.stat().st_mtime
            except FileNotFoundError:
                po_mtime = 0.0
            stale = any(listener.needs_initial_refresh(lang, po_path) for listener in self.listeners)
            # last_mtime 0.0 makes the first poll fire at once; with no baseline
            # that first change is a full (untargeted) rebuild.
            last_mtime = 0.0 if stale else po_mtime
            entries = None if stale else load_po_entries(po_path, self.source_dir)
            self._langs[lang] = _LangState(po_path, last_mtime, entries)
            _logger.debug("[po_changes] tracking %s%s", lang, " (refresh queued)" if stale else "")

    def run(self) -> None:
        self.poll()
        while True:
            time.sleep(self.interval)
            self._sync_langs()
            self.poll()

    def poll(self) -> None:
        """Notify listeners of every language whose PO mtime changed."""
        for lang, state in list(self._langs.items()):
            try:
                mtime = state.po_path.stat().st_mtime
            except FileNotFoundError:
                continue
            if mtime != state.last_mtime:
                self._on_change(lang, state, mtime)

    def _on_change(self, lang: str, state: _LangState, new_mtime: float) -> None:
        initial = state.last_mtime == 0.0
        state.last_mtime = new_mtime
        new_entries = load_po_entries(state.po_path, self.source_dir)
        keys, documents = diff_entries(state.entries, new_entries)
        compared = state.entries is not None and new_entries is not None
        state.entries = new_entries
        change = PoChange(language=lang, po_path=state.po_path, changed_entries=keys,
                          affected_documents=documents,
                          build_config=config_for(self.project_root, lang, self.build_config),
                          initial=initial, compared=compared)
        _logger.debug("[po_changes] %s: %d entr(y/ies), %d page(s) changed",
                      lang, len(keys), len(documents))
        for listener in self.listeners:
            try:
                listener.on_po_change(change)
            except Exception as exc:  # noqa: BLE001 - one consumer's bug must not starve the others
                _logger.warning("[po_changes] %s failed on the %s change: %r", type(listener).__name__, lang, exc)


def start_watcher(project_root: Path, listeners: Sequence[Any],
                  build_config: MultiLanguageBuildConfig | None) -> PoChangeWatcher | None:
    """Start watching when at least one listener consumes PO changes."""
    active = [listener for listener in listeners if listener is not None]
    if not active:
        return None
    watcher = PoChangeWatcher(project_root, active, build_config)
    watcher.start()
    return watcher
