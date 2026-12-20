import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import json
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'tools'))
from resources.prepared_tree import prepare, refresh_shared_images, refresh_shared_static, ROOT, STATIC_PUBLICATION
from resources.urls import page_context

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
        with patch('resources.prepared_tree.sync_shared',side_effect=RuntimeError('producer failed')):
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
        with patch('resources.prepared_tree.inventory', side_effect=AssertionError('inventory')):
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
        with patch('resources.prepared_tree.save_manifest', side_effect=RuntimeError('interrupted')):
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
        with patch('resources.prepared_tree.inventory', side_effect=AssertionError('unexpected inventory')):
            result = refresh_shared_static(self.repo, self.root, ['en','vi'], {css, script})
        assert result is not None
        self.assertEqual(result['shared']['_static']['copied'], 2)
        # Review F1 M10: the watcher skips geometry work on exactly this publication value.
        self.assertEqual(result['publication'], STATIC_PUBLICATION)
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


class ManagedRootLockTests(unittest.TestCase):
    """C2 (D8): the one managed-root lock refuses a symbolic link in place of its file."""

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.dir=Path(self.tmp.name)

    def test_lock_refuses_a_symbolic_link_and_leaves_its_target_alone(self):
        from resources.prepared_tree import lock
        target=self.dir/'elsewhere'; target.write_text('kept')
        link=self.dir/'.lock'; link.symlink_to(target)
        with self.assertRaises(OSError):
            with lock(link):
                pass
        self.assertEqual(target.read_text(),'kept')
        self.assertTrue(link.is_symlink())

    def test_lock_creates_a_private_file_and_reports_contention(self):
        from resources.prepared_tree import lock
        path=self.dir/'.lock'
        with lock(path):
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with self.assertRaisesRegex(RuntimeError,'Another integrated'):
                with lock(path, nonblocking=True):
                    pass
        with lock(path, shared=True), lock(path, shared=True, nonblocking=True):
            pass


class SurvivingResourceHelpersTests(unittest.TestCase):
    """Coverage restored for production helpers whose tests went with the preview modules in C1 (review of 87d80f89d, §2)."""

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name).resolve()

    def test_image_inventory_refuses_case_folded_names_and_source_links(self):
        from resources.images import inventory
        root=self.base/'images'; (root/'nested').mkdir(parents=True)
        (root/'a.png').write_bytes(b'a')
        self.assertEqual(set(inventory(root,flatten=True)),{'a.png'})
        (root/'nested/A.png').write_bytes(b'A')
        with self.assertRaisesRegex(ValueError,'Ambiguous asset name'):
            inventory(root,flatten=True)
        (root/'nested/A.png').unlink()
        (root/'link.png').symlink_to(root/'a.png')
        with self.assertRaisesRegex(ValueError,'Source symlink'):
            inventory(root,flatten=True)

    def test_static_collect_leaves_out_generated_and_templates_and_refuses_case_collisions(self):
        from resources.static_assets import collect
        first,second=self.base/'pkg',self.base/'theme'
        first.mkdir(); second.mkdir()
        for name in ('translations.js','x.js.jinja','doctools.js'):
            (first/name).write_text(name)
        self.assertEqual(set(collect([first])),{'doctools.js'})
        (second/'a.js').write_text('theme')
        (first/'A.js').write_text('package')   # same name ignoring case, in another source root
        with self.assertRaisesRegex(ValueError,'Ambiguous static path'):
            collect([first,second])

    def test_prepare_through_an_aliased_repository_path_override_then_removal(self):
        real=self.base/'physical/nested/repo'
        for d in ('manual/images','build_files/theme','packages'):
            (real/d).mkdir(parents=True)
        (real/'manual/images/a.svg').write_text('English A')
        (real/'build_files/theme/favicon.png').write_text('icon')
        alias=self.base/'alias'; alias.symlink_to(real,target_is_directory=True)
        def run():
            with patch('subprocess.run',side_effect=AssertionError('No Sphinx allowed')):
                return prepare(alias,['vi','en'],roots=[alias/'packages'])
        run()
        root=real/ROOT
        self.assertTrue((root/'vi/_images').is_symlink())
        own=alias/'locale/vi/_images'; own.mkdir(parents=True); (own/'a.svg').write_text('Vietnamese A')
        run()
        self.assertEqual((root/'vi/_images/a.svg').read_text(),'Vietnamese A')
        self.assertEqual((root/'shared/_images/a.svg').read_text(),'English A')
        self.assertEqual(run()['per_language']['vi']['links_changed'],0)
        (own/'a.svg').unlink(); run()
        self.assertTrue((root/'vi/_images').is_symlink())
        self.assertEqual((root/'vi/_images/a.svg').read_text(),'English A')


class SharedCopyRecoveryTests(unittest.TestCase):
    """Review of 87d80f89d §1.3: a shared copy whose rename never reached storage is copied again, never reused."""

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        base=Path(self.tmp.name).resolve()
        self.shared=base/'shared'; (self.shared/'sub').mkdir(parents=True)
        self.source=base/'source.png'; self.source.write_bytes(b'version 1')
        self.sources={'sub/a.png':self.source}
        self.staging=base/'staging'; self.staging.mkdir()

    def test_a_lost_rename_or_a_lost_file_is_copied_again(self):
        from functools import partial
        from resources.prepared_tree import sync_shared as sync
        import os
        sync_shared=partial(sync,scratch=self.staging)
        target=self.shared/'sub/a.png'
        first,_=sync_shared(self.shared,self.sources,{})
        kept=self.shared.parent/'old-inode'; os.link(target,kept)   # the directory entry before the next rename
        self.source.write_bytes(b'version 2')
        second,stats=sync_shared(self.shared,self.sources,first)
        self.assertEqual((stats['copied'],target.read_bytes()),(1,b'version 2'))
        # As after a crash that lost the unsynced directory entry of that rename:
        # the name still points at the previous file, while the durable manifest names the new copy.
        os.replace(kept,target)
        self.assertEqual(target.read_bytes(),b'version 1')
        third,stats=sync_shared(self.shared,self.sources,second)
        self.assertEqual((stats['copied'],stats['reused'],target.read_bytes()),(1,0,b'version 2'))
        # As after a crash that lost the entry of a first copy: the name is missing.
        target.unlink()
        fourth,stats=sync_shared(self.shared,self.sources,third)
        self.assertEqual((stats['copied'],target.read_bytes()),(1,b'version 2'))
        _,stats=sync_shared(self.shared,self.sources,fourth)
        self.assertEqual((stats['copied'],stats['reused']),(0,1))


class PreparationReportTests(unittest.TestCase):
    """Interpretation of a preparation report by its owner (moved from the watcher and managed_command, CP8 C5a)."""

    def report(self, **changes):
        """A report of an English preparation of en and vi that wrote nothing."""
        report = {'producer': 'en', 'languages': ['en', 'vi'], 'sphinx_build_calls': 0,
                  'per_language': {'en': {'links_changed': 0}, 'vi': {'links_changed': 0}},
                  'shared': {'_images': {'copied': 0, 'removed': 0}}}
        report.update(changes)
        return report

    def test_english_preparation(self):
        from resources.prepared_tree import is_english_preparation
        self.assertTrue(is_english_preparation(self.report(), ('en', 'vi')))
        for change in ({'producer': 'vi'}, {'sphinx_build_calls': 1}, {'languages': ['vi', 'en']}):
            self.assertFalse(is_english_preparation(self.report(**change), ['en', 'vi']), change)
        with self.assertRaises(KeyError):
            is_english_preparation({}, ['en'])

    def test_reload_languages(self):
        from resources.prepared_tree import reload_languages
        locale = Path('/repo/locale')
        codes = ['en', 'vi']
        self.assertEqual(reload_languages(self.report(), codes, locale, []), set())
        links = self.report(per_language={'en': {'links_changed': 0}, 'vi': {'links_changed': 2}})
        self.assertEqual(reload_languages(links, codes, locale, []), {'vi'})
        shared = self.report(shared={'_images': {'copied': 1, 'removed': 0}})
        self.assertEqual(reload_languages(shared, codes, locale, []), {'en', 'vi'})
        # A refresh names the languages itself; its shared writes do not widen them.
        named = self.report(shared={'_images': {'copied': 1, 'removed': 0}}, reload_languages=['en'])
        self.assertEqual(reload_languages(named, codes, locale, []), {'en'})
        generated = self.report(generated_static={'vi': {'generated_writes': 1}, 'en': {'generated_writes': 0}})
        self.assertEqual(reload_languages(generated, codes, locale, []), {'vi'})
        paths = [locale/'vi/_static/a.css', locale/'fr/_static/b.css', locale, Path('/repo/manual/a.png')]
        self.assertEqual(reload_languages(self.report(), codes, locale, paths), {'vi'})
