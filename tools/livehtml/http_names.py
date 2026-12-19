"""HTTP and Server-Sent Events names shared by LiveHTML serving and serve_docs.

Every value is sent to browsers or read from them: spellings are part of the
protocol with ``tools/live_dom.js``, ``tools/live_dom_worker.js`` and the
injected Find overlay, and must not change.
"""

from enum import StrEnum


class HttpHeader(StrEnum):
    """Request and response header names."""

    CONTENT_TYPE = "Content-Type"
    CONTENT_LENGTH = "Content-Length"
    CONNECTION = "Connection"
    CACHE_CONTROL = "Cache-Control"
    ETAG = "ETag"
    IF_NONE_MATCH = "If-None-Match"
    LOCATION = "Location"
    LAST_EVENT_ID = "Last-Event-ID"
    ACCEL_BUFFERING = "X-Accel-Buffering"
    ALLOW_ORIGIN = "Access-Control-Allow-Origin"
    SERVING_TRACE = "X-Serving-Trace"
    MANUAL_GENERATION = "X-Manual-Generation"
    MANUAL_CONFIG = "X-Manual-Config"      # client configuration fingerprint on /__livereload


class CacheDirective(StrEnum):
    """``Cache-Control`` header values."""

    NO_STORE = "no-store"
    NO_CACHE = "no-cache"
    NO_CACHE_NO_STORE = "no-cache, no-store"


class ContentType(StrEnum):
    """``Content-Type`` header values."""

    EVENT_STREAM = "text/event-stream; charset=utf-8"
    PLAIN_TEXT = "text/plain; charset=utf-8"
    HTML = "text/html; charset=utf-8"
    JSON = "application/json"


class SseEvent(StrEnum):
    """Server-Sent Events ``event:`` names listened to by the browser scripts."""

    GENERATION = "generation"
    GENERATIONS = "generations"


class DomPayloadKey(StrEnum):
    """JSON keys of DOM-journal payloads read by the browser scripts."""

    GENERATION = "generation"
    GENERATIONS = "generations"
    RELOAD = "reload"
    FROM = "from"
    TO = "to"
    ROUTE = "route"


# Value of X-Accel-Buffering that disables proxy buffering of a stream.
ACCEL_BUFFERING_OFF = "no"
# Access-Control-Allow-Origin value admitting any origin.
ANY_ORIGIN = "*"
# Prefix of a weak entity tag (RFC 9110 section 8.8.3).
WEAK_ETAG_PREFIX = "W/"
# If-None-Match value matching any current representation.
ANY_ETAG = "*"
# Separator between entity tags in an If-None-Match list.
ETAG_LIST_SEPARATOR = ","
# The protocol version of a response whose ETag a browser may revalidate (reload_response).
HTTP_1_1 = "HTTP/1.1"
# Connection value that ends the connection after the response.
CONNECTION_CLOSE = "close"
