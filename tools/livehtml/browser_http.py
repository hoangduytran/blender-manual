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
    def __init__(self, state):
        self.state = state
        self.slots = BoundedSemaphore(MAX_SUBSCRIBERS)
        self.pool = ThreadPoolExecutor(max_workers=MAX_SUBSCRIBERS, thread_name_prefix="manual-dom-sse")

    def attach(self, handler, language, previous):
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
