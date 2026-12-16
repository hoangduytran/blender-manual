import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
from resources.legacy_preparation import prepare, ROOT_NAME
from resources.generated_assets import REQUIRED


class UnifiedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name).resolve()
        self.root = self.repo / ROOT_NAME
        self.images = self.repo / 'manual/images'; self.images.mkdir(parents=True)
        (self.images / 'a.png').write_text('A')
        (self.images / 'b.png').write_text('B')
        self.theme = self.repo / 'build_files/theme/css'; self.theme.mkdir(parents=True)
        (self.theme / 'a.css').write_text('CSS')
        self.calls = []

    def fake(self, src, out, doctrees, code):
        self.calls.append(code)
        self.assertTrue((self.root / 'shared/_images/a.png').is_file())
        if code != 'en':
            self.assertTrue((self.root / 'en/_images/a.png').is_file())
            self.assertTrue((self.root / 'en/_static/documentation_options.js').is_file())
        static = out / '_static'; static.mkdir(parents=True)
        for name in REQUIRED | ({'translations.js'} if code == 'vi' else set()):
            (static / name).write_text(f"LANGUAGE: '{code}'" if name == 'documentation_options.js' else code)
        return 'fixture log'

    def run_preview(self, **kwargs):
        return prepare(self.repo, self.root, ['vi','en','vi'], roots=[], runner=self.fake, **kwargs)

    def test_english_first_cold_warm(self):
        cold = self.run_preview()
        self.assertEqual(self.calls, ['en','vi'])
        self.assertEqual(cold['shared']['_images']['copied'],2)
        self.assertEqual(cold['shared']['_static']['copied'],1)
        self.assertEqual(cold['fixture_rst_documents'],2)
        self.assertEqual(cold['manual_rst_read'],0)
        before = {p: p.stat().st_mtime_ns for p in self.root.rglob('*')
                  if p.is_file() and not p.is_symlink()}
        warm = self.run_preview()
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in before})
        self.assertEqual(self.calls, ['en','vi'])
        self.assertEqual(warm['fixture_rst_documents'],0)
        for stats in warm['shared'].values(): self.assertEqual(stats['copied'],0)
        for stats in warm['per_language'].values():
            self.assertEqual((stats['links_changed'],stats['generated_writes'],stats['shared_copies']),(0,0,0))
        self.assertTrue((self.root/'en/_images').is_symlink())
        self.assertTrue((self.root/'vi/_static/css').is_symlink())
        self.assertFalse((self.root/'shared/_static/documentation_options.js').exists())
        self.assertFalse((self.root/'vi/_static/documentation_options.js').is_symlink())
        self.assertIn("'vi'", (self.root/'vi/_static/documentation_options.js').read_text())
        self.assertFalse(any(self.repo.glob('.unified-static-stage-*')))

    def test_overrides_and_changes_without_fixture(self):
        self.run_preview()
        im = self.repo/'locale/vi/_images'; im.mkdir(parents=True)
        st = self.repo/'locale/vi/_static/css'; st.mkdir(parents=True)
        (im/'a.png').write_text('VI A'); (st/'a.css').write_text('VI CSS')
        r = self.run_preview(); self.assertEqual(r['fixture_rst_documents'],0)
        self.assertEqual((self.root/'vi/_images/a.png').read_text(),'VI A')
        self.assertEqual((self.root/'en/_images/a.png').read_text(),'A')
        self.assertEqual((self.root/'vi/_static/css/a.css').read_text(),'VI CSS')
        self.assertEqual((self.root/'en/_static/css/a.css').read_text(),'CSS')
        (im/'a.png').write_text('VI A2'); self.assertEqual(self.run_preview()['per_language']['vi']['links_changed'],0)
        (im/'a.png').unlink(); (st/'a.css').unlink(); (self.images/'b.png').unlink()
        (self.images/'a.png').write_text('A2')
        r = self.run_preview()
        self.assertEqual(r['shared']['_images']['copied'],1)
        self.assertEqual(r['shared']['_images']['removed'],1)
        self.assertTrue((self.root/'vi/_images').is_symlink())
        self.assertTrue((self.root/'vi/_static/css').is_symlink())
        self.assertEqual((self.root/'vi/_images/a.png').read_text(),'A2')
        self.assertEqual(self.calls,['en','vi'])

    def test_english_failure_and_cleanup(self):
        def fail(src,out,doctrees,code):
            self.calls.append(code); raise RuntimeError('EN failed')
        with self.assertRaises(RuntimeError):
            prepare(self.repo,self.root,['vi'],roots=[],runner=fail)
        self.assertEqual(self.calls,['en'])
        self.assertFalse((self.root/'vi').exists())
        self.assertFalse(any(self.repo.glob('.unified-static-stage-*')))

    def test_generated_repair_and_guard(self):
        self.run_preview()
        p = self.root/'vi/_static/documentation_options.js'; p.write_text('bad')
        r = self.run_preview(); self.assertEqual(r['fixture_rst_documents'],1)
        self.assertEqual(self.calls,['en','vi','vi'])
        self.assertIn("'vi'",p.read_text())
        with self.assertRaises(ValueError): prepare(self.repo,self.repo/'build',['vi'],roots=[],runner=self.fake)
        p.unlink(); p.symlink_to(self.root/'en/_static/documentation_options.js')
        with self.assertRaises(ValueError): self.run_preview()
        self.assertIn("'en'",(self.root/'en/_static/documentation_options.js').read_text())
