"""serve_docs reports its startup, port and search failures through the process logging owner (C5 logging L3e).

Owner 2026-12-20 03:06: "Restore the suppressed server startup, port-binding and failure messages." Before L3e every
one of them went through a ``debug_log`` shim at DEBUG, so a normal run printed none of them.

The server runs as ``make`` runs it: a subprocess without conftest's ``PYTHONPATH`` and without ``BF_VERBOSE``, on a
temporary build root, with the PO watcher off (``--stage6-external-watch``), so nothing outside ``tmp_path`` is
written or watched.
"""
from __future__ import annotations

from contextlib import contextmanager
from http.client import HTTPConnection
import json
import logging
import os
from pathlib import Path
import queue
import re
import signal
import socket
import subprocess
import sys
from threading import Thread
import time
from urllib.parse import urlencode

import pytest

TOOLS = Path(__file__).resolve().parents[2] / 'tools'
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import serve_docs  # noqa: E402
from serve_docs import DocsHandler, ThreadedHTTPServer  # noqa: E402

TIMEOUT_SECONDS = 60
HOST = '127.0.0.1'
BANNER_END = 'Press Ctrl-C to stop.'
# LOG_FORMAT as printed: '2026-12-20 03:06:11,123 INFO MainProcess[4242] __main__: text'.
_RECORD = re.compile(r'^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3} (?P<level>[A-Z]+) [\w-]+\[\d+\] (?P<name>[\w.]+): '
                     r'(?P<text>.*)$')


def _env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k not in ('BF_VERBOSE', 'PYTHONPATH')}


def _records(stderr: str, name: str = '__main__') -> list[tuple[str, str]]:
    return [(m['level'], m['text']) for line in stderr.splitlines()
            if (m := _RECORD.match(line)) and m['name'] == name]


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind((HOST, 0))
        return probe.getsockname()[1]


def _command(build_root: Path, port: int) -> list[str]:
    return [sys.executable, str(TOOLS / 'serve_docs.py'), '--build-dir', str(build_root), '--langs', 'en',
            '--port', str(port), '--host', HOST, '--stage6-external-watch']


class _Lines:
    """The lines of a child's stream, read by a thread, each wait under a deadline (review S-3): a child that
    neither prints the awaited line nor exits fails the test instead of blocking it."""

    def __init__(self, stream):
        self.lines: queue.Queue = queue.Queue()
        self.read: list[str] = []
        Thread(target=self._pump, args=(stream,), daemon=True).start()

    def _pump(self, stream):
        for line in iter(stream.readline, ''):
            self.lines.put(line)
        self.lines.put(None)

    def until(self, last: str | None) -> str:
        """Read up to the line containing *last* (``None``: to the end of the stream); all text read so far."""
        deadline = time.monotonic() + TIMEOUT_SECONDS
        while True:
            try:
                line = self.lines.get(timeout=max(0.0, deadline - time.monotonic()))
            except queue.Empty:
                pytest.fail(f'no {last!r} within {TIMEOUT_SECONDS} s: {"".join(self.read)}')
            if line is None:
                if last is None:
                    return ''.join(self.read)
                pytest.fail(f'the stream ended before {last!r}: {"".join(self.read)}')
            self.read.append(line)
            if last is not None and last in line:
                return ''.join(self.read)


@pytest.mark.skipif(not hasattr(signal, 'SIGTERM'), reason='requires Unix server signals')
def test_a_started_server_prints_its_banner_at_info_and_nothing_on_stdout(tmp_path):
    port = _free_port()
    with subprocess.Popen(_command(tmp_path, port), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, env=_env()) as child:
        try:
            lines = _Lines(child.stderr)
            lines.until(BANNER_END)   # the banner's last line means the server is listening
            child.send_signal(signal.SIGTERM)
            stderr = lines.until(None)
            out = child.stdout.read()
            child.wait(timeout=TIMEOUT_SECONDS)
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
    assert child.returncode == 0, stderr
    assert out == ''
    base_url = f'http://{HOST}:{port}'
    workers = max(serve_docs.MIN_WORKERS, (os.cpu_count() or serve_docs.FALLBACK_CPU_COUNT) - serve_docs.RESERVED_CPUS)
    assert _records(stderr) == [
        ('WARNING', "Missing build output for: en — run 'make build' first."),
        ('INFO', f'Thread pool: {workers} workers (cpu_count - 2)'),
        ('INFO', 'Stage 6: PO watcher disabled; live coordinator owns events'),
        ('INFO', f'Serving Blender manual at {base_url}'),
        ('INFO', f'  English  →  {base_url}/en/'),
        ('INFO', f'  Search: {base_url}/api/search?q=…&lang=vi&mode=regex'),
        ('INFO', 'Live-reload on: edited pages refresh automatically after rebuild.'),
        ('INFO', BANNER_END),
        ('INFO', 'Shutting down.'),
    ], stderr


def test_a_port_in_use_is_an_error_and_a_failed_exit(tmp_path):
    # serve_docs finds the holder with lsof (_find_pids), as on the macOS target; without lsof it would reach the
    # bind failure instead (review S-4).
    with socket.socket() as holder:
        holder.bind((HOST, 0))
        holder.listen()
        port = holder.getsockname()[1]
        result = subprocess.run(_command(tmp_path, port), capture_output=True, text=True, env=_env(),
                                timeout=TIMEOUT_SECONDS, check=False)
    assert result.returncode == serve_docs.ExitCode.FAILURE, result.stderr
    assert result.stdout == ''
    assert _records(result.stderr) == [
        ('ERROR', f'Port {port} is already in use. Use --kill or --restart.')], result.stderr


UNASSIGNABLE_HOST = '192.0.2.1'   # TEST-NET-1 (RFC 5737): no local interface carries it


def _bind_fails(host: str) -> bool:
    with socket.socket() as probe:
        try:
            probe.bind((host, 0))
        except OSError:
            return True
    return False


@pytest.mark.skipif(not _bind_fails(UNASSIGNABLE_HOST), reason=f'{UNASSIGNABLE_HOST} is assignable on this host')
def test_a_failed_bind_is_an_error_and_a_failed_exit(tmp_path):
    """Review S-1. Needs CP8 C5 F2: before it, the failed bind died in server_close before main could report."""
    port = _free_port()
    command = [*_command(tmp_path, port)]
    command[command.index(HOST)] = UNASSIGNABLE_HOST
    result = subprocess.run(command, capture_output=True, text=True, env=_env(), timeout=TIMEOUT_SECONDS,
                            check=False)
    assert result.returncode == serve_docs.ExitCode.FAILURE, result.stderr
    # main reports the failure itself, once, without a traceback (review V3-1): neither a re-raise after the record
    # nor exc_info on it.
    assert 'Traceback' not in result.stderr, result.stderr
    records = _records(result.stderr)
    assert records[0] == ('WARNING', "Missing build output for: en — run 'make build' first."), result.stderr
    assert [level for level, _ in records[1:]] == ['ERROR'], result.stderr
    assert records[1][1].startswith(f'Cannot bind to {UNASSIGNABLE_HOST}:{port} — '), result.stderr


class _WouldSignal(AssertionError):
    """A main_run test reached a collaborator that signals processes without replacing it."""


def _refuse_signal(*arguments):
    raise _WouldSignal(f'main() would signal a process {arguments!r}: replace the collaborator in the test')


# In-process runs of main(): configure_process_logging is recorded instead of run, so the records stay on
# serve_docs' own logger. Every collaborator that finds or signals a process is replaced by default (review V-1):
# no listener is found, and stopping or reloading one raises, so no test, in any order, can signal a real process.
@pytest.fixture
def main_run(tmp_path, monkeypatch, caplog):
    events = []
    monkeypatch.setattr(serve_docs, '_find_pids', lambda port: [])
    monkeypatch.setattr(serve_docs, '_kill_pids', _refuse_signal)
    monkeypatch.setattr(serve_docs, '_reload_listener', _refuse_signal)

    class _Events(logging.Handler):
        def emit(self, record):
            events.append((record.levelname, record.getMessage()))

    handler = _Events(logging.DEBUG)
    monkeypatch.setattr(serve_docs, 'configure_process_logging', lambda: events.append('configured'))
    monkeypatch.setattr(serve_docs, '_SEARCH_IMPORT_ERROR', None)
    serve_docs._logger.addHandler(handler)

    def run(*arguments):
        monkeypatch.setattr(sys, 'argv', ['serve_docs.py', '--stage6-external-watch', '--host', HOST, *arguments])
        with caplog.at_level(logging.DEBUG, logger=serve_docs._logger.name), pytest.raises(SystemExit) as stopped:
            serve_docs.main()
        return stopped.value.code, events

    try:
        yield run
    finally:
        serve_docs._logger.removeHandler(handler)


def test_main_run_signals_no_real_process(tmp_path, monkeypatch, main_run):
    """Review V-1. The replacements are checked first, so without them this test fails before main() runs and
    before anything can be signalled. Then a resumed start that finds a listener is refused at the stop."""
    assert serve_docs._find_pids(0) == []
    assert serve_docs._kill_pids is _refuse_signal and serve_docs._reload_listener is _refuse_signal
    monkeypatch.setattr(serve_docs, '_find_pids', lambda port: [424242])
    with pytest.raises(_WouldSignal):
        main_run('--langs', 'en', '--resume', '--build-dir', str(tmp_path), '--port', str(_free_port()))


def test_an_invalid_build_configuration_is_an_error(tmp_path, main_run):
    code, events = main_run('--build-dir', str(tmp_path), '--langs', 'zz')
    assert code == serve_docs.ExitCode.CONFIGURATION_ERROR
    assert events[0] == 'configured'
    assert [level for level, _ in events[1:]] == ['ERROR'], events
    assert events[1][1].startswith("serve_docs: language 'zz' was requested"), events


def test_an_unavailable_search_engine_is_one_warning_after_the_configuration(tmp_path, monkeypatch, main_run):
    monkeypatch.setattr(serve_docs, '_SEARCH_IMPORT_ERROR', ImportError('fixture: no search engine'))
    code, events = main_run('--build-dir', str(tmp_path), '--langs', 'zz')
    assert code == serve_docs.ExitCode.CONFIGURATION_ERROR
    assert events[:2] == ['configured', ('WARNING', 'PO search engine not available: fixture: no search engine')]
    assert [event[0] for event in events[2:]] == ['ERROR'], events


@pytest.mark.parametrize('action', ['--kill', '--restart'])
def test_a_port_still_in_use_after_stopping_its_listener_is_an_error(tmp_path, monkeypatch, main_run, action):
    stopped = []
    monkeypatch.setattr(serve_docs, '_find_pids', lambda port: [424242])   # never a real process: nothing is killed
    monkeypatch.setattr(serve_docs, '_kill_pids', stopped.extend)
    monkeypatch.setattr(serve_docs, '_wait_for_port_release', lambda port: False)
    code, events = main_run('--build-dir', str(tmp_path), '--langs', 'en', '--port', '8999', action)
    assert code == serve_docs.ExitCode.FAILURE
    assert stopped == [424242]
    assert events == ['configured', ('ERROR', 'Port 8999 still in use; aborting.')]


def test_resume_without_a_state_file_is_a_warning(tmp_path, main_run):
    """Review S-2: the level it had before the debug_log shim (1a0b50593); the operator asked to resume."""
    code, events = main_run('--resume', '--build-dir', str(tmp_path), '--langs', 'zz')
    assert code == serve_docs.ExitCode.CONFIGURATION_ERROR
    assert events[:2] == ['configured', ('WARNING', f'No state file found at '
                                                    f'{tmp_path / serve_docs.STATE_FILENAME}; using current defaults.')]
    assert [event[0] for event in events[2:]] == ['ERROR'], events


@contextmanager
def _search_server(tmp_path):
    handler = type('SearchFailureHandler', (DocsHandler,), {
        'build_dir': str(tmp_path), 'lang_dirs': {'vi': str(tmp_path)}, 'available_langs': ['vi'],
        'default_lang': 'en', 'default_language': 'en', 'quiet': True, 'serving': None})
    listener = ThreadedHTTPServer((HOST, 0), handler, max_workers=2)
    worker = Thread(target=listener.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
    worker.start()
    try:
        yield listener.server_port
    finally:
        listener.shutdown()
        worker.join(4)
        listener.server_close()


def test_a_failed_search_request_is_an_error_record_with_its_traceback(tmp_path, monkeypatch, caplog):
    failure = RuntimeError('fixture search failure')

    def failing_batches(index, request):
        raise failure
        yield  # a generator, as run_parallel_search is: it fails while the hits are collected

    monkeypatch.setattr(serve_docs, 'load_index_for', lambda *args: object())
    monkeypatch.setattr(serve_docs, 'run_parallel_search', failing_batches)
    with caplog.at_level(logging.DEBUG, logger=serve_docs._logger.name), _search_server(tmp_path) as port:
        connection = HTTPConnection(HOST, port, timeout=8)
        try:
            connection.request('GET', '/api/search?' + urlencode({'lang': 'vi', 'q': 'x'}))
            body = connection.getresponse().read()
        finally:
            connection.close()
    events = [json.loads(line[6:]) for line in body.splitlines() if line.startswith(b'data: ')]
    assert events == [{'error': 'fixture search failure', 'done': True, 'total': 0}]
    own = [r for r in caplog.records if r.name == serve_docs._logger.name]
    # A request logs nothing at INFO: its query line is DEBUG, so the volume stays per start, not per request.
    assert [r.getMessage() for r in own if r.levelno == logging.INFO] == []
    assert [r.levelno for r in own if r.getMessage().startswith('api/search query=')] == [logging.DEBUG]
    errors = [r for r in own if r.levelno >= logging.WARNING]
    assert [(r.levelno, r.getMessage()) for r in errors] == [
        (logging.ERROR, 'api/search error: fixture search failure')]
    assert errors[0].exc_info[1] is failure
