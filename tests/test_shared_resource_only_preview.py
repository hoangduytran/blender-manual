import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from shared_resource_only_preview import prepare, ROOT
from shared_direct_urls_preview import page_context

class IndependentResourcesTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.repo=Path(self.tmp.name).resolve()
        for d in ('manual/images','build_files/theme','packages'):
            (self.repo/d).mkdir(parents=True)
        (self.repo/'manual/images/a.svg').write_text('image')
        (self.repo/'build_files/theme/favicon.png').write_text('icon')
        self.root=self.repo/ROOT
    def run_prepare(self):
        with patch('subprocess.run',side_effect=AssertionError('No Sphinx allowed')):
            return prepare(self.repo,['vi','en','vi'],roots=[self.repo/'packages'])
    def test_cold_warm_and_existing_html_preserved(self):
        old=self.repo/'build-resource-stage5-managed/en';old.mkdir(parents=True)
        html=old/'index.html';html.write_text('keep'); before=html.stat().st_mtime_ns
        a=self.run_prepare();b=self.run_prepare()
        self.assertEqual(a['languages'],['en','vi'])
        self.assertEqual(a['per_language']['en']['direct_common'],2)
        self.assertEqual(b['shared']['_images']['copied'],0)
        self.assertEqual(b['shared']['_static']['copied'],0)
        self.assertEqual(b['per_language']['vi']['links_changed'],0)
        self.assertEqual(b['sphinx_invocations'],0)
        self.assertFalse((self.root/'en/_images/a.svg').exists())
        self.assertTrue((self.root/'vi/_images').is_symlink())
        self.assertEqual((html.read_text(),html.stat().st_mtime_ns),('keep',before))
    def test_override_lifecycle(self):
        self.run_prepare(); p=self.repo/'locale/vi/_images/a.svg';p.parent.mkdir(parents=True);p.write_text('vi')
        self.run_prepare(); link=self.root/'vi/_images/a.svg'
        self.assertEqual(link.resolve(),p); before=link.lstat().st_ino
        p.write_text('changed');self.run_prepare();self.assertEqual(link.lstat().st_ino,before)
        p.unlink();self.run_prepare();self.assertTrue((self.root/'vi/_images').is_symlink())
    def test_static_override_and_shared_edit(self):
        self.run_prepare(); p=self.repo/'locale/vi/_static/favicon.png';p.parent.mkdir(parents=True);p.write_text('vi icon')
        a=self.run_prepare();link=self.root/'vi/_static/favicon.png'
        self.assertEqual(link.resolve(),p)
        source=self.repo/'build_files/theme/favicon.png';source.write_text('new shared icon')
        b=self.run_prepare();self.assertEqual(b['shared']['_static']['copied'],1)
        self.assertEqual(link.read_text(),'vi icon')
        self.assertEqual(b['per_language']['vi']['links_changed'],0)
        p.unlink();self.run_prepare();self.assertEqual(link.resolve(),self.root/'shared/_static/favicon.png')
    def test_english_failure_blocks_consumer(self):
        with patch('shared_resource_only_preview.sync_shared',side_effect=RuntimeError('producer failed')):
            with self.assertRaises(RuntimeError): self.run_prepare()
        self.assertFalse((self.root/'vi').exists())
    def test_unmarked_root(self):
        self.root.mkdir()
        with self.assertRaises(ValueError): self.run_prepare()
    def test_branding_context(self):
        out=self.repo/'en';out.mkdir(); (out/'.direct-common.json').write_text(json.dumps(['_static/blender-logo.svg','_static/favicon.png']))
        app=SimpleNamespace(builder=SimpleNamespace(outdir=out))
        for page,prefix in [('index',''),('nested/page','../')]:
            ctx={'pathto':lambda p:p,'logo_url':prefix+'_static/blender-logo.svg','favicon_url':prefix+'_static/favicon.png'}
            page_context(app,page,None,ctx,None)
            self.assertEqual(ctx['logo_url'],prefix+'../shared/_static/blender-logo.svg')
            self.assertEqual(ctx['favicon_url'],prefix+'../shared/_static/favicon.png')
        ctx={'pathto':lambda p:p,'logo_url':'https://example.org/logo.svg','favicon_url':'_static/local.ico'}
        page_context(app,'index',None,ctx,None)
        self.assertEqual(ctx['logo_url'],'https://example.org/logo.svg');self.assertEqual(ctx['favicon_url'],'_static/local.ico')
