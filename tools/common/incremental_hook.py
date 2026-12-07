"""The docs server's single entry to Incremental LiveHTML: :func:`load_incremental`.

Like Find (common.search_hook), the feature is optional and the server never
branches on availability: it gets the feature, or :class:`DisabledIncremental`
when it is switched off (``--no-incremental``) or ``tools/incremental`` is not
installed, in which case a PO change rebuilds no pages.

The feature's part in the server is one consumer of PO changes (compile the
language's MO shards, rebuild the affected pages). Its build-time part (the
shard compiler before each translated Sphinx run) is a launcher stage.
"""

from __future__ import annotations

from typing import Protocol

from sphinx.util.logging import getLogger

from common.po_changes import PoChangeListener  # type: ignore[import-not-found]

_logger = getLogger(__name__)


class Incremental(Protocol):
    """What the docs server needs from Incremental LiveHTML."""

    def po_listener(self) -> PoChangeListener | None: ...
    def stop(self) -> None: ...


class DisabledIncremental:
    """No live page regeneration on PO changes."""

    def po_listener(self) -> PoChangeListener | None:
        return None

    def stop(self) -> None:
        pass


def load_incremental(disabled: bool = False) -> Incremental:
    """Incremental LiveHTML, or :class:`DisabledIncremental` when off or not installed."""
    if disabled:
        return DisabledIncremental()
    try:
        from incremental.feature import IncrementalFeature  # noqa: PLC0415 - optional feature, imported only here
    except ImportError as exc:
        _logger.debug("Incremental LiveHTML not available: %s", exc)
        return DisabledIncremental()
    return IncrementalFeature()
