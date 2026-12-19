"""Bounded SSE subscribers, independent of the request/Find worker pool."""

from concurrent.futures import ThreadPoolExecutor
import json
import select
import socket
from threading import BoundedSemaphore
from http import HTTPStatus
from time import monotonic

from common.constants import COMPACT_JSON_SEPARATORS
from livehtml.http_names import (
    ACCEL_BUFFERING_OFF,
    CacheDirective,
    ContentType,
    DomPayloadKey,
    HttpHeader,
    SseEvent,
)

EVENTS_PATH = "/__manual_dom_events"
FRAGMENT_PATH = "/__manual_dom_fragment"
SCRIPT_PATH = "/__manual_dom.js"
WORKER_PATH = "/__manual_dom_worker.js"
MAX_SUBSCRIBERS = 32
HEARTBEAT_SECONDS = 12
# Language token of a stream that multiplexes every language's generation.
ALL_LANGUAGES = "*"
# Seconds a subscriber socket may block on one send.
SEND_TIMEOUT_SECONDS = 3
# Seconds one wait for a newer generation may last before the heartbeat check.
GENERATION_WAIT_SECONDS = 1
# select() timeout that polls without blocking.
POLL_NOW = 0
# Bytes peeked to tell a closed subscriber from an idle one.
PEEK_BYTES = 1
# Stream preambles: browser reconnect delay (ms), sent when refusing or accepting.
REFUSED_STREAM_PREAMBLE = b"retry: 2000\n\n"
CONNECTED_STREAM_PREAMBLE = b"retry: 1000\n: connected\n\n"
HEARTBEAT_COMMENT = b": heartbeat\n\n"


class DomStreams:
    """Server-Sent Event streams that tell browsers when a language's visible generation changes.

    At most :data:`MAX_SUBSCRIBERS` streams run at once, each on its own thread of a dedicated
    pool, so long-lived subscribers never occupy the request/Find workers. *state* is the
    serving state (``livehtml.serving``): streams block in its ``wait_dom_generation`` /
    ``wait_dom_generations`` and stop when its ``stop_dom_streams`` is called.
    """

    def __init__(self, state):
        self.state = state
        self.slots = BoundedSemaphore(MAX_SUBSCRIBERS)
        self.pool = ThreadPoolExecutor(max_workers=MAX_SUBSCRIBERS, thread_name_prefix="manual-dom-sse")

    def attach(self, handler, language, previous):
        """Answer an event-stream request on *handler* and, if a slot is free, start streaming.

        Without a free slot the response is a short ``text/event-stream`` that only tells the
        browser to retry after two seconds; returns ``False``. Otherwise the request socket is
        duplicated (with a :data:`SEND_TIMEOUT_SECONDS` send timeout), the stream headers are
        sent and :meth:`_stream` is submitted to the pool with the duplicate, so the handler can
        finish its request; returns ``True``. *language* is a language code or
        :data:`ALL_LANGUAGES`; *previous* is the generation the browser already has (ignored for
        :data:`ALL_LANGUAGES`). On any exception the duplicate is closed, the slot released and
        the exception re-raised.
        """
        has_free_slot = self.slots.acquire(blocking=False)
        if not has_free_slot:
            handler.send_response(HTTPStatus.OK)
            handler.send_header(HttpHeader.CONTENT_TYPE, ContentType.EVENT_STREAM)
            handler.send_header(HttpHeader.CACHE_CONTROL, CacheDirective.NO_STORE)
            handler.end_headers()
            handler.wfile.write(REFUSED_STREAM_PREAMBLE)
            return False
        duplicate = None
        try:
            duplicate = handler.connection.dup()
            duplicate.settimeout(SEND_TIMEOUT_SECONDS)
            handler.send_response(HTTPStatus.OK)
            handler.send_header(HttpHeader.CONTENT_TYPE, ContentType.EVENT_STREAM)
            handler.send_header(HttpHeader.CACHE_CONTROL, CacheDirective.NO_CACHE_NO_STORE)
            handler.send_header(HttpHeader.ACCEL_BUFFERING, ACCEL_BUFFERING_OFF)
            handler.end_headers()
            self.pool.submit(self._stream, duplicate, language, previous)
        except BaseException:
            if duplicate is not None:
                duplicate.close()
            self.slots.release()
            raise
        return True

    def _stream(self, connection, language, previous):
        """Pool thread: push generation changes to one subscriber until it or the server stops.

        Sends the connected preamble, then loops: returns when the browser closed its end or the
        serving state is stopping; otherwise waits up to :data:`GENERATION_WAIT_SECONDS` for a
        newer generation and sends a ``generation`` (single language, with an ``id:`` the browser
        sends back as ``Last-Event-ID``) or ``generations`` (all languages) event, or a heartbeat
        comment after :data:`HEARTBEAT_SECONDS` without one. Socket errors end the stream
        quietly. Always closes *connection* and releases the subscriber slot.
        """
        try:
            with connection:
                connection.sendall(CONNECTED_STREAM_PREAMBLE)
                heartbeat = monotonic()
                multiplexed = language == ALL_LANGUAGES
                if multiplexed:
                    previous = {}
                while True:
                    if _subscriber_closed(connection):
                        return
                    if multiplexed:
                        current = self.state.wait_dom_generations(previous, GENERATION_WAIT_SECONDS)
                    else:
                        current = self.state.wait_dom_generation(language, previous, GENERATION_WAIT_SECONDS)
                    if current is None:
                        return
                    has_new_generation = current != previous
                    if has_new_generation:
                        if multiplexed:
                            message = _generations_message(current)
                        else:
                            message = _generation_message(current)
                        connection.sendall(message.encode())
                        previous = current
                        heartbeat = monotonic()
                    elif monotonic() - heartbeat >= HEARTBEAT_SECONDS:
                        connection.sendall(HEARTBEAT_COMMENT)
                        heartbeat = monotonic()
        except OSError:
            pass
        finally:
            self.slots.release()

    def close(self):
        """Stop every stream and wait for the pool threads to finish (at most about one wait period)."""
        self.state.stop_dom_streams()
        self.pool.shutdown(wait=True)


def _subscriber_closed(connection):
    """True when the browser closed its end (readable with no pending byte)."""
    ready, _, _ = select.select([connection], [], [], POLL_NOW)
    return bool(ready) and not connection.recv(PEEK_BYTES, socket.MSG_PEEK)


def _generations_message(generations):
    data = json.dumps({DomPayloadKey.GENERATIONS: generations}, separators=COMPACT_JSON_SEPARATORS)
    return f"event: {SseEvent.GENERATIONS}\ndata: {data}\n\n"


def _generation_message(generation):
    data = json.dumps({DomPayloadKey.GENERATION: generation}, separators=COMPACT_JSON_SEPARATORS)
    return f"id: {generation}\nevent: {SseEvent.GENERATION}\ndata: {data}\n\n"
