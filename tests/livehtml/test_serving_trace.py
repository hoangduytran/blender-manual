"""The opt-in serving trace records switches and request selections in lock order."""

import json
import os
from pathlib import Path
import subprocess
import sys


_SCRIPT = r'''
import sys
from pathlib import Path
from threading import Thread
sys.path[:0] = sys.argv[1:3]
from livehtml import serving_trace
from livehtml.serving import ServingState, LanguageView

assert serving_trace.enabled()
root = Path(sys.argv[3])
state = ServingState.__new__(ServingState)
from threading import RLock, Condition
state.root, state.prefix, state.lock, state.dom, state.sequence = root, 'p', RLock(), False, 0
state.dom_changed = Condition(state.lock)
output = root / 'vi'
output.mkdir()
(output / 'page.html').write_text('old')
state.languages = {'vi': LanguageView(output, state._view(None), fragments=None)}

def reader():
    for _ in range(200):
        request = serving_trace.admit('html', 'vi', '/vi/page.html', 'client')
        state.page('vi', str(output / 'page.html'))
        serving_trace.complete(request, 200)

threads = [Thread(target=reader) for _ in range(4)]
for thread in threads:
    thread.start()
for _ in range(20):
    with state.lock:
        lang = state.languages['vi']
        state._publish_view(lang, state._view(None))
for thread in threads:
    thread.join()
serving_trace._TRACER.flush()
'''


def test_selections_follow_the_publish_order(tmp_path):
    trace = tmp_path / 'trace.jsonl'
    tests = Path(__file__).resolve().parents[1]
    env = {**os.environ, 'BF_LIVEHTML_SERVING_TRACE': str(trace)}
    paths = [str(tests.parent / 'tools'), str(tests.parent / 'build_files' / 'extensions')]
    result = subprocess.run([sys.executable, '-B', '-c', _SCRIPT, *paths, str(tmp_path)],
                            env=env, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    events = [json.loads(line) for line in trace.read_text().splitlines()]
    publishes = [event for event in events if event['e'] == 'publish']
    selections = [event for event in events if event['e'] == 'select']
    assert len(publishes) == 20 and len(selections) == 800
    assert sum(event['e'] == 'admit' for event in events) == sum(event['e'] == 'complete' for event in events) == 800
    # Replaying the switches in time order predicts every selected generation.
    visible = publishes[0]['from']
    timeline = sorted(publishes + selections, key=lambda event: (event['t'], event['e'] != 'publish'))
    for event in timeline:
        if event['e'] == 'publish':
            assert event['from'] == visible
            visible = event['to']
        else:
            assert event['gen'] == visible


def test_disabled_trace_records_nothing(tmp_path):
    tests = Path(__file__).resolve().parents[1]
    env = {key: value for key, value in os.environ.items() if key != 'BF_LIVEHTML_SERVING_TRACE'}
    code = ('import sys; sys.path.insert(0, sys.argv[1]); from livehtml import serving_trace as t; '
            'assert not t.enabled() and t.admit("html", "vi", "/") is None; t.select("vi", "g"); t.publish("vi", "a", "b")')
    result = subprocess.run([sys.executable, '-B', '-c', code, str(tests.parent / 'tools')],
                            env=env, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr


def test_enabled_trace_starts_no_thread_until_an_event(tmp_path):
    """The prewarmed Sphinx worker imports serving code and requires a single thread.

    Starting the writer on import made every prewarmed worker refuse, so each
    save fell back to a native rebuild (17 Dec 2026 traced lanes).
    """
    tests = Path(__file__).resolve().parents[1]
    trace = tmp_path / 'trace.jsonl'
    env = {**os.environ, 'BF_LIVEHTML_SERVING_TRACE': str(trace)}
    code = ('import sys, threading; sys.path[:0] = sys.argv[1:3]; from livehtml import serving_trace as t; '
            'import livehtml.serving; assert t.enabled() and threading.active_count() == 1, threading.enumerate(); '
            't.publish("vi", "a", "b"); assert threading.active_count() == 2')
    result = subprocess.run([sys.executable, '-B', '-c', code, str(tests.parent / 'tools'),
                             str(tests.parent / 'build_files' / 'extensions')],
                            env=env, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert json.loads(trace.read_text())['e'] == 'publish'  # flushed at exit


def test_concurrent_flushes_never_interleave_and_close_stops_the_writer(tmp_path, monkeypatch):
    """D1 fix: the writer thread and the atexit flush take turns; ``close`` sets ``stop``."""
    import threading
    import time

    from livehtml import serving_trace

    tracer = serving_trace._Tracer(str(tmp_path / 'trace.jsonl'))
    state = {'writing': 0, 'overlap': False}
    first_write_started = threading.Event()

    class Stream:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def write(self, text):
            state['writing'] += 1
            state['overlap'] |= state['writing'] > 1
            first_write_started.set()
            time.sleep(0.05)
            state['writing'] -= 1

    monkeypatch.setattr(serving_trace, 'open', lambda *a, **k: Stream(), raising=False)
    tracer.events.append({'e': 'admit'})
    first = threading.Thread(target=tracer.flush)
    first.start()
    first_write_started.wait(5)
    tracer.events.append({'e': 'complete'})
    tracer.close()
    first.join(5)
    assert not state['overlap']
    assert tracer.stop.is_set() and tracer.events == []
