"""Verify that normal stop and in-place restart release search workers."""
from pathlib import Path
import signal
import subprocess
import sys
import time

import pytest


@pytest.mark.skipif(not hasattr(signal, 'SIGHUP'), reason='requires Unix server signals')
@pytest.mark.parametrize('signal_name', ('SIGTERM', 'SIGHUP'))
def test_server_releases_search_pool(tmp_path, signal_name):
    tools = Path(__file__).resolve().parents[2] / 'tools'
    marker = tmp_path / 'listener.pid'
    fixture = tmp_path / 'listener.py'
    fixture.write_text('''
import multiprocessing
import os
from pathlib import Path
import sys
from http.server import BaseHTTPRequestHandler

if __name__ == '__main__':
    sys.path.insert(0, sys.argv[1])
    from serve_docs import ThreadedHTTPServer, _serve_until_stopped
    from search import index_searcher

    os.cpu_count = lambda: 3
    pool = index_searcher.get_pool()
    assert pool.apply_async(abs, (-9,)).get(timeout=10) == 9
    assert multiprocessing.active_children()

    def verify_cleanup(*args):
        assert index_searcher._pool is None
        assert not multiprocessing.active_children()
        print('Reload ready' if args else 'Stopped cleanly', flush=True)

    os.execv = verify_cleanup
    server = ThreadedHTTPServer(('127.0.0.1', 0), BaseHTTPRequestHandler)
    _serve_until_stopped(server, Path(sys.argv[2]), True)
    verify_cleanup()
''')
    with subprocess.Popen([sys.executable, '-B', str(fixture), str(tools), str(marker)],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as child:
        try:
            deadline = time.monotonic() + 15
            while not marker.exists() and child.poll() is None and time.monotonic() < deadline:
                time.sleep(0.05)
            if marker.exists():
                child.send_signal(getattr(signal, signal_name))
            else:
                child.terminate()
            out, err = child.communicate(timeout=15)
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
        assert child.returncode == 0, err
        assert 'Stopped cleanly' in out
        assert ('Reload ready' in out) == (signal_name == 'SIGHUP')
        assert 'leaked semaphore' not in err
        assert not marker.exists()
