"""Incremental LiveHTML as the docs server sees it (loaded by common.incremental_hook)."""

from __future__ import annotations

from incremental.html_rebuild import PoHtmlRebuilder


class IncrementalFeature:
    """Rebuilds a language's shards and pages when its PO changes."""

    def __init__(self) -> None:
        self._rebuilder: PoHtmlRebuilder | None = None

    def po_listener(self) -> PoHtmlRebuilder:
        if self._rebuilder is None:
            self._rebuilder = PoHtmlRebuilder()
        return self._rebuilder

    def stop(self) -> None:
        """Stop the running rebuild and drop pending ones (the next build catches up)."""
        if self._rebuilder is not None:
            self._rebuilder.close()
