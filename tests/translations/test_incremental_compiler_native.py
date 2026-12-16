"""Exercise the managed compiler against Babel, gettext and durable generation state."""

import json
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_stage7b_identity_native as base
from common.constants import ENV_LIVEHTML_MIHR, ENV_MIHR_MULTIDOC
from shared_resource_only_preview import MARKER
from translations import compiler_receipt as receipts
from translations import fragment_owners
from translations import pending_invalidations as pending
from translations import smart_mo_compile as compiler
from translations.incremental_compiler import IncrementalCompiler

MULTIDOC_FLAGS = {ENV_LIVEHTML_MIHR: '1', ENV_MIHR_MULTIDOC: '1'}


class IncrementalCompilerTests(unittest.TestCase):
    write = base.NativeIdentityTests.write
    compile = base.NativeIdentityTests.compile
    mo = base.NativeIdentityTests.mo
    mo_state = base.NativeIdentityTests.mo_state
    translations = base.NativeIdentityTests.translations

    def make_catalog(self):
        catalog = base.NativeIdentityTests.make_catalog(self)
        for index in range(51):
            catalog.add(f'Paragraph {index:02}', f'Original text {index:02}',
                        locations=[('manual/x.rst', index + 10)])
        return catalog

    def setUp(self):
        base.NativeIdentityTests.setUp(self)
        self.compile()
        (self.config.build_root / MARKER).touch()
        ticket = pending.ticket(self.cfg)
        pending.acknowledge(self.cfg, ticket, ticket.documents, success=True)
        self.old_source = self.po.read_bytes()
        self.old_cache = self.cfg.cache_path.read_bytes()
        self.fast = IncrementalCompiler(self.cfg)
        self.assertTrue(self.fast.prime())

    def receipt(self):
        return json.loads(receipts.receipt_path(self.cfg).read_bytes())

    def change(self, translation):
        self.catalog.get('Plain text.').string = translation
        self.write()

    def test_contextual_rapid_saves_retain_latest_generation(self):
        untouched = base.fingerprint(self.mo('y'))
        self.catalog.get('Add', context='Brush').string = 'New brush text'
        self.write()
        first = self.fast.compile()
        self.assertIsNotNone(first)
        self.assertEqual(self.cfg.cache_path.read_bytes(), self.old_cache)
        self.assertEqual(pending.ticket(self.cfg).documents, ('x', 'z'))
        with self.assertRaisesRegex(RuntimeError, 'still needs its cache projection'):
            pending.ticket(self.cfg, require_persisted_cache=True)
        self.assertEqual(self.translations('x').pgettext('Brush', 'Add'), 'New brush text')
        self.assertEqual(self.translations('z').pgettext('Brush', 'Add'), 'New brush text')
        self.assertEqual(self.translations('x').pgettext('', 'Add'), 'empty-context')

        self.po.write_bytes(self.old_source)
        last = self.fast.compile()
        self.assertIsNotNone(last)
        self.assertGreater(last.generation, first.generation)
        self.assertFalse(first.persist())
        self.assertEqual(self.translations('x').pgettext('Brush', 'Add'), 'brush')
        ticket = pending.ticket(self.cfg)
        self.assertTrue(pending.acknowledge(self.cfg, ticket, ticket.documents, success=True))
        previous = self.receipt()[pending.FIELD]
        self.assertTrue(last.persist())
        self.assertEqual(pending.ticket(self.cfg, require_persisted_cache=True).documents, ())
        self.assertEqual(self.receipt()[pending.FIELD], previous)
        self.assertNotIn(receipts.CACHE_DEFERRED, self.receipt())
        self.assertEqual(base.fingerprint(self.mo('y')), untouched)
        self.assertEqual(self.cfg.snapshot_path.read_bytes(), self.old_source)

    def test_grouped_noncontiguous_save_and_restore_publish_one_shard(self):
        baseline = self.mo_state()
        chosen = (0, 1, 3, 8, 14, 50)
        changed = self.old_source
        expected = {}
        for index in chosen:
            key = f'Paragraph {index:02}'
            before = f'Original text {index:02}'
            after = f'Đã cập nhật văn bản {index:02} {"é" * index}'
            changed = changed.replace(before.encode(), after.encode(), 1)
            expected[key] = after
        self.po.write_bytes(changed)
        with patch.object(compiler, '_write_shard_if_changed', wraps=compiler._write_shard_if_changed) as writes:
            edit = self.fast.compile()
            self.assertIsNotNone(edit)
            self.assertEqual(writes.call_count, 1)
        current = self.receipt()
        self.assertEqual(current['planned_shards'], ['x'])
        self.assertEqual(current['mo_shards']['modified'], ['x'])
        actual = {row['identity']: row['after'] for row in current['changed_effective_translations']}
        self.assertEqual(actual, expected)
        shard = self.translations('x')
        self.assertEqual({key: shard.gettext(key) for key in expected}, expected)
        self.assertEqual(pending.ticket(self.cfg).documents, ('x',))
        self.assertTrue(edit.persist())
        native = compiler.load_po(str(self.po))
        index = compiler._index_messages_by_id(native)
        shard = compiler._build_doc_shard(native, edit.payload['doc_to_msgids']['x'], index)
        self.assertEqual(self.mo('x').read_bytes(), compiler._serialize_catalog_to_bytes(shard))

        self.po.write_bytes(self.old_source)
        restored = self.fast.compile()
        self.assertIsNotNone(restored)
        self.assertGreater(restored.generation, edit.generation)
        self.assertFalse(edit.persist())
        self.assertTrue(restored.persist())
        self.assertEqual(self.mo_state()['x.mo'][-1], baseline['x.mo'][-1])
        self.assertEqual(self.mo_state()['y.mo'], baseline['y.mo'])
        self.assertEqual(self.mo_state()['z.mo'], baseline['z.mo'])

    def test_fifty_changes_compile_and_fifty_one_fall_back(self):
        changed = self.old_source.replace(b'msgstr "Original text', b'msgstr "Translation', 50)
        self.po.write_bytes(changed)
        job = self.fast.compile()
        self.assertIsNotNone(job)
        self.assertEqual(self.receipt()['changed_effective_translation_count'], 50)
        self.assertEqual(self.receipt()['planned_shards'], ['x'])
        self.assertTrue(job.persist())

        # The next generation changes all 51 translations relative to the first.
        self.po.write_bytes(self.old_source.replace(b'msgstr "Original text', b'msgstr "New text'))
        receipt_before, shards_before = self.receipt(), self.mo_state()
        self.assertIsNone(self.fast.compile())
        self.assertEqual(self.receipt(), receipt_before)
        self.assertEqual(self.mo_state(), shards_before)

    def test_group_spanning_documents_or_mixed_with_flags_falls_back(self):
        first_change = self.old_source.replace(b'Original text 00', b'Group member')
        for candidate in (
            first_change.replace(b'msgstr "strip"', b'msgstr "Changed strip"'),
            first_change.replace(b'msgid "Paragraph 04"', b'#, fuzzy\nmsgid "Paragraph 04"'),
        ):
            self.assertTrue(self.fast.prime())
            self.po.write_bytes(candidate)
            receipt_before, shards_before = self.receipt(), self.mo_state()
            with patch.dict('os.environ', {ENV_MIHR_MULTIDOC: '0'}):
                self.assertIsNone(self.fast.compile())
            self.assertEqual(self.receipt(), receipt_before)
            self.assertEqual(self.mo_state(), shards_before)
            self.po.write_bytes(self.old_source)
            self.compile()

    def test_multidoc_save_records_shared_and_repeated_ownership(self):
        shared = self.catalog.get('Add', context='Brush')
        shared.locations.append(('manual/x.rst', 8))
        self.write()
        self.compile()
        self.assertTrue(self.fast.prime())
        shared.string = 'Nút Thêm Thay Đổi'
        self.catalog.get('Plain text.').string = 'Page X translation'
        self.catalog.get('Add', context='Strip').string = 'Page Y translation'
        self.write()

        with (patch.dict('os.environ', MULTIDOC_FLAGS),
              patch.object(compiler, '_write_shard_if_changed', wraps=compiler._write_shard_if_changed) as writes):
            job = self.fast.compile()
        self.assertIsNotNone(job)
        self.assertEqual([call.args[0].stem for call in writes.call_args_list], ['x', 'y', 'z'])
        state = self.receipt()
        expected = {'Nút Thêm Thay Đổi': ['x', 'z'], 'Page X translation': ['x'], 'Page Y translation': ['y']}
        self.assertEqual({row['after']: row['documents'] for row in state['changed_effective_translations']},
                         expected)
        self.assertEqual(state['planned_shards'], ['x', 'y', 'z'])
        self.assertEqual(pending.ticket(self.cfg).documents, ('x', 'y', 'z'))
        self.assertEqual(state[receipts.PENDING_MO],
                         {doc: receipts.input_signature(self.mo(doc)) for doc in ('x', 'y', 'z')})
        native = compiler.load_po(str(self.po))
        native_messages = compiler._index_messages_by_id(native)
        for doc in ('x', 'y', 'z'):
            identities = job.payload['doc_to_msgids'][doc]
            shard = compiler._build_doc_shard(native, identities, native_messages)
            self.assertEqual(self.mo(doc).read_bytes(), compiler._serialize_catalog_to_bytes(shard))
        self.assertTrue(job.persist())
        ticket = pending.ticket(self.cfg)
        self.assertTrue(pending.acknowledge(self.cfg, ticket, ticket.documents, success=True))
        shared.string = 'Second shared update'
        self.write()
        with patch.dict('os.environ', MULTIDOC_FLAGS):
            self.assertIsNotNone(self.fast.compile())
        state = self.receipt()
        self.assertEqual(state['changed_effective_translation_count'], 1)
        self.assertEqual(state['changed_effective_translations'][0]['documents'], ['x', 'z'])
        self.assertEqual(state['planned_shards'], ['x', 'z'])

    def test_multidoc_included_fragment_uses_verified_owners(self):
        fragment = self.src/'shared.rst.frag'
        fragment.write_text('Shared paragraph.\n', encoding='utf-8')
        for doc in ('x', 'y'):
            path = self.src/(doc + '.rst')
            with path.open('a', encoding='utf-8') as stream:
                stream.write('\n.. include:: shared.rst.frag\n')
        self.source_before = {path.name: base.fingerprint(path) for path in self.src.glob('*.rst')}
        self.cfg.doctree_dir.mkdir(parents=True, exist_ok=True)
        receipts.durable_json(self.cfg.doctree_dir / fragment_owners.FILENAME, {'shared.rst.frag': ['x', 'y']})
        self.catalog.add('Shared paragraph.', 'Shared A', locations=[('manual/shared.rst.frag', 1)])
        self.write()
        self.compile()
        initial = pending.ticket(self.cfg)
        self.assertTrue(pending.acknowledge(self.cfg, initial, initial.documents, success=True))
        self.assertTrue(self.fast.prime())
        unrelated = base.fingerprint(self.mo('z'))
        self.catalog.get('Shared paragraph.').string = 'Shared B'
        self.catalog.get('Paragraph 00').string = 'Distinct page X'
        self.write()
        with (patch.dict('os.environ', MULTIDOC_FLAGS),
              patch.object(fragment_owners, 'discover', side_effect=AssertionError('unexpected RST walk'))):
            job = self.fast.compile()
        self.assertIsNotNone(job)
        self.assertEqual(self.receipt()['planned_shards'], ['x', 'y'])
        self.assertEqual(self.translations('x').gettext('Shared paragraph.'), 'Shared B')
        self.assertEqual(self.translations('y').gettext('Shared paragraph.'), 'Shared B')
        self.assertEqual(self.translations('x').gettext('Paragraph 00'), 'Distinct page X')
        self.assertEqual(base.fingerprint(self.mo('z')), unrelated)
        self.assertTrue(job.persist())

    def test_multidoc_rejects_a_changed_shard_from_an_earlier_pending_document(self):
        self.catalog.get('Plain text.').string = 'Grouped X'
        self.catalog.get('Add', context='Strip').string = 'Grouped Y'
        self.write()
        with patch.dict('os.environ', MULTIDOC_FLAGS):
            job = self.fast.compile()
            self.assertIsNotNone(job)
            y = self.mo('y')
            replacement = y.with_suffix('.replacement')
            replacement.write_bytes(y.read_bytes())
            replacement.replace(y)
            self.change('Next X')
            previous = self.receipt()
            self.assertIsNone(self.fast.compile())
            self.assertEqual(self.receipt(), previous)
            self.compile()
        self.assertIn('y', self.receipt()['affected_documents'])
        self.assertEqual(self.translations('x').gettext('Plain text.'), 'Next X')

    def test_new_source_rejects_persistence_before_next_compile(self):
        self.change('Generation B')
        job = self.fast.compile()
        self.assertIsNotNone(job)
        self.change('Generation C')
        self.assertFalse(job.persist())
        self.assertEqual(self.cfg.cache_path.read_bytes(), self.old_cache)
        self.assertTrue(self.receipt()[receipts.CACHE_DEFERRED])
        newer = self.fast.compile()
        self.assertIsNotNone(newer)
        self.assertTrue(newer.persist())
        self.assertEqual(self.translations('x').gettext('Plain text.'), 'Generation C')

    def test_plural_update_preserves_gettext_identity_and_flags(self):
        message = self.catalog.get(('item', 'items'), context='Count')
        message.string = ('one different item', 'many different items')
        self.write()
        job = self.fast.compile()
        self.assertIsNotNone(job)
        self.assertEqual(pending.ticket(self.cfg).documents, ('y',))
        self.assertEqual(self.translations('y').npgettext('Count', 'item', 'items', 2),
                         'many different items')
        self.assertTrue(job.persist())
        message.flags.add('fuzzy')
        self.write()
        previous = self.receipt()
        self.assertIsNone(self.fast.compile())
        self.assertEqual(self.receipt(), previous)
        self.compile()
        self.assertEqual(self.translations('y').npgettext('Count', 'item', 'items', 2), 'items')

    def test_missing_deferred_cache_recovers_without_purging_environment(self):
        self.change('Generation B')
        self.assertIsNotNone(self.fast.compile())
        environment = self.cfg.doctree_dir / 'environment.pickle'
        environment.parent.mkdir(parents=True, exist_ok=True)
        environment.write_bytes(b'previous Sphinx environment')
        self.cfg.cache_path.unlink()
        self.po.write_bytes(self.old_source)
        self.compile()
        self.assertEqual(environment.read_bytes(), b'previous Sphinx environment')
        self.assertEqual(self.translations('x').gettext('Plain text.'), 'Nội dung thử.')

    def test_reference_change_falls_back_without_publishing_receipt(self):
        self.catalog.get('Plain text.').locations = [('manual/y.rst', 4)]
        self.change('Moved reference')
        previous = self.receipt()
        self.assertIsNone(self.fast.compile())
        self.assertEqual(self.receipt(), previous)
        self.compile()
        self.assertEqual(self.translations('y').gettext('Plain text.'), 'Moved reference')

    def test_process_death_recovers_after_each_compiler_boundary(self):
        child = '''
import os, sys
sys.path.insert(0, sys.argv[1])
from common.build_config import MultiLanguageBuildConfig
from translations import pending_invalidations as pending, smart_mo_compile as compiler
from translations.incremental_compiler import IncrementalCompiler
from pathlib import Path
cfg = compiler.ShardRunConfig.from_build_config(
    MultiLanguageBuildConfig.from_inputs(Path(sys.argv[2]), languages=['vi'],
                                         build_root='build', no_intersphinx=True), 'vi')
fast = IncrementalCompiler(cfg)
assert fast.prime()
edited = cfg.po_path.read_bytes().replace('Nội dung thử.'.encode(), b'Generation B')
edited = edited.replace(b'Original text 04', b'Grouped generation B')
if sys.argv[4] == 'multidoc':
    edited = edited.replace(b'msgstr "strip"', b'msgstr "Y would be changed"')
cfg.po_path.write_bytes(edited)
boundary = sys.argv[3]
write = compiler._write_shard_if_changed
def interrupt(*args, **kwargs):
    if boundary == 'before_mo':
        os._exit(75)
    result = write(*args, **kwargs)
    if boundary == 'after_mo':
        os._exit(75)
    return result
compiler._write_shard_if_changed = interrupt
assert fast.compile() is not None
if boundary == 'render_ack':
    ticket = pending.ticket(cfg)
    assert pending.acknowledge(cfg, ticket, ticket.documents, success=True)
os._exit(75)
'''
        cases = [(boundary, 'grouped') for boundary in ('before_mo', 'after_mo', 'compiled_receipt', 'render_ack')]
        cases.append(('after_mo', 'multidoc'))
        for boundary, scope in cases:
            flags = MULTIDOC_FLAGS if scope == 'multidoc' else {ENV_MIHR_MULTIDOC: '0'}
            with self.subTest(boundary=boundary, scope=scope), patch.dict('os.environ', flags):
                result = subprocess.run(
                    [sys.executable, '-B', '-c', child, str(base.REPO / 'tools'), str(self.root), boundary, scope],
                    check=False, timeout=20, capture_output=True, text=True)
                self.assertEqual(result.returncode, 75, result.stderr)
                self.assertEqual(self.cfg.cache_path.read_bytes(), self.old_cache)
                if scope == 'multidoc':
                    state = self.receipt()
                    self.assertEqual(state['status'], 'prepared')
                    self.assertEqual(state['planned_shards'], ['x', 'y'])
                    self.assertEqual(self.translations('y').pgettext('Strip', 'Add'), 'strip')
                if boundary != 'before_mo':
                    self.assertEqual(self.translations('x').gettext('Plain text.'), 'Generation B')
                    self.assertEqual(self.translations('x').gettext('Paragraph 04'), 'Grouped generation B')
                self.po.write_bytes(self.old_source)
                untouched = base.fingerprint(self.mo('y'))
                self.compile()
                self.assertEqual(self.translations('x').gettext('Plain text.'), 'Nội dung thử.')
                self.assertEqual(self.translations('x').gettext('Paragraph 04'), 'Original text 04')
                self.assertEqual(base.fingerprint(self.mo('y')), untouched)
                self.assertNotIn(receipts.CACHE_DEFERRED, self.receipt())
                self.old_cache = self.cfg.cache_path.read_bytes()
                ticket = pending.ticket(self.cfg)
                if scope == 'multidoc':
                    self.assertEqual(ticket.documents, ('x', 'y'))
                self.assertTrue(pending.acknowledge(self.cfg, ticket, ticket.documents, success=True))
