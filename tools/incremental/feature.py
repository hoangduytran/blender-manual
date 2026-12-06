"""Incremental LiveHTML as the docs server sees it (loaded by common.incremental_hook)."""

from __future__ import annotations

from incremental.html_rebuild import PoHtmlRebuilder


class IncrementalFeature:
    """Rebuilds a language's shards and pages when its PO changes."""

    def po_listener(self) -> PoHtmlRebuilder:
        return PoHtmlRebuilder()
