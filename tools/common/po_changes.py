"""PO change notifications: one watcher, independent consumers.

The docs server watches every ``locale/<lang>/LC_MESSAGES/blender_manual.po``
once, works out what changed, and hands a :class:`PoChange` to each
:class:`PoChangeListener` it was given. Consumers never see each other:

    Find                 refreshes the language's search index
                         (search.index_refresh.SearchIndexRefresher)
    MO + HTML rebuild    compiles MO shards and rebuilds the affected pages
                         (incremental.html_rebuild.PoHtmlRebuilder; the seam
                         Incremental LiveHTML will take over)

A listener decides what to do with a change and must return quickly: long
work runs on its own thread. Listeners are called in the order given.

The changed-msgid and affected-page computation here is the watcher's own,
unchanged from the former ``search.po_watcher``. It duplicates, less exactly,
smart_mo_compile's msgid→document mapping (``_changed_msgids_from_maps``,
``_msgid_to_locations``, ``_resolve_location``); Incremental LiveHTML is to
provide one mapping for both.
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

from common.build_config import BuildConfigError, MultiLanguageBuildConfig  # type: ignore[import-not-found]
from common.constants import LC_MESSAGES, LOCALE_DIR, PO_FILENAME  # type: ignore[import-not-found]
from common.po_reader import read_po_file  # type: ignore[import-not-found]

_logger = getLogger(__name__)

# {msgid: (msgstr, [rst_rel_path, ...])}
PoSnapshot = dict[str, tuple[str, list[str]]]


@dataclass(frozen=True)
class PoChange:
    """One detected change of one language's PO catalogue."""

    language: str
    po_path: Path
    changed_msgids: frozenset[str]     # empty: no baseline (first change since startup)
    affected_sources: frozenset[str]   # RST paths as in the PO (``manual/...rst``); empty: unknown
    build_config: MultiLanguageBuildConfig | None   # None: language not in the configuration
    initial: bool = False              # startup catch-up rather than an edit


class PoChangeListener(Protocol):
    """A consumer of PO changes."""

    def needs_initial_refresh(self, language: str, po_path: Path) -> bool:
        """At startup: is this consumer's output older than the PO?"""
        ...

    def on_po_change(self, change: PoChange) -> None:
        """React to *change*; return quickly (start a thread for long work)."""
        ...


def load_po_snapshot(po_path: Path) -> PoSnapshot:
    """Parse *po_path* into ``{msgid: (msgstr, [rst_rel_path, ...])}``; {} on failure."""
    try:
        return {e.msgid: (e.msgstr, [loc[0] for loc in e.locations]) for e in read_po_file(po_path)}
    except Exception as exc:  # a half-written PO must not stop the watcher
        _logger.debug("[po_changes] snapshot load failed for %s: %s", po_path.name, exc)
        return {}


def diff_snapshots(old: PoSnapshot, new: PoSnapshot) -> tuple[frozenset[str], frozenset[str]]:
    """Changed msgids and the RST paths they appear in; both empty without a baseline."""
    if not old:
        return frozenset(), frozenset()
    msgids: set[str] = set()
    sources: set[str] = set()
    for msgid, (new_msgstr, rst_paths) in new.items():
        old_msgstr, _ = old.get(msgid, ("__MISSING__", []))
        if new_msgstr != old_msgstr:
            msgids.add(msgid)
            sources.update(rst_paths)
    for msgid, (_, rst_paths) in old.items():
        if msgid not in new:
            msgids.add(msgid)
            sources.update(rst_paths)
    return frozenset(msgids), frozenset(sources)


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
    __slots__ = ("po_path", "last_mtime", "snapshot")

    def __init__(self, po_path: Path, last_mtime: float, snapshot: PoSnapshot) -> None:
        self.po_path = po_path
        self.last_mtime = last_mtime
        self.snapshot = snapshot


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
            # snapshot that first change is a full (untargeted) rebuild.
            last_mtime = 0.0 if stale else po_mtime
            snapshot = {} if stale else load_po_snapshot(po_path)
            self._langs[lang] = _LangState(po_path, last_mtime, snapshot)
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
        new_snapshot = load_po_snapshot(state.po_path)
        msgids, sources = diff_snapshots(state.snapshot, new_snapshot)
        state.snapshot = new_snapshot
        change = PoChange(language=lang, po_path=state.po_path, changed_msgids=msgids,
                          affected_sources=sources,
                          build_config=config_for(self.project_root, lang, self.build_config),
                          initial=initial)
        _logger.debug("[po_changes] %s: %d msgid(s), %d page source(s) changed",
                      lang, len(msgids), len(sources))
        for listener in self.listeners:
            listener.on_po_change(change)


def start_watcher(project_root: Path, listeners: Sequence[Any],
                  build_config: MultiLanguageBuildConfig | None) -> PoChangeWatcher | None:
    """Start watching when at least one listener consumes PO changes."""
    active = [listener for listener in listeners if listener is not None]
    if not active:
        return None
    watcher = PoChangeWatcher(project_root, active, build_config)
    watcher.start()
    return watcher
