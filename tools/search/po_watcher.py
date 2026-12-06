"""PO file watcher — rebuilds the search index and HTML when any PO changes.

``MultiPOWatcher`` is the primary class.  A single daemon thread:

  * auto-discovers every ``locale/<lang>/LC_MESSAGES/blender_manual.po`` at
    startup and on each subsequent poll (so newly added languages are picked
    up without restarting the server);
  * compares the PO mtime against the search-index mtime at startup — if the
    PO is newer the first poll fires *immediately* (no sleep) to incorporate
    edits made before the server was started;
  * diffs the new PO content against an in-memory snapshot to find exactly
    which RST files changed, then passes only those to sphinx-build so only
    the affected pages (e.g. ``snapping.html``) are rebuilt;
  * rebuilds the search-index pickle FIRST (reads the PO directly, no Sphinx
    run needed) so search results are hot within ~30 s of a PO save;
  * rebuilds HTML in a background thread so the poll loop is not blocked.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

# ---------------------------------------------------------------------------
# Optional imports — fall back gracefully when unavailable.
# ---------------------------------------------------------------------------
try:
    from common import build_commands as _commands  # type: ignore[import-not-found]
    from common.build_config import (  # type: ignore[import-not-found]
        BuildConfigError as _BuildConfigError,
        MultiLanguageBuildConfig as _BuildConfig,
    )
    _HAS_BUILD_CONFIG = True
except ImportError:
    _commands = None  # type: ignore[assignment]
    _BuildConfig = None  # type: ignore[assignment,misc]
    _BuildConfigError = Exception  # type: ignore[assignment,misc]
    _HAS_BUILD_CONFIG = False

from common.constants import (  # type: ignore[import-not-found]
    LC_MESSAGES as _LC_MESSAGES,
    LOCALE_DIR as _LOCALE_DIR,
    PO_FILENAME as _PO_FILENAME,
    RST_SOURCE_DIR as _RST_SOURCE_DIR,
    SEARCH_INDEX_FILENAME as _SEARCH_INDEX_FILENAME,
)

try:
    if __package__:
        from .po_parser import read_po_file as _read_po_file
    else:
        from search.po_parser import read_po_file as _read_po_file  # type: ignore[no-redef]
    _HAS_PO_PARSER = True
except ImportError:
    _read_po_file = None  # type: ignore[assignment]
    _HAS_PO_PARSER = False

# Logging goes through Sphinx's logging wrapper.
from sphinx.util.logging import getLogger as _get_logger  # noqa: E402

_logger = _get_logger(__name__)


def debug_log(message: str, *args: object, **_kw: object) -> None:
    _logger.debug(message, *args)


# ---------------------------------------------------------------------------
# Type alias: {msgid: (msgstr, [rst_rel_path, ...])}
# ---------------------------------------------------------------------------
_Snapshot = dict[str, tuple[str, list[str]]]


# ---------------------------------------------------------------------------
# PO snapshot helpers
# ---------------------------------------------------------------------------

def _load_po_snapshot(po_path: Path) -> _Snapshot:
    """Parse *po_path* into ``{msgid: (msgstr, [rst_rel_path, ...])}``."""
    if not _HAS_PO_PARSER or _read_po_file is None:
        return {}
    try:
        entries = _read_po_file(po_path)
        return {e.msgid: (e.msgstr, [loc[0] for loc in e.locations]) for e in entries}
    except Exception as exc:
        debug_log("[POWatcher] snapshot load failed for %s: %s", po_path.name, exc)
        return {}


def _find_changed_rst_paths(old: _Snapshot, new: _Snapshot) -> set[str]:
    """Return RST paths whose ``msgstr`` changed between *old* and *new*.

    Returns an empty set when *old* is empty (no baseline — caller should
    fall back to a full incremental build).
    """
    if not old:
        return set()
    changed: set[str] = set()
    for msgid, (new_msgstr, rst_paths) in new.items():
        old_msgstr, _ = old.get(msgid, ("__MISSING__", []))
        if new_msgstr != old_msgstr:
            changed.update(rst_paths)
    for msgid, (_, rst_paths) in old.items():
        if msgid not in new:
            changed.update(rst_paths)
    return changed


# ---------------------------------------------------------------------------
# Build configuration lookup
# ---------------------------------------------------------------------------

_RESOLVED: dict = {}


def _config_for(project_root: Path, lang: str, build_config=None):
    """The canonical build configuration to use for *lang*, or None.

    Prefers the record the server was started with (the launcher's snapshot,
    passed down by serve_docs). Standalone, the same resolver reads the
    environment once for the whole project and the result is cached. Returns
    None when *lang* is not part of the configuration: a language added to
    locale/ after startup still gets its search index refreshed, but an HTML
    rebuild needs the resolved paths, so it is skipped with a log line.
    """
    if not _HAS_BUILD_CONFIG or _BuildConfig is None:
        return None
    cfg = build_config
    if cfg is None:
        cfg = _RESOLVED.get(project_root)
        if cfg is None:
            try:
                cfg = _BuildConfig.from_environment(os.environ, project_root)
            except _BuildConfigError as exc:
                debug_log("[POWatcher] cannot resolve the build configuration: %s", exc)
                return None
            _RESOLVED[project_root] = cfg
    try:
        cfg.for_language(lang)
    except _BuildConfigError:
        return None
    return cfg


# ---------------------------------------------------------------------------
# Build steps (command lines come from common.build_commands -- one spelling)
# ---------------------------------------------------------------------------

def _rebuild_index(
    po_path: Path,
    rst_root: Path,
    build_dir: Path,
    lang: str,
    cfg=None,
) -> None:
    """Run ``index_builder.py`` as a child process (reads the PO directly)."""
    if cfg is not None and _commands is not None:
        cmd = _commands.index_builder_argv(cfg, lang)
        env = _commands.child_environment(cfg, lang)
    else:
        script = Path(__file__).parent / "index_builder.py"
        cmd = [
            sys.executable, str(script),
            "--po",    str(po_path),
            "--rst",   str(rst_root),
            "--build", str(build_dir),
            "--lang",  lang,
        ]
        env = None
    subprocess.run(cmd, check=False, env=env)


def _rebuild_html(
    project_root: Path,
    build_dir: Path,
    lang: str,
    po_path: Path,
    cfg=None,
    changed_rst_paths: set[str] | None = None,
) -> None:
    """Recompile MO shards then run a targeted (or full) Sphinx HTML build.

    Parameters
    ----------
    changed_rst_paths
        Non-empty set  → build only those RST files (e.g. ``snapping.rst``).
        ``None`` or empty set → full incremental build.
    """
    if not po_path.exists():
        debug_log("[POWatcher] PO file missing, skipping HTML rebuild: %s", po_path)
        return

    if cfg is None:
        cfg = _config_for(project_root, lang)
    if cfg is None or _commands is None:
        debug_log(
            "[POWatcher] no build configuration for %s; skipping HTML rebuild", lang,
        )
        return

    env = _commands.child_environment(cfg, lang)

    # Step 1: recompile PO → per-document MO shards
    subprocess.run(
        _commands.smart_mo_argv(cfg, lang), check=False, cwd=str(project_root), env=env,
    )

    # Step 2: Sphinx HTML build — targeted when changed files are known
    resolved: list[str] = []
    for rst_rel in sorted(changed_rst_paths or ()):
        # rst_rel is e.g. "manual/editors/3dview/controls/snapping.rst"
        full = cfg.project_root / rst_rel
        if full.exists():
            resolved.append(str(full))
    if resolved:
        debug_log(
            "[POWatcher] targeted HTML rebuild: %s",
            ", ".join(Path(p).name for p in resolved),
        )
    cmd = _commands.sphinx_build_argv(cfg, lang, quiet=True, filenames=resolved)
    subprocess.run(cmd, check=False, cwd=str(project_root), env=env)


# ---------------------------------------------------------------------------
# Per-language state used by MultiPOWatcher
# ---------------------------------------------------------------------------

class _LangState:
    """Mutable state for one language tracked by MultiPOWatcher."""
    __slots__ = ("po_path", "last_mtime", "snapshot")

    def __init__(self, po_path: Path, last_mtime: float, snapshot: _Snapshot) -> None:
        self.po_path = po_path
        self.last_mtime = last_mtime
        self.snapshot = snapshot


# ---------------------------------------------------------------------------
# MultiPOWatcher — single thread, all languages
# ---------------------------------------------------------------------------

class MultiPOWatcher(threading.Thread):
    """Single daemon thread watching ALL locale/<lang>/LC_MESSAGES/blender_manual.po.

    Parameters
    ----------
    project_root : repository root (contains ``locale/`` and ``manual/``)
    build_dir    : top-level build directory (e.g. ``build/``);
                   per-language sub-dirs are derived as ``build/<lang>/``
    invalidate   : callable(lang) that evicts the in-memory search-index cache
    interval     : poll interval in seconds (default 5)
    build_config : the resolved MultiLanguageBuildConfig the server was
                   started with; command lines for the rebuild steps are
                   derived from it (see common.build_commands)
    rebuild_html : when True (default) a PO change also triggers a targeted
                   Sphinx HTML rebuild.  Set False under ``make liveall``,
                   where sphinx-autobuild already rebuilds HTML — leaving it
                   True there would double-build the same ``build/<lang>/``
                   output and doctrees.  The search-index rebuild always runs.

    The watcher re-scans ``locale/`` on every poll, so languages added after
    startup are automatically included without restarting the server.
    """

    daemon = True

    def __init__(
        self,
        project_root: Path,
        build_dir: Path,
        invalidate,
        interval: int = 5,
        rebuild_html: bool = True,
        build_config=None,
    ) -> None:
        super().__init__(name="MultiPOWatcher")
        self.project_root = project_root
        self.build_dir = build_dir
        self.invalidate = invalidate
        self.interval = interval
        self.rebuild_html = rebuild_html
        # The launcher's resolved configuration (serve_docs passes it through);
        # None means "resolve from the environment once, on first use".
        self.build_config = build_config
        self.rst_root = project_root / _RST_SOURCE_DIR

        # Per-language state; populated by _sync_langs()
        self._langs: dict[str, _LangState] = {}
        self._sync_langs()

    # ------------------------------------------------------------------
    def _discover_po_files(self) -> dict[str, Path]:
        """Return ``{lang: po_path}`` for every PO found under ``locale/``."""
        found: dict[str, Path] = {}
        locale_root = self.project_root / _LOCALE_DIR
        if not locale_root.is_dir():
            return found
        for entry in sorted(locale_root.iterdir()):
            if not entry.is_dir():
                continue
            po = entry / _LC_MESSAGES / _PO_FILENAME
            if po.is_file():
                found[entry.name] = po
        return found

    def _sync_langs(self) -> None:
        """Add newly discovered languages to ``_langs``; ignore already-tracked ones."""
        for lang, po_path in self._discover_po_files().items():
            if lang in self._langs:
                continue  # already tracked

            try:
                po_mtime = po_path.stat().st_mtime
            except FileNotFoundError:
                po_mtime = 0.0

            try:
                idx_mtime = (self.build_dir / lang / _SEARCH_INDEX_FILENAME).stat().st_mtime
            except FileNotFoundError:
                idx_mtime = 0.0

            # If the PO is newer than the index, set last_mtime=0 so the
            # first _poll() call fires an immediate rebuild (no sleep).
            if po_mtime > idx_mtime:
                last_mtime = 0.0
                debug_log(
                    "[MultiPOWatcher] %s/%s newer than index — "
                    "rebuild queued for startup",
                    lang, _PO_FILENAME,
                )
            else:
                last_mtime = po_mtime

            # Load snapshot only when we won't rebuild immediately.
            snapshot = _load_po_snapshot(po_path) if last_mtime != 0.0 else {}
            self._langs[lang] = _LangState(po_path, last_mtime, snapshot)
            debug_log("[MultiPOWatcher] tracking %s", lang)

    # ------------------------------------------------------------------
    def run(self) -> None:
        # First check fires immediately (no sleep) so startup-stale indexes
        # are rebuilt before the first user request, not up to `interval` s later.
        self._poll_all()
        while True:
            time.sleep(self.interval)
            self._sync_langs()   # pick up new languages added after startup
            self._poll_all()

    def _poll_all(self) -> None:
        """Check every tracked language for PO mtime changes."""
        for lang, state in list(self._langs.items()):
            try:
                mtime = state.po_path.stat().st_mtime
            except FileNotFoundError:
                continue
            if mtime == state.last_mtime:
                continue
            self._on_change(lang, state, mtime)

    def _on_change(self, lang: str, state: _LangState, new_mtime: float) -> None:
        """Handle a detected PO mtime change for *lang*."""
        state.last_mtime = new_mtime
        cfg = _config_for(self.project_root, lang, getattr(self, "build_config", None))

        new_snapshot = _load_po_snapshot(state.po_path)
        changed_rst: set[str] | None = (
            _find_changed_rst_paths(state.snapshot, new_snapshot) or None
        )
        state.snapshot = new_snapshot

        if changed_rst:
            debug_log(
                "[MultiPOWatcher] %s/%s — %d RST file(s) changed: %s",
                lang, _PO_FILENAME, len(changed_rst),
                ", ".join(sorted(changed_rst)[:3]) + ("…" if len(changed_rst) > 3 else ""),
            )
        else:
            debug_log(
                "[MultiPOWatcher] %s/%s changed (full rebuild)", lang, _PO_FILENAME,
            )

        # 1. Rebuild search index first — no Sphinx run needed.
        _rebuild_index(
            state.po_path, self.rst_root,
            self.build_dir / lang, lang, cfg,
        )
        self.invalidate(lang)
        debug_log("[MultiPOWatcher] search index hot-swapped for %s", lang)

        # 2. Rebuild HTML in background — targeted to changed RST files only.
        # Skipped when rebuild_html is False (e.g. under 'make liveall', where
        # sphinx-autobuild already owns HTML rebuilds for this build/<lang>/).
        if not self.rebuild_html:
            debug_log(
                "[MultiPOWatcher] rebuild_html=False; leaving HTML to the live "
                "builder for %s", lang,
            )
            return
        threading.Thread(
            target=_rebuild_html,
            args=(
                self.project_root, self.build_dir / lang,
                lang, state.po_path, cfg, changed_rst,
            ),
            name=f"MultiPOWatcher-html-{lang}",
            daemon=True,
        ).start()
        debug_log(
            "[MultiPOWatcher] HTML rebuild started in background for %s", lang,
        )
