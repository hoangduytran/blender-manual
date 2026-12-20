"""Q1 (static/offline) check: serve an unmanaged build root and find a known translation through /api/search.

Usage: static_check.py CHECKOUT BUILD_ROOT OUT_JSON. Starts tools/serve_docs.py in its own session on a free
port, picks one Vietnamese msgstr from the built searchindex.pkl.gz, queries /api/search for it, and stops
only the server it started (cleanup in ``finally``).
"""
import gzip
import json
import os
from pathlib import Path
import pickle
import signal
import socket
import subprocess
import sys
import time
from urllib.parse import urlencode
from urllib.request import urlopen

checkout, root, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
sys.path.insert(0, str(checkout / 'tools'))
index = root / 'vi' / 'searchindex.pkl.gz'
with gzip.open(index, 'rb') as stream:
    records = pickle.load(stream)
probe = next(r for r in records if r.msgstr and len(r.msgstr.split()) >= 3 and r.html_pages)
with socket.socket() as reservation:
    reservation.bind(('127.0.0.1', 0))
    port = reservation.getsockname()[1]
server = subprocess.Popen([sys.executable, '-B', str(checkout / 'tools' / 'serve_docs.py'), '--build-dir', str(root),
                           '--langs', 'en vi', '--port', str(port), '--quiet', '--no-search-html-rebuild'],
                          cwd=checkout, stdout=subprocess.DEVNULL, stderr=open(out.with_suffix('.server.log'), 'w'), start_new_session=True)
result = {'index': str(index), 'records': len(records), 'probe': probe.msgstr[:120], 'pages': probe.html_pages[:3]}
try:
    deadline = time.monotonic() + 60
    events = None
    query = urlencode({'lang': 'vi', 'q': probe.msgstr, 'regex': '0', 'limit': '200'})
    while time.monotonic() < deadline:
        if server.poll() is not None:
            raise RuntimeError(f'serve_docs exited {server.returncode}')
        try:
            # Server-Sent Events: ``data: {"hits": [...]}`` batches, then ``data: {"done": true, ...}``.
            with urlopen(f'http://127.0.0.1:{port}/api/search?{query}', timeout=30) as response:
                result['status'] = response.status
                events = [json.loads(line[len(b'data:'):]) for line in response.read().splitlines()
                          if line.startswith(b'data:')]
            break
        except ConnectionError:
            time.sleep(0.5)   # the server is not listening yet
        except OSError as exc:
            if 'refused' not in str(exc):
                raise
            time.sleep(0.5)
    events = events or []
    hits = [hit for event in events for hit in event.get('hits', ())]
    result['events'] = len(events)
    result['hits'] = len(hits)
    result['done'] = any(event.get('done') for event in events)
    text = json.dumps(hits, ensure_ascii=False)
    result['found_page'] = any(page.rsplit('/', 1)[-1].removesuffix('.html') in text for page in probe.html_pages)
    result['ok'] = bool(hits) and result['done'] and result['found_page']
finally:
    if server.poll() is None:
        os.killpg(server.pid, signal.SIGTERM)
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(server.pid, signal.SIGKILL)
            server.wait()
out.write_text(json.dumps(result, indent=2, ensure_ascii=False))
print(json.dumps(result, ensure_ascii=False))
sys.exit(0 if result.get('ok') else 1)
