"""M11-F2: a child that writes a managed root holds the session lock for as long as it runs.

A render child runs in its own session (``start_new_session``), so it outlives a launcher killed by SIGKILL
or SIGTERM; any other child (the MO compile, the search index, the one-shot server) is in the launcher's group
and outlives a kill of the launcher's process alone. The lock is an ``flock`` on the open file description: a
child that inherits the descriptor keeps it held until every holder has closed it, so the next session is
refused, naming the holders, until the child has exited.
"""
import contextlib
import fcntl
import io
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import pytest

import launcher
import serve_docs
from resources import prepared_tree
from common.constants import ENV_SESSION_LOCK_FD
from resources.managed_command import run_managed
from search import po_watcher
from resources.prepared_tree import MARKER, ROOT, lock
from resources.resource_names import SESSION_LOCK

TOOLS = Path(launcher.__file__).resolve().parent
_WAIT_SECONDS = 30
REFUSAL = 'Another integrated build/live session is active'

# The launcher's part: hold the session lock and run one child through launcher.run (a render when *proof*).
_PARENT = '''
import os, sys
sys.path.insert(0, sys.argv[1])
import launcher
from resources.prepared_tree import lock
lock_path, proof, inherit, child = sys.argv[2], sys.argv[3], sys.argv[4] == '1', sys.argv[5:]
env = {**os.environ, launcher.RENDER_PROOF_ENV: proof} if proof else dict(os.environ)
with lock(lock_path, nonblocking=True) as descriptor:
    launcher.run(child, env, check=False, pass_fds=(descriptor,) if inherit else ())
'''
# The child: report its pid, then run until released; a PO change makes it rebuild (write) into the root,
# as the one-shot server's PO watcher does.
_CHILD = '''
import os, sys, time
started, release, change, rebuilt = sys.argv[1:5]
with open(started + '.tmp', 'w') as file:
    file.write(str(os.getpid()))
os.replace(started + '.tmp', started)
deadline = time.monotonic() + 30
while not os.path.exists(release) and time.monotonic() < deadline:
    if os.path.exists(change) and not os.path.exists(rebuilt):
        with open(rebuilt, 'w') as file:
            file.write('rebuilt')
    time.sleep(0.02)
'''


def _wait(predicate, what):
    deadline = time.monotonic() + _WAIT_SECONDS
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError(f'timed out waiting for {what}')
        time.sleep(0.02)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _is_refused(path: Path) -> bool:
    try:
        with lock(path, nonblocking=True):
            return False
    except RuntimeError:
        return True


# How the child is started, and what kills the launcher. A render survives the launcher's whole group; a plain
# child (the MO compile, the search index) and the one-shot server survive a kill of the launcher's process.
# The server case also rebuilds into the root on a PO change after the launcher has gone.
PATHS = {'render': (True, os.killpg, False), 'plain-child': (False, os.kill, False),
         'server-rebuild': (False, os.kill, True)}


@pytest.mark.parametrize('path', PATHS)
@pytest.mark.parametrize('inherit', [True, False], ids=['inherited', 'control-not-inherited'])
def test_a_child_outliving_a_killed_launcher_keeps_the_next_session_out(tmp_path, inherit, path):
    """The launcher is SIGKILLed while its child still runs; a new session then tries the lock.

    Inherited (the fix): refused until the child exits, then accepted. Not inherited (the control, the code
    before M11-F2): accepted while the orphan still runs, the race; for the server, while it rebuilds.
    """
    is_render, kill, rebuilds = PATHS[path]
    lock_path, started, release = tmp_path / SESSION_LOCK, tmp_path / 'started', tmp_path / 'release'
    change, rebuilt = tmp_path / 'po-change', tmp_path / 'rebuilt'
    (tmp_path / 'proof').mkdir()
    parent = subprocess.Popen(
        [sys.executable, '-c', _PARENT, str(TOOLS), str(lock_path), str(tmp_path / 'proof') if is_render else '',
         '1' if inherit else '0', sys.executable, '-c', _CHILD, str(started), str(release), str(change),
         str(rebuilt)],
        start_new_session=True, stdout=subprocess.DEVNULL)
    child = None
    try:
        _wait(started.is_file, 'the child')
        child = int(started.read_text())
        kill(parent.pid, signal.SIGKILL)
        assert parent.wait(_WAIT_SECONDS) == -signal.SIGKILL
        assert _alive(child), 'the child must outlive the launcher for this scenario'
        assert _is_refused(lock_path) is inherit
        if rebuilds:
            change.touch()
            _wait(rebuilt.is_file, 'the orphaned server to rebuild')
            assert _is_refused(lock_path) is inherit
        release.touch()
        _wait(lambda: not _alive(child), 'the child to exit')
        assert not _is_refused(lock_path)
    finally:
        release.touch()
        if parent.poll() is None:
            os.killpg(parent.pid, signal.SIGKILL)
            parent.wait(_WAIT_SECONDS)
        if child is not None and _alive(child):
            os.kill(child, signal.SIGKILL)


def test_the_refusal_names_the_holder_and_how_to_stop_it(tmp_path):
    """An orphan can hold the root indefinitely, so the refusal names every process holding it (lsof, asked
    at the refusal: correct after the lock passed to a child, never stale after a crash) and how to stop it."""
    lock_path, ready = tmp_path / SESSION_LOCK, tmp_path / 'ready'
    holder = subprocess.Popen([sys.executable, '-c', f'''
import sys, time
sys.path.insert(0, {str(TOOLS)!r})
from resources.prepared_tree import lock
with lock({str(lock_path)!r}, nonblocking=True):
    open({str(ready)!r}, 'w').close()
    time.sleep(60)
'''])
    try:
        _wait(ready.is_file, 'the holder')
        with pytest.raises(RuntimeError) as refusal:
            with lock(lock_path, nonblocking=True):
                pass
        message = str(refusal.value)
        assert message.startswith(REFUSAL)
        assert 'processes with the lock file open: ' in message
        assert f'pid {holder.pid}: ' in message
        assert f'"kill {holder.pid}"' in message
        # Its command (a multi-line -c script) on one line, cut to a bounded length.
        assert '\n' not in message
        command = message.split(f'pid {holder.pid}: ', 1)[1].split('. Stop them with', 1)[0]
        assert 'python' in command.lower()
        assert len(command) <= 200
    finally:
        holder.kill()
        holder.wait(_WAIT_SECONDS)


def _one_shot(command, calls, pass_fds):
    """run_managed(*command*) with every child recorded as (argv head, inherited descriptors)."""
    project = Path('/nonexistent-m11-f2')
    root = project / ROOT
    config = NS(build_root=root, builder='html', publish_client_documents=Mock(), language_codes=('en', 'vi'),
                sphinx_values=lambda code: {'language': code},
                for_language=lambda code: NS(is_translated=code != 'en', output_dir=root / code,
                                             po_path=root / 'missing.po'))
    commands = NS(child_environment=lambda cfg, code: {'code': code}, smart_mo_argv=lambda cfg, code: ['mo', code],
                  sphinx_build_argv=lambda cfg, code, **kw: ['html', code], serve_argv=lambda cfg: ['serve'])
    stub = NS(PROJECT_ROOT=project, commands=commands, single_language=lambda a, c: 'vi', announce=Mock(),
              run=lambda argv, env, **kwargs: calls.append((argv[0], kwargs.get('pass_fds')) + (
                  (env.get(ENV_SESSION_LOCK_FD),) if argv[0] == 'serve' else ())) or 0,
              cmd_search_index=lambda cfg, **kwargs: calls.append(('search-index', kwargs.get('pass_fds'))))

    def prepare(*a, **k):
        return {'producer': 'en', 'languages': ['en', 'vi'], 'sphinx_build_calls': 0}
    with contextlib.redirect_stdout(io.StringIO()), \
         patch('resources.managed_command.is_english_preparation', return_value=True):
        return run_managed(NS(command=command, quiet=False), config, stub, prepare_fn=prepare, pass_fds=pass_fds)


@pytest.mark.parametrize('command, expected', [
    ('build', [('html', (7,)), ('mo', (7,)), ('html', (7,)), ('search-index', (7,))]),
    ('serve', [('html', (7,)), ('mo', (7,)), ('html', (7,)), ('serve', (7,), '7')]),
    ('search-index', [('search-index', (7,))]),
])
def test_every_writing_child_of_a_managed_one_shot_inherits_the_session_lock(command, expected):
    """Every child that writes the root: the MO compile, the renders, the search index and the server (its PO
    watcher rebuilds into the root)."""
    calls = []
    assert _one_shot(command, calls, (7,)) == 0
    assert calls == expected


def test_a_server_without_a_session_lock_is_told_of_none():
    """No descriptor (no session): the server gets none, and no variable naming one."""
    calls = []
    assert _one_shot('serve', calls, ()) == 0
    assert calls[-1] == ('serve', (), None)


def test_serve_docs_passes_on_only_the_lock_of_its_root_that_it_inherited(tmp_path, monkeypatch):
    """The variable names the inherited descriptor; it is honoured only while that descriptor is the open lock
    file of this root, so an unmanaged server, a stale number or another file passes nothing on."""
    (tmp_path / SESSION_LOCK).touch()
    other = os.open(tmp_path / 'other', os.O_CREAT | os.O_RDWR)
    try:
        with lock(tmp_path / SESSION_LOCK, nonblocking=True) as descriptor:
            closed = os.open(tmp_path / 'closed', os.O_CREAT | os.O_RDWR)   # a number not reused by the lock
            os.close(closed)
            monkeypatch.delenv(ENV_SESSION_LOCK_FD, raising=False)
            assert serve_docs.inherited_session_lock(tmp_path) == ()
            for value, expected in ((str(descriptor), (descriptor,)), (str(other), ()), (str(closed), ()),
                                    ('', ()), ('x', ())):
                monkeypatch.setenv(ENV_SESSION_LOCK_FD, value)
                assert serve_docs.inherited_session_lock(tmp_path) == expected, value
            monkeypatch.setenv(ENV_SESSION_LOCK_FD, str(descriptor))
            assert serve_docs.inherited_session_lock(tmp_path / 'elsewhere') == ()
    finally:
        os.close(other)


@pytest.mark.parametrize('writer_fds', [(7,), None], ids=['managed', 'unmanaged'])
def test_the_po_watcher_hands_the_lock_to_every_rebuild_child(tmp_path, monkeypatch, writer_fds):
    """A PO change runs the index builder, the MO compile and sphinx-build: each gets the server's writer
    descriptors. Unmanaged (no writer_fds given, as before M11-F2): none, exactly as subprocess.run's default."""
    po = tmp_path / 'locale' / 'vi' / 'LC_MESSAGES' / 'blender_manual.po'
    po.parent.mkdir(parents=True)
    po.write_text('msgid ""\nmsgstr ""\n', encoding='utf-8')
    calls, lock_calls = [], threading.Lock()

    def run(cmd, **kwargs):
        with lock_calls:
            calls.append((cmd[0], kwargs.get('pass_fds', ())))
    commands = NS(child_environment=lambda cfg, lang: {}, index_builder_argv=lambda cfg, lang: ['index'],
                  smart_mo_argv=lambda cfg, lang: ['mo'], sphinx_build_argv=lambda cfg, lang, **kw: ['sphinx'])
    monkeypatch.setattr(po_watcher, '_commands', commands)
    monkeypatch.setattr(po_watcher, '_config_for', lambda *a, **k: NS(project_root=tmp_path))
    monkeypatch.setattr(po_watcher.subprocess, 'run', run)
    options = {} if writer_fds is None else {'writer_fds': writer_fds}
    watcher = po_watcher.MultiPOWatcher(tmp_path, tmp_path / 'build', invalidate=lambda lang: None, **options)
    before = set(threading.enumerate())
    watcher._on_change('vi', watcher._langs['vi'], 1.0)
    for thread in set(threading.enumerate()) - before:
        thread.join(_WAIT_SECONDS)
    expected = writer_fds or ()
    assert calls == [('index', expected), ('mo', expected), ('sphinx', expected)]


# The server's part (serve_docs and its PO watcher, as a managed one-shot runs it): it reads the descriptor it
# inherited and runs one rebuild, whose MO compile is the long-running child.
_SERVER = '''
import os, sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from types import SimpleNamespace as NS
import serve_docs
from search import po_watcher
root, started, child = Path(sys.argv[2]), sys.argv[3], sys.argv[4:]
with open(started, 'w') as file:
    file.write(str(os.getpid()))
po_watcher._commands = NS(child_environment=lambda cfg, lang: dict(os.environ),
                          smart_mo_argv=lambda cfg, lang: child,
                          sphinx_build_argv=lambda cfg, lang, **kw: [sys.executable, '-c', 'pass'])
po = root / 'vi.po'
po.touch()
po_watcher._rebuild_html(root, root, 'vi', po, NS(project_root=root),
                         pass_fds=serve_docs.inherited_session_lock(root))
'''
# The launcher's part: hold the session lock and run the server as run_managed does (descriptor and variable).
_LAUNCHER = '''
import os, sys
sys.path.insert(0, sys.argv[1])
import launcher
from common.constants import ENV_SESSION_LOCK_FD
from resources.prepared_tree import lock
lock_path, named, server = sys.argv[2], sys.argv[3] == '1', sys.argv[4:]
with lock(lock_path, nonblocking=True) as descriptor:
    env = {**os.environ, ENV_SESSION_LOCK_FD: str(descriptor)} if named else dict(os.environ)
    launcher.run(server, env, check=False, pass_fds=(descriptor,))
'''


@pytest.mark.parametrize('named', [True, False], ids=['passed-on', 'control-r2-not-passed-on'])
def test_a_rebuild_child_outliving_a_killed_server_keeps_the_next_session_out(tmp_path, named):
    """The server's pid alone is SIGKILLed during a rebuild; the launcher then exits by itself.

    Passed on (the fix): the rebuild child keeps the root locked until it exits. The control (r2: the server
    held the lock, its children did not): the lock is free while the orphaned rebuild child still runs.
    """
    root = tmp_path
    lock_path = root / SESSION_LOCK
    server_started, started, release = root / 'server', root / 'started', root / 'release'
    launcher_process = subprocess.Popen(
        [sys.executable, '-c', _LAUNCHER, str(TOOLS), str(lock_path), '1' if named else '0',
         sys.executable, '-c', _SERVER, str(TOOLS), str(root), str(server_started),
         sys.executable, '-c', _CHILD, str(started), str(release), str(root / 'change'), str(root / 'rebuilt')],
        start_new_session=True, stdout=subprocess.DEVNULL)
    child = None
    try:
        _wait(started.is_file, 'the rebuild child')
        child, server = int(started.read_text()), int(server_started.read_text())
        os.kill(server, signal.SIGKILL)
        assert launcher_process.wait(_WAIT_SECONDS) == 0
        assert _alive(child), 'the rebuild child must outlive the server for this scenario'
        assert _is_refused(lock_path) is named
        release.touch()
        _wait(lambda: not _alive(child), 'the rebuild child to exit')
        assert not _is_refused(lock_path)
    finally:
        release.touch()
        if launcher_process.poll() is None:
            os.killpg(launcher_process.pid, signal.SIGKILL)
            launcher_process.wait(_WAIT_SECONDS)
        if child is not None and _alive(child):
            os.kill(child, signal.SIGKILL)


def test_the_search_index_command_forwards_the_descriptor_to_each_index_builder(tmp_path):
    (tmp_path / 'vi').mkdir()
    config = NS(languages=[NS(is_translated=False, language='en', output_dir=tmp_path / 'en'),
                           NS(is_translated=True, language='vi', output_dir=tmp_path / 'vi')])
    commands = NS(index_builder_argv=lambda cfg, code: ['index', code], child_environment=lambda cfg, code: {})
    calls = []
    with patch.object(launcher, 'commands', commands), \
         patch.object(launcher, 'run', side_effect=lambda argv, env, **kwargs: calls.append(
             (argv[:2], kwargs.get('pass_fds')))), \
         contextlib.redirect_stdout(io.StringIO()):
        launcher.cmd_search_index(config, compiled=True, pass_fds=(7,))
    assert calls == [(['index', 'vi'], (7,))]


def _main(tmp_path, command, *, root_exists):
    """launcher.main(*command*) as a managed one-shot: (what run_managed saw, exit status, stderr, the root)."""
    seen = {}

    def one_shot(args, config, module, *, pass_fds=()):
        seen['descriptors'] = len(pass_fds)
        if pass_fds:
            # The same open file description as the held lock: flock on it succeeds (the holder may lock it
            # again), while a separate open of the same file is refused.
            fcntl.flock(pass_fds[0], fcntl.LOCK_EX | fcntl.LOCK_NB)
            seen['same description'] = True
            seen['held'] = _is_refused(Path(config.build_root) / SESSION_LOCK)
        return 0
    root = tmp_path / 'build'
    if root_exists:
        root.mkdir()
        (root / MARKER).touch()
    stderr = io.StringIO()
    with patch.object(launcher, 'PROJECT_ROOT', tmp_path), \
         patch.object(launcher.ManagedBuildOptions, 'from_environment', return_value=NS(managed=True, mihr=False)), \
         patch.object(launcher, 'resolve', return_value=NS(build_root=root)), \
         patch('resources.managed_command.select', return_value=True), \
         patch('resources.managed_command.run_managed', side_effect=one_shot), \
         contextlib.redirect_stderr(stderr):
        status = launcher.main([command, '--build-root', 'build'])
    return seen, status, stderr.getvalue(), root


@pytest.mark.parametrize('command', ['build', 'search-index'])
def test_the_launcher_hands_its_session_lock_to_the_one_shot(tmp_path, command):
    """launcher.main holds the root's session lock and passes that very open file description to run_managed:
    a preparing command, and search-index on an existing root (it writes the indexes)."""
    seen, status, _, root = _main(tmp_path, command, root_exists=command == 'search-index')
    assert (status, seen) == (0, {'descriptors': 1, 'same description': True, 'held': True})
    assert not _is_refused(root / SESSION_LOCK)


def test_search_index_without_a_root_creates_none_and_holds_nothing(tmp_path):
    """C5k: search-index before any build creates no root, so there is no lock to take."""
    seen, status, _, root = _main(tmp_path, 'search-index', root_exists=False)
    assert (status, seen) == (0, {'descriptors': 0})
    assert not root.exists()


def test_a_held_root_is_refused_at_once(tmp_path):
    """A one-shot on a root another session holds fails at once with the refusal; it never waits."""
    root = tmp_path / 'build'
    root.mkdir()
    (root / MARKER).touch()
    result = {}
    with lock(root / SESSION_LOCK, nonblocking=True):
        worker = threading.Thread(target=lambda: result.update(zip(
            ('seen', 'status', 'stderr', 'root'), _main(tmp_path, 'build', root_exists=False))), daemon=True)
        worker.start()
        worker.join(_WAIT_SECONDS)
        assert not worker.is_alive(), 'the one-shot waited for the lock instead of refusing'
    assert result['status'] == launcher.LauncherExit.FAILED
    assert result['seen'] == {}
    assert result['stderr'].startswith(f'managed build: {REFUSAL}')


def test_a_root_unmarked_while_the_lock_is_taken_is_refused(tmp_path, monkeypatch):
    """session() checks the root again once it holds the lock (review N2): a root unmarked in between is refused,
    not written."""
    root = tmp_path / 'build'
    root.mkdir()
    (root / MARKER).touch()
    taking = prepared_tree.lock

    @contextlib.contextmanager
    def lock_then_unmark(path, **kwargs):
        with taking(path, **kwargs) as descriptor:
            (root / MARKER).unlink()
            yield descriptor
    monkeypatch.setattr(prepared_tree, 'lock', lock_then_unmark)
    with pytest.raises(ValueError):
        with prepared_tree.session(tmp_path, root, create=False):
            pytest.fail('the session ran on an unmarked root')
