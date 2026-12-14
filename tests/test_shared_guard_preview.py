import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from shared_sphinx_guard_preview import install_guard, verify_images

class GuardTests(unittest.TestCase):
    def test_prepared_image_no_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); shared=root/'shared'; shared.mkdir(); image=shared/'a.png'; image.write_bytes(b'original')
            out=root/'out'; out.mkdir(); (out/'.guard-fixture').touch(); (out/'_images').symlink_to(shared)
            builder=SimpleNamespace(name='html',outdir=out,images={'a.png':'a.png'})
            before=image.stat().st_mtime_ns
            install_guard(SimpleNamespace(builder=builder)); builder.copy_image_files()
            self.assertEqual(image.read_bytes(),b'original'); self.assertEqual(image.stat().st_mtime_ns,before)
    def test_missing_and_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); (root/'_images').mkdir()
            for dest in ('missing.png','../outside.png','/tmp/a.png'):
                with self.assertRaises(RuntimeError): verify_images(SimpleNamespace(outdir=root,images={'a':dest}))
    def test_static_link_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); (root/'.guard-fixture').touch(); (root/'_images').mkdir(); (root/'_static').mkdir(); (root/'_static/a').symlink_to(root/'outside')
            with self.assertRaises(RuntimeError): install_guard(SimpleNamespace(builder=SimpleNamespace(name='html',outdir=root)))
    def test_unmarked_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError): install_guard(SimpleNamespace(builder=SimpleNamespace(name='html',outdir=tmp)))
