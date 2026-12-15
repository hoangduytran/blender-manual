import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from shared_resource_only_preview import prepare, refresh_shared_images, refresh_shared_static, ROOT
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

    def test_targeted_update_keeps_links_and_override(self):
        override = self.repo/'locale/vi/_images/a.svg'
        override.parent.mkdir(parents=True)
        override.write_text('Vietnamese image')
        self.run_prepare()
        link = self.root/'vi/_images/a.svg'
        before = link.lstat().st_ino
        source = self.repo/'manual/images/a.svg'
        source.write_text('changed content')
        with patch('shared_resource_only_preview.inventory', side_effect=AssertionError('inventory')):
            result = refresh_shared_images(self.repo, self.root, ['en','vi'], {source})
        self.assertEqual(result['shared']['_images']['copied'], 1)
        self.assertEqual(result['reload_languages'], ['en'])
        self.assertEqual(link.lstat().st_ino, before)
        self.assertEqual(link.read_text(), 'Vietnamese image')
        self.assertEqual((self.root/'shared/_images/a.svg').read_text(), 'changed content')
        self.assertEqual(self.run_prepare()['shared']['_images']['copied'], 0)

    def test_targeted_rejects_new_inode_and_recovers_corrupt_receipt(self):
        self.run_prepare()
        source = self.repo/'manual/images/a.svg'
        substitute = source.with_name('incoming.svg')
        substitute.write_text('replacement')
        substitute.replace(source)
        self.assertIsNone(refresh_shared_images(self.repo, self.root, ['en','vi'], {source}))
        manifest = self.root/'.images.json'
        manifest.write_text('{')
        self.assertIsNone(refresh_shared_images(self.repo, self.root, ['en','vi'], {source}))
        self.assertEqual(self.run_prepare()['shared']['_images']['copied'], 1)
        self.assertEqual((self.root/'shared/_images/a.svg').read_text(), 'replacement')

    def test_interrupted_targeted_copy_reconciles_from_manifest(self):
        self.run_prepare()
        source = self.repo/'manual/images/a.svg'
        source.write_text('changed')
        with patch('shared_resource_only_preview.save_manifest', side_effect=RuntimeError('interrupted')):
            with self.assertRaisesRegex(RuntimeError, 'interrupted'):
                refresh_shared_images(self.repo, self.root, ['en','vi'], {source})
        self.assertIsNone(refresh_shared_images(self.repo, self.root, ['en','vi'], {source}))
        self.assertEqual(self.run_prepare()['shared']['_images']['copied'], 1)
        self.assertEqual(self.run_prepare()['shared']['_images']['copied'], 0)

    def test_multi_image_batch_and_directory_rename(self):
        source = self.repo/'manual/images/a.svg'
        nested = source.parent/'nested'
        nested.mkdir()
        other = nested/'b.svg'
        other.write_text('another image')
        self.run_prepare()
        source.write_text('changed a')
        other.write_text('changed b')
        result = refresh_shared_images(self.repo, self.root, ['en','vi'], {source, other})
        self.assertEqual(result['shared']['_images']['copied'], 2)
        self.assertEqual(result['reload_languages'], ['en','vi'])
        renamed = nested.with_name('renamed')
        nested.rename(renamed)
        self.assertIsNone(refresh_shared_images(self.repo, self.root, ['en','vi'], {nested, renamed}))
        self.run_prepare()
        (renamed/'b.svg').rename(renamed/'c.svg')
        self.assertIsNone(refresh_shared_images(self.repo, self.root, ['en','vi'],
                                                {renamed/'b.svg', renamed/'c.svg'}))
        result = self.run_prepare()['shared']['_images']
        self.assertEqual((result['copied'], result['removed']), (1, 1))
        self.assertEqual((self.root/'vi/_images/c.svg').read_text(), 'changed b')

    def test_css_and_javascript_reconcile_without_replacing_links(self):
        css = self.repo/'build_files/theme/manual.css'
        script = self.repo/'build_files/theme/manual.js'
        for source in (css, script):
            source.write_text('initial')
        self.run_prepare()
        links = [self.root/'vi/_static'/source.name for source in (css, script)]
        before = [link.lstat().st_ino for link in links]
        for source in (css, script):
            source.write_text('updated')
        self.assertIsNone(refresh_shared_images(self.repo, self.root, ['en','vi'], {css, script}))
        self.assertEqual(self.run_prepare()['shared']['_static']['copied'], 2)
        self.assertEqual([link.lstat().st_ino for link in links], before)
        self.assertEqual([link.read_text() for link in links], ['updated', 'updated'])
    def test_targeted_shared_css_and_js_respect_local_overrides(self):
        theme = self.repo/'build_files/theme'
        folder = theme/'js'
        folder.mkdir()
        css, script = theme/'manual.css', folder/'manual.js'
        css.write_text('old style')
        script.write_text('old script')
        override = self.repo/'locale/vi/_static/js/manual.js'
        override.parent.mkdir(parents=True)
        override.write_text('localized script')
        self.run_prepare()
        localized = self.root/'vi/_static/js/manual.js'
        style_link = self.root/'vi/_static/manual.css'
        inodes = [entry.lstat().st_ino for entry in (localized, style_link)]

        css.write_text('new style')
        script.write_text('new script')
        with patch('shared_resource_only_preview.inventory', side_effect=AssertionError('unexpected inventory')):
            result = refresh_shared_static(self.repo, self.root, ['en','vi'], {css, script})
        self.assertEqual(result['shared']['_static']['copied'], 2)
        self.assertEqual(result['reload_languages'], ['en','vi'])
        self.assertEqual([entry.lstat().st_ino for entry in (localized, style_link)], inodes)
        self.assertEqual((self.root/'shared/_static/js/manual.js').read_text(), 'new script')
        self.assertEqual(localized.read_text(), 'localized script')

        script.write_text('newer script')
        self.assertEqual(
            refresh_shared_static(self.repo, self.root, ['en','vi'], {script})['reload_languages'], ['en']
        )
        replacement = theme/'replacement.css'
        replacement.write_text('replacement')
        replacement.replace(css)
        self.assertIsNone(refresh_shared_static(self.repo, self.root, ['en','vi'], {css}))
        self.assertEqual(style_link.read_text(), 'new style')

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
