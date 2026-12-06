"""The search endpoint: a query string in, Server-Sent Events out.

Events are ``{"hits": [...]}`` (at most one, best score first, one hit per page
section) followed by ``{"done": true, "total": N}``. An unusable request or index
ends with ``{"error": ..., "done": true, "total": 0}``.
"""

import dataclasses
import json
from collections.abc import Iterable, Iterator
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs

from sphinx.util.logging import getLogger

from common.constants import DEFAULT_LANGUAGE, SearchField

from .index_loader import load_index_for
from .index_searcher import run_parallel_search
from .searchable_record import SearchHit, SearchRequest

Event = dict[str, object]

_logger = getLogger(__name__)
_DISCONNECTED = (BrokenPipeError, ConnectionResetError, OSError)


def _ranked(hits: Iterable[SearchHit]) -> list[SearchHit]:
    """Hits by score, best first, keeping the first hit of each page section."""
    seen: set[str] = set()
    ranked = []
    for hit in sorted(hits, key=lambda h: h.score, reverse=True):
        key = hit.fragment_url or (hit.html_page + hit.section_key)
        if key not in seen:
            seen.add(key)
            ranked.append(hit)
    return ranked


def search_events(query_string: str, build_dir: Path) -> Iterator[Event]:
    """The events answering one ``/api/search`` query string."""
    request = SearchRequest.from_qs(parse_qs(query_string))
    if request.lang == DEFAULT_LANGUAGE:
        # The source language has no translation, so only its msgid can match.
        request = dataclasses.replace(request, field=SearchField.MSGID)
    if not request.query:
        yield {"done": True, "total": 0}
        return
    try:
        index = load_index_for(build_dir, request.lang)
    except Exception as exc:  # a damaged index answers like any other search failure
        _logger.debug("api/search index error: %s", exc)
        yield {"error": f"index not readable for lang={request.lang}", "done": True, "total": 0}
        return
    if index is None:
        yield {"error": f"index not found for lang={request.lang}", "done": True, "total": 0}
        return
    _logger.debug("api/search query=%r lang=%s regex=%s cs=%s ww=%s", request.query,
                  request.lang, request.regex, request.case_sensitive, request.whole_word)
    try:
        hits = _ranked(hit for batch in run_parallel_search(index, request) for hit in batch)
    except Exception as exc:  # e.g. a worker failure: report it to the client
        _logger.debug("api/search error: %s", exc)
        yield {"error": str(exc), "done": True, "total": 0}
        return
    if hits:
        yield {"hits": [dataclasses.asdict(hit) for hit in hits]}
    yield {"done": True, "total": len(hits)}


def stream_events(handler: BaseHTTPRequestHandler, events: Iterable[Event]) -> None:
    """Send *events* as a Server-Sent Events response; stop when the client leaves."""
    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
    handler.send_header("Cache-Control", "no-cache")
    handler.send_header("X-Accel-Buffering", "no")
    handler.send_header("Access-Control-Allow-Origin", "*")
    handler.end_headers()
    for event in events:
        try:
            handler.wfile.write(f"data: {json.dumps(event, ensure_ascii=False)}\n\n".encode("utf-8"))
            handler.wfile.flush()
        except _DISCONNECTED:
            return
