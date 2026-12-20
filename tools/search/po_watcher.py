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

``POWatcher`` (single-language) is retained for callers that start one
watcher per language; it delegates to the same helpers.
"""

from __future__ import annotations

import logging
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

try:
    from common.constants import (  # type: ignore[import-not-found]
        LC_MESSAGES as _LC_MESSAGES,
        LOCALE_DIR as _LOCALE_DIR,
        PO_FILENAME as _PO_FILENAME,
        RST_SOURCE_DIR as _RST_SOURCE_DIR,
        SEARCH_INDEX_FILENAME as _SEARCH_INDEX_FILENAME,
    )
except ImportError:
    _LC_MESSAGES = "LC_MESSAGES"
    _LOCALE_DIR = "locale"
    _PO_FILENAME = "blender_manual.po"
    _RST_SOURCE_DIR = "manual"
    _SEARCH_INDEX_FILENAME = "searchindex.pkl.gz"

# Changed RST files named in a log line before the list is cut short.
_LOGGED_RST_FILES = 3
# msgstr of a message absent from the previous catalogue (never a real value).
_MISSING_MSGSTR = "__MISSING__"


def _rst_preview(changed_rst) -> str:
    """The first few changed RST files, with an ellipsis when there are more."""
    shown = ", ".join(sorted(changed_rst)[:_LOGGED_RST_FILES])
    return shown + ("…" if len(changed_rst) > _LOGGED_RST_FILES else "")


try:
    if __package__:
        from .po_parser import read_po_file as _read_po_file
    else:
        from search.po_parser import read_po_file as _read_po_file  # type: ignore[no-redef]
    _HAS_PO_PARSER = True
except ImportError:
    _read_po_file = None  # type: ignore[assignment]
    _HAS_PO_PARSER = False

# A stdlib logger: this module runs in the serve_docs process, never inside Sphinx (check i, LR-1).
_logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Type alias: {(msgctxt, msgid): (msgstr, [rst_rel_path, ...])}
# ---------------------------------------------------------------------------
_Snapshot = dict[tuple[str | None, str], tuple[str, list[str]]]


# ---------------------------------------------------------------------------
# PO snapshot helpers
# ---------------------------------------------------------------------------

def _load_po_snapshot(po_path: Path) -> _Snapshot:
    """Parse *po_path* into ``{(msgctxt, msgid): (msgstr, [rst_rel_path, ...])}``.

    Keyed by gettext identity (context and msgid), so messages that differ
    only in context are compared separately. Returns ``{}``
    when the PO parser is unavailable or the file cannot be parsed (any
    exception is logged as a WARNING, with its traceback, and swallowed).
    """
    if not _HAS_PO_PARSER or _read_po_file is None:
        return {}
    try:
        entries = _read_po_file(po_path)
        return {(e.msgctxt, e.msgid): (e.msgstr, [loc[0] for loc in e.locations]) for e in entries}
    except Exception as exc:
        _logger.warning("[POWatcher] snapshot load failed for %s: %s", po_path.name, exc, exc_info=exc)
        return {}


def _find_changed_rst_paths(old: _Snapshot, new: _Snapshot) -> set[str]:
    """Return RST paths whose ``msgstr`` changed between *old* and *new*.

    Returns an empty set when *old* is empty (no baseline — caller should
    fall back to a full incremental build).
    """
    if not old:
        return set()
    changed: set[str] = set()
    for key, (new_msgstr, rst_paths) in new.items():
        old_msgstr, _ = old.get(key, (_MISSING_MSGSTR, []))
        if new_msgstr != old_msgstr:
            changed.update(rst_paths)
    for key, (_, rst_paths) in old.items():
        if key not in new:
            changed.update(rst_paths)
    return changed


# ---------------------------------------------------------------------------
# Build configuration lookup
# ---------------------------------------------------------------------------

_RESOLVED: dict = {}
# The last configuration error reported for each project root. An expected configuration error is reported once per
# change of its text, without a traceback: its message is the diagnosis, and one save may resolve twice (L3c S2).
_CONFIG_FAILURES: dict = {}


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
                if _CONFIG_FAILURES.get(project_root) != str(exc):
                    _CONFIG_FAILURES[project_root] = str(exc)
                    _logger.warning("[POWatcher] cannot resolve the build configuration: %s", exc)
                return None
            _CONFIG_FAILURES.pop(project_root, None)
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
    *,
    pass_fds: tuple[int, ...] = (),
) -> None:
    """Run ``index_builder.py`` as a child process (reads the PO directly).

    Parameters
    ----------
    po_path, rst_root, build_dir, lang
        Used to build the command line only when no configuration is
        available (standalone fallback: ``--po/--rst/--build/--lang``).
    cfg
        The resolved build configuration. When given (and
        ``common.build_commands`` is importable), the command line and the
        child environment come from ``build_commands`` and the path arguments
        above are not used.
    pass_fds
        Descriptors the child inherits: the session lock of a managed root (M11-F2), empty otherwise.

    Blocks until the child exits. The exit status is not checked: a failed
    rebuild leaves the previous index in place and is not reported to the
    caller.
    """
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
    subprocess.run(cmd, check=False, env=env, pass_fds=pass_fds)


def _rebuild_html(
    project_root: Path,
    build_dir: Path,
    lang: str,
    po_path: Path,
    cfg=None,
    changed_rst_paths: set[str] | None = None,
    *,
    lock: threading.Lock | None = None,
    pass_fds: tuple[int, ...] = (),
) -> None:
    """Recompile MO shards then run a targeted (or full) Sphinx HTML build.

    Parameters
    ----------
    project_root
        Working directory of both child processes; also used to resolve the
        configuration when *cfg* is ``None``.
    build_dir
        Not used; the output directory comes from the configuration.
    po_path
        The language's PO file; the rebuild is skipped when it is missing.
    cfg
        The resolved build configuration, or ``None`` to resolve it with
        :func:`_config_for`. Without a configuration the rebuild is skipped
        (logged at debug level).
    changed_rst_paths
        Non-empty set  → build only those RST files (e.g. ``snapping.rst``).
        ``None`` or empty set → full incremental build. Paths are relative
        to the project root; files that no longer exist are left out.
    lock
        Held for the whole rebuild when given: the watchers pass one lock per
        language, so two rebuilds never run ``sphinx-build`` on the same
        ``build/<lang>/`` at once (a later one waits for the earlier one).
    pass_fds
        Descriptors both children inherit: the session lock of a managed root (M11-F2), empty otherwise.

    Runs ``smart_mo_compile`` then ``sphinx-build`` with the commands and
    environment from ``common.build_commands``, blocking until each exits.
    Exit statuses are not checked.
    """
    if lock is not None:
        with lock:
            _rebuild_html(project_root, build_dir, lang, po_path, cfg, changed_rst_paths, pass_fds=pass_fds)
        return
    if not po_path.exists():
        _logger.debug("[POWatcher] PO file missing, skipping HTML rebuild: %s", po_path)
        return

    if cfg is None:
        cfg = _config_for(project_root, lang)
    if cfg is None or _commands is None:
        _logger.debug(
            "[POWatcher] no build configuration for %s; skipping HTML rebuild", lang,
        )
        return

    env = _commands.child_environment(cfg, lang)

    # Step 1: recompile PO → per-document MO shards
    subprocess.run(
        _commands.smart_mo_argv(cfg, lang), check=False, cwd=str(project_root), env=env, pass_fds=pass_fds,
    )

    # Step 2: Sphinx HTML build — targeted when changed files are known
    resolved: list[str] = []
    for rst_rel in sorted(changed_rst_paths or ()):
        # rst_rel is e.g. "manual/editors/3dview/controls/snapping.rst"
        full = cfg.project_root / rst_rel
        if full.exists():
            resolved.append(str(full))
    if resolved:
        _logger.debug(
            "[POWatcher] targeted HTML rebuild: %s",
            ", ".join(Path(p).name for p in resolved),
        )
    cmd = _commands.sphinx_build_argv(cfg, lang, quiet=True, filenames=resolved)
    subprocess.run(cmd, check=False, cwd=str(project_root), env=env, pass_fds=pass_fds)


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
    writer_fds   : descriptors every rebuild child inherits: the session lock a
                   managed server inherited (M11-F2); empty when unmanaged.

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
        writer_fds: tuple[int, ...] = (),
    ) -> None:
        """Store the settings (see the class docstring) and discover the languages present now.

        Discovery stats each PO and its search index and may parse PO files
        for the initial snapshots (:meth:`_sync_langs`); the thread is not
        started.
        """
        super().__init__(name="MultiPOWatcher")
        self.project_root = project_root
        self.build_dir = build_dir
        self.invalidate = invalidate
        self.interval = interval
        self.rebuild_html = rebuild_html
        self.writer_fds = writer_fds
        # The launcher's resolved configuration (serve_docs passes it through);
        # None means "resolve from the environment once, on first use".
        self.build_config = build_config
        self.rst_root = project_root / _RST_SOURCE_DIR

        # Per-language state; populated by _sync_langs()
        self._langs: dict[str, _LangState] = {}
        # One lock per language serialises its background HTML rebuilds.
        self._html_locks: dict[str, threading.Lock] = {}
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
        """Add newly discovered languages to ``_langs``; ignore already-tracked ones.

        A new language whose PO is newer than its search index (or has no
        index) gets ``last_mtime = 0.0`` and an empty snapshot, so the next
        poll rebuilds it at once with a full HTML rebuild. Otherwise its
        current mtime is recorded and its PO is parsed into the baseline
        snapshot. Languages whose PO disappeared stay tracked.
        """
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
                _logger.debug(
                    "[MultiPOWatcher] %s/%s newer than index — "
                    "rebuild queued for startup",
                    lang, _PO_FILENAME,
                )
            else:
                last_mtime = po_mtime

            # Load snapshot only when we won't rebuild immediately.
            snapshot = _load_po_snapshot(po_path) if last_mtime != 0.0 else {}
            self._langs[lang] = _LangState(po_path, last_mtime, snapshot)
            _logger.debug("[MultiPOWatcher] tracking %s", lang)

    # ------------------------------------------------------------------
    def run(self) -> None:
        """Poll every tracked language now, then every ``interval`` seconds, forever.

        New languages are discovered before each later poll. Runs on this
        daemon thread until the process exits; an exception raised by a poll
        ends the thread.
        """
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
        """Handle a detected PO mtime change for *lang*.

        Records *new_mtime*, re-parses the PO and diffs it against the previous
        snapshot to find the changed RST files (``None`` when there is no
        baseline or no difference, which means a full HTML rebuild). Then it
        rebuilds the search index synchronously on this thread, calls
        ``invalidate(lang)``, and, unless ``rebuild_html`` is False, starts a
        daemon thread running :func:`_rebuild_html`. The rebuilds of one
        language hold that language's lock, so a rebuild started while an
        earlier one still runs waits for it instead of building the same
        ``build/<lang>/`` concurrently.
        """
        state.last_mtime = new_mtime
        cfg = _config_for(self.project_root, lang, getattr(self, "build_config", None))

        new_snapshot = _load_po_snapshot(state.po_path)
        changed_rst: set[str] | None = (
            _find_changed_rst_paths(state.snapshot, new_snapshot) or None
        )
        state.snapshot = new_snapshot

        if changed_rst:
            _logger.debug(
                "[MultiPOWatcher] %s/%s — %d RST file(s) changed: %s",
                lang, _PO_FILENAME, len(changed_rst),
                _rst_preview(changed_rst),
            )
        else:
            _logger.debug(
                "[MultiPOWatcher] %s/%s changed (full rebuild)", lang, _PO_FILENAME,
            )

        # 1. Rebuild search index first — no Sphinx run needed.
        _rebuild_index(
            state.po_path, self.rst_root,
            self.build_dir / lang, lang, cfg, pass_fds=self.writer_fds,
        )
        self.invalidate(lang)
        _logger.debug("[MultiPOWatcher] search index hot-swapped for %s", lang)

        # 2. Rebuild HTML in background — targeted to changed RST files only.
        # Skipped when rebuild_html is False (e.g. under 'make liveall', where
        # sphinx-autobuild already owns HTML rebuilds for this build/<lang>/).
        if not self.rebuild_html:
            _logger.debug(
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
            kwargs={"lock": self._html_locks.setdefault(lang, threading.Lock()), "pass_fds": self.writer_fds},
            name=f"MultiPOWatcher-html-{lang}",
            daemon=True,
        ).start()
        _logger.debug(
            "[MultiPOWatcher] HTML rebuild started in background for %s", lang,
        )


# ---------------------------------------------------------------------------
# POWatcher — single-language wrapper (kept for backward compatibility)
# ---------------------------------------------------------------------------

class POWatcher(threading.Thread):
    """Watch one language's PO file and rebuild its search index when it changes.

    A daemon thread that polls a single ``blender_manual.po`` every *interval*
    seconds. On each detected change it (1) rebuilds that language's search
    index synchronously, (2) evicts the in-memory cache via the *invalidate*
    callback so the next query reads the fresh index, and (3) kicks off a
    background Sphinx HTML rebuild — targeted to just the changed RST files when
    they can be determined, otherwise a full rebuild.

    Prefer :class:`MultiPOWatcher` for new code: a single thread there watches
    every language and also auto-discovers languages added after startup. This
    class is retained for existing callers that construct one watcher per
    language, and delegates to the same module-level helpers
    (``_rebuild_index``, ``_rebuild_html``, ``_load_po_snapshot``).

    Notes:
        - Runs as a ``daemon`` thread, so it does not block interpreter exit.
        - The index rebuild is synchronous (blocks the poll loop briefly); the
          HTML rebuild runs in its own short-lived thread so the watcher keeps
          polling. Those threads take turns through one lock.
        - Not thread-safe to share across threads; create one per language.
    """

    daemon = True

    def __init__(
        self,
        po_path: Path,
        rst_root: Path,
        build_dir: Path,
        lang: str,
        invalidate,
        project_root: Path | None = None,
        interval: int = 5,
    ) -> None:
        """Initialise the watcher and decide whether a startup rebuild is due.

        Args:
            po_path: Path to the language's ``blender_manual.po`` to watch.
            rst_root: Root of the RST sources (``manual/``), used to resolve
                section anchors during the index rebuild.
            build_dir: This language's output directory (``build/<lang>/``);
                the search index is written/read here.
            lang: Language code (e.g. ``"vi"``).
            invalidate: Callback ``(lang: str) -> None`` that evicts *lang* from
                the in-memory index cache after a successful rebuild.
            project_root: Repository root; defaults to ``po_path.parents[3]``
                (``locale/<lang>/LC_MESSAGES/blender_manual.po`` → repo root).
            interval: Poll interval in seconds (default 5).

        Notes:
            If the PO file is newer than the existing index (or the index is
            missing), ``_last_mtime`` is set to ``0.0`` so the first
            :meth:`run` poll fires an immediate rebuild instead of waiting for
            the next edit. The PO snapshot is loaded eagerly only when no such
            startup rebuild is queued, since a queued rebuild reloads it anyway.
        """
        super().__init__(name=f"POWatcher-{lang}")
        self.po_path = po_path
        self.rst_root = rst_root
        self.build_dir = build_dir
        self.lang = lang
        self.invalidate = invalidate
        self.project_root = project_root or po_path.parents[3]
        self.interval = interval
        # Serialises this language's background HTML rebuilds (see _rebuild_html).
        self._html_lock = threading.Lock()

        try:
            po_mtime = po_path.stat().st_mtime
        except FileNotFoundError:
            po_mtime = 0.0

        try:
            idx_mtime = (build_dir / _SEARCH_INDEX_FILENAME).stat().st_mtime
        except FileNotFoundError:
            idx_mtime = 0.0

        if po_mtime > idx_mtime:
            _logger.debug(
                "[POWatcher] %s is newer than index — rebuild queued for startup",
                po_path.name,
            )
            self._last_mtime: float = 0.0
        else:
            self._last_mtime = po_mtime

        self._snapshot: _Snapshot = _load_po_snapshot(po_path) if self._last_mtime != 0.0 else {}

    def run(self) -> None:
        """Poll loop: check once immediately, then every *interval* seconds.

        The immediate first check lets a startup-stale index (see ``__init__``)
        be rebuilt before the first user request rather than up to *interval*
        seconds later. Runs until the process exits (daemon thread).
        """
        self._check()
        while True:
            time.sleep(self.interval)
            self._check()

    def _check(self) -> None:
        """Rebuild index + HTML if the PO file changed since the last check.

        Returns early (no-op) when the PO file is missing or its mtime is
        unchanged. On a real change it diffs the previous PO snapshot against
        the current one to find which RST files were affected, rebuilds the
        search index synchronously, invalidates the cache, then starts a
        background HTML rebuild scoped to those RST files (or a full rebuild
        when the changed set cannot be determined).
        """
        try:
            mtime = self.po_path.stat().st_mtime
        except FileNotFoundError:
            return
        if mtime == self._last_mtime:
            return
        self._last_mtime = mtime
        cfg = _config_for(self.project_root, self.lang)

        new_snapshot = _load_po_snapshot(self.po_path)
        changed_rst: set[str] | None = (
            _find_changed_rst_paths(self._snapshot, new_snapshot) or None
        )
        self._snapshot = new_snapshot

        if changed_rst:
            _logger.debug(
                "[POWatcher] %s — %d RST file(s): %s",
                self.po_path.name, len(changed_rst),
                _rst_preview(changed_rst),
            )
        else:
            _logger.debug("[POWatcher] %s changed (full rebuild)", self.po_path.name)

        _rebuild_index(self.po_path, self.rst_root, self.build_dir, self.lang, cfg)
        self.invalidate(self.lang)
        _logger.debug("[POWatcher] search index hot-swapped for %s", self.lang)

        threading.Thread(
            target=_rebuild_html,
            args=(self.project_root, self.build_dir, self.lang,
                  self.po_path, cfg, changed_rst),
            kwargs={"lock": self._html_lock},
            name=f"POWatcher-html-{self.lang}",
            daemon=True,
        ).start()
        _logger.debug("[POWatcher] HTML rebuild started in background for %s", self.lang)
