import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from shared_sphinx_static_guard_preview import prepare_static, install_guard, verify_static

class StaticGuardTests(unittest.TestCase):
    def test_english_producer_and_foreign_consumer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve(); shared=root/'shared'; shared.mkdir()
            for lang in ('en','vi'):
                base=root/(lang+'-base'); base.mkdir(); out=root/lang; out.mkdir()
                (base/'doctools.js').write_text('common'); (base/'documentation_options.js').write_text(lang)
                result=prepare_static(base,out,shared,lang)
                self.assertEqual(result['shared_copies'],int(lang=='en'))
                self.assertTrue((out/'_static/doctools.js').is_symlink())
                self.assertFalse((out/'_static/documentation_options.js').is_symlink())
                native=Mock(); builder=SimpleNamespace(name='html',outdir=out,copy_static_files=native)
                install_guard(SimpleNamespace(builder=builder)); builder.copy_static_files(); native.assert_not_called()
    def test_missing_and_generated_link_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve(); base=root/'base'; base.mkdir(); shared=root/'shared'; shared.mkdir(); out=root/'en'; out.mkdir()
            (base/'documentation_options.js').write_text('en'); prepare_static(base,out,shared,'en')
            target=out/'_static/documentation_options.js'; target.unlink()
            with self.assertRaises(RuntimeError): verify_static(out)
            target.symlink_to(base/'documentation_options.js')
            with self.assertRaises(RuntimeError): verify_static(out)
    def test_unmarked_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError): verify_static(tmp)
    def test_different_common_file_stays_local(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve(); shared=root/'shared'; shared.mkdir()
            (shared/'doctools.js').write_text('English'); base=root/'base'; base.mkdir(); (base/'doctools.js').write_text('Vietnamese'); out=root/'vi'; out.mkdir()
            result=prepare_static(base,out,shared,'vi')
            self.assertEqual(result['shared_copies'],0); self.assertEqual((shared/'doctools.js').read_text(),'English'); self.assertFalse((out/'_static/doctools.js').is_symlink())
