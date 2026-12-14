import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from shared_manual_integration_preview import marked_root, ROOTS, prepare_language, snapshot, ordered_build, verify

class ManualIntegrationTests(unittest.TestCase):
    def test_order_and_failure(self):
        seen=[]
        ordered_build(['vi','en','vi'],seen.append)
        self.assertEqual(seen,['en','vi'])
        seen=[]
        def fail(code):
            seen.append(code)
            raise RuntimeError('failed')
        with self.assertRaises(RuntimeError): ordered_build(['vi'],fail)
        self.assertEqual(seen,['en'])

    def test_root_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo=Path(tmp)
            (repo/ROOTS[0]).mkdir()
            with self.assertRaises(ValueError): marked_root(repo,ROOTS[0])
            with self.assertRaises(ValueError): marked_root(repo,'build')
            (repo/ROOTS[1]).symlink_to(repo/ROOTS[0])
            with self.assertRaises(ValueError): marked_root(repo,ROOTS[1])

    def test_native_assets_and_direct_urls(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo=Path(tmp); native=marked_root(repo,ROOTS[0]); managed=marked_root(repo,ROOTS[1])
            before=None
            for code in ('en','vi'):
                src=native/code
                (src/'_images').mkdir(parents=True); (src/'_static').mkdir()
                (src/'_images/p.svg').write_text('image')
                (src/'_static/theme.css').write_text('css')
                (src/'_static/documentation_options.js').write_text("LANGUAGE: '%s',"%code)
                (src/'index.html').write_text('<img src="_images/p.svg"><link href="_static/theme.css">')
                stats,common,expected=prepare_language(native,managed,code,{'theme.css'})
                out=managed/code
                (out/'index.html').write_text('<img src="../shared/_images/p.svg"><link href="../shared/_static/theme.css">' if code=='en' else (src/'index.html').read_text())
                self.assertEqual(verify(native,managed,code,common,expected),{'pages':1,'urls':2})
                if code=='en':
                    self.assertEqual(stats['shared_copies'],2); before=snapshot(managed/'shared')
                    self.assertFalse((out/'_images/p.svg').exists())
                else:
                    self.assertEqual(stats['shared_copies'],0); self.assertEqual(before,snapshot(managed/'shared'))
                    self.assertTrue((out/'_images/p.svg').is_symlink())
                self.assertFalse((out/'_static/documentation_options.js').is_symlink())

    def test_override_refused(self):
        with self.assertRaises(ValueError): prepare_language(None,None,'vi',{},overrides={'x':True})

    def test_guard_scope(self):
        from types import SimpleNamespace
        from shared_manual_guard_preview import check_scope
        with tempfile.TemporaryDirectory() as tmp:
            root=marked_root(Path(tmp),ROOTS[1]); out=root/'vi'; out.mkdir()
            app=SimpleNamespace(builder=SimpleNamespace(outdir=out),config=SimpleNamespace(language='vi',shared_assets_enabled=False))
            self.assertEqual(check_scope(app),out)
            app.config.shared_assets_enabled=True
            with self.assertRaises(RuntimeError): check_scope(app)
            app.config.shared_assets_enabled=False; app.config.language='en'
            with self.assertRaises(RuntimeError): check_scope(app)

    def test_receipt_requires_both_guards(self):
        from types import SimpleNamespace
        from shared_manual_guard_preview import finish, RECEIPT
        with tempfile.TemporaryDirectory() as tmp:
            root=marked_root(Path(tmp),ROOTS[1]); out=root/'en'; out.mkdir()
            app=SimpleNamespace(builder=SimpleNamespace(outdir=out),config=SimpleNamespace(language='en',shared_assets_enabled=False),_stage5_guard_counts={'image_guard_calls':1,'static_guard_calls':0})
            with self.assertRaises(RuntimeError): finish(app,None)
            self.assertFalse((out/RECEIPT).exists())
            app._stage5_guard_counts['static_guard_calls']=1
            finish(app,None)
            self.assertTrue((out/RECEIPT).is_file())
