"""SIGINT and SIGTERM as a LiveHTML session's stop request (F1).

The handler only records the signal and sets one ``threading.Event``; ``run_live`` leaves through its own
clean-exit path at its own safe points. Moved out of ``livehtml.watcher`` (independent review B2,
architecture-technique-guidelines §11, §13: no new concept in the oversized coordinator module), then changed by the
review's S1 (first signal decided before it is recorded) and N3 (project prefixes computed at import); round 84 adds
``session_step`` and ``raised_through`` (review S2(a): which failure is the stop's outcome).
"""
from __future__ import annotations

import contextlib
import logging
import os
import signal
import threading
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from types import CodeType, FrameType

_logger = logging.getLogger(__name__)
# This project's code, as frames name it (as imported, and resolved): computed once, never inside the handler (N3).
_PROJECT_PREFIXES = tuple(dict.fromkeys(os.path.join(root, '') for root in (
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))))))

# The signals that ask a live session to stop (F1): a user's Ctrl-C, the harnesses' group SIGINT, SIGTERM.
SHUTDOWN_SIGNALS = (signal.SIGINT, signal.SIGTERM)
# Logged when the session restores the previous handlers, after all of run_live's cleanup: counts every signal the
# session's handler received (auditor R82-2), e.g. "SIGINT x2". A later signal meets the restored handler.
STOP_SIGNALLED_MESSAGE = 'LiveHTML stop requested by %s; session cleanup finished, previous signal handlers restored'
# A signal after the first, while the session is still leaving: logged once (auditor R81-3). The step named is the
# one the main thread is in; the session never escalates by itself. Every wait is bounded (architecture review B1-B19):
# the longest single step is a Git command, GIT_TIMEOUT_SECONDS 120 s.
REPEATED_STOP_MESSAGE = ('LiveHTML stop already requested (%s); still waiting in %s. Every wait is bounded (longest '
                         'about 120 s, a Git command); send SIGKILL to force the exit (recovery happens at restart)')
# A previous handler as ``signal.signal``/``signal.getsignal`` return it: a callable, SIG_DFL or SIG_IGN, or None for
# a handler not installed from Python (typeshed's private ``signal._HANDLER``).
PreviousHandler = Callable[[int, FrameType | None], object] | int | signal.Handlers | None
# A step whose child the stop request stopped; logged with its traceback, the session then ends.
STOPPED_STEP_MESSAGE = 'LiveHTML step ended by the stop request (%s); its work stays pending'

@contextlib.contextmanager
def shutdown_requests() -> Iterator[tuple[threading.Event, list[int]]]:
    """Turn :data:`SHUTDOWN_SIGNALS` into the session's stop request; restore the previous handlers on exit.

    The handler records the signal number and, for the first signal, sets the
    Event: it raises nothing, so no ``KeyboardInterrupt`` lands at an arbitrary
    bytecode of the watcher (for example inside ``socket.SocketIO.__init__``).
    The first signal neither logs nor takes any lock but the Event's own; the
    second logs one record (below). ``run_live`` leaves at its own safe points.
    Same install-and-restore pattern as ``serve_docs._serve_until_stopped``.

    Threads and re-entry: the handler runs on the main thread, between any two
    bytecodes, also inside itself when signals repeat. Whether this call is the
    first is decided *before* its ``append`` (review S1): a nested signal that
    lands after the append still finds the stop requested by the outer call,
    which goes on to ``set()``. Only a first call takes the Event's lock: a
    nested one that lands inside ``Event.set`` (lock held, flag not yet set)
    takes no lock and returns, instead of waiting on its own thread forever. If
    two calls both see an empty list (the nested one landing before the outer
    append), both call ``set()`` one after the other, never nested. Every reader,
    on any thread, uses ``is_set()`` only.

    The second signal, and only that one, logs :data:`REPEATED_STOP_MESSAGE`
    naming the step the main thread is waiting in (auditor R81-3). Logging
    takes the logging handler's ``RLock`` (re-entrant on this thread; another
    thread holds it only for one record) and none of the Event's locks. A signal
    landing inside a blocked write to stderr makes that write fail with
    ``RuntimeError: reentrant call``; ``logging`` handles it itself
    (``Handler.handleError``: the record is dropped, with a "--- Logging error
    ---" report when ``logging.raiseExceptions``), and if that report fails the
    same way the line is written raw (review N4). Nothing is raised into the
    interrupted code.

    :yields: ``(requested, received)``: the ``threading.Event`` and the list of
        signal numbers received, in order.
    """
    requested = threading.Event()
    received: list[int] = []

    def request_stop_on_signal(signum: int, frame: FrameType | None) -> None:
        is_first = not received   # decided before the append: a nested signal cannot make it skip set() (S1)
        received.append(signum)
        if is_first:
            requested.set()
        elif len(received) == 2:
            _log_repeated_stop(received, frame)

    previous: dict[signal.Signals, PreviousHandler] = {}
    try:
        for signum in SHUTDOWN_SIGNALS:
            previous[signum] = signal.signal(signum, request_stop_on_signal)
        yield requested, received
    finally:
        if received:
            _logger.info(STOP_SIGNALLED_MESSAGE, signal_tally(received))
        for signum, handler in previous.items():
            # None: a handler not installed from Python; SIG_DFL is the nearest one signal() accepts.
            signal.signal(signum, signal.SIG_DFL if handler is None else handler)


def session_step(frame: FrameType | None, session: CodeType) -> FrameType | None:
    """The step *frame* belongs to: the call made directly by the running *session* function on this thread.

    :param frame: Where to start, usually the current frame.
    :param session: The session function's code object (``run_live``'s).
    :returns: That call's frame, or None when this thread is not inside *session* (a worker thread) or *frame* is
        *session*'s own.
    """
    while frame is not None and frame.f_back is not None:
        if frame.f_back.f_code is session:
            return frame
        frame = frame.f_back
    return None


def raised_through(exc: BaseException, frames: Iterable[FrameType]) -> bool:
    """Whether *exc* left through one of *frames*: it was raised in that call or below it."""
    candidates = tuple(frames)
    tb = exc.__traceback__
    while tb is not None:
        if any(tb.tb_frame is frame for frame in candidates):
            return True
        tb = tb.tb_next
    return False


def signal_tally(received: list[int]) -> str:
    """``SIGINT x2, SIGTERM x1``: each signal name with its count, in order of first arrival."""
    return ', '.join(f'{signal.Signals(signum).name} x{count}' for signum, count in Counter(received).items())


def waiting_step(frame: FrameType | None) -> str:
    """Where the main thread is: its innermost frame, and the innermost one of this project's code that called it."""
    if frame is None:
        return 'an unknown step'
    innermost = f'{frame.f_code.co_qualname} ({Path(frame.f_code.co_filename).name}:{frame.f_lineno})'
    caller = frame
    while caller is not None and not caller.f_code.co_filename.startswith(_PROJECT_PREFIXES):
        caller = caller.f_back
    if caller is None or caller is frame:
        return innermost
    return f'{innermost}, called from {caller.f_code.co_qualname} ({Path(caller.f_code.co_filename).name}:{caller.f_lineno})'


def _log_repeated_stop(received: list[int], frame: FrameType | None) -> None:
    """Log :data:`REPEATED_STOP_MESSAGE` from the signal handler (see :func:`shutdown_requests`)."""
    tally, step = signal_tally(received), waiting_step(frame)
    try:
        _logger.warning(REPEATED_STOP_MESSAGE, tally, step)
    except RuntimeError:   # stderr's buffer was mid-write in the interrupted code: write the line without it
        os.write(2, f'WARNING {_logger.name}: {REPEATED_STOP_MESSAGE % (tally, step)}\n'.encode(errors='replace'))
