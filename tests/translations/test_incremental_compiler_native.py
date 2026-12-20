"""Exercise the managed compiler against Babel, gettext and durable generation state."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_gettext_identity_native as base
from common.constants import ENV_LIVEHTML_MIHR
from common import durability
from resources.prepared_tree import MARKER
from translations import compiler_receipt as receipts
from translations.compiler_keys import ReceiptField
from translations import compiler_recovery as recovery
from translations import fragment_owners
from translations import pending_invalidations as pending
from translations import smart_mo_compile as compiler
from translations.incremental_compiler import IncrementalCompiler

# MIHR tracks each change's documents (one to MAX_MIHR_DOCUMENTS); without it one message or one document.
MIHR_FLAGS = {ENV_LIVEHTML_MIHR: '1'}
MIHR_OFF = {ENV_LIVEHTML_MIHR: '0'}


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

    def test_mo_batch_syncs_each_directory_once_before_the_receipt(self):
        """Sync pruning: the MO files of one save are synced one by one, their directories once, then acknowledged."""
        from translations import incremental_compiler

        events = []
        sync_directory, finish = incremental_compiler.sync_directory, receipts.Receipt.finish
        directory = durability.sync_directory

        def record_directory(path):
            events.append(('directory', Path(path)))
            return sync_directory(path)

        def record_finish(receipt, *args, **kwargs):
            events.append(('finish', None))
            return finish(receipt, *args, **kwargs)

        self.catalog.get('Add', context='Brush').string = 'Batched brush text'
        self.write()
        with patch.object(incremental_compiler, 'sync_directory', record_directory), \
                patch.object(receipts.Receipt, 'finish', record_finish), \
                patch.object(durability, 'sync_directory',
                             side_effect=lambda path, **options: (events.append(('per-file', Path(path))),
                                                                  directory(path, **options))):
            self.assertIsNotNone(self.fast.compile())
        mo_directories = {self.mo('x').parent, self.mo('z').parent}
        batch = [path for kind, path in events if kind == 'directory']
        self.assertEqual(sorted(batch), sorted(mo_directories))  # x and z: each directory once
        self.assertNotIn(('per-file', self.mo('x').parent), events)
        self.assertLess(max(i for i, (kind, _) in enumerate(events) if kind == 'directory'),
                        events.index(('finish', None)))

    def test_mo_batch_syncs_the_directory_of_an_identical_target_too(self):
        """Review of 6248bd934: a retry that finds an identical MO still syncs its directory before the receipt."""
        from translations import incremental_compiler

        synced = []
        sync_directory = incremental_compiler.sync_directory
        self.catalog.get('Add', context='Brush').string = 'Retried brush text'
        self.write()
        write = compiler._write_shard_if_changed

        def already_written(target, body, **kwargs):
            # As after a kill between the rename and its directory sync: the
            # file already holds the new bytes, so no write happens.
            target.write_bytes(body)
            return write(target, body, **kwargs)

        with patch.object(compiler, '_write_shard_if_changed', already_written), \
                patch.object(incremental_compiler, 'sync_directory',
                             side_effect=lambda path: (synced.append(Path(path)), sync_directory(path))):
            self.assertIsNotNone(self.fast.compile())
        self.assertIn(self.mo('x').parent, synced)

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
        previous = self.receipt()[ReceiptField.INVALIDATION_STATE]
        self.assertTrue(last.persist())
        self.assertEqual(pending.ticket(self.cfg, require_persisted_cache=True).documents, ())
        self.assertEqual(self.receipt()[ReceiptField.INVALIDATION_STATE], previous)
        self.assertNotIn(receipts.CACHE_DEFERRED, self.receipt())
        self.assertEqual(base.fingerprint(self.mo('y')), untouched)
        self.assertFalse(self.legacy_copy(self.cfg).exists())

    def legacy_copy(self, cfg):
        """The full catalogue copy builds before CP8 C5 L4 kept beside the cache."""
        return cfg.cache_dir / f'{cfg.language}{compiler.LEGACY_PO_SNAPSHOT_SUFFIX}'

    def plant_legacy_copy(self, cfg):
        copy = self.legacy_copy(cfg)
        copy.write_bytes(self.po.read_bytes())
        return copy

    def test_no_full_catalogue_copy_is_kept_and_an_old_one_is_retired(self):
        """CP8 C5 L4: with or without private Git, no copy is written, and one an earlier build left is removed."""
        self.assertFalse(self.legacy_copy(self.cfg).exists())    # the setUp's conventional compile wrote none
        copy = self.plant_legacy_copy(self.cfg)
        self.assertTrue(self.fast.prime())                       # a LiveHTML session start retires it
        self.assertFalse(copy.exists())
        self.change('Generation without Git')
        compiled = self.fast.compile()
        ticket = pending.ticket(self.cfg)
        self.assertTrue(pending.acknowledge(self.cfg, ticket, ticket.documents, success=True))
        self.assertTrue(compiled.persist())
        self.assertFalse(copy.exists())
        self.assertNotEqual(self.cfg.cache_path.read_bytes(), self.old_cache)  # the derived cache is still written
        self.assertEqual(self.translations('x').gettext('Plain text.'), 'Generation without Git')
        # A conventional compile retires one too, at its first run under the language lock.
        self.plant_legacy_copy(self.cfg)
        self.change('Conventional generation without Git')
        self.compile()
        self.assertFalse(copy.exists())
        # Private Git: the same.
        config = base.MultiLanguageBuildConfig.from_inputs(self.root, languages=['vi'], build_root='build',
                                                           no_intersphinx=True, live=True, environment_git=True)
        cfg = compiler.ShardRunConfig.from_build_config(config, 'vi')
        self.assertFalse(hasattr(cfg, 'catalogue_in_git') or hasattr(cfg, 'snapshot_path'))
        self.assertFalse(any(self.root.rglob('*.git')))           # the compiler never reads a repository
        self.plant_legacy_copy(cfg)
        fast = IncrementalCompiler(cfg)
        self.assertTrue(fast.prime())
        self.assertFalse(copy.exists())
        self.change('Generation in Git')
        compiled = fast.compile()
        ticket = pending.ticket(cfg)
        self.assertTrue(pending.acknowledge(cfg, ticket, ticket.documents, success=True))
        self.assertTrue(compiled.persist())
        self.assertFalse(copy.exists())
        self.assertEqual(self.translations('x').gettext('Plain text.'), 'Generation in Git')

    def test_a_linked_legacy_copy_is_left_alone(self):
        """Negative control: only a regular file is the copy; a link at its name is not followed or removed."""
        target = self.root / 'not-a-copy'
        target.write_bytes(b'kept')
        self.legacy_copy(self.cfg).symlink_to(target)
        self.assertTrue(self.fast.prime())
        self.assertTrue(self.legacy_copy(self.cfg).is_symlink())
        self.assertEqual(target.read_bytes(), b'kept')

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

    @patch('translations.po_delta.MAX_CHANGES', 50)
    def test_fifty_changes_compile_and_fifty_one_fall_back(self):
        # The batch bound is a parameter (CP-3 M4 raised it to the per-page
        # bound, 256); the fixture has 51 messages, so test the edge at 50.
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
            with patch.dict('os.environ', MIHR_OFF):
                self.assertIsNone(self.fast.compile())
            self.assertEqual(self.receipt(), receipt_before)
            self.assertEqual(self.mo_state(), shards_before)
            self.po.write_bytes(self.old_source)
            self.compile()

    def test_documents_and_pending_shards_are_tracked_only_under_mihr(self):
        """CP8 C3e: ``BF_LIVEHTML_MIHR`` alone names each change's documents and stamps its shards.

        Before C3e this took ``BF_LIVEHTML_MIHR_MULTIDOC`` as well; without it
        a durable one-document render had no documents to publish and declined
        (review of C3c/C3d S1). With MIHR off nothing is tracked.
        """
        for flags, tracked in ((MIHR_OFF, False), (MIHR_FLAGS, True)):
            with self.subTest(flags=flags):
                self.assertTrue(self.fast.prime())
                self.change(f'Tracked {tracked}')
                with patch.dict('os.environ', flags):
                    job = self.fast.compile()
                self.assertIsNotNone(job)
                state = self.receipt()
                rows = state['changed_effective_translations']
                self.assertEqual([row.get('documents') for row in rows], [['x'] if tracked else None])
                self.assertEqual(state.get(receipts.PENDING_MO),
                                 {'x': receipts.input_signature(self.mo('x'))} if tracked else None)
                self.assertTrue(job.persist())
                ticket = pending.ticket(self.cfg)
                self.assertTrue(pending.acknowledge(self.cfg, ticket, ticket.documents, success=True))

    def test_linked_shard_directory_still_compiles_natively_under_mihr(self):
        """Review of C3e SF1: under ``BF_LIVEHTML_MIHR`` a linked shard directory is not stamped, never fatal.

        Its shards cannot be proven by a durable MIHR render (the watcher
        refuses the layout at session start), but the native compiler still
        completes with documents pending, as before the fold.
        """
        language = self.cfg.shard_lc_dir.parent
        real = language.with_name(language.name + '-real')
        language.rename(real)
        language.symlink_to(real, target_is_directory=True)
        with patch.dict('os.environ', MIHR_FLAGS):
            for value in ('Linked generation', 'Linked generation again'):
                self.change(value)
                self.compile()
                state = self.receipt()
                self.assertEqual(state['status'], 'compiled')
                self.assertIn('x', pending.ticket(self.cfg).documents)
                self.assertNotIn(receipts.PENDING_MO, state)
                self.assertEqual(self.translations('x').gettext('Plain text.'), value)

    def test_linked_shard_file_still_compiles_natively_under_mihr(self):
        """Review of CP8 C3 §5: a linked shard file, like a linked shard directory, is not stamped, never fatal.

        The receipt stamps each pending document's shard when it opens
        (``Receipt.pending_mo``). A shard that is itself a link used to raise
        there, so every compile failed, the native one included. It is now
        unproven like a shard under a linked directory: the compile completes
        with the document pending and its stamp recovered, and the compiler's
        own write replaces the link with a regular file.
        """
        shard = self.mo('x')
        real = self.cfg.shard_lc_dir.parent / 'x-real.mo'
        with patch.dict('os.environ', MIHR_FLAGS):
            self.change('Pending before the link')
            self.compile()
            self.assertIn('x', self.receipt()[receipts.PENDING_MO])
            for value in ('Linked shard', 'Linked shard again'):
                shard.rename(real)
                shard.symlink_to(real)
                self.assertIsNone(receipts.Receipt(self.cfg, None).pending_mo('x'))
                self.change(value)
                self.compile()
                state = self.receipt()
                self.assertEqual(state['status'], 'compiled')
                self.assertIn('x', pending.ticket(self.cfg).documents)
                self.assertFalse(shard.is_symlink())
                self.assertEqual(self.translations('x').gettext('Plain text.'), value)

    def test_old_pending_mo_signatures_lead_to_recovery_not_failure(self):
        """N4 (CP8 C3e): a receipt written before the fold is read, never refused.

        The single lane stamped a one-document ticket's shard with
        ``input_signature`` (``stat``); the one lane stamps it with ``lstat``.
        For a regular, unlinked shard the two are the same value, so such a
        receipt is still current. A missing, stale or malformed stamp (a
        receipt of a ticket the single lane did not stamp, or a shard
        rewritten since) marks the receipt interrupted and recovers the
        document; the native compiler then completes it.
        """
        self.change('Generation N4')
        with patch.dict('os.environ', MIHR_FLAGS):
            job = self.fast.compile()
        self.assertTrue(job is not None and job.persist())
        written = self.receipt()
        signature = receipts.input_signature(self.mo('x'))
        self.assertEqual(written[receipts.PENDING_MO], {'x': signature})
        path = receipts.receipt_path(self.cfg)

        def reopen(stamps):
            old = {key: value for key, value in written.items() if key != receipts.PENDING_MO}
            if stamps is not None:
                old[receipts.PENDING_MO] = stamps
            path.write_text(json.dumps(old), encoding='utf-8')
            with patch.dict('os.environ', MIHR_FLAGS):
                # Under MIHR the job is compact (CP8 C5c): the projection is the compiler's, not the cache file.
                return receipts.Receipt(self.cfg, self.fast.cache)

        current = reopen({'x': signature})
        self.assertFalse(current.interrupted)
        self.assertNotIn('x', current.recovery)
        stale = [*signature[:3], signature[3] - 1, signature[4]]
        for old_stamps in (None, {'x': stale}, [signature]):
            with self.subTest(old_stamps=old_stamps):
                state = reopen(old_stamps)
                self.assertTrue(state.interrupted)
                self.assertIn('x', state.recovery)
        with patch.dict('os.environ', MIHR_FLAGS):
            self.compile()
        recovered = self.receipt()
        self.assertEqual(recovered['status'], 'compiled')
        self.assertIn('x', recovered['recovery_documents'])
        self.assertEqual(recovered[receipts.PENDING_MO], {'x': receipts.input_signature(self.mo('x'))})
        self.assertEqual(self.translations('x').gettext('Plain text.'), 'Generation N4')
        ticket = pending.ticket(self.cfg)
        self.assertIn('x', ticket.documents)
        self.assertTrue(pending.acknowledge(self.cfg, ticket, ticket.documents, success=True))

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

        with (patch.dict('os.environ', MIHR_FLAGS),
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
            # Under MIHR the job is compact (CP8 C5c): the projection stays in the compiler.
            identities = self.fast.cache['doc_to_msgids'][doc]
            shard = compiler._build_doc_shard(native, identities, native_messages)
            self.assertEqual(self.mo(doc).read_bytes(), compiler._serialize_catalog_to_bytes(shard))
        self.assertTrue(job.persist())
        ticket = pending.ticket(self.cfg)
        self.assertTrue(pending.acknowledge(self.cfg, ticket, ticket.documents, success=True))
        shared.string = 'Second shared update'
        self.write()
        with patch.dict('os.environ', MIHR_FLAGS):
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
        durability.durable_json(self.cfg.doctree_dir / fragment_owners.FILENAME, {'shared.rst.frag': ['x', 'y']})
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
        with (patch.dict('os.environ', MIHR_FLAGS),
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
        with patch.dict('os.environ', MIHR_FLAGS):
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
            flags = MIHR_FLAGS if scope == 'multidoc' else MIHR_OFF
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

    def enable_recovery(self):
        # Compiler recovery is part of managed MIHR (CP8 C5c).
        scope = patch.dict('os.environ', MIHR_FLAGS)
        scope.start()
        self.addCleanup(scope.stop)
        self.assertTrue(self.fast.prime())

    def test_compact_recovery_keeps_projection_and_restarts_after_multiple_saves(self):
        self.enable_recovery()
        projection = base.fingerprint(self.cfg.cache_path)
        self.change('Generation B')
        earlier = self.fast.compile()
        self.assertTrue(earlier.compact and earlier.persist())
        self.catalog.get(('item', 'items'), context='Count').string = ('different one', 'different many')
        self.catalog.get('Add', context='').string = 'different explicit context'
        self.write()
        latest = self.fast.compile()
        self.assertTrue(latest.compact and latest.persist())
        self.assertFalse(earlier.persist())
        self.assertFalse(self.legacy_copy(self.cfg).exists())
        self.assertEqual(base.fingerprint(self.cfg.cache_path), projection)
        self.assertEqual(len(self.receipt()[recovery.FIELD]['deltas']), 2)
        ticket = pending.ticket(self.cfg, require_persisted_cache=True)
        self.assertEqual(ticket.documents, ('x', 'y'))
        restarted = IncrementalCompiler(self.cfg)
        self.assertTrue(restarted.prime())
        self.assertEqual(self.translations('x').pgettext('', 'Add'), 'different explicit context')
        self.assertEqual(self.translations('y').npgettext('Count', 'item', 'items', 2), 'different many')
        self.assertIn('tier 1', self.compile())
        saved_recovery = self.receipt()[recovery.FIELD]
        replacement = self.po.with_suffix('.replacement')
        replacement.write_bytes(self.po.read_bytes())
        replacement.replace(self.po)
        self.assertIn('tier 2', self.compile())
        self.assertEqual(self.receipt()[recovery.FIELD], saved_recovery)
        self.assertEqual(base.fingerprint(self.cfg.cache_path), projection)
        self.assertFalse(self.legacy_copy(self.cfg).exists())
        self.assertEqual(pending.ticket(self.cfg), ticket)
        self.assertTrue(pending.acknowledge(self.cfg, ticket, ticket.documents, success=True))
        self.assertEqual(pending.ticket(self.cfg).documents, ())
        self.assertIsNotNone(self.receipt()[recovery.FIELD])

    def test_compact_formatting_rewrite_preserves_current_search_fingerprint(self):
        self.enable_recovery()
        self.change('Generation B')
        self.assertTrue(self.fast.compile().persist())
        ticket = pending.ticket(self.cfg)
        self.assertTrue(pending.acknowledge(self.cfg, ticket, ticket.documents, success=True))
        projection = self.receipt()[receipts.SEARCH_FINGERPRINT]
        shard = self.mo_state()
        self.po.write_bytes(self.po.read_bytes().replace(b'\n\n', b'\n\n\n'))
        self.assertIsNone(self.fast.compile())
        self.assertIn('tier 3', self.compile())
        self.assertEqual(self.receipt()[receipts.SEARCH_FINGERPRINT], projection)
        self.assertNotIn(recovery.FIELD, self.receipt())
        self.assertEqual(self.mo_state(), shard)
        self.po.write_bytes(self.po.read_bytes().replace(b'\n\n\n', b'\n\n'))
        self.assertIn('tier 3', self.compile())
        self.assertEqual(self.receipt()[receipts.SEARCH_FINGERPRINT], projection)
        self.assertEqual(self.mo_state(), shard)
        self.assertTrue(self.fast.prime())
        self.po.write_bytes(self.po.read_bytes().replace(b'Generation B', b'Generation C'))
        self.assertTrue(self.fast.compile().compact)

    def test_compaction_keeps_previous_baseline_until_receipt_commit(self):
        self.enable_recovery()
        self.change('Generation B')
        self.assertTrue(self.fast.compile().persist())
        prior = self.receipt()[recovery.FIELD]
        path = recovery._baseline_path(self.cfg, prior['baseline']['digest'])
        self.catalog.get('Add', context='Strip').string = 'Changed second document'
        self.write()
        publish_receipt = durability.durable_json

        def verify_prior(destination, state):
            self.assertTrue(path.is_file())
            publish_receipt(destination, state)

        with (patch.object(recovery, 'MAX_GENERATIONS', 1),
              patch.object(durability, 'durable_json', side_effect=verify_prior) as publish):
            latest = self.fast.compile()
        self.assertTrue(latest.compact)
        self.assertFalse(path.exists())
        backups = list(self.cfg.cache_dir.glob('vi.recovery-baseline-*.pkl'))
        self.assertEqual(len(backups), 1)
        self.assertNotEqual(self.receipt()[recovery.FIELD]['baseline']['digest'], prior['baseline']['digest'])
        self.assertEqual(publish.call_count, 2)
        self.assertEqual(len(self.receipt()[recovery.FIELD]['deltas']), 1)
        self.assertTrue(IncrementalCompiler(self.cfg).prime())
        self.mo('x').write_bytes(b'corrupt a shard proved by the older baseline')
        self.assertFalse(IncrementalCompiler(self.cfg).prime())
        self.compile()
        self.assertEqual(self.translations('x').gettext('Plain text.'), 'Generation B')

    def test_compact_lost_record_does_not_certify_restored_po_against_newer_shard(self):
        self.enable_recovery()
        self.change('Generation B')
        latest = self.fast.compile()
        self.assertTrue(latest.compact and latest.persist())
        broken = self.receipt()
        del broken[recovery.FIELD]
        durability.durable_json(receipts.receipt_path(self.cfg), broken)
        self.assertFalse(IncrementalCompiler(self.cfg).prime())
        self.po.write_bytes(self.old_source)
        self.assertFalse(latest.persist())
        self.assertNotIn('tier 2', self.compile())
        self.assertEqual(self.translations('x').gettext('Plain text.'), 'Nội dung thử.')
        self.assertNotIn(recovery.FIELD, self.receipt())
        self.assertIn('x', pending.ticket(self.cfg).documents)

    def test_recovery_process_exit_at_receipt_and_mo_boundaries(self):
        self.enable_recovery()
        child = '''
import os, sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path

from common.build_config import MultiLanguageBuildConfig
from translations import compiler_receipt as receipts
from translations import compiler_recovery as recovery
from translations import smart_mo_compile as compiler
from translations.incremental_compiler import IncrementalCompiler

cfg = compiler.ShardRunConfig.from_build_config(
    MultiLanguageBuildConfig.from_inputs(Path(sys.argv[2]), languages=['vi'],
                                         build_root='build', no_intersphinx=True), 'vi')
fast = IncrementalCompiler(cfg)
assert fast.prime()
boundary = sys.argv[3]
cfg.po_path.write_bytes(cfg.po_path.read_bytes().replace('Nội dung thử.'.encode(), b'Exit boundary'))
publish = receipts.Receipt.prepare
write_mo = compiler._write_shard_if_changed
replace = receipts.os.replace
target = receipts.receipt_path(cfg)
receipts_replaced = 0

def prepare(*args, **kwargs):
    if boundary == 'before_intent':
        os._exit(77)
    return publish(*args, **kwargs)

def replace_file(source, destination):
    global receipts_replaced
    if Path(destination) == target:
        receipts_replaced += 1
        if receipts_replaced == 2 and boundary == 'during_receipt':
            os._exit(77)
    if 'recovery-baseline-' in Path(destination).name and boundary == 'during_consolidation':
        os._exit(77)
    return replace(source, destination)

def write(*args, **kwargs):
    if boundary == 'before_mo':
        os._exit(77)
    result = write_mo(*args, **kwargs)
    if boundary == 'after_mo':
        os._exit(77)
    return result

if boundary == 'during_consolidation':
    recovery.MAX_GENERATIONS = 1
receipts.Receipt.prepare = prepare
receipts.os.replace = replace_file
compiler._write_shard_if_changed = write
assert fast.compile().compact
os._exit(77)
'''
        for boundary in ('before_intent', 'before_mo', 'after_mo', 'during_receipt', 'after_commit',
                         'during_consolidation'):
            with self.subTest(boundary=boundary):
                prior = None
                if boundary == 'during_consolidation':
                    self.assertTrue(self.fast.prime())
                    self.po.write_bytes(self.po.read_bytes().replace(b'Original text 01', b'Earlier edit B'))
                    self.assertTrue(self.fast.compile().compact)
                    prior = self.receipt()[recovery.FIELD]
                result = subprocess.run(
                    [sys.executable, '-B', '-c', child, str(base.REPO / 'tools'), str(self.root), boundary],
                    check=False, timeout=20, capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 77, result.stderr)
                receipt = self.receipt()
                if boundary == 'after_commit':
                    self.assertTrue(IncrementalCompiler(self.cfg).prime())
                    self.assertIn('x', pending.ticket(self.cfg, require_persisted_cache=True).documents)
                elif prior is not None:
                    self.assertEqual(receipt[recovery.FIELD], prior)
                    self.assertTrue(recovery._baseline_path(self.cfg, prior['baseline']['digest']).is_file())
                elif boundary != 'before_intent':
                    self.assertEqual(receipt['status'], 'prepared')
                    self.assertFalse(IncrementalCompiler(self.cfg).prime())
                self.compile()
                self.assertEqual(self.translations('x').gettext('Plain text.'), 'Exit boundary')
                if boundary != 'during_consolidation':
                    self.po.write_bytes(self.old_source)
                    self.compile()
                    self.assertEqual(self.translations('x').gettext('Plain text.'), 'Nội dung thử.')
                ticket = pending.ticket(self.cfg, require_persisted_cache=True)
                self.assertIn('x', ticket.documents)
                self.assertTrue(pending.acknowledge(self.cfg, ticket, ticket.documents, success=True))

    def test_corrupt_recovery_or_mo_falls_back_to_authoritative_po(self):
        self.enable_recovery()
        for artifact in ('checksum', 'baseline', 'shard'):
            with self.subTest(artifact=artifact):
                self.assertTrue(self.fast.prime())
                self.change(f'Updated {artifact}')
                job = self.fast.compile()
                self.assertTrue(job.compact)
                receipt = self.receipt()
                if artifact == 'checksum':
                    receipt[recovery.FIELD]['checksum'] = '0' * 64
                    durability.durable_json(receipts.receipt_path(self.cfg), receipt)
                elif artifact == 'baseline':
                    target = recovery._baseline_path(self.cfg, receipt[recovery.FIELD]['baseline']['digest'])
                    target.unlink()
                else:
                    self.mo('x').write_bytes(b'stale MO contents')
                self.assertFalse(IncrementalCompiler(self.cfg).prime())
                if artifact != 'shard':
                    self.assertFalse(job.persist())
                self.compile()
                self.assertEqual(self.translations('x').gettext('Plain text.'), f'Updated {artifact}')
                current = pending.ticket(self.cfg, require_persisted_cache=True)
                self.assertIn('x', current.documents)
                self.assertTrue(pending.acknowledge(self.cfg, current, current.documents, success=True))

    def test_compact_languages_commit_independently(self):
        self.enable_recovery()
        french_po = self.root / 'locale/fr/LC_MESSAGES/blender_manual.po'
        french_po.parent.mkdir(parents=True)
        french_po.write_bytes(self.old_source)
        config = base.MultiLanguageBuildConfig.from_inputs(
            self.root, languages=['vi', 'fr'], build_root='build', no_intersphinx=True,
        )
        french = compiler.ShardRunConfig.from_build_config(config, 'fr')
        self.assertEqual(compiler._main_shard(french), 0)
        first = pending.ticket(french)
        self.assertTrue(pending.acknowledge(french, first, first.documents, success=True))
        second = IncrementalCompiler(french)
        self.assertTrue(second.prime())
        self.change('Vietnamese generation')
        french.po_path.write_bytes(self.old_source.replace('Nội dung thử.'.encode(), b'French generation'))

        with ThreadPoolExecutor(max_workers=2) as workers:
            jobs = [workers.submit(compile_job) for compile_job in (self.fast.compile, second.compile)]
            vi, fr = (job.result(timeout=10) for job in jobs)
        self.assertTrue(vi.compact and vi.persist())
        self.assertTrue(fr.compact and fr.persist())
        self.assertNotEqual(vi.token[0], fr.token[0])
        for config_record, value in ((self.cfg, 'Vietnamese generation'), (french, 'French generation')):
            state, _ = receipts.read_previous(receipts.receipt_path(config_record), config_record.language)
            self.assertEqual(state[recovery.FIELD]['language'], config_record.language)
            self.assertEqual(recovery.replay(config_record, state)['old_map']['Plain text.'], value)
            self.assertEqual(pending.ticket(config_record).documents, ('x',))

    def test_compact_structural_changes_use_conventional_compiler(self):
        self.enable_recovery()
        self.change('Generation B')
        self.assertTrue(self.fast.compile().compact)
        self.catalog.get('Plain text.').locations = [('manual/y.rst', 4)]
        self.catalog.get('Add', context='Strip').flags.add('fuzzy')
        entry = self.catalog.get('Paragraph 04')
        del self.catalog['Paragraph 04']
        self.catalog.obsolete[entry.id] = entry
        self.write()
        before = self.receipt()
        self.assertIsNone(self.fast.compile())
        self.assertEqual(self.receipt(), before)
        self.compile()
        self.assertNotIn(recovery.FIELD, self.receipt())
        self.assertEqual(self.translations('y').gettext('Plain text.'), 'Generation B')
        self.assertEqual(self.translations('y').pgettext('Strip', 'Add'), 'Add')
        self.assertEqual(self.translations('x').gettext('Paragraph 04'), 'Paragraph 04')


def _non_plain_strings(value, where='payload'):
    """Every place in a pickled payload that holds a str subclass (a StrEnum member) or an Enum instead of a plain str."""
    import enum
    found = []
    if isinstance(value, enum.Enum) or (isinstance(value, str) and type(value) is not str):
        found.append(f'{where}: {type(value).__module__}.{type(value).__qualname__}')
    elif isinstance(value, dict):
        for key, item in value.items():
            found += _non_plain_strings(key, f'{where} key {key!r}')
            found += _non_plain_strings(item, f'{where}[{key!r}]')
    elif isinstance(value, (list, tuple, set, frozenset)):
        for item in value:
            found += _non_plain_strings(item, f'{where} item')
    return found


class PickledPayloadKeyTests(unittest.TestCase):
    """Review of 87d80f89d §4.4: compiler pickles hold plain strings only, so they never depend on an enum's class path."""

    setUp = IncrementalCompilerTests.setUp
    make_catalog = IncrementalCompilerTests.make_catalog
    write = IncrementalCompilerTests.write
    compile = IncrementalCompilerTests.compile
    change = IncrementalCompilerTests.change
    enable_recovery = IncrementalCompilerTests.enable_recovery

    def payloads(self):
        import pickle
        paths = [self.cfg.cache_path, *sorted(self.cfg.cache_dir.glob('*.pkl'))]
        return {path.name: pickle.loads(path.read_bytes()) for path in paths if path.is_file()}

    def assert_plain(self, payloads):
        self.assertTrue(payloads)
        for name, payload in payloads.items():
            self.assertEqual(_non_plain_strings(payload, name), [])

    def test_every_written_compiler_pickle_has_plain_string_keys_and_values(self):
        self.assert_plain(self.payloads())               # full compile (smart_mo_compile._write_cache)
        self.catalog.get('Add', context='Brush').string = 'Deferred projection'
        self.write()
        self.assertTrue(self.fast.compile().persist())   # deferred projection (DeferredCache.persist)
        self.assert_plain(self.payloads())

    def test_recovery_baselines_have_plain_string_keys_and_values(self):
        self.enable_recovery()
        self.change('Generation B')
        self.assertTrue(self.fast.compile().persist())
        self.catalog.get('Add', context='Strip').string = 'Changed second document'
        self.write()
        with patch.object(recovery, 'MAX_GENERATIONS', 1):
            self.assertTrue(self.fast.compile().compact)
        self.assertTrue(list(self.cfg.cache_dir.glob('*.recovery-baseline-*.pkl')))   # compiler_recovery.baseline
        self.assert_plain(self.payloads())

    def test_a_cache_written_with_plain_spelled_keys_is_accepted(self):
        """Stored data stays compatible: the readers index with members, the files hold the plain spellings."""
        import pickle
        current = pickle.loads(self.cfg.cache_path.read_bytes())
        stored = {''.join(key): value for key, value in current.items()}   # rebuilt as plain str objects
        self.assertLessEqual({'version', 'po_mtime_ns', 'po_size', 'raw_hash', 'semantic_hash', 'layout_hash',
                              'old_map', 'msgid_to_docs', 'doc_to_msgids', 'doc_hashes', 'runtime_metadata'}, set(stored))
        self.cfg.cache_path.write_bytes(pickle.dumps(stored, protocol=pickle.HIGHEST_PROTOCOL))
        self.assertIsNotNone(compiler._read_cache(self.cfg.cache_path))
        self.assertTrue(IncrementalCompiler(self.cfg).prime())
        self.assertIn('tier 1', self.compile())
