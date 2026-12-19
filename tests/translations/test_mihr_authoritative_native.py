"""Compare authoritative MIHR state with independent native Sphinx builds."""

import os
import pickle
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import pytest

from docutils import nodes
from sphinx.search import js_index

import test_gettext_identity_native as fixture
from common import build_commands
from common.constants import ENV_LIVEHTML_MIHR, ENV_MIHR_AUTHORITATIVE, ENV_MIHR_FRAGMENT
from incremental_build.document_removals import ADDITIONS_JOURNAL
from livehtml.sphinx_documents import finish
from resources.managed_sphinx_hook import check_rendered_image
from resources.prepared_tree import MARKER
from translations.compiler_receipt import receipt_path
from translations.incremental_compiler import IncrementalCompiler
from translations.mihr_authoritative import NATIVE_INDEX, _supported
from translations.mihr_reconciliation import ReconciliationError
from translations.pending_invalidations import ticket
from translations.render_acknowledgement import MIHR_DURABLE_RENDER, run_sphinx


_DIRECT = '''
import os
from pathlib import Path
import sys

sys.path.insert(0, sys.argv[1])

from common.build_config import MultiLanguageBuildConfig
from common.constants import ENV_BUILD_CONFIG
from sphinx.application import Sphinx
from sphinx.util.docutils import docutils_namespace, patch_docutils
from translations.mihr_authoritative import reconcile_fragment
from translations.render_acknowledgement import RENDER_PROOF_ENV

configuration = MultiLanguageBuildConfig.from_json(os.environ[ENV_BUILD_CONFIG])
record = configuration.for_language('vi')
with patch_docutils(configuration.source_dir), docutils_namespace():
    app = Sphinx(configuration.source_dir, configuration.source_dir, record.output_dir,
                 record.doctree_dir, 'html', confoverrides={'language': 'vi'}, parallel=1)
    boundaries = {'exit': 'environment.pickle', 'exit-index': 'searchindex.js',
                  'exit-html': 'y.html', 'exit-doctree': 'y.doctree'}
    if sys.argv[2] in boundaries:
        replace = os.replace
        interrupted_file = boundaries[sys.argv[2]]
        def interrupted_stage(stage, target):
            if Path(target).name == interrupted_file:
                os._exit(83)
            replace(stage, target)
        os.replace = interrupted_stage
    if sys.argv[2] == 'repeat-changed':
        # Native Sphinx would now extract one more REPEAT record from the page.
        import repeatable_builder
        extract = repeatable_builder.extract_repeatable_records
        repeatable_builder.extract_repeatable_records = lambda tree, context: (*extract(tree, context), None)
    if reconcile_fragment(app, app._mihr_fragment, Path(os.environ[RENDER_PROOF_ENV])):
        if sys.argv[2] == 'exit-before-ack':
            os._exit(83)
        print('direct publication completed')
    else:
        sys.exit(84)
'''


def test_additions_journal_must_be_a_valid_empty_list(tmp_path):
    app = SimpleNamespace(
        builder=SimpleNamespace(searchindex_filename=NATIVE_INDEX),
        config=SimpleNamespace(
            extensions=['shared_stage5d_guard_preview', 'shared_stage6_document_preview'],
            html_theme='basic',
        ),
        doctreedir=tmp_path,
        env=SimpleNamespace(reread_always=set()),
        events=SimpleNamespace(listeners={
            'build-finished': [SimpleNamespace(handler=finish)],
            'doctree-resolved': [SimpleNamespace(handler=check_rendered_image)],
        }),
    )
    journal = tmp_path / ADDITIONS_JOURNAL
    assert _supported(app)
    journal.write_text('[]', encoding='utf-8')
    assert _supported(app)
    for contents in ('{}', 'null', '["pending"]'):
        journal.write_text(contents, encoding='utf-8')
        assert not _supported(app)
    journal.write_text('[]', encoding='utf-8')
    unapproved = SimpleNamespace(__module__='resources.unqualified_extension')
    app.events.listeners['build-finished'].append(SimpleNamespace(handler=unapproved))
    assert not _supported(app)


_C3D = 'C3d: single lane unreachable since C3c; ported in C3b'


@pytest.mark.skip(reason=_C3D)
class AuthoritativeMIHRNativeTests(unittest.TestCase):
    make_catalog = fixture.NativeIdentityTests.make_catalog
    write = fixture.NativeIdentityTests.write
    compile = fixture.NativeIdentityTests.compile
    msgid = 'An independent paragraph uses simple words.'
    other_msgid = 'Another passage uses independent words.'
    extra_paragraphs = ()
    extensions = ('i18n_shards', 'native_index_entries')

    def setUp(self):
        fixture.NativeIdentityTests.setUp(self)
        flags = patch.dict(os.environ, {ENV_LIVEHTML_MIHR: '1'})
        flags.start()
        self.addCleanup(flags.stop)
        self.config.write_snapshots()
        with (self.src / 'x.rst').open('a', encoding='utf-8') as stream:
            stream.write('\n.. toctree::\n\n   y\n')
        with (self.src / 'y.rst').open('a', encoding='utf-8') as stream:
            stream.write(f'\n{self.msgid}\n\n{self.other_msgid}\n')
            for message, _ in self.extra_paragraphs:
                stream.write(f'\n{message}\n')
        self.catalog.add(self.msgid, 'Nội dung văn bản trước.', locations=[('manual/y.rst', 6)])
        self.catalog.add(self.other_msgid, 'Một đoạn khác độc lập.', locations=[('manual/y.rst', 8)])
        for index, (message, translation) in enumerate(self.extra_paragraphs):
            self.catalog.add(message, translation, locations=[('manual/y.rst', 10 + index * 2)])
        self.source_before = {path.name: fixture.fingerprint(path) for path in self.src.glob('*.rst')}
        self.write()
        (self.src / 'conf.py').write_text(
            f"import sys\nsys.path.insert(0, {str(fixture.REPO / 'build_files/extensions')!r})\n"
            f"extensions = {list(self.extensions)!r}\n"
            "html_theme = 'basic'\n"
            "master_doc = 'x'\n"
            "gettext_compact = False\n"
            "rst_epilog = '\\n.. |MANUAL_VERSION| replace:: See :doc:`x`.\\n'\n"
            f"locale_dirs = {[str(self.cfg.shard_root)]!r}\n", encoding='utf-8')
        self.record = self.config.for_language('vi')
        self.html = self.record.output_dir / 'y.html'
        self.parent = self.record.output_dir / 'x.html'
        self.index = self.record.output_dir / 'searchindex.js'
        self.doctree = self.record.doctree_dir / 'y.doctree'
        self.environment = self.record.doctree_dir / 'environment.pickle'
        self.receipt = receipt_path(self.cfg)
        self.compile()
        self.assertEqual(self.render(durable=False), 0)
        (self.config.build_root / MARKER).touch()
        self.compile()
        self.compiler = IncrementalCompiler(self.cfg)
        self.assertTrue(self.compiler.prime())
        seed = self.change('Nội dung ban đầu.')
        self.assertEqual(self.render(), 0)
        self.assertTrue(seed.persist())

    def change(self, value, *, msgid=None, fuzzy=False):
        entry = self.catalog.get(msgid or self.msgid)
        entry.string = value
        if fuzzy:
            entry.flags.add('fuzzy')
        self.write()
        result = self.compiler.compile()
        if result is None:
            self.compile()
        return result

    def render(self, *, direct=None, durable=True, with_ticket=True, status=0, before_ack=None):
        env = build_commands.child_environment(self.config, 'vi')
        env.update({ENV_MIHR_FRAGMENT: '1', ENV_MIHR_AUTHORITATIVE: '1'})
        if durable:
            env[MIHR_DURABLE_RENDER] = '1'
        if direct is None:
            argv = build_commands.sphinx_build_argv(self.config, 'vi', jobs='1')
            argv[:1] = [sys.executable, '-m', 'sphinx']
        else:
            argv = [sys.executable, '-B', '-c', _DIRECT, str(fixture.REPO / 'tools'), direct]

        def run(argv, env, *, check=False):
            process = subprocess.run(argv, env=env, capture_output=True, text=True)
            self.log = process.stdout + process.stderr
            self.assertEqual(process.returncode, status, self.log)
            return process.returncode

        if with_ticket:
            return run_sphinx(self.config, 'vi', argv, env, run, require_complete=True, before_ack=before_ack)
        return run(argv, env)

    def test_direct_and_native_outputs_match_and_normal_incremental_reuses_state(self):
        replace = self.change('Nội dung mới với xylophon.')
        prior = {path: path.read_bytes() for path in
                 (self.html, self.parent, self.index, self.doctree, self.environment, self.receipt)}
        self.assertEqual(self.render(direct='normal'), 0)
        self.assertIn('direct publication completed', self.log)
        self.assertNotIn('reading sources', self.log)
        self.assertEqual(ticket(self.cfg).documents, ())
        after_html = self.html.read_bytes()
        after_index = js_index.loads(self.index.read_text())
        after_tree = pickle.loads(self.doctree.read_bytes())
        after_env = pickle.loads(self.environment.read_bytes())
        self.assertEqual(self.parent.read_bytes(), prior[self.parent])
        self.assertTrue(replace.persist())
        self.assertEqual(self.render(with_ticket=False), 0)
        self.assertIn('0 added, 0 changed, 0 removed', self.log)
        self.assertEqual(self.html.read_bytes(), after_html)

        # Re-run the exact same pending generation from its authoritative
        # baseline so the native oracle does not see the patched doctree.
        for path, data in prior.items():
            path.write_bytes(data)
        self.assertEqual(self.render(), 0)
        self.assertEqual(self.html.read_bytes(), after_html)
        self.assertEqual(js_index.loads(self.index.read_text()), after_index)
        native_tree = pickle.loads(self.doctree.read_bytes())
        self.assertEqual(native_tree.pformat(), after_tree.pformat())
        for direct_node, native_node in zip(after_tree.findall(nodes.paragraph),
                                            native_tree.findall(nodes.paragraph), strict=True):
            self.assertEqual((direct_node.rawsource, direct_node.source, direct_node.line),
                             (native_node.rawsource, native_node.source, native_node.line))
            self.assertEqual(type(direct_node.parent), type(native_node.parent))
            self.assertIs(direct_node[0].parent, direct_node)
        native_env = pickle.loads(self.environment.read_bytes())
        for field in ('dependencies', 'titles', 'toctree_includes', 'files_to_rebuild', 'domaindata'):
            value, native = getattr(after_env, field), getattr(native_env, field)
            if field == 'titles':
                value = {doc: title.pformat() for doc, title in value.items()}
                native = {doc: title.pformat() for doc, title in native.items()}
            elif field == 'domaindata':
                for data in (value, native):
                    for domain in ('c', 'cpp'):
                        data[domain]['root_symbol'] = data[domain]['root_symbol'].dump(0)
            self.assertEqual(value, native, field)
        self.assertEqual(self.source_before,
                         {path.name: fixture.fingerprint(path) for path in self.src.glob('*.rst')})

    def test_interrupted_direct_publication_stays_pending_and_native_repairs_it(self):
        self.change('Nội dung sao lưu với xylophon.')
        pending = ticket(self.cfg)
        original_environment = self.environment.read_bytes()

        self.assertEqual(self.render(direct='exit', status=83), 83)
        self.assertEqual(ticket(self.cfg), pending)
        self.assertEqual(self.environment.read_bytes(), original_environment)
        self.assertIn('Nội dung sao lưu với xylophon.', self.html.read_text())
        self.assertEqual(self.render(), 0)
        self.assertEqual(ticket(self.cfg).documents, ())
        self.assertIn('Nội dung sao lưu với xylophon.', pickle.loads(self.doctree.read_bytes()).astext())

    def test_exit_after_html_before_native_index_preserves_pending_ticket(self):
        self.change('Nội dung thay đổi với xylophon.')
        pending = ticket(self.cfg)
        previous = {path: path.read_bytes() for path in (self.index, self.doctree, self.environment)}

        self.assertEqual(self.render(direct='exit-index', status=83), 83)
        self.assertIn('Nội dung thay đổi với xylophon.', self.html.read_text())
        self.assertEqual(ticket(self.cfg), pending)
        self.assertEqual({path: path.read_bytes() for path in previous}, previous)
        self.assertEqual(self.render(), 0)
        self.assertEqual(ticket(self.cfg).documents, ())
        self.assertIn('xylophon', js_index.loads(self.index.read_text())['terms'])

    def test_subsequent_edit_and_restore_matches_native_term_postings(self):
        changed = self.change('Nội dung có từ xylophon.')
        self.assertEqual(self.render(direct='normal'), 0)
        self.assertTrue(changed.persist())
        restored = self.change('Nội dung ban đầu.')
        prior = {path: path.read_bytes() for path in
                 (self.html, self.parent, self.index, self.doctree, self.environment, self.receipt)}
        self.assertEqual(self.render(direct='normal'), 0)
        direct_html = self.html.read_bytes()
        direct_index = self.index.read_bytes()
        # A word no page holds any more is removed, as in a clean build.
        self.assertNotIn('xylophon', js_index.loads(direct_index.decode())['terms'])
        old_env = pickle.loads(prior[self.environment])
        direct_env = pickle.loads(self.environment.read_bytes())
        self.assertEqual(old_env._search_index_mapping, direct_env._search_index_mapping)
        self.assertTrue(restored.persist())

        for path, data in prior.items():
            path.write_bytes(data)
        self.assertEqual(self.render(), 0)
        self.assertEqual(self.html.read_bytes(), direct_html)
        self.assertEqual(self.index.read_bytes(), direct_index)

    def test_independent_paragraph_requires_its_own_native_baseline(self):
        first = self.change('Nội dung đã được chỉnh sửa.')
        self.assertEqual(self.render(direct='normal'), 0)
        self.assertTrue(first.persist())
        second = self.change('Một đoạn nội dung khác.', msgid=self.other_msgid)
        self.assertEqual(self.render(direct='normal', status=84), 84)
        self.assertEqual(self.render(), 0)
        self.assertTrue(second.persist())
        self.change('Đoạn thứ hai đã thay đổi.', msgid=self.other_msgid)
        self.assertEqual(self.render(direct='normal'), 0)
        self.assertIn('Nội dung đã được chỉnh sửa.', self.html.read_text())
        self.assertIn('Đoạn thứ hai đã thay đổi.', self.html.read_text())

    def test_empty_fuzzy_and_structural_translations_use_native_rendering(self):
        for value, fuzzy, visible in (
            ('', False, self.msgid),
            ('*Nội dung mới* có định dạng.', False, '<em>Nội dung mới</em>'),
            ('Nội dung đang chờ duyệt.', True, self.msgid),
        ):
            with self.subTest(value=value, fuzzy=fuzzy):
                result = self.change(value, fuzzy=fuzzy)
                self.assertEqual(self.render(direct='normal', status=84), 84)
                self.assertEqual(self.render(), 0)
                if result is not None:
                    self.assertTrue(result.persist())
                else:
                    self.assertTrue(self.compiler.prime())
                self.assertIn(visible, self.html.read_text())
                self.assertEqual(ticket(self.cfg).documents, ())

    def test_rst_edit_after_direct_publication_reuses_current_translation(self):
        changed = self.change('Nội dung hiện hành sau khi sửa.')
        self.assertEqual(self.render(direct='normal'), 0)
        self.assertTrue(changed.persist())
        with (self.src / 'y.rst').open('a', encoding='utf-8') as stream:
            stream.write('\nNew native RST content.\n')
        self.assertEqual(self.render(with_ticket=False), 0)
        self.assertIn('reading sources', self.log)
        self.assertIn('New native RST content.', self.html.read_text())
        self.assertIn('Nội dung hiện hành sau khi sửa.', self.html.read_text())

    def test_newer_compilation_between_direct_publication_and_ack_stays_pending(self):
        self.change('Nội dung đã xuất bản trước.')
        previous = ticket(self.cfg)
        newer = []

        def compile_next():
            newer.append(self.change('Nội dung đã cập nhật lần nữa.'))

        with self.assertRaises(ReconciliationError):
            self.render(direct='normal', before_ack=compile_next)
        pending = ticket(self.cfg)
        self.assertGreater(pending.generation, previous.generation)
        self.assertEqual(pending.documents, ('y',))
        self.assertIn('Nội dung đã xuất bản trước.', self.html.read_text())
        self.assertEqual(self.render(), 0)
        self.assertTrue(newer[0].persist())
        self.assertEqual(ticket(self.cfg).documents, ())
        self.assertIn('Nội dung đã cập nhật lần nữa.', self.html.read_text())

    def test_process_exit_after_all_direct_writes_does_not_acknowledge(self):
        self.change('Nội dung trước khi xác nhận.')
        pending = ticket(self.cfg)
        self.assertEqual(self.render(direct='exit-before-ack', status=83), 83)
        self.assertEqual(ticket(self.cfg), pending)
        self.assertIn('Nội dung trước khi xác nhận.', pickle.loads(self.doctree.read_bytes()).astext())
        self.assertEqual(self.render(), 0)
        self.assertEqual(ticket(self.cfg).documents, ())

    def test_modified_native_index_requires_fallback_before_html(self):
        self.change('Nội dung được xuất bản sau.')
        previous = self.html.read_bytes()
        self.index.write_text('unverified native index', encoding='utf-8')
        self.assertEqual(self.render(direct='normal', status=84), 84)
        self.assertEqual(self.html.read_bytes(), previous)
        self.assertEqual(ticket(self.cfg).documents, ('y',))


class AuthoritativeMIHRRepeatTests(AuthoritativeMIHRNativeTests):
    """The same project with the REPEAT extension (``repeatable_builder``) loaded."""

    extensions = ('i18n_shards', 'native_index_entries', 'repeatable_builder')

    def test_a_publication_that_would_change_repeat_records_renders_natively(self):
        changed = self.change('Nội dung có REPEAT khác.')
        pending = ticket(self.cfg)
        previous = self.html.read_bytes()
        self.assertEqual(self.render(direct='repeat-changed', status=84), 84)
        self.assertEqual(self.html.read_bytes(), previous)
        self.assertEqual(ticket(self.cfg), pending)
        self.assertEqual(self.render(), 0)
        self.assertTrue(changed.persist())
        self.assertIn('Nội dung có REPEAT khác.', self.html.read_text())
