"""Native coverage of the opt-in durable render acknowledgement gate.

Since CP8 C3c every durable render takes the one MIHR proof
(``MultiDocumentProof``); the single-document lane retired in C3d.
:class:`NativeMIHRReconciliationTests` runs it with no lane switch
(paragraph-table locator); the subclasses at the end of the module set the
multi lane's switches (``lane``) for each element locator and keep every
assertion. The three collapse into one when C3e removes the lane switches.
"""

from dataclasses import asdict
import json
from pathlib import Path
import os
import pickle
import unittest
from unittest.mock import patch

from sphinx.application import ENV_PICKLE_FILENAME

import test_render_acknowledgement_native as native
from common.constants import ENV_LIVEHTML_MIHR, ENV_MIHR_MARKERS
from common.durability import file_version
from test_gettext_identity_native import fingerprint
from test_mihr_one_document_native import LANE_FLAGS, MARKERS, PARAGRAPH_TABLE
from translations.compiler_receipt import input_signature
from translations.mihr_keys import InputKey, OutputKey, ProofKey
from translations.environment_authority import source_versions
from translations.mihr_reconciliation import PROOF_FILE, incremental_changes
from translations.pending_invalidations import render_lock, render_snapshot_locked, ticket
from translations.render_acknowledgement import (
    MIHR_DURABLE_RENDER,
    RENDER_PROOF_ENV,
    run_sphinx,
    write_ticket,
)


class NativeMIHRReconciliationTests(unittest.TestCase):
    # Environment switches of the lane under test, set for the whole test (compiler and renderer).
    lane = {}
    make_catalog = native.NativeRenderTests.make_catalog
    write = native.NativeRenderTests.write
    mo = native.NativeRenderTests.mo
    html = native.NativeRenderTests.html
    state = native.NativeRenderTests.state

    def setUp(self):
        switches = patch.dict(os.environ, self.lane)
        switches.start()
        self.addCleanup(switches.stop)
        native.NativeRenderTests.setUp(self)
        self.include = self.src / 'details.inc'
        self.include.write_text('Original include text.\n', encoding='utf-8')
        with (self.src / 'x.rst').open('a', encoding='utf-8') as source:
            source.write('\n.. include:: details.inc\n')
        self.source_before = {path.name: fingerprint(path) for path in self.src.glob('*.rst')}
        self.compile()
        self.assertEqual(native.NativeRenderTests.render(self), 0)
        self.stale_shard = self.mo('x').read_bytes()
        self.previous_generation = self.state()['rendered_generation']
        self.assertFalse(self.state()['pending'])
        self.catalog.get('Plain text.').string = 'Nội dung mới B.'
        self.write()
        self.compile()
        self.pending = ticket(self.cfg)
        self.assertEqual(self.pending.documents, ('x',))

    def compile(self):
        with patch.dict(os.environ, {ENV_LIVEHTML_MIHR: '1'}):
            return native.NativeRenderTests.compile(self)

    def render(self, *, mode='normal', after_child=None):
        def guarded(config, code, argv, env, run, *, require_complete):
            return run_sphinx(config, code, argv, {**env, MIHR_DURABLE_RENDER: '1'}, run,
                              require_complete=require_complete)

        with patch.object(native, 'run_sphinx', guarded):
            return native.NativeRenderTests.render(self, mode=mode, after_child=after_child,
                                                   prioritize=True, require_complete=True)

    def assert_pending(self, expected):
        self.assertEqual(ticket(self.cfg), expected)
        self.assertEqual(self.state()['rendered_generation'], self.previous_generation)

    def test_native_html_and_doctree_complete_current_generation(self):
        self.assertEqual(self.render(), 0)
        self.assertEqual(ticket(self.cfg).documents, ())
        self.assertEqual(self.state()['rendered_generation'], self.pending.generation)
        self.assertIn('Nội dung mới B.', self.html().read_text(encoding='utf-8'))
        doctree = pickle.loads((self.cfg.doctree_dir / 'x.doctree').read_bytes())
        self.assertIn('Nội dung mới B.', doctree.astext())
        self.assertEqual(self.last_reads, ['x'])
        self.assertEqual(self.last_doctrees, ['x.doctree'])

    def test_html_only_child_success_cannot_acknowledge(self):
        def render_html_only(argv, env, *, check):
            proof = Path(env[RENDER_PROOF_ENV])
            self.html().write_text('<p>Nội dung mới B.</p>', encoding='utf-8')
            write_ticket(proof, self.pending)
            (proof / '0').touch()
            return 0

        with self.assertRaises(RuntimeError):
            run_sphinx(self.config, 'vi', [], {MIHR_DURABLE_RENDER: '1'}, render_html_only,
                       require_complete=True)
        self.assert_pending(self.pending)
        self.assertIn('Nội dung mới B.', self.html().read_text(encoding='utf-8'))

    def test_environment_lost_after_native_html_cannot_acknowledge(self):
        environment = self.cfg.doctree_dir / ENV_PICKLE_FILENAME

        def remove_environment():
            self.assertIn('Nội dung mới B.', self.html().read_text(encoding='utf-8'))
            environment.unlink()

        with self.assertRaises(RuntimeError):
            self.render(after_child=remove_environment)
        self.assert_pending(self.pending)

    def test_native_process_interrupt_after_html_cannot_acknowledge(self):
        with (self.src / 'conf.py').open('a', encoding='utf-8') as conf:
            conf.write(
                '\noriginal_setup = setup\n'
                'def setup(app):\n'
                '    original_setup(app)\n'
                '    def interrupt_after_html(app, exception):\n'
                '        if exception is None and os.getenv("FIXTURE_RENDER_MODE") == "after-html":\n'
                '            os._exit(87)\n'
                '    app.connect("build-finished", interrupt_after_html, priority=998)\n'
            )

        self.assertEqual(self.render(mode='after-html'), 87)
        self.assertIn('Nội dung mới B.', self.html().read_text(encoding='utf-8'))
        self.assert_pending(self.pending)
        self.assertEqual(self.render(), 0)
        self.assertEqual(ticket(self.cfg).documents, ())

    def test_native_sync_failure_after_html_cannot_acknowledge(self):
        with (self.src / 'conf.py').open('a', encoding='utf-8') as conf:
            conf.write(
                '\noriginal_setup = setup\n'
                'def setup(app):\n'
                '    original_setup(app)\n'
                '    def fail_sync_after_html(app, exception):\n'
                '        if exception is None and os.getenv("FIXTURE_RENDER_MODE") == "fail-sync":\n'
                '            def failed_sync(fd):\n'
                '                raise OSError("injected render artifact sync failure")\n'
                '            os.fsync = failed_sync\n'
                '    app.connect("build-finished", fail_sync_after_html, priority=998)\n'
            )

        with self.assertRaisesRegex(RuntimeError, 'Missing or invalid durable MIHR document state proof'):
            self.render(mode='fail-sync')
        self.assertIn('Nội dung mới B.', self.html().read_text(encoding='utf-8'))
        self.assert_pending(self.pending)

    def test_old_single_document_proof_is_refused_and_the_page_renders_natively(self):
        """N2 (CP8 C3c): a proof in the retired single-document format is refused; native Sphinx renders the page.

        The proof is what the single-document lane wrote (no ``format`` field)
        for the current ticket, inputs, sources and outputs, so that lane's
        acknowledgement would have accepted it. The one MIHR proof refuses it
        as an invalid proof and the ticket stays pending; the native retry
        (the coordinator's, here a durable render) renders and acknowledges it.
        """
        def render_with_old_proof(argv, env, *, check):
            proof = Path(env[RENDER_PROOF_ENV])
            self.html().write_text('<p>Nội dung mới B.</p>', encoding='utf-8')
            write_ticket(proof, self.pending)
            (proof / '0').touch()
            with render_lock(self.cfg):
                receipt, _ = render_snapshot_locked(self.cfg)
            inputs = {InputKey.PO.value: input_signature(self.cfg.po_path),
                      InputKey.MO.value: file_version(self.cfg.shard_lc_dir / 'x.mo'),
                      InputKey.CHANGES.value: incremental_changes(receipt)}
            outputs = {OutputKey.HTML.value: file_version(self.html()),
                       OutputKey.DOCTREE.value: file_version(self.cfg.doctree_dir / 'x.doctree'),
                       OutputKey.ENVIRONMENT.value: file_version(self.cfg.doctree_dir / ENV_PICKLE_FILENAME)}
            sources = source_versions(self.src, ['x.rst', 'details.inc'])
            (proof / PROOF_FILE).write_text(json.dumps({
                ProofKey.FRAGMENT_BASE.value: None, ProofKey.TICKET.value: asdict(self.pending),
                ProofKey.INPUTS.value: inputs, ProofKey.SOURCES.value: sources,
                ProofKey.OUTPUTS.value: outputs, ProofKey.DEPENDENT_HTML.value: {},
            }), encoding='utf-8')
            return 0

        with self.assertRaisesRegex(RuntimeError, 'Missing or invalid durable MIHR document state proof'):
            run_sphinx(self.config, 'vi', [], {MIHR_DURABLE_RENDER: '1'}, render_with_old_proof,
                       require_complete=True)
        self.assert_pending(self.pending)
        self.assertEqual(self.render(), 0)
        self.assertEqual(ticket(self.cfg).documents, ())
        self.assertEqual(self.state()['rendered_generation'], self.pending.generation)
        self.assertEqual(self.last_doctrees, ['x.doctree'])
        self.assertIn('Nội dung mới B.', self.html().read_text(encoding='utf-8'))

    def test_corrupt_managed_mo_cannot_acknowledge(self):
        shard = self.mo('x')
        shard.write_bytes(b'Invalid gettext catalog')

        self.assertEqual(self.render(mode='invalid-mo'), 2)
        self.assert_pending(self.pending)
        self.assertNotIn('Nội dung mới B.', self.html().read_text(encoding='utf-8'))

        self.compile()
        repaired = ticket(self.cfg)
        self.assertIn('x', repaired.documents)
        self.assertEqual(self.render(), 0)
        self.assertIn('Nội dung mới B.', self.html().read_text(encoding='utf-8'))
        self.assertEqual(ticket(self.cfg).documents, ())
        self.assertEqual(self.state()['rendered_generation'], repaired.generation)

    def test_valid_mo_from_previous_generation_requires_compiler_recovery(self):
        self.mo('x').write_bytes(self.stale_shard)
        self.assertEqual(self.render(mode='invalid-mo'), 2)
        self.assert_pending(self.pending)

        self.compile()
        self.assertNotEqual(self.mo('x').read_bytes(), self.stale_shard)
        self.assertEqual(self.render(), 0)
        self.assertIn('Nội dung mới B.', self.html().read_text(encoding='utf-8'))
        self.assertEqual(ticket(self.cfg).documents, ())

    def test_missing_environment_with_include_has_safe_native_retry(self):
        (self.cfg.doctree_dir / ENV_PICKLE_FILENAME).unlink()
        with self.assertRaisesRegex(RuntimeError, 'Missing or invalid durable MIHR document state proof'):
            self.render()
        self.assert_pending(self.pending)
        self.assertEqual(self.render(), 0)
        self.assertEqual(ticket(self.cfg).documents, ())

    def test_dependent_html_write_failure_preserves_pending_ticket(self):
        with (self.src / 'x.rst').open('a', encoding='utf-8') as source:
            source.write('\n.. toctree::\n\n   y\n')
        self.source_before = {path.name: fingerprint(path) for path in self.src.glob('*.rst')}
        self.catalog.add('Y', 'Tiêu đề cũ', locations=[('manual/y.rst', 1)])
        self.write()
        self.compile()
        self.assertEqual(native.NativeRenderTests.render(self), 0)
        self.stale_shard = self.mo('x').read_bytes()
        self.previous_generation = self.state()['rendered_generation']
        self.assertIn('Tiêu đề cũ', self.html().read_text(encoding='utf-8'))

        self.catalog.get('Y').string = 'Tiêu đề mới'
        self.write()
        self.compile()
        pending = ticket(self.cfg)
        self.assertEqual(pending.documents, ('y',))
        conf = self.src / 'conf.py'
        original_settings = conf.read_text(encoding='utf-8')
        with conf.open('a', encoding='utf-8') as settings:
            settings.write(
                '\noriginal_setup = setup\n'
                'def setup(app):\n'
                '    original_setup(app)\n'
                '    def fail_parent_write(app, page, template, context, tree):\n'
                '        if page == "x":\n'
                '            from pathlib import Path\n'
                '            original_write = Path.write_text\n'
                '            def write(path, *args, **kwargs):\n'
                '                if path == app.builder.get_output_path("x"):\n'
                '                    raise OSError("injected dependent page write failure")\n'
                '                return original_write(path, *args, **kwargs)\n'
                '            Path.write_text = write\n'
                '    app.connect("html-page-context", fail_parent_write)\n'
            )

        with self.assertRaises(RuntimeError):
            self.render()
        self.assertEqual(self.page_order, ['y', 'x'])
        self.assert_pending(pending)
        self.assertIn('Tiêu đề mới', self.html('y').read_text(encoding='utf-8'))
        self.assertIn('Tiêu đề cũ', self.html().read_text(encoding='utf-8'))
        conf.write_text(original_settings, encoding='utf-8')

        self.assertEqual(self.render(), 0)
        self.assertIn('Tiêu đề mới', self.html().read_text(encoding='utf-8'))
        self.assertEqual(ticket(self.cfg).documents, ())
        self.assertEqual(self.state()['rendered_generation'], pending.generation)

    def test_doctree_disappears_after_child_returns(self):
        doctree = self.cfg.doctree_dir / 'x.doctree'
        with self.assertRaises(RuntimeError):
            self.render(after_child=doctree.unlink)
        self.assert_pending(self.pending)

    def test_stale_doctree_replaced_after_child_returns(self):
        doctree = self.cfg.doctree_dir / 'x.doctree'
        old_tree = doctree.read_bytes()

        def restore_old_doctree():
            self.assertNotEqual(doctree.read_bytes(), old_tree)
            doctree.write_bytes(old_tree)

        with self.assertRaises(RuntimeError):
            self.render(after_child=restore_old_doctree)
        self.assert_pending(self.pending)
        self.assertEqual(self.render(), 0)
        self.assertEqual(ticket(self.cfg).documents, ())
        restored_tree = pickle.loads(doctree.read_bytes())
        self.assertIn('Nội dung mới B.', restored_tree.astext())

    def test_po_changes_between_child_and_acknowledgement(self):
        def write_c():
            self.catalog.get('Plain text.').string = 'Nội dung mới C.'
            self.write()

        with self.assertRaises(RuntimeError):
            self.render(after_child=write_c)
        self.assert_pending(self.pending)

    def test_included_source_changes_between_child_and_acknowledgement(self):
        def edit_include():
            self.include.write_text('Updated include text.\n', encoding='utf-8')

        with self.assertRaises(RuntimeError):
            self.render(after_child=edit_include)
        self.assert_pending(self.pending)
        self.assertIn('Original include text.', self.html().read_text(encoding='utf-8'))
        self.assertEqual(self.render(), 0)
        self.assertIn('Updated include text.', self.html().read_text(encoding='utf-8'))
        self.assertEqual(ticket(self.cfg).documents, ())
        self.assertEqual(self.state()['rendered_generation'], self.pending.generation)

    def test_newer_compilation_between_child_and_acknowledgement(self):
        def compile_c():
            self.catalog.get('Plain text.').string = 'Nội dung mới C.'
            self.write()
            self.compile()

        with self.assertRaises(RuntimeError):
            self.render(after_child=compile_c)
        newer = ticket(self.cfg)
        self.assertGreater(newer.generation, self.pending.generation)
        self.assertEqual(newer.documents, self.pending.documents)
        self.assert_pending(newer)
        self.assertEqual(self.render(), 0)
        self.assertIn('Nội dung mới C.', self.html().read_text(encoding='utf-8'))
        self.assertEqual(ticket(self.cfg).documents, ())
        self.assertEqual(self.state()['rendered_generation'], newer.generation)


class MultiLaneParagraphTableReconciliationTests(NativeMIHRReconciliationTests):
    """The durable-proof gates on the multi lane (``MultiDocumentProof``), paragraph-table locator."""

    lane = {**dict.fromkeys(LANE_FLAGS, '1'), ENV_MIHR_MARKERS: PARAGRAPH_TABLE}


class MultiLaneMarkersReconciliationTests(MultiLaneParagraphTableReconciliationTests):
    """The durable-proof gates on the multi lane, marker locator."""

    lane = {**dict.fromkeys(LANE_FLAGS, '1'), ENV_MIHR_MARKERS: MARKERS}
