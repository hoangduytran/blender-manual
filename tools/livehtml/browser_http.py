"""Bounded SSE subscribers, independent of the request/Find worker pool."""

from concurrent.futures import ThreadPoolExecutor
import json
import select
import socket
from threading import BoundedSemaphore
from time import monotonic

EVENTS_PATH = "/__manual_dom_events"
FRAGMENT_PATH = "/__manual_dom_fragment"
SCRIPT_PATH = "/__manual_dom.js"
WORKER_PATH = "/__manual_dom_worker.js"
MAX_SUBSCRIBERS = 32
HEARTBEAT_SECONDS = 12


class DomStreams:
    def __init__(self, state):
        self.state = state
        self.slots = BoundedSemaphore(MAX_SUBSCRIBERS)
        self.pool = ThreadPoolExecutor(max_workers=MAX_SUBSCRIBERS, thread_name_prefix="manual-dom-sse")

    def attach(self, handler, language, previous):
        if not self.slots.acquire(blocking=False):
            handler.send_response(200)
            handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
            handler.send_header("Cache-Control", "no-store")
            handler.end_headers()
            handler.wfile.write(b"retry: 2000\n\n")
            return False
        duplicate = None
        try:
            duplicate = handler.connection.dup()
            duplicate.settimeout(3)
            handler.send_response(200)
            handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
            handler.send_header("Cache-Control", "no-cache, no-store")
            handler.send_header("X-Accel-Buffering", "no")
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
                connection.sendall(b"retry: 1000\n: connected\n\n")
                heartbeat = monotonic()
                multiplexed = language == "*"
                if multiplexed:
                    previous = {}
                while True:
                    ready, _, _ = select.select([connection], [], [], 0)
                    if ready and not connection.recv(1, socket.MSG_PEEK):
                        return
                    if multiplexed:
                        current = self.state.wait_dom_generations(previous, 1)
                    else:
                        current = self.state.wait_dom_generation(language, previous, 1)
                    if current is None:
                        return
                    if current != previous:
                        if multiplexed:
                            data = json.dumps({"generations": current}, separators=(",", ":"))
                            message = f"event: generations\ndata: {data}\n\n"
                        else:
                            data = json.dumps({"generation": current}, separators=(",", ":"))
                            message = f"id: {current}\nevent: generation\ndata: {data}\n\n"
                        connection.sendall(message.encode())
                        previous = current
                        heartbeat = monotonic()
                    elif monotonic() - heartbeat >= HEARTBEAT_SECONDS:
                        connection.sendall(b": heartbeat\n\n")
                        heartbeat = monotonic()
        except OSError:
            pass
        finally:
            self.slots.release()

    def close(self):
        self.state.stop_dom_streams()
        self.pool.shutdown(wait=True)
