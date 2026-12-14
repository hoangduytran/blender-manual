import sys
import unittest
import tempfile
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from shared_direct_urls_preview import direct_url, install, page_context

class DirectURLTests(unittest.TestCase):
    def test_root_and_nested(self):
        common={'_images/a.svg','_static/css/a.css'}
        self.assertEqual(direct_url('_images/a.svg','index.html',common),'../shared/_images/a.svg')
        self.assertEqual(direct_url('../_static/css/a.css','nested/page.html',common),'../../shared/_static/css/a.css')
    def test_local_and_external_unchanged(self):
        for url in ('_static/documentation_options.js','https://example.com/_images/a.svg','/_images/a.svg','//example.com/_images/a.svg','other.html'):
            self.assertEqual(direct_url(url,'index.html',{'_images/a.svg'}),url)
    def test_query_fragment_and_encoding(self):
        self.assertEqual(direct_url('_images/a%20b.svg?v=1#x','index.html',{'_images/a b.svg'}),'../shared/_images/a%20b.svg?v=1#x')
    def test_unmarked_rejected(self):
        with self.assertRaises(RuntimeError): install(SimpleNamespace(builder=SimpleNamespace(name='html',outdir='/nonexistent')))

    def test_static_helpers_close_over_original_pathto(self):
        class SafeHTML(str):
            pass
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'en'; out.mkdir()
            (out/'.direct-common.json').write_text(json.dumps(['_static/styles/a.css','_static/scripts/a.js','_images/a.svg']))
            app=SimpleNamespace(builder=SimpleNamespace(outdir=out))
            for page,prefix in [('index',''),('nested/page','../')]:
                def original(path): return prefix+path
                context=dict(pathto=original,
                    css_tag=lambda name: SafeHTML(f'<link href="{original(name)}?v=1">'),
                    js_tag=lambda name: SafeHTML(f'<script src="{original(name)}"></script>'),
                    body=f'<img src="{prefix}_images/a.svg">')
                page_context(app,page,None,context,None)
                css=context['css_tag']('_static/styles/a.css')
                self.assertIsInstance(css,SafeHTML)
                self.assertIn(prefix+'../shared/_static/styles/a.css?v=1',css)
                self.assertIn(prefix+'../shared/_static/scripts/a.js',context['js_tag']('_static/scripts/a.js'))
                self.assertIn(prefix+'_static/documentation_options.js',context['js_tag']('_static/documentation_options.js'))
                self.assertIn(prefix+'../shared/_images/a.svg',context['body'])
                self.assertEqual(context['pathto']('_static/styles/a.css'),prefix+'../shared/_static/styles/a.css')
