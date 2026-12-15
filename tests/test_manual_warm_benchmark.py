import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from manual_warm_benchmark import (Benchmark, Conflict, ORIGINAL, Source, VerifiedPage, VisibleText,
                                   attach_phase_profile, implementation_versions, newer_image_dependents,
                                   single_po_report, translation_edit, watcher_failures)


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

    def test_timing_requires_complete_http_html_and_exact_translation_state(self):
        benchmark = Benchmark.__new__(Benchmark)
        benchmark.read_http = lambda _url: (200, b'<html><body>Expected translation')
        self.assertIsNone(benchmark.translation_page('/test', 'Expected translation'))
        benchmark.read_http = lambda _url: (200, b'<html><body>Expected translation</body></html>\n')
        self.assertIsInstance(benchmark.translation_page('/test', 'Expected translation'), VerifiedPage)
        self.assertIsNone(benchmark.translation_page('/test', 'Expected translation', absent='translation'))

    def test_subsecond_report_rejects_a_slow_tail_and_failed_operations(self):
        args = SimpleNamespace(languages=('en', 'vi', 'fr'), po_language=None,
                               repeats=25, fixture=False, audit=False)
        records = []
        for code, case in (('vi', 'Vietnamese PO'), ('fr', 'fr PO')):
            for trial in range(1, 26):
                for label in (case, case+' restoration'):
                    records.append({'case': label, 'trial': trial, 'status': 'PASS',
                                    'workload': 'single-document-po', 'http_s': {code: .5}})
        self.assertIn('**Subsecond acceptance: pass.**', single_po_report(records, args))
        self.assertIn('**Subsecond acceptance: pending.**', single_po_report(records[:-1], args))
        records[0]['status'] = 'FAIL'
        self.assertIn('**Subsecond acceptance: pending.**', single_po_report(records, args))
        records[0]['status'] = 'PASS'
        for row in records[:3]:
            row['http_s']['vi'] = 1.01
        self.assertIn('**Subsecond acceptance: missed.**', single_po_report(records, args))

    def test_phase_profile_correlates_child_and_watcher_spans_to_a_save(self):
        row = {'started_monotonic': 8.0, 'ended_monotonic': 10.0}
        spans = [('warm_start', 7.0, 7.8), ('watchfiles_delivery', 8.050, 8.051),
                 ('watcher_dispatch', 8.06, 9.8), ('compiler_command', 8.07, 8.95),
                 ('python_profile_entry', 8.095, 8.095), ('po_parse', 8.10, 8.45),
                 ('po_parse', 8.47, 8.48)]
        (self.root/'spans.jsonl').write_text(''.join(json.dumps({
            'command': '/tools/translations/smart_mo_compile.py',
            'phase': phase, 'start_ns': round(start*1e9), 'end_ns': round(end*1e9),
        })+'\n' for phase, start, end in spans))
        attach_phase_profile([row], self.root)
        self.assertNotIn('warm_start', row['phase_seconds'])
        self.assertAlmostEqual(row['phase_seconds']['po_parse'], .360)
        self.assertAlmostEqual(row['phase_seconds']['compiler_launch_to_python_profile'], .025)
        self.assertAlmostEqual(row['save_to_watchfiles_delivery_s'], .050)
        self.assertAlmostEqual(row['save_to_watcher_dispatch_s'], .060)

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

    @patch('manual_warm_benchmark.time.sleep')
    def test_wait_idle_uses_batch_markers_instead_of_prewarmer_output(self, _sleep):
        benchmark = Benchmark.__new__(Benchmark)
        started = 'STAGE6 batch started\n'
        complete = 'STAGE6 batch complete\n'
        warm = 'loading translations [vi]... done\n'
        for log, idle in ((warm, True), (started + warm, False),
                          (started + complete + warm, True),
                          (started + complete + started + warm, False)):
            with self.subTest(log=log):
                benchmark.read_log = lambda _offset: log
                benchmark.wait = lambda check: self.assertEqual(check(), idle)
                benchmark.wait_idle()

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
