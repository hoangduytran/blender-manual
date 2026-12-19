"""Opt-in monotonic trace of serving-generation switches and request handling.

Enabled only when ``BF_LIVEHTML_SERVING_TRACE`` names a file. Each event is
one JSON line with ``time.monotonic_ns()`` (``t``) and the process id (``p``) (system-wide on macOS and Linux,
so it can be aligned with external observers on the same machine):

- ``publish``: a language's visible view changed (HTML, Find and the DOM
  journal together), recorded inside the ``ServingState`` lock;
- ``admit``: an HTML or Find request reached the handler;
- ``select``: the request chose its generation, recorded inside the same lock;
- ``computed`` (Find only): search finished before the response body;
- ``complete``: the response was written.

Requests carry the client's ``X-Serving-Trace`` header value when present.
Events are appended to memory and written by one background thread, so the
request path only takes a short in-process lock. Disabled, every call is a
single attribute check.

The writer thread starts on the first event, never on import: processes
that import this module without serving (the prewarmed Sphinx worker
requires ``threading.active_count() == 1``) must stay single-threaded.
"""

import atexit
import json
import os
import threading
import time
from enum import StrEnum
from itertools import count

from common.constants import COMPACT_JSON_SEPARATORS


ENV_SERVING_TRACE = 'BF_LIVEHTML_SERVING_TRACE'
# Seconds between background flushes of buffered events.
FLUSH_INTERVAL_SECONDS = .2
TRACE_LINE_END = '\n'


class TraceEvent(StrEnum):
    """Values of the ``e`` field: the phase an event records."""

    ADMIT = 'admit'
    SELECT = 'select'
    COMPUTED = 'computed'
    COMPLETE = 'complete'
    PUBLISH = 'publish'


class RequestKind(StrEnum):
    """Values of the ``kind`` field of an admitted request."""

    HTML = 'html'
    FIND = 'find'


class TraceField(StrEnum):
    """Field names of one trace line, read by the serving benchmarks."""

    TIME = 't'
    PROCESS = 'p'
    EVENT = 'e'
    ID = 'id'
    KIND = 'kind'
    LANGUAGE = 'lang'
    PATH = 'path'
    CLIENT = 'client'
    GENERATION = 'gen'
    STATUS = 'status'
    FROM = 'from'
    TO = 'to'


class _Tracer:
    """Buffer of trace events for one output file, written by a lazily started daemon thread.

    ``emit`` appends under ``lock`` and starts the writer on the first event; the writer
    flushes every :data:`FLUSH_INTERVAL_SECONDS`, and ``close`` is registered with
    :mod:`atexit`. ``write_lock`` serialises flushes, so the writer thread and ``close`` never
    interleave lines or reorder batches. ``local`` holds the id of the request the current
    thread is handling.
    """

    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.write_lock = threading.Lock()
        self.events = []
        self.ids = count(1)
        self.local = threading.local()
        self.stop = threading.Event()
        self.writer = None

    def emit(self, **event):
        """Stamp *event* with the monotonic time and process id and buffer it; thread-safe."""
        event[TraceField.TIME] = time.monotonic_ns()
        event[TraceField.PROCESS] = os.getpid()
        with self.lock:
            self.events.append(event)
            if self.writer is None:
                self.writer = threading.Thread(target=self._drain, name='serving-trace', daemon=True)
                self.writer.start()
                atexit.register(self.close)

    def flush(self):
        """Append the buffered events to the trace file as compact JSON lines.

        The whole flush holds ``write_lock``; the buffer is swapped out under ``lock`` (held only
        for the swap, so ``emit`` is never blocked by the file), then the file is opened in append
        mode and written without ``fsync``. Raises ``OSError`` if the file cannot be written (the
        swapped-out events are then lost).
        """
        with self.write_lock:
            with self.lock:
                events, self.events = self.events, []
            if events:
                with open(self.path, 'a', encoding='utf-8') as stream:
                    stream.write(''.join(json.dumps(event, separators=COMPACT_JSON_SEPARATORS) + TRACE_LINE_END
                                         for event in events))

    def close(self):
        """Stop the writer thread's loop and write the remaining events (registered with :mod:`atexit`)."""
        self.stop.set()
        self.flush()

    def _drain(self):
        while not self.stop.wait(FLUSH_INTERVAL_SECONDS):
            self.flush()


_TRACER = _Tracer(os.environ[ENV_SERVING_TRACE]) if os.environ.get(ENV_SERVING_TRACE) else None


def enabled():
    """Return whether ``BF_LIVEHTML_SERVING_TRACE`` was set when this module was imported."""
    return _TRACER is not None


def _is_traced(request):
    """Tracing is on and *request* was admitted by it."""
    return _TRACER is not None and request is not None


def admit(kind, language, path, client=None):
    """Start a traced request on this thread; return its id or None."""
    if _TRACER is None:
        return None
    request = next(_TRACER.ids)
    _TRACER.local.request = request
    _TRACER.emit(**{TraceField.EVENT: TraceEvent.ADMIT, TraceField.ID: request, TraceField.KIND: kind,
                    TraceField.LANGUAGE: language, TraceField.PATH: path, TraceField.CLIENT: client})
    return request


def select(language, generation):
    """Record the generation chosen by the current request (call inside the serving lock)."""
    if _TRACER is None:
        return
    request = getattr(_TRACER.local, 'request', None)
    if request is not None:
        _TRACER.emit(**{TraceField.EVENT: TraceEvent.SELECT, TraceField.ID: request,
                        TraceField.LANGUAGE: language, TraceField.GENERATION: generation})


def mark(request, phase, **fields):
    """Record *phase* (a :class:`TraceEvent`) with extra *fields* for the traced *request*.

    Does nothing when tracing is off or *request* is ``None`` (not admitted).
    """
    if _is_traced(request):
        _TRACER.emit(**{TraceField.EVENT: phase, TraceField.ID: request}, **fields)


def mark_current(phase, **fields):
    """Record *phase* for the request this thread is handling, if traced."""
    if _TRACER is not None:
        mark(getattr(_TRACER.local, 'request', None), phase, **fields)


def complete(request, status):
    """Record that the response to *request* was written with HTTP *status*.

    Also clears this thread's current request, so later ``select`` and ``mark_current`` calls are
    not attributed to it. Does nothing when tracing is off or *request* is ``None``.
    """
    if _is_traced(request):
        _TRACER.emit(**{TraceField.EVENT: TraceEvent.COMPLETE, TraceField.ID: request,
                        TraceField.STATUS: status})
        _TRACER.local.request = None


def publish(language, previous, current):
    """Record a visible-view switch (call inside the serving lock)."""
    if _TRACER is not None:
        _TRACER.emit(**{TraceField.EVENT: TraceEvent.PUBLISH, TraceField.LANGUAGE: language,
                        TraceField.FROM: previous, TraceField.TO: current})
