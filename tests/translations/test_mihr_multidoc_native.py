"""A complete multi-document generation against an independent native Sphinx build."""

import json
import os
from pathlib import Path
import pickle
import subprocess
import sys
from unittest.mock import patch

import pytest
from sphinx.search import js_index

import test_gettext_identity_native as fixture
from common import build_commands
from common.constants import ENV_LIVEHTML_MIHR, ENV_MIHR_MARKERS
from resources.prepared_tree import MARKER
from translations import environment_authority as authority
from translations.compiler_keys import RECEIPT_PIN
from translations.compiler_receipt import receipt_path
from translations.environment_git import for_language
from translations.incremental_compiler import IncrementalCompiler
from translations.mihr_reconciliation import ReconciliationError
from translations.pending_invalidations import FRAGMENT_BASE, ticket
from translations.render_acknowledgement import MIHR_DURABLE_RENDER, SEED_DISCARDED_STATUS, run_sphinx


_WORKER = '''
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from common.build_config import MultiLanguageBuildConfig
from common.constants import ENV_BUILD_CONFIG
from sphinx.application import Sphinx
from sphinx.util.docutils import docutils_namespace, patch_docutils
from translations.mihr_multi_render import Reconciliation, reconcile_generation
from translations.render_acknowledgement import PARTIAL_RENDER_STATUS, RENDER_PROOF_ENV
from translations import environment_authority as authority
from translations.environment_git import for_language
from translations.smart_mo_compile import ShardRunConfig

cfg = MultiLanguageBuildConfig.from_json(os.environ[ENV_BUILD_CONFIG])
lang = cfg.for_language('vi')
mode = sys.argv[1]
authoritative = mode.startswith('git-')
store = for_language(cfg, 'vi') if authoritative else None
pin = authority.read_pin(ShardRunConfig.from_build_config(cfg, 'vi')) if authoritative else None
if mode in ('git-exit-before-ref', 'git-exit-after-ref'):
    publish = store._publish
    def interrupt(revision, parent):
        if mode == 'git-exit-after-ref':
            publish(revision, parent)
        os._exit(83)
    store._publish = interrupt
elif mode.endswith('repeat-changed'):
    # Native Sphinx would now extract one more REPEAT record from each page.
    import repeatable_builder
    extract = repeatable_builder.extract_repeatable_records
    repeatable_builder.extract_repeatable_records = lambda tree, context: (*extract(tree, context), None)
elif mode == 'git-exit-before-commit':
    # Killed after the guard is marked and before the eligible part is committed.
    store.commit_authoritative = lambda *args, **kwargs: os._exit(83)

class FixtureSphinx(Sphinx):
    def _init_env(self, freshenv):
        if pin is None:
            return super()._init_env(freshenv)
        env = store.recover(pin['revision'])
        env.setup(self)
        self._fresh_env_used = False
        return env

with TemporaryDirectory(prefix='.prewarmed-environment-', dir=lang.doctree_dir) as stage, patch_docutils(cfg.source_dir), docutils_namespace():
    app = FixtureSphinx(cfg.source_dir, cfg.source_dir, lang.output_dir, lang.doctree_dir, 'html',
                        confoverrides={'language': 'vi'}, parallel=1)
    if mode == 'exit-before-switch':
        from translations import mihr_multi_render
        def exit_before_switch(*args, **kwargs):
            os._exit(83)
        mihr_multi_render.serving_call = exit_before_switch
    elif mode.startswith('exit-') and mode != 'exit-after':
        target = mode.removeprefix('exit-')
        original = os.replace
        def stop_at_next_file(source, destination):
            if Path(destination).name == target:
                os._exit(83)
            original(source, destination)
        os.replace = stop_at_next_file
    result = reconcile_generation(app, app._mihr_multi, Path(os.environ[RENDER_PROOF_ENV]), Path(stage),
                                  environment_git=store, authoritative=authoritative, environment_seed=pin)
    if result is Reconciliation.DECLINED:
        sys.exit(84)
    if result is Reconciliation.PARTIAL:
        sys.exit(PARTIAL_RENDER_STATUS)
    if mode in ('exit-after', 'git-exit-before-ack'):
        os._exit(83)
'''


DISTINCT = ('An independent first paragraph.', 'An independent second paragraph.',
            'An independent third paragraph.')
SHARED = 'This repeated standalone message belongs to several pages.'
INCLUDED = 'This message comes from the source fragment.'


class NativeWorkspace(fixture.NativeIdentityTests):
    __test__ = False
    # doc -> (RST appended to the page, {msgid: msgstr}); line numbers are derived.
    EXTRA = {}
    EXTENSIONS = ('i18n_shards', 'native_index_entries')

    def setUp(self):
        super().setUp()
        (self.src / 'x.rst').write_text('Index\n=====\n\n.. toctree::\n\n   y\n   z\n   w\n', encoding='utf-8')
        (self.src / 'shared.rst.frag').write_text(INCLUDED + '\n', encoding='utf-8')
        self.extra_files()
        for doc, msgid, repeat in zip(('y', 'z', 'w'), DISTINCT, (2, 1, 1), strict=True):
            heading = doc.upper() + '\n=\n\n'
            text = heading + msgid + '\n\n' + (SHARED + '\n\n') * repeat + '.. include:: shared.rst.frag\n'
            extra, messages = self.EXTRA.get(doc, ('', {}))
            if extra:
                text += '\n'
                for number, line in enumerate(extra.splitlines(), text.count('\n') + 1):
                    for key, value in messages.items():
                        if key in line:
                            self.catalog.add(key, value, locations=[(f'manual/{doc}.rst', number)])
                text += extra
            (self.src / (doc + '.rst')).write_text(text, encoding='utf-8')
            self.catalog.add(msgid, f'Nội dung riêng của trang {doc}.', locations=[(f'manual/{doc}.rst', 4)])
        self.catalog.add(SHARED, 'Nội dung được lặp lại trong các trang.',
                         locations=[('manual/y.rst', 6), ('manual/y.rst', 8),
                                    ('manual/z.rst', 6), ('manual/w.rst', 6)])
        self.catalog.add(INCLUDED, 'Nội dung được lấy từ đoạn chèn.', locations=[('manual/shared.rst.frag', 1)])
        self.source_before = {path.name: fixture.fingerprint(path) for path in self.src.glob('*.rst')}
        self.write()
        self.config.write_snapshots()
        self.record = self.config.for_language('vi')
        (self.src / 'conf.py').write_text(
            f"import sys\nsys.path.insert(0, {str(fixture.REPO / 'build_files/extensions')!r})\n"
            f"extensions = {list(self.EXTENSIONS)!r}\nhtml_theme = 'basic'\nmaster_doc = 'x'\ngettext_compact = False\n"
            f"locale_dirs = {[str(self.cfg.shard_root)]!r}\n",
            encoding='utf-8',
        )
        self.compile()
        self.render(durable=False)
        (self.config.build_root / MARKER).touch()
        self.compile()
        self.compiler = IncrementalCompiler(self.cfg)
        assert self.compiler.prime()
        seeded = self.change({key: f'Đoạn văn nền ban đầu số {i}.' for i, key in enumerate(DISTINCT)})
        self.render()
        assert seeded.persist()
        self.receipt = receipt_path(self.cfg)
        base = json.loads(self.receipt.read_bytes()).get(FRAGMENT_BASE)
        assert base and set(base['documents']) == {'y', 'z', 'w'}, base

    def extra_files(self):
        """Hook for subclasses: more source files before the first build."""

    def change(self, values):
        for key, value in values.items():
            self.catalog.get(key).string = value
        self.write()
        result = self.compiler.compile()
        assert result is not None
        return result

    def render(self, mode=None, *, status=0, durable=True, with_ticket=True, before_ack=None, documents=(),
               before_child=None):
        """Render vi through run_sphinx (or the MIHR worker *mode*), as the watcher does.

        *documents* target a native render (the watcher's filenames for a page edit);
        *before_child* runs with each child's environment before the child starts.
        """
        env = build_commands.child_environment(self.config, 'vi')
        if durable:
            env[MIHR_DURABLE_RENDER] = '1'
        filenames = [str(self.src / f'{doc}.rst') for doc in documents]
        if mode is None:
            argv = build_commands.sphinx_build_argv(self.config, 'vi', jobs='1', filenames=filenames)
            argv[:1] = [sys.executable, '-m', 'sphinx']
        else:
            argv = [sys.executable, '-B', '-c', _WORKER, mode]

        self.log = ''

        def run(command, environment, *, check=False):
            if before_child is not None:
                before_child(environment)
            process = subprocess.run(command, env=environment, capture_output=True, text=True)
            self.log += process.stdout + process.stderr
            # A native recovery whose seed Sphinx did not use stops before
            # reading; run_sphinx then runs the fresh native build.
            is_stopped_recovery = (process.returncode == SEED_DISCARDED_STATUS
                                   and authority.NATIVE_SEED in environment)
            assert is_stopped_recovery or process.returncode == status, self.log
            return process.returncode

        if with_ticket:
            return run_sphinx(self.config, 'vi', argv, env, run, require_complete=True, before_ack=before_ack,
                              prewarmed=mode is not None and mode.startswith('git-'), filenames=filenames)
        return run(argv, env)

    def artifacts(self):
        out, trees = self.record.output_dir, self.record.doctree_dir
        return {p: p.read_bytes() for p in (
            *(out / (doc + '.html') for doc in ('x', 'y', 'z', 'w')),
            *(trees / (doc + '.doctree') for doc in ('x', 'y', 'z', 'w')),
            out / 'searchindex.js', trees / 'environment.pickle', self.receipt,
        )}


# The two element locators of the multi lane (``BF_LIVEHTML_MIHR_MARKERS``): the paragraph table (``0``, the
# default) and the markers (``1``). Every test of this module runs with each (CP8 C3a N3).
LOCATORS = pytest.mark.parametrize('markers', ['0', '1'], ids=['paragraph-table', 'markers'], indirect=True)
pytestmark = LOCATORS


@pytest.fixture
def markers(request):
    """The ``BF_LIVEHTML_MIHR_MARKERS`` value of the test: ``'0'`` (paragraph table) or ``'1'`` (markers).

    Modules that import :func:`workspace` without :data:`LOCATORS` keep the markers (``'1'``), as before.
    """
    return getattr(request, 'param', '1')


@pytest.fixture
def workspace(request, markers):
    """A three-page native workspace with MIHR on (``BF_LIVEHTML_MIHR``), for the locator *markers* selects.

    ``request.param``, when given (``indirect``), is the workspace class.
    """
    state = getattr(request, 'param', NativeWorkspace)()
    with patch.dict(os.environ, {ENV_LIVEHTML_MIHR: '1', ENV_MIHR_MARKERS: markers}):
        try:
            state.setUp()
            yield state
        finally:
            state.doCleanups()


def test_shared_repeated_included_and_distinct_edits_match_native(workspace):
    updates = {DISTINCT[0]: 'Đoạn đầu sử dụng từ xylophon.',
               SHARED: 'Đây là nội dung chung đã chỉnh sửa.',
               INCLUDED: 'Câu trong đoạn chèn được sửa đồng thời.'}
    compiled = workspace.change(updates)
    assert ticket(workspace.cfg).documents == ('w', 'y', 'z')
    before = workspace.artifacts()
    workspace.render('apply')
    after = workspace.artifacts()
    timing = multi_timings(workspace)
    assert timing['fragment_count'] == 8
    assert timing['document_count'] == timing['html_publication_count'] == timing['doctree_write_count'] == 3
    assert timing['environment_serialization_count'] == timing['native_index_load_count']         == timing['native_index_update_count'] == 1
    assert after[workspace.record.output_dir / 'x.html'] == before[workspace.record.output_dir / 'x.html']
    assert ticket(workspace.cfg).documents == ()
    assert compiled.persist()
    workspace.render(with_ticket=False)
    assert '0 added, 0 changed, 0 removed' in workspace.log
    assert all(path.read_bytes() == data for path, data in after.items()
               if path.suffix in {'.html', '.doctree'})
    assert_native_render_matches(workspace, before, after)


def multi_timings(workspace):
    """The timings the multi lane logged for its last generation."""
    return next(json.loads(line.split('MIHR multi-document timings ', 1)[1])
                for line in workspace.log.splitlines() if line.startswith('MIHR multi-document timings '))


def assert_native_render_matches(workspace, before, after):
    """Restore *before* (outputs and the pending receipt), render natively and compare with *after*.

    Pages compare as bytes, doctrees by their ``pformat`` and the search index
    as loaded data; a following native build then has nothing left to do.
    """
    for path, data in before.items():
        path.write_bytes(data)
    workspace.render()
    for path, data in after.items():
        if path.suffix == '.html':
            assert path.read_bytes() == data
        elif path.suffix == '.doctree':
            left, right = pickle.loads(path.read_bytes()), pickle.loads(data)
            assert left.pformat() == right.pformat()
        elif path.name == 'searchindex.js':
            assert js_index.loads(path.read_text()) == js_index.loads(data.decode())
    workspace.render(with_ticket=False)
    assert '0 added, 0 changed, 0 removed' in workspace.log


def test_one_document_one_message_without_git_matches_native(workspace):
    """N1 (CP8 C3a): a one-document, one-message generation goes through the multi lane, Git off.

    The ticket holds one page; ``reconcile_generation`` publishes it directly
    (exit 0: a decline would exit 84), and the result equals what native
    Sphinx renders from the same pending receipt.
    """
    compiled = workspace.change({DISTINCT[1]: 'Một thông điệp duy nhất trên một trang.'})
    assert ticket(workspace.cfg).documents == ('z',)
    before = workspace.artifacts()
    workspace.render('apply')
    after = workspace.artifacts()
    timing = multi_timings(workspace)
    assert timing['document_count'] == timing['html_publication_count'] == timing['fragment_count'] == 1
    assert 'Một thông điệp duy nhất trên một trang.' in (workspace.record.output_dir / 'z.html').read_text()
    for doc in ('x', 'y', 'w'):
        page = workspace.record.output_dir / (doc + '.html')
        assert after[page] == before[page]
    assert ticket(workspace.cfg).documents == ()
    assert compiled.persist()
    assert_native_render_matches(workspace, before, after)


@pytest.mark.parametrize('point', ['exit-y.html', 'exit-z.html', 'exit-searchindex.js',
                                    'exit-environment.pickle', 'exit-after'])
def test_partial_multi_publication_stays_pending_until_native_recovery(workspace, point):
    updates = {key: f'Câu thử ngắt tiến trình hiển thị số {i}.' for i, key in enumerate(DISTINCT)}
    workspace.change(updates)
    pending = ticket(workspace.cfg)
    workspace.render(point, status=83)
    assert ticket(workspace.cfg) == pending
    workspace.render()
    assert ticket(workspace.cfg).documents == ()
    for doc, msgid in zip(('y', 'z', 'w'), DISTINCT, strict=True):
        assert updates[msgid] in (workspace.record.output_dir / f'{doc}.html').read_text()


def test_mixed_generation_stages_without_publishing_before_native_fallback(workspace):
    updates = {DISTINCT[0]: 'Một cập nhật an toàn.', DISTINCT[1]: '`Liên kết có tên <https://example.org>`_ cần được giữ.'}
    workspace.change(updates)
    original = workspace.artifacts()
    # Sphinx's parse gives the msgstr a named target (a document-wide name), refused
    # on every path while z is prepared, after y was staged; the in-process refusal is an
    # exception, which the prewarmed worker turns into native recovery.
    workspace.render('apply', status=1)
    assert 'needs native processing in z' in workspace.log
    # Without per-document fallback (switch off, no serving process) the first
    # refusal declines the generation at once: no further page is prepared
    # only to be discarded (independent audit, rule 14).
    assert 'MIHR partition' not in workspace.log
    assert workspace.artifacts() == original
    assert ticket(workspace.cfg).documents == ('y', 'z')
    workspace.render()
    assert 'href="https://example.org"' in (workspace.record.output_dir / 'z.html').read_text()
    assert ticket(workspace.cfg).documents == ()


def test_new_generation_supersedes_complete_multi_publication(workspace):
    workspace.change({DISTINCT[0]: 'Câu đầu được sửa.', DISTINCT[1]: 'Câu thứ hai được sửa.'})
    pending = ticket(workspace.cfg)

    def supersede():
        workspace.change({DISTINCT[0]: 'Bản mới hơn của câu đầu.', DISTINCT[2]: 'Câu cuối đã sửa thêm.'})

    with pytest.raises(ReconciliationError):
        workspace.render('apply', before_ack=supersede)
    newer = ticket(workspace.cfg)
    assert newer.generation > pending.generation
    assert set(newer.documents) == {'w', 'y', 'z'}
    workspace.render()
    assert ticket(workspace.cfg).documents == ()



def test_source_change_after_publication_refuses_the_old_proof(workspace):
    workspace.change({INCLUDED: 'Nội dung mới trong đoạn chèn.'})
    pending = ticket(workspace.cfg)

    def edit_source():
        with (workspace.src / 'shared.rst.frag').open('a', encoding='utf-8') as stream:
            stream.write('\nA newer included paragraph.\n')

    with pytest.raises(ReconciliationError):
        workspace.render('apply', before_ack=edit_source)
    assert ticket(workspace.cfg) == pending
    workspace.render()
    assert ticket(workspace.cfg).documents == ()
    for doc in pending.documents:
        page = (workspace.record.output_dir / f'{doc}.html').read_text()
        assert 'Nội dung mới trong đoạn chèn.' in page
        assert 'A newer included paragraph.' in page


def test_full_catalogue_rewrap_remains_native_and_exact(workspace):
    from sphinx_intl.catalog import dump_po

    po = workspace.po
    before = workspace.mo_state()
    # The installed dump_po writes in place: a sibling, then an atomic replace (as a translator's editor saves).
    staged = po.with_suffix('.staged')
    dump_po(str(staged), fixture.snapshot_contexts(workspace.catalog), width=38)
    staged.replace(po)
    assert workspace.compiler.compile() is None
    workspace.compile()
    assert workspace.mo_state() == before
    assert ticket(workspace.cfg).documents == ()

    replacements = {DISTINCT[0]: 'Nội dung mới tại trang thứ nhất.',
                    DISTINCT[1]: 'Nội dung mới tại trang thứ hai.'}
    for identity, text in replacements.items():
        workspace.catalog.get(identity).string = text
    dump_po(str(staged), fixture.snapshot_contexts(workspace.catalog), width=51)
    staged.replace(po)
    assert workspace.compiler.compile() is None
    workspace.compile()
    assert ticket(workspace.cfg).documents == ('y', 'z')
    workspace.render()
    assert ticket(workspace.cfg).documents == ()
    for doc, identity in zip(('y', 'z'), replacements, strict=True):
        assert replacements[identity] in (workspace.record.output_dir / f'{doc}.html').read_text()


def test_direct_subsets_keep_pool_and_native_reseed_evicts_older_pages(workspace):
    first = workspace.change({DISTINCT[0]: 'Đây là văn bản riêng cho trang một.'})
    workspace.render('apply')
    assert first.persist()
    second = workspace.change({DISTINCT[1]: 'Đây là văn bản riêng cho trang hai.'})
    workspace.render('apply')
    assert second.persist()
    assert set(json.loads(workspace.receipt.read_bytes())[FRAGMENT_BASE]['documents']) == {'w', 'y', 'z'}
    third = workspace.change({DISTINCT[2]: 'Đây là văn bản riêng cho trang ba.'})
    workspace.render()
    assert third.persist()
    assert set(json.loads(workspace.receipt.read_bytes())[FRAGMENT_BASE]['documents']) == {'w'}
    workspace.change({DISTINCT[0]: 'Đây là một bản sửa khác cho trang một.'})
    if os.environ.get(ENV_MIHR_MARKERS) == '1':
        # CP-4: the marker path binds a page outside the pool on demand.
        workspace.render('apply')
    else:
        workspace.render('apply', status=84)
        workspace.render()
    assert ticket(workspace.cfg).documents == ()



def test_native_fallback_keeps_external_dependency_support(workspace):
    outside = workspace.root / 'outside.rst.frag'
    outside.write_text('This paragraph lives outside the source root.\n', encoding='utf-8')
    with (workspace.src / 'y.rst').open('a', encoding='utf-8') as stream:
        stream.write('\n.. include:: ../outside.rst.frag\n')
    workspace.change({DISTINCT[0]: 'Đoạn đã sửa trong trang này.', DISTINCT[1]: 'Trang thứ hai đã đổi.'})
    workspace.render('apply', status=84)
    with pytest.raises(ReconciliationError):
        workspace.render()
    assert ticket(workspace.cfg).documents == ('y', 'z')
    workspace.render()
    receipt = json.loads(workspace.receipt.read_bytes())
    assert FRAGMENT_BASE not in receipt
    assert ticket(workspace.cfg).documents == ()
    assert 'This paragraph lives outside the source root.' in (workspace.record.output_dir / 'y.html').read_text()


def test_replacing_native_index_during_ack_preserves_pending_generation(workspace):
    workspace.change({DISTINCT[0]: 'Một đoạn đã sửa.', DISTINCT[1]: '*Cần* định dạng gốc.'})
    pending = ticket(workspace.cfg)
    index = workspace.record.output_dir / 'searchindex.js'

    def overwrite_index():
        index.write_text('not the verified index', encoding='utf-8')

    with pytest.raises(ReconciliationError, match='Native search or QA changed'):
        workspace.render(before_ack=overwrite_index)
    assert ticket(workspace.cfg) == pending
    workspace.render()
    assert ticket(workspace.cfg).documents == ()


@pytest.mark.parametrize('boundary', ['before-switch', 'after-switch'])
def test_synchronized_native_recovery_after_first_page_replace(workspace, monkeypatch, boundary):
    """A real renderer exit around visibility cannot expose mismatched pages."""
    from tempfile import TemporaryDirectory

    from common.constants import ENV_INCREMENTAL_RECOVERY, ENV_MIHR_SYNC_FIND, ENV_SERVING_SOCKET, SearchField
    from search.index_builder import _strip_tones, write_index
    from search.searchable_record import SearchRequest, SearchableRecord
    from livehtml.serving import ServingState, serving_control

    messages = dict(zip(('y', 'z'), DISTINCT[:2], strict=True))
    before = {key: f'Đoạn văn nền ban đầu số {i}.' for i, key in enumerate(DISTINCT[:2])}
    after = {key: f'Nội dung vừa cập nhật số {i}.' for i, key in enumerate(DISTINCT[:2])}
    files = {doc: workspace.record.output_dir / f'{doc}.html' for doc in messages}

    def store_records(values):
        records = [
            SearchableRecord(key, values[key], _strip_tones(key), _strip_tones(values[key]),
                             [(f'manual/{doc}.rst', 4)], [f'/vi/{doc}.html'], [doc],
                             msgctxt=None, semantic_key=key)
            for doc, key in messages.items()
        ]
        write_index(records, workspace.record.output_dir / 'searchindex.pkl.gz')

    store_records(before)
    state = ServingState(workspace.config.build_root, {'vi': workspace.record.output_dir})
    with TemporaryDirectory(prefix='test-serving-', dir='/tmp') as owner:
        endpoint = str(Path(owner) / 'control')
        with serving_control(endpoint, state):
            monkeypatch.setenv(ENV_MIHR_SYNC_FIND, '1')
            monkeypatch.setenv(ENV_SERVING_SOCKET, endpoint)
            monkeypatch.setenv(ENV_INCREMENTAL_RECOVERY, '1')
            assert workspace.compiler.prime()
            compiled = workspace.change(after)
            assert compiled.compact
            pending = ticket(workspace.cfg, require_persisted_cache=True)
            old = state.search_view('vi')
            state.prepare('vi', compiled.token[:3], compiled.changes)
            mode = 'exit-before-switch' if boundary == 'before-switch' else 'exit-z.html'
            workspace.render(mode, status=83)

            current = state.search_view('vi')
            visible_change = boundary == 'after-switch'
            assert (current.revision != old.revision) is visible_change
            assert ticket(workspace.cfg) == pending
            for doc, key in messages.items():
                generation, _, body = state.page('vi', files[doc])
                assert generation == current.revision
                assert (after if visible_change else before)[key].encode() in body
                assert (before if visible_change else after)[key].encode() not in body
            assert before[messages['z']].encode() in files['z'].read_bytes()
            request = SearchRequest(query='Nội dung vừa cập nhật', regex=False,
                                    field=SearchField.MSGSTR, lang='vi')
            assert not list(old.index.search(request))
            observed = {item.msgstr for batch in current.index.search(request) for item in batch}
            assert observed == (set(after.values()) if visible_change else set())

            state.native_begin('vi')
            workspace.render()
            assert compiled.persist()
            store_records(after)
            state.native_commit('vi')
            assert not ticket(workspace.cfg).documents
            assert {item.msgstr for batch in state.search_view('vi').index.search(request)
                    for item in batch} == set(after.values())
            for doc, key in messages.items():
                assert after[key].encode() in files[doc].read_bytes()


def git_workspace(workspace):
    from dataclasses import replace

    workspace.config = replace(workspace.config, environment_git=True, environment_git_authoritative=True,
                               path_for_private_git_livehtml=workspace.config.project_root.parent / 'environment-git')
    workspace.cfg = replace(workspace.cfg, build=workspace.config)
    workspace.config.write_snapshots()
    native = workspace.record.doctree_dir / 'environment.pickle'
    store = for_language(workspace.config, 'vi')
    store.bootstrap(native)
    return store, native


@pytest.mark.parametrize('boundary', ['git-exit-before-ref', 'git-exit-after-ref', 'git-exit-before-ack'])
def test_git_commit_interruptions_keep_the_receipt_pin(workspace, boundary):
    store, native = git_workspace(workspace)
    first = workspace.change({DISTINCT[0]: 'Văn bản mới cho lần lưu đầu tiên.'})
    workspace.render('git-direct')
    initial = authority.read_pin(workspace.cfg)
    assert initial and not native.exists()
    assert first.persist()
    followup = workspace.change({DISTINCT[1]: 'Văn bản mới cho lần lưu thứ hai.'})
    pending = ticket(workspace.cfg)
    workspace.render(boundary, status=83)
    assert authority.read_pin(workspace.cfg) == initial
    assert ticket(workspace.cfg) == pending
    abandoned = store._head()
    assert (abandoned == initial['revision']) == (boundary == 'git-exit-before-ref')
    if boundary == 'git-exit-before-ack':
        # Page and index files moved. Reconcile the pending ticket natively
        # using the acknowledged Git revision, then clear the old pin.
        workspace.render()
        assert native.is_file() and authority.read_pin(workspace.cfg) is None
    else:
        # An abandoned HEAD did not change any native output. Repeating the
        # same ticket forks from the older receipt pin.
        workspace.render('git-direct')
        latest = authority.read_pin(workspace.cfg)
        assert latest['revision'] != abandoned
        ancestry = store._git('rev-parse', latest['revision'] + '^').stdout.decode().strip()
        assert ancestry == initial['revision']
        assert not native.exists()
    assert ticket(workspace.cfg).documents == ()
    assert followup.persist()
    assert store.recover(initial['revision']).all_docs['y'] > 0


def test_missing_git_ref_forces_a_fresh_native_build(workspace, capsys):
    store, native = git_workspace(workspace)
    previous = native.read_bytes()
    update = workspace.change({DISTINCT[0]: 'Đây là nội dung chính xác sau khi phục hồi.'})
    workspace.render('git-direct')
    assert update.persist()
    assert authority.guarded(native.parent)
    pin = authority.read_pin(workspace.cfg)
    store._git('update-ref', '-d', store.ref_prefix + 'pin-' + pin['revision'])
    # Emulate a stale file left by an interrupted native invocation.
    native.write_bytes(previous)
    workspace.render()
    assert 'requires a fresh native build' in capsys.readouterr().out
    assert '4 added' in workspace.log
    assert authority.read_pin(workspace.cfg) is None
    assert not authority.guarded(native.parent)
    assert native.read_bytes() != previous
    assert 'Đây là nội dung chính xác sau khi phục hồi.' in (workspace.record.output_dir / 'y.html').read_text()


@pytest.mark.parametrize('boundary', ['before-replace', 'after-replace', 'maintenance'])
def test_interrupted_materialization_and_pack_maintenance_leave_pin_recoverable(workspace, boundary):
    store, native = git_workspace(workspace)
    old_native = native.read_bytes()
    update = workspace.change({DISTINCT[0]: 'Nội dung lưu trữ để kiểm tra gián đoạn.'})
    workspace.render('git-direct')
    assert update.persist()
    pin = authority.read_pin(workspace.cfg)
    script = """
import os
from pathlib import Path
import sys
from common.build_config import MultiLanguageBuildConfig
from translations.environment_git import for_language
from translations.environment_authority import read_pin
from translations.smart_mo_compile import ShardRunConfig

config = MultiLanguageBuildConfig.from_json(sys.argv[1])
cfg = ShardRunConfig.from_build_config(config, 'vi')
store = for_language(config, 'vi')
boundary = sys.argv[2]
if boundary == 'maintenance':
    # The repository owns pack maintenance; interrupt its Git command.
    run_git = store.store._git
    def interrupt(*args, **kwargs):
        result = run_git(*args, **kwargs)
        if args[:2] == ('multi-pack-index', 'write'):
            os._exit(79)
        return result
    store.store._git = interrupt
    store.maintain(minimum_packs=1)
else:
    replace = os.replace
    def interrupt(source, destination):
        if Path(destination).name == 'environment.pickle':
            if boundary == 'after-replace':
                replace(source, destination)
            os._exit(79)
        replace(source, destination)
    os.replace = interrupt
    store.materialize(read_pin(cfg)['revision'], cfg.doctree_dir / 'environment.pickle')
"""
    process = subprocess.run([sys.executable, '-B', '-c', script,
                              str(workspace.config.invocation_snapshot_path), boundary])
    assert process.returncode == 79
    assert authority.read_pin(workspace.cfg) == pin
    store.verify_authoritative(pin)
    assert authority.guarded(native.parent)
    if boundary == 'before-replace':
        assert not native.exists()
    elif boundary == 'after-replace':
        assert native.exists()

    # An arbitrary cached pickle still goes through the fresh-env loader
    # while the receipt guard is active.
    native.write_bytes(old_native)
    from types import SimpleNamespace
    app = SimpleNamespace(doctreedir=native.parent, _load_existing_env=lambda _: 'cached',
                          _create_fresh_env=lambda: 'fresh')
    authority.guard_sphinx(app, None)
    assert app._load_existing_env(native) == 'fresh'
    assert authority.prepare_native(workspace.cfg)
    assert pickle.loads(native.read_bytes()).all_docs == store.recover(pin['revision']).all_docs


def test_damaged_history_is_preserved_and_reanchored(workspace):
    store, native = git_workspace(workspace)
    update = workspace.change({DISTINCT[1]: 'Bản dịch đã xác thực sau khi tạo lại môi trường.'})
    workspace.render('git-direct')
    assert update.persist()
    (store.repo / 'refs' / 'heads' / 'environment').write_text('invalid ref\n')
    # Corrupt HEAD is independent of the valid receipt-pinned commit.
    workspace.render()
    assert authority.read_pin(workspace.cfg) is None
    replacement, size = store.bootstrap(native, repair=True)
    assert size and store._head() == replacement
    assert any(store.checkout_dir.glob('.mihr.git.damaged-*'))
    assert 'Bản dịch đã xác thực' in (workspace.record.output_dir / 'z.html').read_text()


@pytest.mark.parametrize('artifact', ['html', 'doctree', 'mo', 'native_index'])
def test_git_ack_rejects_artifact_replaced_after_proof(workspace, artifact):
    _, native = git_workspace(workspace)
    workspace.change({DISTINCT[0]: 'Đây là bản dịch đang chờ xác nhận.'})
    paths = {
        'html': workspace.record.output_dir / 'y.html',
        'doctree': workspace.record.doctree_dir / 'y.doctree',
        'mo': workspace.cfg.shard_lc_dir / 'y.mo',
        'native_index': workspace.record.output_dir / 'searchindex.js',
    }
    wanted = ticket(workspace.cfg)

    def replace_after_proof():
        paths[artifact].write_bytes(b'changed after proof')

    with pytest.raises(ReconciliationError):
        workspace.render('git-direct', before_ack=replace_after_proof)
    assert authority.read_pin(workspace.cfg) is None
    assert ticket(workspace.cfg) == wanted
    assert not native.exists()


def test_interruption_after_receipt_commit_keeps_new_environment_authoritative(workspace, monkeypatch):
    from common import durability

    store, native = git_workspace(workspace)
    changed = workspace.change({DISTINCT[0]: 'Đoạn văn được giữ sau khi đã xác nhận.'})
    original = durability.durable_json

    def interrupt(path, receipt):
        original(path, receipt)
        if path == workspace.receipt and RECEIPT_PIN in receipt:
            raise RuntimeError('injected interruption after durable receipt update')

    with monkeypatch.context() as scoped:
        scoped.setattr(durability, 'durable_json', interrupt)
        with pytest.raises(ReconciliationError, match='after durable receipt'):
            workspace.render('git-direct')
    pin = authority.read_pin(workspace.cfg)
    assert pin['revision'] == store._head()
    assert not native.exists() and ticket(workspace.cfg).documents == ()
    assert authority.prepare_native(workspace.cfg)
    assert pickle.loads(native.read_bytes()).all_docs == store.recover(pin['revision']).all_docs
    assert changed.persist()


def test_value_identical_records_are_skipped_and_only_real_changes_render(workspace):
    """CP-3 M4: a record whose bytes change but whose value does not is not work."""
    workspace.catalog.get(DISTINCT[1]).string = 'Một giá trị mới thật sự.'
    workspace.write()
    po = workspace.po
    data = po.read_bytes()
    current = workspace.catalog.get(DISTINCT[2]).string.encode()
    line = b'msgstr "' + current + b'"\n'
    assert data.count(line) == 1
    po.write_bytes(data.replace(line, b'msgstr "' + current + b'"  \n'))
    job = workspace.compiler.compile()
    assert job is not None
    assert [edit['identity'] for edit in job.changes] == [DISTINCT[1]]
    assert ticket(workspace.cfg).documents == ('z',)


class RepeatWorkspace(NativeWorkspace):
    """The same pages with the REPEAT extension (``repeatable_builder``) loaded."""

    __test__ = False
    EXTENSIONS = ('i18n_shards', 'native_index_entries', 'repeatable_builder')


@pytest.mark.parametrize('workspace', [RepeatWorkspace], indirect=True)
def test_a_generation_that_would_change_repeat_records_renders_natively(workspace):
    updates = {key: f'Câu có bản ghi REPEAT khác số {i}.' for i, key in enumerate(DISTINCT)}
    compiled = workspace.change(updates)
    original = workspace.artifacts()
    pending = ticket(workspace.cfg)
    # The refusal is an exception, which the prewarmed worker turns into native recovery.
    workspace.render('repeat-changed', status=1)
    assert 'Native REPEAT output has changed for' in workspace.log
    assert ticket(workspace.cfg) == pending
    assert all(path.read_bytes() == data for path, data in original.items() if path.suffix == '.html')
    workspace.render()
    assert compiled.persist()
    for doc, msgid in zip(('y', 'z', 'w'), DISTINCT, strict=True):
        assert updates[msgid] in (workspace.record.output_dir / f'{doc}.html').read_text()


@pytest.mark.parametrize('workspace', [RepeatWorkspace], indirect=True)
def test_the_git_commit_of_a_generation_holds_the_records_of_its_environment(workspace):
    store, native = git_workspace(workspace)
    updates = {DISTINCT[0]: 'Văn bản mới có REPEAT.'}
    compiled = workspace.change(updates)
    workspace.render('git-direct')
    pin = authority.read_pin(workspace.cfg)
    assert compiled.persist()
    committed = store.repeat_records(pin['revision'])
    assert {'y', 'z', 'w'} <= set(committed)
    assert committed == {doc: tuple(records) for doc, records in store.recover(pin['revision']).repeatable_records.items()
                         if records}
