"""Native Sphinx and compiler coverage of the opt-in MIHR fragment."""

import json
import os
import unittest
from unittest.mock import patch

import pytest

from sphinx.application import ENV_PICKLE_FILENAME

import test_render_acknowledgement_native as native
from common.constants import ENV_LIVEHTML_MIHR, ENV_MIHR_FRAGMENT
from resources.prepared_tree import MARKER
from test_gettext_identity_native import fingerprint
from translations import compiler_receipt, pending_invalidations
from translations.incremental_compiler import IncrementalCompiler
from translations.render_acknowledgement import MIHR_DURABLE_RENDER, run_sphinx


_C3D = 'C3d: single lane unreachable since C3c; ported in C3b'


class NativeMIHRFragmentTests(unittest.TestCase):
    make_catalog = native.NativeRenderTests.make_catalog
    write = native.NativeRenderTests.write
    compile = native.NativeRenderTests.compile
    html = native.NativeRenderTests.html
    state = native.NativeRenderTests.state

    def setUp(self):
        native.NativeRenderTests.setUp(self)
        environment = patch.dict(os.environ, {ENV_LIVEHTML_MIHR: '1'})
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop(ENV_MIHR_FRAGMENT, None)
        self.receipt = compiler_receipt.receipt_path(self.cfg)
        self.doctree = self.cfg.doctree_dir / 'x.doctree'
        self.environment = self.cfg.doctree_dir / ENV_PICKLE_FILENAME
        self.observation = self.root / 'before-native-render'
        self.observation.mkdir()

    def seed(self, *, repeated=False, extra_settings=''):
        if repeated:
            with (self.src / 'x.rst').open('a', encoding='utf-8') as source:
                source.write('\nPlain text.\n')
            self.catalog.get('Plain text.').locations.append(('manual/x.rst', 6))
            self.write()
            self.source_before['x.rst'] = fingerprint(self.src / 'x.rst')
        self.compile()
        (self.config.build_root / MARKER).touch()
        self.assertEqual(native.NativeRenderTests.render(self), 0)
        with (self.src / 'conf.py').open('a', encoding='utf-8') as settings:
            settings.write(
                '\noriginal_setup = setup\n'
                'def setup(app):\n'
                '    original_setup(app)\n'
                '    def record_early_publication(app):\n'
                '        if not os.getenv("FIXTURE_MIHR_OBSERVATION"):\n'
                '            return\n'
                '        fragment = getattr(app, "_mihr_fragment", None)\n'
                '        if fragment is None:\n'
                '            return\n'
                '        from pathlib import Path\n'
                '        output = Path(os.environ["FIXTURE_MIHR_OBSERVATION"])\n'
                '        target = app.builder.get_output_path("x")\n'
                '        before = target.read_bytes()\n'
                '        source_opens = []\n'
                '        measuring = True\n'
                '        def audit(event, args):\n'
                '            if measuring and event == "open" and isinstance(args[0], (str, bytes)):\n'
                '                if Path(os.fsdecode(args[0])).suffix in {".rst", ".inc", ".frag"}:\n'
                '                    source_opens.append(os.fsdecode(args[0]))\n'
                '        sys.addaudithook(audit)\n'
                '        try:\n'
                '            fragment.publish()\n'
                '        finally:\n'
                '            measuring = False\n'
                '        after = target.read_bytes()\n'
                '        (output / "attempted").touch()\n'
                '        (output / "source-opens.txt").write_text("\\n".join(source_opens), encoding="utf-8")\n'
                '        if after != before:\n'
                '            (output / "x.html").write_bytes(after)\n'
                f'            (output / "receipt.json").write_bytes(Path({str(self.receipt)!r}).read_bytes())\n'
                f'            (output / "x.doctree").write_bytes(Path({str(self.doctree)!r}).read_bytes())\n'
                f'            (output / "environment.pickle").write_bytes(Path({str(self.environment)!r}).read_bytes())\n'
                '            if os.environ["FIXTURE_RENDER_MODE"] == "abort-after-fragment":\n'
                '                os._exit(83)\n'
                '    app.connect("builder-inited", record_early_publication, priority=600)\n'
            )
            settings.write(extra_settings)
        self.compile()
        self.fast = IncrementalCompiler(self.cfg)
        self.assertTrue(self.fast.prime())
        seed = self.change('Nội dung trước.')
        self.assertEqual(self.render(), 0)
        self.assertEqual(self.state()['rendered_generation'], seed.generation)
        self.assertTrue(seed.persist())

    def change(self, value):
        self.catalog.get('Plain text.').string = value
        self.write()
        job = self.fast.compile()
        self.assertIsNotNone(job)
        self.assertEqual(pending_invalidations.ticket(self.cfg).documents, ('x',))
        return job

    def render(self, *, observe=False, opt_in=True, mode='normal'):
        def guarded(config, code, argv, env, run, *, require_complete):
            env = {**env, MIHR_DURABLE_RENDER: '1'}
            if opt_in:
                env[ENV_MIHR_FRAGMENT] = '1'
            if observe:
                env['FIXTURE_MIHR_OBSERVATION'] = str(self.observation)
            return run_sphinx(config, code, argv, env, run, require_complete=require_complete)

        with patch.object(native, 'run_sphinx', guarded):
            return native.NativeRenderTests.render(self, mode=mode, prioritize=True, require_complete=True)

    def assert_fallback(self, generation):
        self.assertTrue((self.observation / 'attempted').is_file())
        self.assertFalse((self.observation / 'x.html').exists())
        self.assertEqual(pending_invalidations.ticket(self.cfg).documents, ())
        self.assertEqual(self.state()['rendered_generation'], generation)

    @pytest.mark.skip(reason=_C3D)
    def test_early_html_matches_native_output_before_doctree_acknowledgement(self):
        self.seed()
        old_doctree = self.doctree.read_bytes()
        old_environment = self.environment.read_bytes()
        old_generation = self.state()['rendered_generation']
        unrelated = fingerprint(self.html('y'))
        job = self.change('Nội dung mới & ảnh.')

        self.assertEqual(self.render(observe=True), 0)

        early_html = (self.observation / 'x.html').read_bytes()
        self.assertIn('Nội dung mới &amp; ảnh.'.encode(), early_html)
        self.assertEqual(early_html, self.html().read_bytes())
        self.assertEqual(old_doctree, (self.observation / 'x.doctree').read_bytes())
        self.assertEqual(old_environment, (self.observation / 'environment.pickle').read_bytes())
        early_receipt = json.loads((self.observation / 'receipt.json').read_bytes())
        early_state = early_receipt[pending_invalidations.FIELD]
        self.assertEqual(early_state['rendered_generation'], old_generation)
        self.assertEqual(early_state['pending'], {'x': job.generation})
        self.assertEqual(self.state()['rendered_generation'], job.generation)
        self.assertEqual(pending_invalidations.ticket(self.cfg).documents, ())
        self.assertNotEqual(old_doctree, self.doctree.read_bytes())
        self.assertEqual(fingerprint(self.html('y')), unrelated)
        self.assertEqual((self.observation / 'source-opens.txt').read_text(encoding='utf-8'), '')
        self.assertEqual(self.last_reads, ['x'])

    def test_durable_render_without_fragment_opt_in(self):
        self.seed()
        job = self.change('Nội dung không bật thử nghiệm.')

        self.assertEqual(self.render(observe=True, opt_in=False), 0)

        self.assertFalse((self.observation / 'attempted').exists())
        self.assertIn('Nội dung không bật thử nghiệm.', self.html().read_text(encoding='utf-8'))
        self.assertEqual(self.state()['rendered_generation'], job.generation)

    @pytest.mark.skip(reason=_C3D)
    def test_process_exit_after_publication_keeps_native_reconciliation_pending(self):
        self.seed()
        old_doctree = self.doctree.read_bytes()
        old_environment = self.environment.read_bytes()
        old_generation = self.state()['rendered_generation']
        job = self.change('Nội dung cần phục hồi.')
        pending = pending_invalidations.ticket(self.cfg)

        self.assertEqual(self.render(observe=True, mode='abort-after-fragment'), 83)
        early_html = (self.observation / 'x.html').read_bytes()
        self.assertIn('Nội dung cần phục hồi.'.encode(), early_html)
        self.assertEqual(self.html().read_bytes(), early_html)
        self.assertEqual(self.last_reads, [])
        self.assertEqual(self.doctree.read_bytes(), old_doctree)
        self.assertEqual(self.environment.read_bytes(), old_environment)
        self.assertEqual(self.state()['rendered_generation'], old_generation)
        self.assertEqual(pending_invalidations.ticket(self.cfg), pending)

        self.assertEqual(self.render(), 0)
        self.assertEqual(self.html().read_bytes(), early_html)
        self.assertNotEqual(self.doctree.read_bytes(), old_doctree)
        self.assertEqual(pending_invalidations.ticket(self.cfg).documents, ())
        self.assertEqual(self.state()['rendered_generation'], job.generation)

    @pytest.mark.skip(reason=_C3D)
    def test_markup_uses_native_rendering(self):
        self.seed()
        job = self.change('*Nội dung có định dạng.*')

        self.assertEqual(self.render(observe=True), 0)

        self.assert_fallback(job.generation)
        self.assertIn('<em>Nội dung có định dạng.</em>', self.html().read_text(encoding='utf-8'))

    @pytest.mark.skip(reason=_C3D)
    def test_duplicate_paragraphs_use_native_rendering(self):
        self.seed(repeated=True)
        job = self.change('Nội dung lặp lại.')

        self.assertEqual(self.render(observe=True), 0)

        self.assert_fallback(job.generation)
        self.assertEqual(self.html().read_text(encoding='utf-8').count('Nội dung lặp lại.'), 2)

    @pytest.mark.skip(reason=_C3D)
    def test_resolved_class_and_matching_raw_html_cannot_seed_a_fragment(self):
        self.seed(extra_settings=(
            '\nobserve_setup = setup\n'
            'def setup(app):\n'
            '    observe_setup(app)\n'
            '    def decorate_resolved_paragraph(app, doctree, docname):\n'
            '        if docname != "x":\n'
            '            return\n'
            '        from docutils import nodes\n'
            '        paragraph = next(node for node in doctree.findall(nodes.paragraph)\n'
            '                         if node.rawsource == "Plain text.")\n'
            '        paragraph["classes"].append("resolved-translation")\n'
            '        aside = "<aside><p>Nội dung trước.</p>\\n</aside>"\n'
            '        parent = paragraph.parent\n'
            '        parent.insert(parent.index(paragraph) + 1, nodes.raw("", aside, format="html"))\n'
            '    app.connect("doctree-resolved", decorate_resolved_paragraph)\n'
        ))
        seeded = json.loads(self.receipt.read_bytes())
        html = self.html().read_text(encoding='utf-8')
        self.assertIn('<p class="resolved-translation">Nội dung trước.</p>', html)
        self.assertEqual(html.count('<p>Nội dung trước.</p>\n'), 1)
        job = self.change('Nội dung mới.')

        self.assertEqual(self.render(observe=True), 0)

        self.assert_fallback(job.generation)
        self.assertNotIn(pending_invalidations.FRAGMENT_BASE, seeded)
        self.assertNotIn(pending_invalidations.FRAGMENT_BASE, json.loads(self.receipt.read_bytes()))
        html = self.html().read_text(encoding='utf-8')
        self.assertIn('<p class="resolved-translation">Nội dung mới.</p>', html)
        self.assertIn('<aside><p>Nội dung trước.</p>\n</aside>', html)

    @pytest.mark.skip(reason=_C3D)
    def test_same_msgid_in_title_and_paragraph_uses_native_rendering(self):
        source = self.src / 'x.rst'
        source.write_text('Plain text.\n===========\n\nPlain text.\n', encoding='utf-8')
        self.source_before['x.rst'] = fingerprint(source)
        self.catalog.get('Plain text.').locations.insert(0, ('manual/x.rst', 1))
        self.write()
        self.seed()
        self.assertNotIn(pending_invalidations.FRAGMENT_BASE, json.loads(self.receipt.read_bytes()))
        job = self.change('Nội dung mới.')

        self.assertEqual(self.render(observe=True), 0)

        self.assert_fallback(job.generation)
        html = self.html().read_text(encoding='utf-8')
        self.assertIn('<h1>Nội dung mới.', html)
        self.assertIn('<p>Nội dung mới.</p>', html)

    @pytest.mark.skip(reason=_C3D)
    def test_changed_rst_uses_native_rendering(self):
        self.seed()
        job = self.change('Nội dung mới.')
        with (self.src / 'x.rst').open('a', encoding='utf-8') as source:
            source.write('\nNew source paragraph.\n')

        self.assertEqual(self.render(observe=True), 0)

        self.assert_fallback(job.generation)
        html = self.html().read_text(encoding='utf-8')
        self.assertIn('Nội dung mới.', html)
        self.assertIn('New source paragraph.', html)

    @pytest.mark.skip(reason=_C3D)
    def test_unverified_html_uses_native_rendering(self):
        self.seed()
        job = self.change('Nội dung mới.')
        target = self.html()
        html = target.read_bytes()
        target.write_bytes(html.replace(b'</body>', b'<!-- external edit -->\n</body>'))
        self.assertNotEqual(target.read_bytes(), html)

        self.assertEqual(self.render(observe=True), 0)

        self.assert_fallback(job.generation)
        html = target.read_text(encoding='utf-8')
        self.assertIn('Nội dung mới.', html)
        self.assertNotIn('external edit', html)
