"""SIGINT and SIGTERM only request a LiveHTML session's stop (F1, owner decision 2026-12-20 10:53).

Each test runs in a fresh interpreter (``subprocess`` of this Python), so the signals, the handlers and the
watcher's module state belong to a process the test started; no test signals any other process.

- ``shutdown_requests``: the handler sets the stop Event and records the signal, raises nothing, and the
  previous handlers (``signal.getsignal``) are back afterwards, also after an exception. Negative control: the
  default handlers raise ``KeyboardInterrupt`` / end the process.
- ``run_live`` with its collaborators replaced just enough (as in ``test_live_session_ownership``): a signal at
  startup, while idle, or during a batch leaves through the clean-exit path at the next safe point; a batch that
  had started completes instead of being cut at an arbitrary bytecode; a signal during a batch is not a clean
  exit; a child still running is stopped and reported as failed, never as completed. Negative control: the
  same session with the default handlers (the old behaviour) is cut inside the batch, and SIGTERM ends it
  without any cleanup.
- ``launcher.run(stop=)``: a stuck child, in the group or in its own session, is stopped within its bound.
- A signal storm on ``socket.makefile`` / ``serving_call`` leaves no half-built ``SocketIO`` (no ``'_sock'``
  finalizer message) with the handler. Negative control: the default handler, by the proposal's repro method.
- RC-1: the unsynchronized HTTP server exits once its watcher is killed with SIGKILL, because it is started
  with ``--serving-owner``. Negative control: without it, the server outlives its watcher.
"""

import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import launcher as real_launcher  # pyright: ignore

_TOOLS = Path(real_launcher.__file__).resolve().parent
# Generous bounds for a loaded machine; each is far below the hang it guards against.
_SESSION_TIMEOUT_SECONDS = 60
_GROUP_CHILD_STOP_BOUND_SECONDS = 8      # terminate_all: 5 s grace, then SIGKILL
_RENDER_CHILD_STOP_BOUND_SECONDS = 4     # _run_render_process: 0.5 s per signal
_STORM_SECONDS = 2.0
_SOCK_FINALIZER = "no attribute '_sock'"


def _python(script: str, *args: str, timeout: float = _SESSION_TIMEOUT_SECONDS) -> subprocess.CompletedProcess:
    """Run *script* in a fresh interpreter with the checkout's tools importable."""
    return subprocess.run([sys.executable, '-c', script, *args], capture_output=True, text=True, timeout=timeout,
                          cwd=_TOOLS.parent)


def _report(process: subprocess.CompletedProcess) -> dict:
    """The JSON line the harness printed last."""
    lines = [line for line in process.stdout.splitlines() if line.startswith('{')]
    assert lines, process.stdout + process.stderr
    return json.loads(lines[-1])


# ---------------------------------------------------------------------------
# shutdown_requests on its own
# ---------------------------------------------------------------------------

_REQUESTS = r'''
import json, os, signal, sys
from livehtml import shutdown_signals

def previous_int(signum, frame): pass
def previous_term(signum, frame): pass
signal.signal(signal.SIGINT, previous_int)
signal.signal(signal.SIGTERM, previous_term)
result = {}
with shutdown_signals.shutdown_requests() as (requested, received):
    result['installed'] = signal.getsignal(signal.SIGINT) is not previous_int
    for name in sys.argv[1:]:
        os.kill(os.getpid(), getattr(signal, name))
    result['set'] = requested.is_set()
    result['received'] = [signal.Signals(number).name for number in received]
result['restored'] = (signal.getsignal(signal.SIGINT) is previous_int
                      and signal.getsignal(signal.SIGTERM) is previous_term)
try:
    with shutdown_signals.shutdown_requests():
        raise ValueError('inside the session')
except ValueError:
    result['restored_after_error'] = (signal.getsignal(signal.SIGINT) is previous_int
                                      and signal.getsignal(signal.SIGTERM) is previous_term)
signal.signal(signal.SIGINT, signal.SIG_DFL)
with shutdown_signals.shutdown_requests():
    pass
result['default_restored'] = signal.getsignal(signal.SIGINT) is signal.SIG_DFL
print(json.dumps(result))
'''


@pytest.mark.parametrize('signals', [('SIGINT',), ('SIGTERM',), ('SIGINT', 'SIGINT', 'SIGTERM')])
def test_a_shutdown_signal_only_requests_the_stop_and_the_previous_handlers_come_back(signals):
    process = _python(_REQUESTS, *signals)
    assert process.returncode == 0, process.stderr
    assert 'KeyboardInterrupt' not in process.stderr
    assert _report(process) == {'installed': True, 'set': True, 'received': list(signals), 'restored': True,
                                'restored_after_error': True, 'default_restored': True}


_REENTRY = r'''
import json, os, signal
from livehtml import shutdown_signals

with shutdown_signals.shutdown_requests() as (requested, received):
    os.kill(os.getpid(), signal.SIGINT)
    # A repeated signal that lands while the first handler is inside Event.set (holding its lock).
    with requested._cond:
        os.kill(os.getpid(), signal.SIGINT)
        os.kill(os.getpid(), signal.SIGTERM)
    print(json.dumps({'set': requested.is_set(), 'received': len(received)}))
'''


def test_a_repeated_signal_inside_the_first_handler_never_waits_for_its_lock():
    """Signals repeat (a second Ctrl-C): only the first handler takes the Event's lock, so none deadlocks."""
    process = _python(_REENTRY, timeout=10)
    assert process.returncode == 0, process.stderr
    assert _report(process) == {'set': True, 'received': 3}


_REPEATED = r'''
import json, logging, os, signal
from livehtml import shutdown_signals

records = []
class Keep(logging.Handler):
    def emit(self, record): records.append((record.levelname, record.getMessage()))
logging.getLogger('livehtml').addHandler(Keep())
logging.getLogger('livehtml').setLevel(logging.INFO)

def waiting_for_a_git_command():
    for name in ('SIGINT', 'SIGTERM', 'SIGINT'):
        os.kill(os.getpid(), getattr(signal, name))   # the handler runs here, in this frame

with shutdown_signals.shutdown_requests() as (requested, received):
    os.kill(os.getpid(), signal.SIGINT)
    after_first = list(records)
    waiting_for_a_git_command()
print(json.dumps({'after_first': after_first, 'records': records, 'received': len(received)}))
'''


def test_a_repeated_signal_logs_one_warning_naming_the_waited_step_and_never_escalates():
    """Auditor R81-3: the second signal says which step is waited on and that SIGKILL forces the exit; once."""
    process = _python(_REPEATED, timeout=10)
    assert process.returncode == 0, process.stderr
    report = _report(process)
    assert report['after_first'] == [] and report['received'] == 4
    warnings = [record for record in report['records'] if record[0] == 'WARNING']
    assert len(warnings) == 1, report
    _, message = warnings[0]
    assert '(SIGINT x2)' in message and 'waiting_for_a_git_command' in message
    assert 'SIGKILL' in message and '120 s' in message
    # R82-2: the tally is logged when the handlers are restored, so it counts every signal the session received.
    assert report['records'][-1][0] == 'INFO' and 'SIGINT x3, SIGTERM x1' in report['records'][-1][1]


_NESTED = r'''
import json, linecache, logging, signal, sys, threading
from livehtml import shutdown_signals

where = sys.argv[1]
warnings = []
class Keep(logging.Handler):
    def emit(self, record):
        if record.levelno == logging.WARNING: warnings.append(record.getMessage())
logging.getLogger('livehtml').addHandler(Keep())
state = {'injected': False}

def source(frame):
    return linecache.getline(frame.f_code.co_filename, frame.f_lineno)

def tracer(frame, event, arg):
    # A second delivery of the installed handler, nested once at the chosen point of the first delivery:
    #   after-append: the first line after ``received.append`` (CPython checks for signals after a CALL);
    #   inside-set:   inside Event.set while it holds the Event's lock and the flag is not yet set.
    in_handler = frame.f_code.co_name == 'request_stop_on_signal'
    in_set = frame.f_code.co_name == 'set' and frame.f_code.co_filename == threading.__file__
    if not (in_handler or in_set):
        return None
    previous = {'line': ''}
    def local(frame, event, arg):
        if event == 'line' and not state['injected']:
            hit = (where == 'after-append' and in_handler and 'received.append' in previous['line']) or (
                where == 'inside-set' and in_set and '_flag = True' in source(frame))
            if hit:
                state['injected'] = True
                handler(signal.SIGTERM, frame)
            previous['line'] = source(frame)
        return local
    return local

with shutdown_signals.shutdown_requests() as (requested, received):
    handler = signal.getsignal(signal.SIGINT)
    sys.settrace(tracer)
    handler(signal.SIGINT, sys._getframe())   # the first delivery
    sys.settrace(None)
    print(json.dumps({'injected': state['injected'], 'received': len(received), 'set': requested.is_set(),
                      'warnings': len(warnings)}))
'''


@pytest.mark.parametrize('where', ['after-append', 'inside-set'])
def test_a_nested_second_signal_never_loses_the_stop_nor_deadlocks(where):
    """Review S1 and MR10: a second signal nested right after the first handler's append, or inside its Event.set
    (lock held, flag not yet set): the stop is still requested, nothing waits on its own lock, one WARNING."""
    process = _python(_NESTED, where, timeout=10)
    assert process.returncode == 0, process.stderr
    assert _report(process) == {'injected': True, 'received': 2, 'set': True, 'warnings': 1}


def test_negative_control_the_default_handlers_interrupt_or_end_the_process():
    interrupted = _python('import os, signal\nos.kill(os.getpid(), signal.SIGINT)\nprint("not reached")')
    assert 'KeyboardInterrupt' in interrupted.stderr and 'not reached' not in interrupted.stdout
    ended = _python('import os, signal\nos.kill(os.getpid(), signal.SIGTERM)\nprint("not reached")')
    assert ended.returncode == -signal.SIGTERM and 'not reached' not in ended.stdout


# ---------------------------------------------------------------------------
# run_live in a fresh interpreter
# ---------------------------------------------------------------------------

_SESSION = r'''
import contextlib, json, logging, os, queue, signal, subprocess, sys, threading, time
from pathlib import Path
from types import SimpleNamespace

logging.basicConfig(level=logging.INFO)   # the session's log records reach stderr

import launcher as real_launcher
import incremental_build.warm_start as warm_start
from livehtml import english_edits, watcher
from common.constants import ENV_LIVEHTML_MIHR, HTML_BUILDER_NAME

phase, signame, workdir, mode = sys.argv[1], sys.argv[2], Path(sys.argv[3]), sys.argv[4]
signum = getattr(signal, signame)
seen = {'phase': phase, 'signal': signame, 'events': []}
note = seen['events'].append
SELF = os.getpid()

if mode == 'default':
    # The old behaviour: no handler is installed for the session.
    @contextlib.contextmanager
    def no_handlers():
        class Never:
            def is_set(self): return False
        yield Never(), []
    watcher.shutdown_requests = no_handlers

# Child that ignores SIGINT and SIGTERM and would sleep for a minute: a stuck compiler or renderer.
STUCK = ('import signal, time\n'
         'signal.signal(signal.SIGINT, signal.SIG_IGN); signal.signal(signal.SIGTERM, signal.SIG_IGN)\n'
         'time.sleep(60)\n')

# Child killed by a signal of its own (a crash, an out-of-memory kill), not by the session's stop.
CRASHED = 'import os, signal\nos.kill(os.getpid(), signal.SIGKILL)\n'
# Child that outlives the stop request's SIGTERM and then fails by itself: status 3.
FAILS_LATER = ('import signal, sys, time\n'
               'signal.signal(signal.SIGINT, signal.SIG_IGN); signal.signal(signal.SIGTERM, signal.SIG_IGN)\n'
               'time.sleep(1)\nsys.exit(3)\n')
MIHR_PHASES = ('mihr-stop', 'mihr-no-stop')

def python_work(seconds):
    """Pure Python work: an asynchronous KeyboardInterrupt would land in here."""
    deadline = time.monotonic() + seconds
    count = 0
    while time.monotonic() < deadline:
        count += 1
    return count

def signal_here():
    note('signalled')
    os.kill(SELF, signum)

class Renders:
    def __init__(self, *, run_child, **_):
        seen_run_child.append(run_child)
        self.invalidate_warm = lambda *args, **kwargs: note('invalidate_warm')
        self.prime = lambda *args, **kwargs: None
        self.build = self.publish_search = lambda *args, **kwargs: None
        self.compiled_includes, self.asset_checksums = {}, {}
        self.needs_prime, self.baseline_due = set(), {}
        self.startup_search = True
seen_run_child = []

def prepare(*args, **kwargs):
    note('prepare started')
    if phase == 'startup':
        signal_here()
        python_work(0.3)
    elif phase == 'stopped-step':
        # A startup step whose child the stop request stops: the step fails because of the stop.
        signal_here()
        status = seen_run_child[0]([sys.executable, '-c', STUCK], dict(os.environ), check=False)
        seen['child_status'] = status
        raise RuntimeError(f'Sphinx en exited {status}')
    elif phase == 'stopped-then-unrelated':
        # S2(a): the step's child is stopped, the step itself completes; a later, different step fails.
        signal_here()
        seen['child_status'] = seen_run_child[0]([sys.executable, '-c', STUCK], dict(os.environ), check=False)
    elif phase == 'crashed-child':
        # MS2a: a child ended by a signal while no stop was requested: the step's failure is its own.
        status = seen_run_child[0]([sys.executable, '-c', CRASHED], dict(os.environ), check=False)
        seen['child_status'] = status
        raise RuntimeError(f'Sphinx en exited {status}')
    elif phase == 'failed-child-after-stop':
        # MS2b: the stop is requested while the child runs, but the child fails by itself (positive status).
        threading.Timer(0.3, signal_here).start()
        status = seen_run_child[0]([sys.executable, '-c', FAILS_LATER], dict(os.environ), check=False)
        seen['child_status'] = status
        raise RuntimeError(f'Sphinx en exited {status}')
    elif phase == 'mihr-stop':
        signal_here()
    elif phase == 'unrelated-failure':
        # A failure of its own while a stop is requested: never reported as the stop's outcome (review S2).
        signal_here()
        raise RuntimeError('Cannot settle the startup generation')
    note('prepare completed')
    return {}

class Events:
    def __init__(self, *args, **kwargs):
        self.batches = 1 if phase in ('batch', 'child', 'mihr-no-stop') else 0
        self.deadline = time.monotonic() + 20
    def __enter__(self): return self
    def __exit__(self, *args): note('events closed')
    def get(self, timeout=None):
        if time.monotonic() > self.deadline:
            raise RuntimeError('the session never stopped')
        if self.batches:
            self.batches -= 1
            return {'changed.rst': set()}
        if phase == 'idle' and 'idle' not in seen['events']:
            note('idle')
            print('IDLE', flush=True)
        time.sleep(timeout)
        raise queue.Empty

class Coordinator:
    def __init__(self, *args, **kwargs):
        if phase == 'spawn':
            signal_here()   # the last startup step before the HTTP server is spawned
        self.pending_search, self.pending_po, self.pending_sources = {}, set(), {}
        self.counters = {}
    def process(self, batch):
        note('batch started')
        if phase == 'mihr-no-stop':
            return False   # the session ends by itself, no stop requested
        signal_here()
        if phase == 'batch':
            python_work(0.3)
            note('batch completed')
        else:
            started = time.monotonic()
            status = seen_run_child[0]([sys.executable, '-c', STUCK], dict(os.environ), check=False)
            seen['child_status'] = status
            seen['child_seconds'] = round(time.monotonic() - started, 3)
            note('batch failed' if status else 'batch acknowledged')
        return True

class Server:
    returncode = None
    def poll(self): return None

def spawn(argv, env, *, pass_fds=()):
    seen['server_argv'] = list(argv)
    note('server started')
    return Server()

class Snapshots:
    """The session's MIHR records (MN1): records how run_live closes them."""
    def __init__(self, *args, **kwargs): pass
    def begin(self, codes): return {}
    def published(self, *args, **kwargs): pass
    def abandon(self, handles): note('snapshots abandoned')
    def close(self, timeout=None):
        seen['close_timeout'] = timeout
        seen['stop_bound'] = watcher.WATCHER_STOP_TIMEOUT_SECONDS
        note('snapshots closed')

def startup_geometry(repo, root, codes):
    if phase == 'stopped-then-unrelated':
        raise RuntimeError('Managed outputs changed while preparing the startup geometry')
    return {}, {'en': set()}, ()

def shutdown_baselines(due, *, clean):
    seen['clean'] = clean
    return []

watcher.SERVING_SOCKET_PARENT = str(workdir / 'sockets')
(workdir / 'sockets').mkdir(mode=0o700, exist_ok=True)
watcher.SERVING_SOCKET_PREFIX = 'mv-f1-test-'
watcher.LanguageRenders = Renders
watcher.package_roots = lambda: ()
watcher.Routing = lambda *args, **kwargs: None
watcher.EventStream = Events
warm_start.inputs = lambda *args, **kwargs: None
warm_start.matches = lambda *args, **kwargs: False
watcher.prepare_actual = prepare
watcher.is_english_preparation = lambda report, codes: True
watcher.startup_geometry = startup_geometry
watcher.LiveSnapshots = Snapshots
watcher.MihrRepository = lambda *args, **kwargs: None
watcher.bootstrap_startup_environments = lambda *args, **kwargs: note('environments bootstrapped')
watcher.publish_geometry = lambda root, *geometry: None
watcher.verified_search_seed = lambda config, code: True
watcher.render_settled = lambda config, code: True
watcher.Coordinator = Coordinator
english_edits.shutdown_baselines = shutdown_baselines
os.environ['BF_MANAGED_BUILD'] = '1'
# CP8 C5c: synchronized serving is part of MIHR. The MIHR phases run a synchronized session whose (fake) server
# answers ready at once; the other phases run the unsynchronized session (no MIHR, no serving socket).
if phase in MIHR_PHASES:
    os.environ[ENV_LIVEHTML_MIHR] = '1'
    watcher.serving_call = lambda *args, **kwargs: True
else:
    os.environ.pop(ENV_LIVEHTML_MIHR, None)
record = SimpleNamespace(is_translated=False)
config = SimpleNamespace(
    builder=HTML_BUILDER_NAME, translation=SimpleNamespace(no_touch_rst=True),
    server=SimpleNamespace(extra_serve_opts=[]), environment_git=phase in MIHR_PHASES,
    environment_git_authoritative=False, path_for_private_git_livehtml=workdir / 'mihr', project_root=workdir,
    language_codes=['en'], build_root=workdir / 'build', for_language=lambda code: record,
    publish_client_documents=lambda: None)
launcher = SimpleNamespace(
    PROJECT_ROOT=workdir, single_language=lambda args, config: 'en', run=real_launcher.run, spawn=spawn,
    terminate_all=lambda children: note('server stopped'), announce=lambda config, write: None,
    commands=SimpleNamespace(serve_argv=lambda config, **kwargs: ['serve']))
args = SimpleNamespace(command=watcher.LauncherCommand.LIVEHTML, quiet=True)

signal.signal(signal.SIGINT, signal.default_int_handler)
signal.signal(signal.SIGTERM, signal.SIG_DFL)
started = time.monotonic()
try:
    seen['status'] = watcher.run_live(args, config, launcher)
except BaseException as exc:
    seen['raised'] = type(exc).__name__
seen['seconds'] = round(time.monotonic() - started, 3)
seen['restored'] = (signal.getsignal(signal.SIGINT) is signal.default_int_handler
                    and signal.getsignal(signal.SIGTERM) is signal.SIG_DFL)
print(json.dumps(seen), flush=True)
'''


def _session(tmp_path, phase: str, signame: str, mode: str = 'f1') -> tuple[dict, subprocess.CompletedProcess]:
    """Run the stubbed session; for the idle phase the test signals the session it started."""
    command = [sys.executable, '-c', _SESSION, phase, signame, str(tmp_path), mode]
    if phase != 'idle':
        process = subprocess.run(command, capture_output=True, text=True, timeout=_SESSION_TIMEOUT_SECONDS,
                                 cwd=_TOOLS.parent)
        return (_report(process) if process.returncode == 0 else {}), process
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                          cwd=_TOOLS.parent) as child:
        try:
            for line in child.stdout:   # the session's own STAGE6 lines come first
                if line.strip() == 'IDLE':
                    break
            else:
                raise AssertionError('the session never became idle')
            signalled = time.monotonic()
            os.kill(child.pid, getattr(signal, signame))   # our own child, verified alive by its IDLE line
            stdout, stderr = child.communicate(timeout=_SESSION_TIMEOUT_SECONDS)
            latency = time.monotonic() - signalled
        finally:
            if child.poll() is None:
                child.kill()
    process = subprocess.CompletedProcess(command, child.returncode, stdout, stderr)
    seen = _report(process) if child.returncode == 0 else {}
    seen['latency'] = latency
    return seen, process


@pytest.mark.parametrize('signame', ['SIGINT', 'SIGTERM'])
def test_a_signal_at_startup_leaves_at_the_next_safe_point(tmp_path, signame):
    seen, process = _session(tmp_path, 'startup', signame)
    assert process.returncode == 0, process.stderr
    assert 'KeyboardInterrupt' not in process.stderr and 'raised' not in seen
    assert seen['status'] == 0 and seen['restored']
    # The step that was running completes; the session goes no further (no server is started).
    assert seen['events'][:3] == ['prepare started', 'signalled', 'prepare completed']
    assert 'server started' not in seen['events']
    assert 'events closed' in seen['events'] and 'invalidate_warm' in seen['events']


@pytest.mark.parametrize('signame', ['SIGINT', 'SIGTERM'])
def test_a_signal_while_idle_is_a_clean_exit_that_stops_the_server(tmp_path, signame):
    seen, process = _session(tmp_path, 'idle', signame)
    assert process.returncode == 0, process.stderr
    assert 'KeyboardInterrupt' not in process.stderr and 'raised' not in seen
    assert seen['status'] == 0 and seen['restored'] and seen['clean'] is True
    # CP8 C5g2: the coordinator holds no background work to close (the background Find is retired).
    assert {'invalidate_warm', 'server stopped', 'events closed'} <= set(seen['events'])
    # Idle wait is bounded by IDLE_POLL_SECONDS (1 s); generous bound for a loaded machine.
    assert seen['latency'] < 10
    assert f'LiveHTML stop requested by {signame} x1' in process.stderr


@pytest.mark.parametrize('signame', ['SIGINT', 'SIGTERM'])
def test_a_signal_during_a_batch_lets_it_complete_and_the_exit_is_not_clean(tmp_path, signame):
    seen, process = _session(tmp_path, 'batch', signame)
    assert process.returncode == 0, process.stderr
    assert 'KeyboardInterrupt' not in process.stderr and 'raised' not in seen
    assert seen['status'] == 0 and seen['restored']
    assert seen['events'].index('batch completed') > seen['events'].index('signalled')
    assert seen['clean'] is False   # no shutdown baseline from an environment the stop may have interrupted
    assert 'server stopped' in seen['events']


@pytest.mark.parametrize('signame', ['SIGINT', 'SIGTERM'])
def test_a_stuck_child_of_a_stopped_session_is_stopped_and_reported_failed(tmp_path, signame):
    seen, process = _session(tmp_path, 'child', signame)
    assert process.returncode == 0, process.stderr
    assert seen['child_status'] != 0 and 'batch failed' in seen['events']
    assert 'batch acknowledged' not in seen['events']
    assert seen['child_seconds'] < _GROUP_CHILD_STOP_BOUND_SECONDS
    assert seen['clean'] is False and seen['status'] == 0 and seen['restored']


@pytest.mark.parametrize('signame', ['SIGINT', 'SIGTERM'])
def test_a_signal_just_before_the_server_spawn_starts_no_server(tmp_path, signame):
    """Review S3/MR5: the safe point before the spawn; without it a server is started for a stopping session."""
    seen, process = _session(tmp_path, 'spawn', signame)
    assert process.returncode == 0, process.stderr
    assert seen['status'] == 0 and seen['restored'] and 'signalled' in seen['events']
    assert 'server started' not in seen['events'] and 'events closed' in seen['events']


def test_a_startup_step_failing_because_the_stop_stopped_its_child_is_the_stop_outcome(tmp_path):
    """Review S2: the expected outcome of a stop: WARNING with the traceback, status 0, work pending."""
    seen, process = _session(tmp_path, 'stopped-step', 'SIGTERM')
    assert process.returncode == 0, process.stderr
    assert seen['child_status'] < 0 and seen['status'] == 0 and 'raised' not in seen and seen['restored']
    assert 'WARNING' in process.stderr and 'LiveHTML step ended by the stop request (RuntimeError)' in process.stderr
    assert 'Traceback' in process.stderr and 'Sphinx en exited' in process.stderr


def test_an_unrelated_failure_while_a_stop_is_requested_is_not_reported_as_the_stop(tmp_path):
    """Review S2: a failure of its own propagates unchanged (non-zero exit, full traceback) after the cleanup."""
    seen, process = _session(tmp_path, 'unrelated-failure', 'SIGTERM')
    assert process.returncode == 0, process.stderr   # the harness reports what run_live raised
    assert seen['raised'] == 'RuntimeError' and 'status' not in seen and seen['restored']
    assert 'ended by the stop request' not in process.stderr
    assert {'events closed', 'invalidate_warm'} <= set(seen['events'])


def test_a_failure_after_the_stopped_step_completed_is_not_reported_as_the_stop(tmp_path):
    """Review S2(a): a stopped child counts only for its own step; a later step's failure propagates."""
    seen, process = _session(tmp_path, 'stopped-then-unrelated', 'SIGTERM')
    assert process.returncode == 0, process.stderr   # the harness reports what run_live raised
    assert seen['child_status'] < 0 and seen['raised'] == 'RuntimeError' and 'status' not in seen
    assert 'ended by the stop request' not in process.stderr and seen['restored']


def test_a_child_crashing_by_a_signal_without_a_stop_request_fails_the_session(tmp_path):
    """Review MS2a: a negative status is the stop's only when the stop was requested."""
    seen, process = _session(tmp_path, 'crashed-child', 'SIGTERM')
    assert process.returncode == 0, process.stderr
    assert seen['child_status'] == -signal.SIGKILL and seen['raised'] == 'RuntimeError' and 'status' not in seen
    assert 'ended by the stop request' not in process.stderr and 'signalled' not in seen['events']


def test_a_child_failing_by_itself_after_the_stop_request_fails_the_session(tmp_path):
    """Review MS2b: after a stop request, only a child the stop ended (negative status) is the stop's outcome."""
    seen, process = _session(tmp_path, 'failed-child-after-stop', 'SIGTERM')
    assert process.returncode == 0, process.stderr
    assert 'signalled' in seen['events'] and seen['child_status'] == 3
    assert seen['raised'] == 'RuntimeError' and 'status' not in seen
    assert 'ended by the stop request' not in process.stderr


def test_a_stopped_session_bounds_the_close_of_its_mihr_records(tmp_path):
    """Review MN1: run_live passes WATCHER_STOP_TIMEOUT_SECONDS to LiveSnapshots.close once a stop was requested."""
    seen, process = _session(tmp_path, 'mihr-stop', 'SIGTERM')
    assert process.returncode == 0, process.stderr
    assert seen['status'] == 0 and 'snapshots closed' in seen['events']
    assert seen['close_timeout'] == seen['stop_bound'] == 5


def test_negative_control_a_session_ending_without_a_stop_closes_its_records_unbounded(tmp_path):
    """The control for MN1: without a stop request the close keeps waiting for every record, as before F1."""
    seen, process = _session(tmp_path, 'mihr-no-stop', 'SIGTERM')
    assert process.returncode == 0, process.stderr
    assert seen['status'] == 0 and 'signalled' not in seen['events'] and 'snapshots closed' in seen['events']
    assert seen['close_timeout'] is None


def test_negative_control_the_default_sigint_handler_cuts_the_batch(tmp_path):
    seen, process = _session(tmp_path, 'batch', 'SIGINT', mode='default')
    assert process.returncode == 0, process.stderr
    # The old behaviour: KeyboardInterrupt lands inside the batch's Python work, which never completes.
    assert 'batch started' in seen['events'] and 'batch completed' not in seen['events']


def test_negative_control_the_default_sigterm_handler_skips_every_cleanup(tmp_path):
    _, process = _session(tmp_path, 'batch', 'SIGTERM', mode='default')
    assert process.returncode == -signal.SIGTERM
    # The process ended inside the batch: no report, no cleanup.
    assert not any(line.startswith('{') for line in process.stdout.splitlines())


def test_every_http_server_is_started_with_its_watcher_as_owner(tmp_path):
    """RC-1: also the unsynchronized server gets ``--serving-owner``, so it exits once its watcher is gone."""
    seen, process = _session(tmp_path, 'idle', 'SIGTERM')
    assert process.returncode == 0, process.stderr
    argv = seen['server_argv']
    assert '--serving-socket' not in argv
    owner = argv[argv.index('--serving-owner') + 1]
    assert owner.isdigit() and int(owner) > 1


# ---------------------------------------------------------------------------
# launcher.run(stop=)
# ---------------------------------------------------------------------------

_STUCK = ('import signal, time\n'
          'signal.signal(signal.SIGINT, signal.SIG_IGN); signal.signal(signal.SIGTERM, signal.SIG_IGN)\n'
          'time.sleep(60)\n')


@pytest.mark.parametrize('own_session', [False, True], ids=['group-child', 'render-child'])
def test_a_stop_request_stops_a_stuck_child_within_its_bound(tmp_path, own_session):
    from translations.render_acknowledgement import RENDER_PROOF_ENV

    env = dict(os.environ)
    if own_session:
        env[RENDER_PROOF_ENV] = str(tmp_path)
    stop = threading.Event()
    threading.Timer(0.3, stop.set).start()
    started = time.monotonic()
    status = real_launcher.run([sys.executable, '-c', _STUCK], env, check=False, stop=stop)
    elapsed = time.monotonic() - started
    assert status == -signal.SIGKILL   # it ignored SIGTERM, so the escalation reached SIGKILL
    bound = _RENDER_CHILD_STOP_BOUND_SECONDS if own_session else _GROUP_CHILD_STOP_BOUND_SECONDS
    assert elapsed < bound


def test_without_a_stop_request_the_child_runs_to_its_own_status():
    assert real_launcher.run([sys.executable, '-c', 'raise SystemExit(3)'], dict(os.environ), check=False) == 3
    never = threading.Event()
    assert real_launcher.run([sys.executable, '-c', 'raise SystemExit(4)'], dict(os.environ), check=False,
                             stop=never) == 4


# ---------------------------------------------------------------------------
# SocketIO under a signal storm
# ---------------------------------------------------------------------------

_STORM = r'''
import json, os, signal, socket, sys, threading, time
from livehtml import shutdown_signals
from common.serving_control import serving_call

mode, seconds, endpoint = sys.argv[1], float(sys.argv[2]), sys.argv[3]
result = {'interrupts': 0, 'calls': 0}

def answer(listener):
    while True:
        try:
            connection, _ = listener.accept()
        except OSError:
            return
        with connection:
            connection.recv(65536)
            connection.sendall(b'{"result": true}\n')

listener = socket.socket(socket.AF_UNIX)
listener.bind(endpoint)
listener.listen(64)
threading.Thread(target=answer, args=(listener,), daemon=True).start()
a, b = socket.socketpair()
armed = False

def alarm(*_):
    # The repro's method: deliver SIGINT only while inside makefile().
    if armed:
        os.kill(os.getpid(), signal.SIGINT)

signal.signal(signal.SIGALRM, alarm)

def storm():
    global armed
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            armed = True
            stream = a.makefile('rb')
            armed = False
            stream.close()
            serving_call(endpoint, 'ready')
            result['calls'] += 1
        except KeyboardInterrupt:
            armed = False
            result['interrupts'] += 1

signal.setitimer(signal.ITIMER_REAL, 0.0003, 0.0003)
if mode == 'f1':
    with shutdown_signals.shutdown_requests() as (requested, received):
        storm()
        result['received'] = len(received)
else:
    signal.signal(signal.SIGINT, signal.default_int_handler)
    storm()
signal.setitimer(signal.ITIMER_REAL, 0)
import gc; gc.collect()
print(json.dumps(result), flush=True)
'''


def _storm(tmp_path, mode: str) -> tuple[dict, str]:
    endpoint = Path('/tmp') / f'f1-storm-{os.getpid()}-{mode}.sock'   # AF_UNIX paths are short; ours alone
    try:
        process = _python(_STORM, mode, str(_STORM_SECONDS), str(endpoint))
    finally:
        endpoint.unlink(missing_ok=True)
    assert process.returncode == 0, process.stderr
    return _report(process), process.stderr


def test_a_signal_storm_leaves_no_half_built_socketio(tmp_path):
    result, stderr = _storm(tmp_path, 'f1')
    assert result['interrupts'] == 0 and result['received'] > 0 and result['calls'] > 0
    assert stderr.count(_SOCK_FINALIZER) == 0


def test_negative_control_the_default_handler_leaves_half_built_socketio(tmp_path):
    result, stderr = _storm(tmp_path, 'default')
    assert result['interrupts'] > 0
    assert stderr.count(_SOCK_FINALIZER) > 0


# ---------------------------------------------------------------------------
# RC-1: the HTTP server and its watcher's SIGKILL
# ---------------------------------------------------------------------------

_OWNER = r'''
import os, subprocess, sys
command = sys.argv[2:]
if sys.argv[1] == 'owned':
    command += ['--serving-owner', str(os.getpid())]
server = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
print(server.pid, flush=True)
server.wait()
'''


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@pytest.mark.parametrize('owned', [True, False], ids=['with-owner', 'negative-control-without-owner'])
def test_an_unsynchronized_server_exits_when_its_watcher_is_killed(tmp_path, owned):
    output = tmp_path / 'en'
    output.mkdir()
    (output / 'index.html').write_text('<html><body>page</body></html>', encoding='utf-8')
    with socket.socket() as reservation:   # an ephemeral port, never a fixed one
        reservation.bind(('127.0.0.1', 0))
        port = reservation.getsockname()[1]
    serve = [sys.executable, str(_TOOLS / 'serve_docs.py'), '--build-dir', str(tmp_path), '--langs', 'en',
             '--port', str(port), '--stage6-external-watch', '--no-search-html-rebuild']
    owner = subprocess.Popen([sys.executable, '-c', _OWNER, 'owned' if owned else 'plain', *serve],
                             stdout=subprocess.PIPE, text=True)
    server_pid = None
    try:
        server_pid = int(owner.stdout.readline())
        deadline = time.monotonic() + 20
        while True:   # the server is up once it accepts a connection
            try:
                socket.create_connection(('127.0.0.1', port), timeout=1).close()
                break
            except OSError:
                assert time.monotonic() < deadline and _alive(server_pid)
                time.sleep(0.05)
        owner.kill()   # SIGKILL: no cleanup code of the watcher runs
        owner.wait(timeout=5)
        deadline = time.monotonic() + 5
        while _alive(server_pid) and time.monotonic() < deadline:
            try:
                os.waitpid(server_pid, os.WNOHANG)   # not our child (the owner's); reaped by init
            except ChildProcessError:
                pass
            time.sleep(0.05)
        assert _alive(server_pid) is not owned
    finally:
        if owner.poll() is None:
            owner.kill()
            owner.wait(timeout=5)
        owner.stdout.close()
        if server_pid is not None and _alive(server_pid):
            # Our own grandchild, started above for this test: verify it is still serve_docs first.
            command = subprocess.run(['/bin/ps', '-o', 'command=', '-p', str(server_pid)], capture_output=True,
                                     text=True).stdout
            if 'serve_docs.py' in command and str(port) in command:
                os.kill(server_pid, signal.SIGTERM)
