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
  current" and reads every page again; the result equals a clean build;
  a generation still pending then is acknowledged natively on the first
  pass (before C4p-4b its durable render failed twice and LiveHTML could
  not start);
* the pin's commit stays in environment Git: an older version is never a
  reason to delete history (owner 21:32 item 2).
"""

import os
import pickle
import subprocess
import sys
from unittest.mock import patch

import pytest

from common import build_commands  # type: ignore[import-not-found]
from common.constants import ENV_LIVEHTML_MIHR, ENV_MIHR_MARKERS  # type: ignore[import-not-found]
from translations import environment_authority as authority  # type: ignore[import-not-found]
from translations.compiler_keys import PIN_COMPLETE  # type: ignore[import-not-found]
from translations.pending_invalidations import ticket  # type: ignore[import-not-found]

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
NOT_CURRENT = 'build environment version not current'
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


@pytest.fixture
def older_pin():
    """A complete MIHR receipt pin whose environment was recorded at env_version 5."""
    state = RepeatWorkspace()
    with patch.dict(os.environ, {ENV_LIVEHTML_MIHR: '1', ENV_MIHR_MARKERS: '1'}):
        try:
            state.setUp()
            conf = state.src / 'conf.py'
            conf.write_text(conf.read_text(encoding='utf-8') + _LOWER_VERSION, encoding='utf-8')
            with patch.dict(os.environ, {VERSION_VARIABLE: str(OLDER_VERSION)}):
                # The version-5 project: native Sphinx reads every page again into a version-5 environment.
                state.render(durable=False)
                # A durable native render records the version-5 document state MIHR starts from.
                seeded = state.change({DISTINCT[2]: "Nền được ghi ở phiên bản cũ."})
                state.render()
                assert seeded.persist()
                store, native = git_workspace(state)
                assert authority.record_completed(state.cfg, store, store._head()) is not None
                compiled = state.change({DISTINCT[0]: 'Một bản dịch được ghi ở phiên bản cũ.'})
                state.render('git-direct')
                assert compiled.persist()
            pin = authority.read_pin(state.cfg)
            assert pin['kind'] == PIN_COMPLETE and not native.exists() and not ticket(state.cfg).documents
            assert store.recover(pin['revision']).version[EXTENSION] == OLDER_VERSION
            yield state, store, native, pin
        finally:
            state.doCleanups()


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
    # Sphinx discards it as not current and reads every page again.
    state.render(durable=False)
    log = capsys.readouterr().out + state.log
    assert 'complete pin materialized' in log
    assert NOT_CURRENT in log and '4 added' in log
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
    the fresh environment cannot prove MIHR document state. The render says so
    (``render_acknowledgement.mark_seed_discarded``) and the generation is
    acknowledged natively on the first pass, without the watcher's retry.
    """
    state, store, native, pin = older_pin
    newer = 'Bản dịch đang chờ khi nâng phiên bản môi trường.'
    compiled = state.change({DISTINCT[1]: newer})
    state.render()  # durable, as the watcher asks; no ReconciliationError, so no retry
    log = capsys.readouterr().out + state.log
    assert NOT_CURRENT in log and 'discarded by Sphinx; acknowledged natively' in log
    assert compiled.persist() and ticket(state.cfg).documents == ()
    assert native.is_file() and not authority.guarded(native.parent) and authority.read_pin(state.cfg) is None
    assert pickle.loads(native.read_bytes()).version[EXTENSION] == CURRENT_VERSION
    assert newer in (state.record.output_dir / 'z.html').read_text(encoding='utf-8')
    store.verify_authoritative(pin)
