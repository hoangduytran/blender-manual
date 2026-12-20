#!/usr/bin/env python3
"""Prefix each stdin line with seconds since start (stdin -> stdout)."""
import sys, time
t0 = time.monotonic()
for line in sys.stdin:
    sys.stdout.write(f'{time.monotonic() - t0:9.3f} {line}')
    sys.stdout.flush()
