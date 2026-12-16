"""A truncated, garbage or unverified environment.pickle under a guarded root is never trusted."""

import contextlib
import io
import json
import os
import pickle
from unittest.mock import patch

import pytest
from sphinx.application import Sphinx
from sphinx.util.docutils import docutils_namespace, patch_docutils

import test_gettext_identity_native as base
from translations import environment_authority as authority
from translations.mihr_reconciliation import _version


CONF = (
    "html_theme = 'basic'\nroot_doc = 'x'\n"
    "def setup(app):\n"
    "    from translations.environment_authority import guard_sphinx\n"
    "    app.connect('config-inited', guard_sphinx)\n"
)


class Workspace:
    setUp = base.NativeIdentityTests.setUp
    make_catalog = base.NativeIdentityTests.make_catalog
    write = base.NativeIdentityTests.write

    def __init__(self):
        self._cleanups = []

    def addCleanup(self, function, *args):
        self._cleanups.append((function, args))

    def cleanup(self):
        while self._cleanups:
            function, args = self._cleanups.pop()
            function(*args)

    def assertTrue(self, value):
        assert value

    def assertEqual(self, first, second):
        assert first == second

    @property
    def pickle(self):
        return self.cfg.doctree_dir / 'environment.pickle'

    @contextlib.contextmanager
    def app(self):
        record = self.config.for_language('vi')
        with patch_docutils(self.src), docutils_namespace():
            yield Sphinx(self.src, self.src, record.output_dir, record.doctree_dir, 'html',
                         status=io.StringIO(), warning=io.StringIO(), parallel=1)

    def build(self):
        with self.app() as app:
            fresh = app.fresh_env_used
            app.build()
            return fresh, set(app.env.all_docs)


@pytest.fixture
def workspace():
    state = Workspace()
    try:
        state.setUp()
        (state.src / 'conf.py').write_text(CONF, encoding='utf-8')
        (state.src / 'x.rst').write_text('X\n=\n\n.. toctree::\n\n   y\n   z\n', encoding='utf-8')
        fresh, docs = state.build()
        assert fresh and docs == {'x', 'y', 'z'}
        yield state
    finally:
        state.cleanup()


def damage(path, kind):
    if kind == 'truncated':
        data = path.read_bytes()
        path.write_bytes(data[:len(data) // 3])
    elif kind == 'garbage':
        path.write_bytes(os.urandom(4096))
    elif kind == 'empty':
        path.write_bytes(b'')


@pytest.mark.parametrize('kind', ['truncated', 'garbage', 'empty', 'stale-but-loadable'])
def test_guarded_root_rebuilds_a_fresh_native_environment(workspace, kind):
    authority.mark(workspace.cfg.doctree_dir)
    damage(workspace.pickle, kind)
    with patch.dict(os.environ), contextlib.redirect_stdout(io.StringIO()):
        os.environ.pop(authority.NATIVE_SEED, None)
        fresh, docs = workspace.build()
    assert fresh is True
    assert docs == {'x', 'y', 'z'}
    # The recovery wrote a complete environment that Sphinx can load again.
    assert set(pickle.loads(workspace.pickle.read_bytes()).all_docs) == {'x', 'y', 'z'}
    assert authority.guarded(workspace.cfg.doctree_dir)


def test_verified_seed_is_the_only_pickle_the_guard_loads(workspace):
    authority.mark(workspace.cfg.doctree_dir)
    seed = json.dumps(_version(workspace.pickle))
    with patch.dict(os.environ, {authority.NATIVE_SEED: seed}):
        fresh, _ = workspace.build()
    assert fresh is False
    # Replacing the pickle after verification changes its version: refuse it.
    data = workspace.pickle.read_bytes()
    workspace.pickle.unlink()
    workspace.pickle.write_bytes(data)
    with patch.dict(os.environ, {authority.NATIVE_SEED: seed}):
        fresh, docs = workspace.build()
    assert fresh is True and docs == {'x', 'y', 'z'}


def test_prepare_native_without_a_pin_discards_a_damaged_pickle(workspace):
    damage(workspace.pickle, 'garbage')
    log = io.StringIO()
    with contextlib.redirect_stdout(log):
        assert authority.prepare_native(workspace.cfg) is None
    assert 'requires a fresh native build' in log.getvalue()
    assert not workspace.pickle.exists()
    assert authority.guarded(workspace.cfg.doctree_dir)
    assert authority.needs_native_preparation(workspace.cfg)
    fresh, docs = workspace.build()
    assert fresh is True and docs == {'x', 'y', 'z'}
    assert set(pickle.loads(workspace.pickle.read_bytes()).all_docs) == {'x', 'y', 'z'}


def test_unguarded_garbage_pickle_falls_back_natively(workspace):
    assert not authority.guarded(workspace.cfg.doctree_dir)
    damage(workspace.pickle, 'garbage')
    fresh, docs = workspace.build()
    assert fresh is True and docs == {'x', 'y', 'z'}
