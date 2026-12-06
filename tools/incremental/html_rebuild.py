"""MO compilation + targeted HTML rebuild as a consumer of PO changes.

Registered with the server's :class:`common.po_changes.PoChangeWatcher` unless
``--no-search-html-rebuild`` is given (under liveall, sphinx-autobuild already
rebuilds HTML). It is independent of Find: ``make serve NO_FIND=1`` still
rebuilds pages after a PO edit.

Part of Incremental LiveHTML: it receives the same
:class:`~common.po_changes.PoChange` as Find and rebuilds shards and pages.
"""

from __future__ import annotations

import subprocess
import threading
from pathlib import Path

from sphinx.util.logging import getLogger

from common import build_commands  # type: ignore[import-not-found]
from common.page_mapping import doc_source  # type: ignore[import-not-found]
from common.po_changes import PoChange  # type: ignore[import-not-found]

_logger = getLogger(__name__)


def rebuild_html(change: PoChange) -> None:
    """Recompile MO shards, then run a targeted (or full incremental) Sphinx build.

    Targeted to the ``change.affected_documents`` whose RST exists; none known
    means a full incremental build. Skipped when the PO is gone or the language is not part
    of the build configuration.
    """
    if not change.po_path.exists():
        _logger.debug("[po_html] PO file missing, skipping HTML rebuild: %s", change.po_path)
        return
    cfg = change.build_config
    if cfg is None:
        _logger.debug("[po_html] no build configuration for %s; skipping HTML rebuild", change.language)
        return
    lang = change.language
    env = build_commands.child_environment(cfg, lang)
    subprocess.run(build_commands.smart_mo_argv(cfg, lang), check=False,
                   cwd=str(cfg.project_root), env=env)
    resolved = [str(path) for path in (doc_source(cfg.source_dir, slug)
                                       for slug in sorted(change.affected_documents))
                if path.is_file()]
    if resolved:
        _logger.debug("[po_html] targeted HTML rebuild: %s", ", ".join(Path(p).name for p in resolved))
    subprocess.run(build_commands.sphinx_build_argv(cfg, lang, quiet=True, filenames=resolved),
                   check=False, cwd=str(cfg.project_root), env=env)


class PoHtmlRebuilder:
    """Start :func:`rebuild_html` on a background thread for each PO change."""

    def needs_initial_refresh(self, language: str, po_path: Path) -> bool:
        return False   # smart_mo_compile decides staleness on the next build

    def on_po_change(self, change: PoChange) -> None:
        threading.Thread(target=rebuild_html, args=(change,),
                         name=f"po-html-{change.language}", daemon=True).start()
        _logger.debug("[po_html] HTML rebuild started in background for %s", change.language)
