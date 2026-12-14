import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('preview', Path(__file__).resolve().parents[1] / 'tools/shared_resources_preview.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class PreviewTests(unittest.TestCase):
    def test_cold_warm_override_and_removal(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            images = repo / 'manual/images'
            images.mkdir(parents=True)
            (images / 'a.png').write_bytes(b'English A')
            (images / 'b.png').write_bytes(b'English B')
            root = repo / 'build-resource-preview'
            r = m.prepare(repo, root, ['vi'])
            self.assertEqual(r['copied'], 2)
            self.assertEqual(r['links_changed'], 2)
            self.assertTrue((root / 'en/_images').is_symlink())
            self.assertTrue((root / 'vi/_images').is_symlink())
            r = m.prepare(repo, root, ['vi'])
            self.assertEqual((r['copied'], r['links_changed']), (0, 0))
            own = repo / 'locale/vi/_images'
            own.mkdir(parents=True)
            (own / 'a.png').write_bytes(b'Vietnamese A')
            m.prepare(repo, root, ['vi'])
            self.assertFalse((root / 'vi/_images').is_symlink())
            self.assertEqual((root / 'vi/_images/a.png').read_bytes(), b'Vietnamese A')
            self.assertEqual((root / 'en/_images/a.png').read_bytes(), b'English A')
            self.assertEqual((root / 'vi/_images/b.png').read_bytes(), b'English B')
            (own / 'a.png').unlink()
            (images / 'a.png').write_bytes(b'English A changed')
            (images / 'b.png').unlink()
            r = m.prepare(repo, root, ['vi'])
            self.assertEqual((r['copied'], r['removed']), (1, 1))
            self.assertTrue((root / 'vi/_images').is_symlink())
            self.assertEqual((root / 'vi/_images/a.png').read_bytes(), b'English A changed')
            self.assertFalse((root / 'vi/_images/b.png').exists())

    def test_aliased_repository_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            real = base / 'physical' / 'nested' / 'repo'
            images = real / 'manual/images'
            images.mkdir(parents=True)
            (images / 'a.png').write_bytes(b'English A')
            alias = base / 'alias'
            alias.symlink_to(real, target_is_directory=True)
            root = alias / 'build-resource-preview'
            m.prepare(alias, root, ['vi'])
            own = alias / 'locale/vi/_images'
            own.mkdir(parents=True)
            (own / 'a.png').write_bytes(b'Vietnamese A')
            m.prepare(alias, root, ['vi'])
            self.assertEqual((root / 'vi/_images/a.png').read_bytes(), b'Vietnamese A')
            self.assertEqual((root / 'en/_images/a.png').read_bytes(), b'English A')
            self.assertEqual(m.prepare(alias, root, ['vi'])['links_changed'], 0)
            (own / 'a.png').unlink()
            m.prepare(alias, root, ['vi'])
            self.assertEqual((root / 'vi/_images/a.png').read_bytes(), b'English A')

    def test_collision_and_production_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            images = repo / 'manual/images'
            (images / 'nested').mkdir(parents=True)
            (images / 'a.png').write_bytes(b'a')
            (images / 'nested/A.png').write_bytes(b'b')
            with self.assertRaises(ValueError):
                m.prepare(repo, repo / 'build-resource-preview', ['vi'])
            with self.assertRaises(ValueError):
                m.prepare(repo, repo / 'build', ['vi'])
            self.assertFalse((repo / 'build-resource-preview').exists())

    def test_unmarked_directory_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            root = repo / 'build-resource-preview'
            root.mkdir()
            (root / 'keep').write_text('keep')
            with self.assertRaises(ValueError):
                m.prepare(repo, root, ['vi'])
            self.assertEqual((root / 'keep').read_text(), 'keep')


if __name__ == '__main__':
    unittest.main()
