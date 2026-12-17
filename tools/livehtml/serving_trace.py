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
from itertools import count


ENV_SERVING_TRACE = 'BF_LIVEHTML_SERVING_TRACE'


class _Tracer:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.events = []
        self.ids = count(1)
        self.local = threading.local()
        self.stop = threading.Event()
        self.writer = None

    def emit(self, **event):
        event['t'] = time.monotonic_ns()
        event['p'] = os.getpid()
        with self.lock:
            self.events.append(event)
            if self.writer is None:
                self.writer = threading.Thread(target=self._drain, name='serving-trace', daemon=True)
                self.writer.start()
                atexit.register(self.flush)

    def flush(self):
        with self.lock:
            events, self.events = self.events, []
        if events:
            with open(self.path, 'a', encoding='utf-8') as stream:
                stream.write(''.join(json.dumps(event, separators=(',', ':')) + '\n' for event in events))

    def _drain(self):
        while not self.stop.wait(.2):
            self.flush()


_TRACER = _Tracer(os.environ[ENV_SERVING_TRACE]) if os.environ.get(ENV_SERVING_TRACE) else None


def enabled():
    return _TRACER is not None


def admit(kind, language, path, client=None):
    """Start a traced request on this thread; return its id or None."""
    if _TRACER is None:
        return None
    request = next(_TRACER.ids)
    _TRACER.local.request = request
    _TRACER.emit(e='admit', id=request, kind=kind, lang=language, path=path, client=client)
    return request


def select(language, generation):
    """Record the generation chosen by the current request (call inside the serving lock)."""
    if _TRACER is None:
        return
    request = getattr(_TRACER.local, 'request', None)
    if request is not None:
        _TRACER.emit(e='select', id=request, lang=language, gen=generation)


def mark(request, phase, **fields):
    if _TRACER is not None and request is not None:
        _TRACER.emit(e=phase, id=request, **fields)


def mark_current(phase, **fields):
    """Record *phase* for the request this thread is handling, if traced."""
    if _TRACER is not None:
        mark(getattr(_TRACER.local, 'request', None), phase, **fields)


def complete(request, status):
    if _TRACER is not None and request is not None:
        _TRACER.emit(e='complete', id=request, status=status)
        _TRACER.local.request = None


def publish(language, previous, current):
    """Record a visible-view switch (call inside the serving lock)."""
    if _TRACER is not None:
        _TRACER.emit(e='publish', lang=language, **{'from': previous, 'to': current})
