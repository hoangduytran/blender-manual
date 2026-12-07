"""Find's consumer of PO changes: refresh the language's search index.

Registered with the server's :class:`common.po_changes.PoChangeWatcher`. It
only rebuilds ``build/<lang>/searchindex.pkl.gz`` from the PO (no Sphinx run)
and evicts the in-memory copy; MO compilation and HTML rebuilding belong to
another listener (incremental.html_rebuild) and are not Find's concern.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from sphinx.util.logging import getLogger

from common import build_commands  # type: ignore[import-not-found]
from common.constants import RST_SOURCE_DIR, SEARCH_INDEX_FILENAME  # type: ignore[import-not-found]
from common.po_changes import PoChange  # type: ignore[import-not-found]

_logger = getLogger(__name__)


def _rebuild_index(po_path: Path, rst_root: Path, build_dir: Path, lang: str, cfg=None) -> None:
    """Run ``index_builder.py`` as a child process (reads the PO directly)."""
    if cfg is not None:
        cmd = build_commands.index_builder_argv(cfg, lang)
        env = build_commands.child_environment(cfg, lang)
    else:
        cmd = [
            sys.executable, str(Path(__file__).parent / "index_builder.py"),
            "--po", str(po_path),
            "--rst", str(rst_root),
            "--build", str(build_dir),
            "--lang", lang,
        ]
        env = None
    subprocess.run(cmd, check=False, env=env)


class SearchIndexRefresher:
    """Rebuild and hot-swap a language's search index when its PO changes."""

    def __init__(self, project_root: Path, build_dir: Path, invalidate: Callable[[str], None]) -> None:
        self.build_dir = build_dir
        self.rst_root = project_root / RST_SOURCE_DIR
        self.invalidate = invalidate

    def needs_initial_refresh(self, language: str, po_path: Path) -> bool:
        """The PO is newer than the language's index (or there is no index)."""
        try:
            po_mtime = po_path.stat().st_mtime
        except FileNotFoundError:
            return False
        try:
            index_mtime = (self.build_dir / language / SEARCH_INDEX_FILENAME).stat().st_mtime
        except FileNotFoundError:
            index_mtime = 0.0
        return po_mtime > index_mtime

    def on_po_change(self, change: PoChange) -> None:
        _rebuild_index(change.po_path, self.rst_root, self.build_dir / change.language,
                       change.language, change.build_config)
        self.invalidate(change.language)
        _logger.debug("[search] index hot-swapped for %s", change.language)
