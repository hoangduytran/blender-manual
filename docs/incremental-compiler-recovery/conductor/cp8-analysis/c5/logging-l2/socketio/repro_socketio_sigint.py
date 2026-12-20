"""Blocker 2 reproduction: an asynchronous KeyboardInterrupt landing inside socket.makefile() (CPython 3.14).

The loop builds and closes ``makefile('rb')`` streams on a socketpair, as ``serving_call`` and
``PrewarmedClient.__init__`` do in the watcher's main thread. An interval timer delivers a signal whose handler
raises KeyboardInterrupt, as Python's default SIGINT handler does. It raises only while the loop is inside
``makefile`` (``armed``), so the interpreter's own reporting is never interrupted.

If the interrupt lands between ``io.RawIOBase.__init__(self)`` and ``self._sock = sock`` (socket.py:707-708), the
half-built SocketIO is finalized and stderr shows the soak's message:
    Exception ignored while finalizing file <socket.SocketIO ...>: AttributeError: ... '_sock'
Usage: python3 -I repro_socketio_sigint.py SECONDS 2> err.txt; grep -c "no attribute '_sock'" err.txt
"""
import signal, socket, sys, time

armed = False
caught = 0


def interrupt(*_):
    if armed:
        raise KeyboardInterrupt


a, b = socket.socketpair()
signal.signal(signal.SIGALRM, interrupt)
signal.setitimer(signal.ITIMER_REAL, 0.0003, 0.0003)
deadline = time.monotonic() + float(sys.argv[1] if len(sys.argv) > 1 else 5)
loops = 0
while time.monotonic() < deadline:
    try:
        armed = True
        stream = a.makefile('rb')
        armed = False
        stream.close()
    except KeyboardInterrupt:
        armed = False
        caught += 1
    loops += 1
signal.setitimer(signal.ITIMER_REAL, 0)
print(f'makefile loops: {loops}; KeyboardInterrupts inside makefile: {caught}')
