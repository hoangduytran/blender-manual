"""A failed bind reaches serve_docs' own error path (CP8 C5 F2).

``ThreadedHTTPServer`` assigned its thread pool after ``HTTPServer.__init__``; a failed bind makes socketserver call
``server_close()`` from that constructor, which then raised ``AttributeError`` (no ``_pool``) instead of letting
``main``'s ``except OSError`` report the failure and exit with ``ExitCode.FAILURE``.
"""
from __future__ import annotations

import os
from pathlib import Path
import socket
import subprocess
import sys

import pytest

TOOLS = Path(__file__).resolve().parents[2] / 'tools'
UNASSIGNABLE_HOST = '192.0.2.1'   # TEST-NET-1 (RFC 5737): no local interface carries it
TIMEOUT_SECONDS = 60
EXIT_FAILURE = 1                  # serve_docs.ExitCode.FAILURE


def _bind_fails(host: str) -> bool:
    with socket.socket() as probe:
        try:
            probe.bind((host, 0))
        except OSError:
            return True
    return False


@pytest.mark.skipif(not _bind_fails(UNASSIGNABLE_HOST), reason=f'{UNASSIGNABLE_HOST} is assignable on this host')
def test_a_failed_bind_is_reported_by_main_and_exits_with_failure(tmp_path):
    with socket.socket() as probe:   # a port nothing listens on, so the lsof lookup finds no listener
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    env = {k: v for k, v in os.environ.items() if k != 'PYTHONPATH'}
    env['BF_VERBOSE'] = '1'   # shows main's report at any level
    result = subprocess.run(
        [sys.executable, str(TOOLS / 'serve_docs.py'), '--build-dir', str(tmp_path), '--langs', 'en',
         '--port', str(port), '--host', UNASSIGNABLE_HOST, '--stage6-external-watch'],
        capture_output=True, text=True, env=env, timeout=TIMEOUT_SECONDS, check=False)
    assert result.returncode == EXIT_FAILURE, result.stderr
    assert 'AttributeError' not in result.stderr and 'Traceback' not in result.stderr, result.stderr
    assert f'Cannot bind to {UNASSIGNABLE_HOST}:{port}' in result.stderr, result.stderr
