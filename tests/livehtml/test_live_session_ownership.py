"""A live session hands its locks to every child (CP8 C5 L3, owner 04:01; L3 review B1/S1/S2, L3b review B2).

``run_live`` runs for real: switch validation, the managed root and its session lock, the start-up sweep of
abandoned control-socket folders, the control-socket folder (``common.scratch.OwnedScratch``) and ``run_child``
(the real ``launcher.run`` with the session's ``pass_fds``). What comes after is replaced just enough to reach
the HTTP server's start: ``LanguageRenders`` records what it was given and starts one real child through
``run_child``, and ``launcher.spawn`` starts one real child with the descriptors it was given, then stops the
session.

Each child proves which locks it holds: for each lock file, its inherited descriptor is that file, a fresh open
of the file cannot be locked, and its own descriptor can. In every mode every working child holds the root's session
lock, so a child that outlives a killed watcher keeps a new session out; with synchronized Find it also holds
the control-socket folder's owner lock, so no sweep takes the folder while it may use the socket. The one
exception is the unsynchronized HTTP server: it exits once it loses its watcher (``--serving-owner``, RC-1), but it
does not hold the lock, so an immediate restart after a watcher's SIGKILL is never refused while it is still
leaving. The negative control runs the same child through ``launcher.run`` without the session's descriptors, and
it holds nothing.

The control-socket folders live in this test's own folder under a test-only prefix (review S2): no test reads
or sweeps the real ``/tmp/manual-view-*``.
"""

import contextlib
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from uuid import uuid4

import pytest

import launcher as real_launcher  # pyright: ignore
import incremental_build.warm_start as warm_start  # pyright: ignore
from livehtml import english_edits, watcher  # pyright: ignore
from common.constants import ENV_LIVEHTML_MIHR, HTML_BUILDER_NAME  # pyright: ignore
from common.scratch import SCRATCH_OWNER, OwnedScratch  # pyright: ignore
from resources.resource_names import SESSION_LOCK  # pyright: ignore
from translations import incremental_compiler, prewarmed_sphinx, smart_mo_compile  # pyright: ignore

# For each path in argv[2:], whether one of this process's inherited descriptors holds that file's lock.
_CHILD = '''
import fcntl, json, os, sys
report, paths = sys.argv[1], sys.argv[2:]
result = {}
for path in paths:
    target = os.stat(path)
    inherited = None
    for fd in range(3, 1024):
        try:
            info = os.fstat(fd)
        except OSError:
            continue
        if (info.st_dev, info.st_ino) == (target.st_dev, target.st_ino):
            inherited = fd
            break
    fresh = os.open(path, os.O_RDONLY)
    try:
        fcntl.flock(fresh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(fresh, fcntl.LOCK_UN)
        locked_elsewhere = False
    except BlockingIOError:
        locked_elsewhere = True
    os.close(fresh)
    holds = False
    if inherited is not None and locked_elsewhere:
        fcntl.flock(inherited, fcntl.LOCK_EX | fcntl.LOCK_NB)   # only the holding description can
        holds = True
    result[os.path.basename(path)] = dict(inherited=inherited is not None, holds=holds)
with open(report, 'w') as stream:
    json.dump(result, stream)
'''

HOLDS = dict(inherited=True, holds=True)
NOTHING = dict(inherited=False, holds=False)


class Stopped(Exception):
    """The session reached its HTTP server's start and was stopped there."""


def _probe(run, report: Path, paths) -> dict:
    """Run the :data:`_CHILD` check through *run* (``run(argv, env, check=False)``); its report."""
    run([sys.executable, '-c', _CHILD, str(report), *map(str, paths)], dict(os.environ), check=False)
    return json.loads(report.read_text())


def _is_locked(path: Path) -> bool:
    """Whether some process holds *path*'s lock."""
    probe = os.open(path, os.O_RDONLY)
    try:
        fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except BlockingIOError:
        return True
    finally:
        os.close(probe)


def _isolate_sockets(monkeypatch, tmp_path) -> tuple[Path, str]:
    """Give the session a private control-socket parent and a test-only prefix (review S2)."""
    parent = tmp_path / 'sockets'
    parent.mkdir(mode=0o700)
    prefix = f'mv-test-{uuid4().hex[:8]}-'
    monkeypatch.setattr(watcher, 'SERVING_SOCKET_PARENT', str(parent))
    monkeypatch.setattr(watcher, 'SERVING_SOCKET_PREFIX', prefix)
    return parent, prefix


def _session(monkeypatch, tmp_path, *, synchronized: bool, before=None) -> dict:
    """Run ``run_live`` up to its HTTP server's start; what its children held, and what it was given."""
    monkeypatch.setenv('BF_MANAGED_BUILD', '1')
    # Synchronized serving is part of managed MIHR (CP8 C5c); without it the session is unsynchronized.
    if synchronized:
        monkeypatch.setenv(ENV_LIVEHTML_MIHR, '1')
    else:
        monkeypatch.delenv(ENV_LIVEHTML_MIHR, raising=False)
    parent, prefix = _isolate_sockets(monkeypatch, tmp_path)
    if before is not None:
        before(parent, prefix)
    seen = {}

    def locks(root, endpoint):
        return [root / SESSION_LOCK, *([Path(endpoint).parent / SCRATCH_OWNER] if endpoint else [])]

    class Renders:
        def __init__(self, *, root, endpoint, run_child, descriptors, **_):
            seen.update(root=root, endpoint=endpoint, descriptors=descriptors,
                        folders_at_start=sorted(path.name for path in parent.iterdir()))
            seen['run_child'] = _probe(run_child, tmp_path / 'run_child.json', locks(root, endpoint))
            seen['control'] = _probe(real_launcher.run, tmp_path / 'control.json', locks(root, endpoint))
            self.invalidate_warm = self.prime = lambda *args, **kwargs: None
            self.build = self.publish_search = lambda *args, **kwargs: None
            self.compiled_includes, self.asset_checksums = {}, {}
            self.needs_prime, self.baseline_due = set(), {}
            self.startup_search = True

    def spawn(argv, env, *, pass_fds=()):
        paths = locks(seen['root'], seen['endpoint'])
        seen['server'] = _probe(partial_run(pass_fds), tmp_path / 'server.json', paths)
        seen['held_by_session'] = {path.name: _is_locked(path) for path in paths}
        raise Stopped()

    def partial_run(pass_fds):
        def run(argv, env, *, check):
            return subprocess.run(argv, env=env, pass_fds=pass_fds, check=check).returncode
        return run

    monkeypatch.setattr(watcher, 'LanguageRenders', Renders)
    monkeypatch.setattr(watcher, 'package_roots', lambda: ())
    monkeypatch.setattr(watcher, 'Routing', lambda *args, **kwargs: None)
    monkeypatch.setattr(watcher, 'EventStream', lambda *args, **kwargs: contextlib.nullcontext())
    monkeypatch.setattr(warm_start, 'inputs', lambda *args, **kwargs: None)
    monkeypatch.setattr(warm_start, 'matches', lambda *args, **kwargs: False)
    monkeypatch.setattr(watcher, 'prepare_actual', lambda *args, **kwargs: {})
    monkeypatch.setattr(watcher, 'is_english_preparation', lambda report, codes: True)
    monkeypatch.setattr(watcher, 'startup_geometry', lambda repo, root, codes: ({}, {'en': set()}, ()))
    monkeypatch.setattr(watcher, 'publish_geometry', lambda root, *geometry: None)
    monkeypatch.setattr(watcher, 'verified_search_seed', lambda config, code: True)
    monkeypatch.setattr(watcher, 'render_settled', lambda config, code: True)
    monkeypatch.setattr(watcher, 'Coordinator', lambda *args, **kwargs: SimpleNamespace(close=lambda: None))
    record = SimpleNamespace(is_translated=False)
    config = SimpleNamespace(
        builder=HTML_BUILDER_NAME, translation=SimpleNamespace(no_touch_rst=True),
        server=SimpleNamespace(extra_serve_opts=[]), environment_git=False, environment_git_authoritative=False,
        language_codes=['en'], build_root=tmp_path / 'build', for_language=lambda code: record,
        publish_client_documents=lambda: None)
    launcher = SimpleNamespace(PROJECT_ROOT=tmp_path, single_language=lambda args, config: 'en',
                               run=real_launcher.run, spawn=spawn, announce=lambda config, write: None,
                               commands=SimpleNamespace(serve_argv=lambda config, **kwargs: ['serve']))
    args = SimpleNamespace(command=watcher.LauncherCommand.LIVEHTML, quiet=True)
    with pytest.raises(Stopped):
        watcher.run_live(args, config, launcher)
    seen['folders_after'] = sorted(path.name for path in parent.iterdir())
    return seen


def test_synchronized_children_hold_the_session_lock_and_the_control_folder_owner_lock(monkeypatch, tmp_path):
    seen = _session(monkeypatch, tmp_path, synchronized=True)
    lock, owner = SESSION_LOCK, SCRATCH_OWNER
    # Both locks reach the renderers (and from there every warm worker), run_child's children and the server,
    # which exits when it loses the watcher (--serving-owner).
    assert len(seen['descriptors']) == 2
    assert seen['run_child'] == {lock: HOLDS, owner: HOLDS}
    assert seen['server'] == {lock: HOLDS, owner: HOLDS}
    # Negative control: the same child started without the session's descriptors holds nothing.
    assert seen['control'] == {lock: NOTHING, owner: NOTHING}
    assert seen['held_by_session'] == {lock: True, owner: True}
    # A normal end of the session removes its folder.
    assert seen['folders_after'] == []


def test_every_mode_hands_the_session_lock_to_every_child(monkeypatch, tmp_path):
    """Without synchronized Find there is no control socket, but children still hold the session lock (L3b B2).

    The exception is the HTTP server: unsynchronized, it does not hold the lock. It exits once its watcher
    dies (``--serving-owner``, RC-1; tests/livehtml/test_shutdown_signals.py)."""
    seen = _session(monkeypatch, tmp_path, synchronized=False)
    lock = SESSION_LOCK
    assert seen['endpoint'] is None and len(seen['descriptors']) == 1
    assert seen['run_child'] == {lock: HOLDS}
    assert seen['server'] == {lock: NOTHING}
    assert seen['control'] == {lock: NOTHING}
    assert seen['folders_at_start'] == [] and seen['folders_after'] == []


def test_the_start_sweeps_abandoned_control_folders_only(monkeypatch, tmp_path):
    """An abandoned owned folder goes; a held one and one without an owner file stay (review S1)."""
    kept = {}

    def plant(parent, prefix):
        abandoned = parent / (prefix + 'abandoned')
        abandoned.mkdir(mode=0o700)
        (abandoned / SCRATCH_OWNER).write_bytes(b'')
        (abandoned / 'socket').write_bytes(b'')
        ownerless = parent / (prefix + 'ownerless')
        ownerless.mkdir(mode=0o700)
        kept['held'] = OwnedScratch(parent, prefix)
        kept['ownerless'] = ownerless.name

    try:
        seen = _session(monkeypatch, tmp_path, synchronized=False, before=plant)
        assert seen['folders_at_start'] == sorted([kept['held'].path.name, kept['ownerless']])
    finally:
        kept['held'].cleanup()


def test_prime_hands_the_session_descriptors_to_every_warm_renderer(monkeypatch):
    """``LanguageRenders.prime`` gives its descriptors to the prewarmed and the English renderers (review B1)."""
    created = []

    class Compiler:
        def __init__(self, config):
            pass

        def prime(self):
            return True

    def prewarmed(config, code, env, *, pass_fds=()):
        created.append(('prewarmed', code, pass_fds))
        return object()

    def english(config, launcher, code, *, pass_fds=()):
        created.append(('english', code, pass_fds))
        return object()

    monkeypatch.setattr(incremental_compiler, 'IncrementalCompiler', Compiler)
    monkeypatch.setattr(smart_mo_compile.ShardRunConfig, 'from_build_config', classmethod(lambda cls, config, code: None))
    monkeypatch.setattr(prewarmed_sphinx, 'PrewarmedRenderer', prewarmed)
    monkeypatch.setattr(english_edits, 'start', english)
    records = {'en': SimpleNamespace(is_translated=False), 'vi': SimpleNamespace(is_translated=True)}
    config = SimpleNamespace(for_language=records.__getitem__)
    launcher = SimpleNamespace(commands=SimpleNamespace(child_environment=lambda config, code: {}))
    descriptors = (7, 9)
    renders = watcher.LanguageRenders(config=config, launcher=launcher, codes=['en', 'vi'], root=Path('/'),
                                      endpoint=None, run_child=None, descriptors=descriptors,
                                      mihr=True, english=True, quiet=True, read_includes=None)
    renders.prime('en')
    renders.prime('vi')
    assert created == [('english', 'en', descriptors), ('english', 'vi', descriptors),
                       ('prewarmed', 'vi', descriptors)]


def test_english_edits_start_hands_its_descriptors_to_the_english_renderer(monkeypatch):
    """``english_edits.start`` passes *pass_fds* through to ``EnglishRenderer`` (verification V1)."""
    given = []

    def renderer(config, environment, code, *, pass_fds=()):
        given.append((code, pass_fds))
        return object()

    monkeypatch.setattr(prewarmed_sphinx, 'EnglishRenderer', renderer)
    launcher = SimpleNamespace(commands=SimpleNamespace(child_environment=lambda config, code: {}))
    assert english_edits.start(None, launcher, 'vi', pass_fds=(7, 9)) is not None
    assert given == [('vi', (7, 9))]


def test_the_child_check_can_fail(tmp_path):
    """The child's check itself: a descriptor of the lock file that does not hold the lock is not enough."""
    owner = tmp_path / SCRATCH_OWNER
    owner.write_bytes(b'')
    fd = os.open(owner, os.O_RDONLY)
    try:
        report = tmp_path / 'r.json'
        subprocess.run([sys.executable, '-c', _CHILD, str(report), str(owner)], pass_fds=(fd,), check=True)
        assert json.loads(report.read_text()) == {SCRATCH_OWNER: NOTHING | dict(inherited=True)}
    finally:
        os.close(fd)
