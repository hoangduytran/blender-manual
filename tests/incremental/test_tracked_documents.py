"""Exact source deltas applied to a reused Sphinx inventory (tracked_documents.py)."""

import contextlib
import io
import os
from pathlib import Path
from unittest.mock import patch

import pytest
from sphinx.application import Sphinx
from sphinx.util.docutils import docutils_namespace, patch_docutils

from common.build_commands import ENV_SOURCE_EVENTS, ENV_TRACKED_DOCUMENTS
from incremental_build import tracked_documents
from incremental_build.warm_start import DEPENDENCIES


CONF = "html_theme = 'basic'\ngettext_auto_build = False\nroot_doc = 'index'\n"


class Project:
    def __init__(self, root):
        self.src = root / 'manual'
        self.out = root / 'build/en'
        self.trees = root / 'build/.doctrees/en'
        self.src.mkdir()
        (self.src / 'conf.py').write_text(CONF, encoding='utf-8')
        (self.src / 'index.rst').write_text('Index\n=====\n\n.. toctree::\n   :glob:\n\n   *\n', encoding='utf-8')
        for name in ('alpha', 'beta'):
            self.write(name, f'{name.title()} original text.')
        self.build()
        (self.out / DEPENDENCIES).write_text('[]', encoding='utf-8')

    def write(self, name, text):
        title = name.title()
        (self.src / f'{name}.rst').write_text(f'{title}\n{"=" * len(title)}\n\n{text}\n', encoding='utf-8')

    @contextlib.contextmanager
    def app(self):
        with patch_docutils(self.src), docutils_namespace():
            yield Sphinx(self.src, self.src, self.out, self.trees, 'html',
                         status=io.StringIO(), warning=io.StringIO(), parallel=1)

    def build(self):
        with self.app() as app:
            app.build()

    def tracked(self, sources):
        env = {ENV_TRACKED_DOCUMENTS: '1', ENV_SOURCE_EVENTS: sources}
        log = io.StringIO()
        stack = contextlib.ExitStack()
        stack.enter_context(patch.dict(os.environ, env))
        app = stack.enter_context(self.app())
        with contextlib.redirect_stdout(log):
            installed = tracked_documents.install(app)
        return stack, app, installed, log.getvalue()


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path.resolve())


def test_disabled_without_the_tracked_flag(project):
    with patch.dict(os.environ, {ENV_TRACKED_DOCUMENTS: '0'}), project.app() as app:
        assert tracked_documents.install(app) is False
        assert not hasattr(app, '_tracked_documents_installed')


def test_modify_rereads_only_the_changed_document(project):
    project.write('alpha', 'Alpha modified text.')
    beta = (project.out / 'beta.html').stat().st_mtime_ns
    stack, app, installed, log = project.tracked('["alpha.rst"]')
    with stack:
        assert installed, log
        assert 'reused Sphinx inventory for 1 document' in log
        assert set(app.builder.get_outdated_docs()) == {'alpha'}
        with patch.object(type(app.env), 'find_files', side_effect=AssertionError('native discovery')) as find:
            app.build()
        assert not find.called
    assert 'Alpha modified text.' in (project.out / 'alpha.html').read_text(encoding='utf-8')
    assert (project.out / 'beta.html').stat().st_mtime_ns == beta


def test_add_and_delete_apply_one_exact_delta(project):
    project.write('gamma', 'Gamma new text.')
    (project.src / 'beta.rst').unlink()
    stack, app, installed, log = project.tracked('["gamma.rst", "beta.rst"]')
    with stack:
        assert installed, log
        added, changed, removed = tracked_documents._source_delta(app, ['gamma.rst', 'beta.rst'])
        assert added == {'gamma': Path('gamma.rst')} and changed == set() and removed == {'beta'}
        app.build()
        assert 'gamma' in app.env.all_docs and 'beta' not in app.env.all_docs
        assert app.env.project.docnames == {'index', 'alpha', 'gamma'}
        assert app.env.project.path2doc('gamma.rst') == 'gamma'
        assert app.env.project._docname_to_path.get('beta') is None
    assert 'Gamma new text.' in (project.out / 'gamma.html').read_text(encoding='utf-8')
    assert 'gamma.html' in (project.out / 'index.html').read_text(encoding='utf-8')
    # The next native load sees the same inventory the delta produced.
    with project.app() as app:
        assert app.env.found_docs == {'index', 'alpha', 'gamma'}


def test_apply_delta_copies_project_maps(project):
    with project.app() as app:
        project_state = app.env.project
        original = project_state._path_to_docname
        tracked_documents._apply_delta(project_state, {'new': Path('new.rst')}, {'beta'})
        assert project_state._path_to_docname is not original
        assert Path('beta.rst') in original and Path('beta.rst') not in project_state._path_to_docname
        assert project_state._docname_to_path['new'] == Path('new.rst')
        assert project_state.docnames == {'index', 'alpha', 'new'}


@pytest.mark.parametrize('sources, reason', [
    ('{"alpha.rst": 1}', 'source notifications are ambiguous'),
    ('[1]', 'invalid source notification'),
    ('["../alpha.rst"]', 'requires native discovery'),
    ('["/abs/alpha.rst"]', 'requires native discovery'),
    ('["./alpha.rst"]', 'requires native discovery'),
    ('["e\\u0301.rst"]', 'requires native discovery'),
    ('["ALPHA.rst"]', None),
    ('not json', None),
])
def test_unknown_or_ambiguous_paths_force_native_discovery(project, sources, reason):
    if sources == '["ALPHA.rst"]':
        # A case-only variant of a known document is a possible collision.
        (project.src / 'alpha.rst').rename(project.src / 'tmp.rst')
        (project.src / 'tmp.rst').rename(project.src / 'ALPHA.rst')
        reason = 'possible document name collision'
    stack, app, installed, log = project.tracked(sources)
    with stack:
        assert installed is False
        assert 'STAGE6 using native Sphinx discovery' in log
        if reason:
            assert reason in log
        assert app.builder.read.__func__ is type(app.builder).read
        assert not hasattr(app, '_tracked_documents_installed')


def test_linked_source_forces_native_discovery(project):
    target = project.src.parent / 'outside.rst'
    target.write_text('Linked\n======\n\nOutside text.\n', encoding='utf-8')
    (project.src / 'alpha.rst').unlink()
    (project.src / 'alpha.rst').symlink_to(target)
    stack, _app, installed, log = project.tracked('["alpha.rst"]')
    with stack:
        assert installed is False
        assert 'source is unreadable or linked' in log


def test_missing_dependency_record_or_empty_batch_forces_native_discovery(project):
    stack, _app, installed, log = project.tracked('[]')
    with stack:
        assert installed is False
        assert 'pending documents do not match' in log
    (project.out / DEPENDENCIES).unlink()
    stack, _app, installed, log = project.tracked('["alpha.rst"]')
    with stack:
        assert installed is False
        assert 'STAGE6 using native Sphinx discovery' in log


def test_unowned_include_is_left_to_native_owner_resolution(project):
    (project.src / 'fragment.txt').write_text('Included.\n', encoding='utf-8')
    project.write('alpha', 'Alpha changed with include.')
    stack, app, installed, log = project.tracked('["fragment.txt", "alpha.rst"]')
    with stack:
        assert installed, log
        assert tracked_documents._source_delta(app, ['fragment.txt']) == ({}, set(), set())
