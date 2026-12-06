"""The docs server's single entry to Find: :func:`load_search`.

The server holds one :class:`Search` and never branches on availability: it gets
:class:`~search.feature.SearchFeature`, or :class:`DisabledSearch` when Find
(``tools/search``) is not installed or cannot be imported, in which case
Sphinx's own static search page stays in use.

This contract lives with the server, not in ``tools/search``, so the server
starts whether or not Find is present.
"""

from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Protocol

from sphinx.util.logging import getLogger

from common.po_changes import PoChangeListener  # type: ignore[import-not-found]

_logger = getLogger(__name__)


class Search(Protocol):
    """What the docs server needs from the Find feature."""

    def start(self, langs: list[str]) -> None: ...
    def po_listener(self, project_root: Path) -> PoChangeListener | None: ...
    def overlay(self, lang: str) -> str: ...
    def redirect(self, lang: str, path: str, query_string: str) -> str | None: ...
    def serve(self, handler: BaseHTTPRequestHandler, query_string: str) -> None: ...
    def stop(self) -> None: ...


class DisabledSearch:
    """No search engine: no overlay, no redirect, and the endpoint answers 503."""

    def start(self, langs: list[str]) -> None:
        pass

    def po_listener(self, project_root: Path) -> PoChangeListener | None:
        return None

    def overlay(self, lang: str) -> str:
        return ""

    def redirect(self, lang: str, path: str, query_string: str) -> str | None:
        return None

    def serve(self, handler: BaseHTTPRequestHandler, query_string: str) -> None:
        handler.send_response(503)
        handler.send_header("Content-Type", "application/json")
        handler.end_headers()
        handler.wfile.write(b'{"error":"search engine not available"}')

    def stop(self) -> None:
        pass


def load_search(build_dir: Path) -> Search:
    """The Find feature for *build_dir*, or :class:`DisabledSearch` without its engine."""
    try:
        from search.feature import SearchFeature  # noqa: PLC0415 - optional feature, imported only here
    except ImportError as exc:
        _logger.debug("PO search engine not available: %s", exc)
        return DisabledSearch()
    return SearchFeature(build_dir)
