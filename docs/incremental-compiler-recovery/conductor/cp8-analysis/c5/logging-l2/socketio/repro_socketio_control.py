"""Negative control of repro_socketio_sigint.py: the same makefile loop, no timer, no KeyboardInterrupt."""
import socket, sys, time
deadline = time.monotonic() + float(sys.argv[1] if len(sys.argv) > 1 else 5)
a, b = socket.socketpair()
n = 0
while time.monotonic() < deadline:
    with a.makefile('rb'):
        pass
    n += 1
print(f'makefile loops: {n}')
