"""A receipt pin recorded at an older extension env_version (CP8 C4p-4; review-cp8-c4p3 S2).

C4p-3 raised ``repeatable_builder``'s env_version from 5 to 6: environments of
version 5 can hold the retired reading-hint marker inlines, which the native
writer would render as bare ``<span>``. Under authoritative environment Git a
version-5 environment can survive as a receipt pin. These tests record a real
version-5 pin (the extension's version is lowered in the workspace's
``conf.py`` while it is recorded) and then, with the current version:

* the prewarmed translated renderer (``prewarmed_sphinx._work``) and the
  English renderer (``prewarmed_sphinx._start_english``) refuse to start from
  the pin: Sphinx raises ``BuildEnvironmentError`` in ``BuildEnvironment.setup``
  before any page is rendered, so the watcher's generic renderer fallback
  renders natively;
* the native recovery materializes the pin, Sphinx discards it as "not
  current", and the render stops before reading anything; the recovery then
  runs the fresh native build (``-E -a``, every page, no durable proof), as
  when ``prepare_native`` selects one, and records why the seed was not used.
  Every page equals an independent clean build byte for byte, also when the
  render was targeted at one page; a generation still pending is
  acknowledged natively on the first pass (before C4p-4b its durable render
  failed twice and LiveHTML could not start; review-c4p4 S1 and S3);
* a valid current-version pin keeps its durable MIHR recovery, and its pages
  also equal the clean build (review-c4p4 S2);
* the pin's commit stays in environment Git: an older version is never a
  reason to delete history (owner 21:32 item 2).
"""

import os
import pickle
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import pytest

from common import build_commands  # type: ignore[import-not-found]
from common.constants import ENV_LIVEHTML_MIHR, ENV_MIHR_MARKERS  # type: ignore[import-not-found]
from translations import environment_authority as authority  # type: ignore[import-not-found]
from translations.compiler_keys import PIN_COMPLETE  # type: ignore[import-not-found]
from translations.mihr_reconciliation import MIHR_DURABLE_RENDER  # type: ignore[import-not-found]
from translations.pending_invalidations import ticket  # type: ignore[import-not-found]
from translations.render_acknowledgement import run_sphinx  # type: ignore[import-not-found]

from test_mihr_multidoc_native import DISTINCT, RepeatWorkspace, git_workspace

OLDER_VERSION = 5
CURRENT_VERSION = 6
EXTENSION = 'repeatable_builder'
# Read by the workspace's conf.py: the env_version the REPEAT extension reports in this process.
VERSION_VARIABLE = 'MIHR_TEST_REPEAT_ENV_VERSION'
_LOWER_VERSION = f'''
import os
if os.environ.get({VERSION_VARIABLE!r}):
    import {EXTENSION} as _extension
    _current_setup = _extension.setup
    def _older_setup(app):
        return {{**_current_setup(app), 'env_version': int(os.environ[{VERSION_VARIABLE!r}])}}
    _extension.setup = _older_setup
'''
# The native recovery guard, installed as manual/conf.py installs it.
_GUARD = '''
def setup(app):
    from translations.environment_authority import guard_sphinx
    app.connect('config-inited', guard_sphinx)
'''
NOT_CURRENT = 'build environment version not current'
# What run_sphinx prints when Sphinx did not use the recovery seed, and the reasons the guard records.
FRESH_RENDER = 'rendering a fresh native build'
VERSION_DISCARD = f'Sphinx discarded it: BuildEnvironmentError: {NOT_CURRENT}'
GUARD_REFUSAL = 'the native recovery guard refused it: the environment file is not the materialized seed'
DURABLE_ACK = 'MIHR durable document state acknowledged'
STALE = '<!-- written before the recovery -->'
PAGES = ('x', 'y', 'z', 'w')
SERVER_MARKUP = ('data-reading-hint=', 'manual_reading_hint', 'i18n-en-hint', 'i18n-native-hint')

# Each renderer's own start, as the watcher's worker process runs it. The
# outcome is printed: "started", or the exception that refused the start.
_PREWARMED = '''
import socket
from translations import prewarmed_sphinx
caller, worker = socket.socketpair()
caller.close()  # no requests: a started worker ends at once instead of waiting for one
try:
    prewarmed_sphinx._work('vi', worker)
except Exception as exc:
    print(f'refused {type(exc).__module__}.{type(exc).__name__}: {exc}')
else:
    print('started')
'''
_ENGLISH = '''
import os
from common.build_config import MultiLanguageBuildConfig
from common.constants import ENV_BUILD_CONFIG
from resources.prepared_tree import managed_root
from sphinx.util.docutils import docutils_namespace, patch_docutils
from translations import environment_authority as authority
from translations import prewarmed_sphinx
from translations.smart_mo_compile import ShardRunConfig
config = MultiLanguageBuildConfig.from_json(os.environ[ENV_BUILD_CONFIG])
root = managed_root(config.project_root, config.build_root)
record = config.for_language('vi')
cfg = ShardRunConfig.from_build_config(config, 'vi')
seed = authority.read_pin(cfg)
inputs = prewarmed_sphinx._EnglishInputs.of(config, root, record, 'vi')
try:
    with patch_docutils(config.source_dir), docutils_namespace():
        prewarmed_sphinx._start_english(config, root, record, inputs, 'vi', cfg, seed)
except Exception as exc:
    print(f'refused {type(exc).__module__}.{type(exc).__name__}: {exc}')
else:
    print('started')
'''
REFUSED = f'refused sphinx.errors.BuildEnvironmentError: {NOT_CURRENT}'


def _receipt_pin(version):
    """A workspace with a complete MIHR receipt pin recorded at env_version *version* (None: the current one).

    The workspace's ``conf.py`` installs the recovery guard (as manual/conf.py does) and can lower the
    extension's env_version (``VERSION_VARIABLE``), which is set only while the pin is recorded.
    """
    state = RepeatWorkspace()
    lowered = {VERSION_VARIABLE: str(version)} if version is not None else {}
    with patch.dict(os.environ, {ENV_LIVEHTML_MIHR: '1', ENV_MIHR_MARKERS: '1'}):
        try:
            state.setUp()
            conf = state.src / 'conf.py'
            conf.write_text(conf.read_text(encoding='utf-8') + _LOWER_VERSION + _GUARD, encoding='utf-8')
            with patch.dict(os.environ, lowered):
                # Native Sphinx reads every page again into an environment of that version.
                state.render(durable=False)
                # A durable native render records the document state MIHR starts from.
                seeded = state.change({DISTINCT[2]: "Nền được ghi cho ghim."})
                state.render()
                assert seeded.persist()
                store, native = git_workspace(state)
                assert authority.record_completed(state.cfg, store, store._head()) is not None
                compiled = state.change({DISTINCT[0]: 'Một bản dịch được ghi vào ghim.'})
                state.render('git-direct')
                assert compiled.persist()
            pin = authority.read_pin(state.cfg)
            assert pin['kind'] == PIN_COMPLETE and not native.exists() and not ticket(state.cfg).documents
            recorded = store.recover(pin['revision']).version[EXTENSION]
            assert recorded == (CURRENT_VERSION if version is None else version)
            yield state, store, native, pin
        finally:
            state.doCleanups()


@pytest.fixture
def older_pin():
    """A complete MIHR receipt pin whose environment was recorded at env_version 5."""
    yield from _receipt_pin(OLDER_VERSION)


@pytest.fixture
def current_pin():
    """A complete MIHR receipt pin recorded at the current env_version."""
    yield from _receipt_pin(None)


def _pages(output):
    return {doc: (output / f'{doc}.html').read_bytes() for doc in PAGES}


def _clean_build(state, tmp_path):
    """The pages of an independent native ``-E -a`` build of the same sources and catalogue."""
    out, trees = tmp_path / 'clean-html', tmp_path / 'clean-doctrees'
    replaced = {str(state.record.output_dir): str(out), str(state.record.doctree_dir): str(trees)}
    argv = build_commands.sphinx_build_argv(state.config, 'vi', jobs='1')
    argv[:1] = [sys.executable, '-m', 'sphinx']
    argv = [replaced.get(arg, arg) for arg in argv] + ['-E', '-a']
    process = subprocess.run(argv, env=build_commands.child_environment(state.config, 'vi'),
                             capture_output=True, text=True)
    assert process.returncode == 0, process.stdout + process.stderr
    return _pages(out)


def _start(state, code):
    env = build_commands.child_environment(state.config, 'vi')
    process = subprocess.run([sys.executable, '-B', '-c', code], env=env, capture_output=True, text=True,
                             timeout=120)
    return process.stdout + process.stderr


def _retained(store):
    """Every pin ref of the store and the commit it names."""
    lines = store._git('for-each-ref', '--format=%(refname) %(objectname)').stdout.decode().splitlines()
    return dict(line.split() for line in lines if line)


@pytest.mark.parametrize('renderer', [_PREWARMED, _ENGLISH], ids=['prewarmed', 'english'])
def test_a_renderer_refuses_a_receipt_pin_of_an_older_env_version(older_pin, renderer):
    state, store, native, pin = older_pin
    output = _start(state, renderer)
    assert REFUSED in output, output
    # Refusing changes nothing: the pin, its commit and the native state stay as they were.
    assert authority.read_pin(state.cfg) == pin and not native.exists()
    store.verify_authoritative(pin)


def test_native_recovery_from_an_older_pin_reads_every_page_and_keeps_its_history(older_pin, capsys):
    state, store, native, pin = older_pin
    retained = _retained(store)
    newer = 'Bản dịch mới sau khi nâng phiên bản môi trường.'
    compiled = state.change({DISTINCT[1]: newer})
    # The native render (non-durable, as at startup, ``run_sphinx``'s recovery): the pin is materialized,
    # Sphinx discards it as not current and the fresh native build reads every page again.
    state.render(durable=False)
    log = capsys.readouterr().out + state.log
    assert 'complete pin materialized' in log
    assert VERSION_DISCARD in log and FRESH_RENDER in log and '4 added' in log
    assert compiled.persist() and ticket(state.cfg).documents == ()
    assert native.is_file() and not authority.guarded(native.parent)
    assert pickle.loads(native.read_bytes()).version[EXTENSION] == CURRENT_VERSION
    pages = {doc: (state.record.output_dir / f'{doc}.html').read_text(encoding='utf-8') for doc in 'xyzw'}
    assert newer in pages['z']
    assert not [markup for html in pages.values() for markup in SERVER_MARKUP if markup in html]
    # History is kept: every earlier pin ref still names its commit, and the older pin still loads.
    after = _retained(store)
    assert {name: after.get(name) for name in retained} == retained
    store.verify_authoritative(pin)
    assert store.recover(pin['revision']).version[EXTENSION] == OLDER_VERSION


def test_a_pending_generation_over_an_older_pin_is_acknowledged_natively(older_pin, capsys):
    """A generation pending over an older-version pin (C4p-4 finding; LiveHTML startup used to exit).

    The durable native render materializes the pin and Sphinx discards it, so
    the render stops (``render_acknowledgement.stop_if_seed_discarded``) and the
    recovery runs the fresh native build, which cannot prove MIHR document
    state: the generation is acknowledged natively on the first pass, without
    the watcher's retry.
    """
    state, store, native, pin = older_pin
    newer = 'Bản dịch đang chờ khi nâng phiên bản môi trường.'
    compiled = state.change({DISTINCT[1]: newer})
    state.render()  # durable, as the watcher asks; no ReconciliationError, so no retry
    log = capsys.readouterr().out + state.log
    # The reason guard_sphinx captures from Sphinx's own load failure (Sphinx calls _create_fresh_env inside
    # its except block): a Sphinx upgrade that changes this must fail here, not lose the reason silently.
    assert f'MIHR Git environment of vi not used ({VERSION_DISCARD}); {FRESH_RENDER}' in log, log
    assert DURABLE_ACK not in log
    assert compiled.persist() and ticket(state.cfg).documents == ()
    assert native.is_file() and not authority.guarded(native.parent) and authority.read_pin(state.cfg) is None
    assert pickle.loads(native.read_bytes()).version[EXTENSION] == CURRENT_VERSION
    assert newer in (state.record.output_dir / 'z.html').read_text(encoding='utf-8')
    store.verify_authoritative(pin)


def test_a_targeted_recovery_over_a_discarded_seed_writes_every_page(older_pin, capsys, tmp_path):
    """A page edit (filenames) whose recovery seed Sphinx discards renders the fresh build (review-c4p4 S1).

    The fresh environment reads every page, so every page is written, not
    only the targeted one and its dependents: the untargeted pages lose the
    output written before the recovery and equal a clean build byte for byte.
    """
    state, store, native, pin = older_pin
    for doc in PAGES:
        page = state.record.output_dir / f'{doc}.html'
        page.write_bytes(page.read_bytes() + STALE.encode())
    newer = 'Bản dịch đang chờ, chỉ trang z.'
    compiled = state.change({DISTINCT[1]: newer})
    assert state.render(documents=['z']) == 0, state.log
    log = capsys.readouterr().out + state.log
    assert VERSION_DISCARD in log and FRESH_RENDER in log and '4 added' in log
    assert compiled.persist() and ticket(state.cfg).documents == ()
    assert not authority.guarded(native.parent) and authority.read_pin(state.cfg) is None
    pages = _pages(state.record.output_dir)
    assert newer in pages['z'].decode('utf-8')
    assert pages == _clean_build(state, tmp_path)


def test_a_valid_current_pin_stays_durable_through_recovery(current_pin, capsys, tmp_path):
    """Negative control of the discarded seed (review-c4p4 S2): Sphinx keeps a valid seed.

    The recovery seeded with the current pin stays a durable MIHR render: no
    fresh native build, the generation is acknowledged with its proof, and
    every page equals a clean build byte for byte.
    """
    state, store, native, pin = current_pin
    newer = 'Bản dịch chờ trên ghim hiện tại.'
    compiled = state.change({DISTINCT[1]: newer})
    assert state.render(documents=['z']) == 0, state.log
    log = capsys.readouterr().out + state.log
    assert 'complete pin materialized' in log
    assert FRESH_RENDER not in log and 'failed:' not in log
    assert DURABLE_ACK in log, log
    assert compiled.persist() and ticket(state.cfg).documents == ()
    assert not authority.guarded(native.parent) and authority.read_pin(state.cfg) is None
    pages = _pages(state.record.output_dir)
    assert newer in pages['z'].decode('utf-8')
    assert pages == _clean_build(state, tmp_path)


def test_a_seed_the_guard_refuses_is_named_and_renders_the_fresh_build(current_pin, capsys, tmp_path):
    """A valid seed rewritten after materialization is refused by the guard, which says so (review-c4p4 S3).

    The pickle keeps its content but not the file version recovery verified,
    as after a concurrent writer: the guard refuses it, the reason names the
    guard (not Sphinx), and the fresh native build renders every page.
    """
    state, store, native, pin = current_pin
    for doc in PAGES:
        page = state.record.output_dir / f'{doc}.html'
        page.write_bytes(page.read_bytes() + STALE.encode())
    compiled = state.change({DISTINCT[1]: 'Bản dịch chờ khi môi trường bị thay.'})

    def rewrite_seed(environment):
        if authority.NATIVE_SEED in environment:
            native.write_bytes(native.read_bytes())
            os.utime(native, ns=(1, 1))

    assert state.render(documents=['z'], before_child=rewrite_seed) == 0, state.log
    log = capsys.readouterr().out + state.log
    assert f'not used ({GUARD_REFUSAL})' in log and 'MIHR native recovery guard refused' in log
    assert 'Sphinx discarded it' not in log and DURABLE_ACK not in log
    assert compiled.persist() and ticket(state.cfg).documents == ()
    assert not authority.guarded(native.parent)
    assert _pages(state.record.output_dir) == _clean_build(state, tmp_path)


def test_a_recovery_renders_at_most_twice(older_pin, monkeypatch):
    """The re-render after a discarded seed is one bounded retry (auditor R35-1).

    Here the fresh build is made to keep the seed and every child stops as if
    Sphinx discarded it: run_sphinx renders twice (the seeded render and the
    fresh build) and then raises, never a third time.
    """
    from translations import render_acknowledgement  # type: ignore[import-not-found]

    state, store, native, pin = older_pin
    state.change({DISTINCT[1]: 'Bản dịch chờ, lần thử có giới hạn.'})
    fresh_build = render_acknowledgement._fresh_native_build

    def keep_seed(argv, env, filenames):
        fresh_argv, fresh_env = fresh_build(argv, env, filenames)
        return fresh_argv, {**fresh_env, authority.NATIVE_SEED: env[authority.NATIVE_SEED]}

    monkeypatch.setattr(render_acknowledgement, '_fresh_native_build', keep_seed)
    renders = []

    def stopped(command, environment, *, check=False):
        renders.append(command)
        assert len(renders) <= 2, 'a third render'
        directory = Path(environment[render_acknowledgement.RENDER_PROOF_ENV])
        (directory / render_acknowledgement.SEED_DISCARDED_FILENAME).write_text('probe', encoding='utf-8')
        return render_acknowledgement.SEED_DISCARDED_STATUS

    argv = build_commands.sphinx_build_argv(state.config, 'vi', jobs='1')
    env = {**build_commands.child_environment(state.config, 'vi'), MIHR_DURABLE_RENDER: '1'}
    with pytest.raises(RuntimeError, match='stopped as if it had a seed'):
        run_sphinx(state.config, 'vi', argv, env, stopped, require_complete=True)
    assert len(renders) == 2 and '-E' in renders[1] and '-E' not in renders[0]
