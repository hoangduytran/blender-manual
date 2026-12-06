"""PO-based Find over ``<build_dir>/<lang>/`` search indexes, as the docs server uses it."""

import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, quote

from sphinx.util.logging import getLogger

from common.constants import QS_QUERY, SEARCH_API_PATH, SEARCH_OVERLAY_PARAM, SPHINX_SEARCH_PAGE

from .endpoint import search_events, stream_events
from .index_loader import invalidate_cache, prewarm
from .index_refresh import SearchIndexRefresher
from .index_searcher import shutdown_pool
from .ui import overlay_snippet

_logger = getLogger(__name__)


class SearchFeature:
    """Start, inject, answer, redirect and stop the Find feature."""

    def __init__(self, build_dir: Path) -> None:
        self.build_dir = build_dir

    def start(self, langs: list[str]) -> None:
        """Pre-warm each language's index in the background."""
        for lang in langs:
            threading.Thread(target=prewarm, args=(self.build_dir, lang),
                             name=f"search-prewarm-{lang}", daemon=True).start()
        _logger.debug("  Search: %s?q=…&lang=vi&mode=regex", SEARCH_API_PATH)

    def po_listener(self, project_root: Path) -> SearchIndexRefresher:
        """Refreshes a language's index when its PO changes (server's PO watcher)."""
        return SearchIndexRefresher(project_root, self.build_dir, invalidate_cache)

    def overlay(self, lang: str) -> str:
        return overlay_snippet(lang)

    def redirect(self, lang: str, path: str, query_string: str) -> str | None:
        """The overlay URL replacing Sphinx's ``search.html?q=...``, when there is a query."""
        if not path.endswith("/" + SPHINX_SEARCH_PAGE):
            return None
        query = parse_qs(query_string).get(QS_QUERY, [""])[0].strip()
        return f"/{lang}/?{SEARCH_OVERLAY_PARAM}={quote(query)}" if query else None

    def serve(self, handler: BaseHTTPRequestHandler, query_string: str) -> None:
        stream_events(handler, search_events(query_string, self.build_dir))

    def stop(self) -> None:
        shutdown_pool()
