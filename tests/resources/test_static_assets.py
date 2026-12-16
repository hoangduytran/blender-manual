import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools'))
from resources.static_assets import prepare

class StaticTests(unittest.TestCase):
    def test_cold_warm_override_removal(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            theme = repo/'build_files/theme/css'; theme.mkdir(parents=True)
            (theme/'a.css').write_text('a'); (theme/'b.css').write_text('b')
            pkg = repo/'pkg'; pkg.mkdir()
            (pkg/'documentation_options.js.jinja').write_text('template')
            (pkg/'translations.js').write_text('never share')
            (pkg/'doctools.js').write_text('common')
            root = repo/'build-resource-preview-static'
            run = lambda: prepare(repo, root, ['en','vi'], [pkg])
            self.assertEqual(run()['copied'], 3)
            self.assertTrue((root/'vi/_static/css').is_symlink())
            self.assertFalse((root/'shared/_static/translations.js').exists())
            warm = run(); self.assertEqual((warm['copied'], warm['links_changed']), (0,0))
            own = repo/'locale/vi/_static/css'; own.mkdir(parents=True)
            (own/'a.css').write_text('vi')
            run(); self.assertFalse((root/'vi/_static/css').is_symlink())
            self.assertEqual((root/'vi/_static/css/a.css').read_text(), 'vi')
            self.assertEqual((root/'en/_static/css/a.css').read_text(), 'a')
            (own/'a.css').unlink(); run()
            self.assertTrue((root/'vi/_static/css').is_symlink())
            (theme/'b.css').unlink(); self.assertEqual(run()['removed'],1)
            self.assertFalse((root/'vi/_static/css/b.css').exists())
    def test_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo=Path(tmp); root=repo/'build-resource-preview-static'; root.mkdir()
            (root/'unowned').touch()
            with self.assertRaises(ValueError): prepare(repo,root,['vi'],[])
            with self.assertRaises(ValueError): prepare(repo,repo/'build',['vi'],[])
