import os
import tempfile
import unittest
from pathlib import Path

from manual_warm_benchmark import (Conflict, ORIGINAL, Source, VisibleText,
                                   implementation_versions, newer_image_dependents,
                                   translation_edit, watcher_failures)


class BenchmarkSafetyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.entry = ('#: ../../manual/physics/particles/emitter/velocity.rst:21\n'
                      'msgid "Object Align"\n'
                      f'msgstr "{ORIGINAL}"\n').encode()

    def test_po_patch_preserves_unrelated_entries_and_line_endings(self):
        other = b'#: elsewhere:42\nmsgid "Object Align"\nmsgstr "Original"\n'
        data = (other+b'\n'+self.entry).replace(b'\n', b'\r\n')
        changed = translation_edit(data)
        self.assertEqual(changed.replace(b' Editing Some Text', b''), data)
        self.assertEqual(changed.count(b' Editing Some Text'), 1)

    def test_po_patch_refuses_ambiguous_even_if_one_translation_matches(self):
        changed = self.entry.replace(ORIGINAL.encode(), b'A different translation')
        with self.assertRaises(Conflict):
            translation_edit(self.entry+b'\n'+changed)

    def test_source_keeps_inode_and_refuses_concurrent_restoration(self):
        path = self.root/'existing'
        path.write_bytes(b'original')
        source = Source(path, self.root/'backup')
        identity = path.stat().st_ino
        source.write(b'temporary change')
        self.assertEqual(path.stat().st_ino, identity)
        path.write_bytes(b'user wrote this')
        with self.assertRaises(Conflict):
            source.write(source.original)
        self.assertEqual(path.read_bytes(), b'user wrote this')

    def test_existing_parent_is_not_claimed(self):
        parent = self.root/'user'
        parent.mkdir()
        source = Source(parent/'benchmark.png', self.root/'backup', create=True, create_parent=True)
        source.write(b'ours')
        self.assertIsNone(source.created_parent)
        source.write(None)
        self.assertTrue(parent.is_dir())

    def test_new_source_never_overwrites_racing_file(self):
        path = self.root/'new.rst'
        source = Source(path, self.root/'backup', create=True)
        path.write_bytes(b'user source')
        with self.assertRaises(Conflict):
            source.write(b'benchmark')
        self.assertEqual(path.read_bytes(), b'user source')

    def test_only_visible_text_matches(self):
        text = VisibleText(b'<script>IGNORE</script><p>Original <span>label</span> Editing Some Text</p>')
        self.assertEqual(text.text, 'Original label Editing Some Text')

    def test_build_code_snapshot_detects_an_edit_without_tracking_fixture_sources(self):
        tools = self.root/'tools'
        tools.mkdir()
        script = tools/'build.py'
        script.write_text("original = True\n")
        baseline = implementation_versions(self.root)
        (self.root/'manual').mkdir()
        (self.root/'manual/fixture.rst').write_text("Benchmark content\n")
        self.assertEqual(implementation_versions(self.root), baseline)
        script.write_text("original = False\n")
        self.assertNotEqual(implementation_versions(self.root), baseline)

    def test_all_watcher_failures_remain_visible_between_successful_batches(self):
        failures = [
            'STAGE6 failed batch; retained for next source event: Search index failed: vi',
            'STAGE6 failed batch; retained for next source event: MO compilation failed: vi',
        ]
        log = '\nSTAGE6 batch complete\n'.join(failures)
        self.assertEqual(watcher_failures(log), failures)

    def test_deferred_image_dependents_require_a_known_older_doctree(self):
        source = self.root/'shared.png'
        source.touch()
        (self.root/'vi').mkdir()
        (self.root/'vi/.stage6-image-references.json').write_text(
            '{"shared.png":["known","../outside","missing"]}')
        doctree = self.root/'.doctrees/vi/known.doctree'
        doctree.parent.mkdir(parents=True)
        doctree.touch()
        os.utime(doctree, ns=(1, 1))
        self.assertEqual(newer_image_dependents(self.root, source, ('en', 'vi', 'fr')),
                         {'.doctrees/vi/known.doctree'})
