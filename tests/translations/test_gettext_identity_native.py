"""7B-01 actual compiler and search integration on isolated real PO/MO files.

No production paths are passed to the compiler or Sphinx.
"""
import contextlib
import gettext
import hashlib
import io
import os
import pickle
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / 'tools'))
from babel.messages.catalog import Catalog
from babel.messages.pofile import write_po
from common.build_config import MultiLanguageBuildConfig
from common.semantic_identity import message_key, snapshot_contexts
from translations import smart_mo_compile as compiler
from search.po_parser import read_po_file
from search.index_builder import build_records, deduplicate_by_msgid
from sphinx_intl.catalog import load_po


def fingerprint(path):
    s = path.stat()
    return (s.st_ino, s.st_size, s.st_mtime_ns, hashlib.sha256(path.read_bytes()).hexdigest())


class NativeIdentityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='stage7b01-native-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.src = self.root/'manual'; self.src.mkdir()
        for name in ('x','y','z'):
            (self.src/(name+'.rst')).write_text(name.upper()+'\n=\n\nPlain text.\n', encoding='utf-8')
        self.po = self.root/'locale/vi/LC_MESSAGES/blender_manual.po'
        self.po.parent.mkdir(parents=True)
        self.catalog = self.make_catalog()
        self.write()
        self.config = MultiLanguageBuildConfig.from_inputs(self.root, languages=['vi'], build_root='build', no_intersphinx=True)
        self.cfg = compiler.ShardRunConfig.from_build_config(self.config,'vi')
        self.assertTrue(self.cfg.no_touch_rst)
        self.assertEqual(self.cfg.po_path,self.po)
        self.source_before = {p.name:fingerprint(p) for p in self.src.glob('*.rst')}

    def make_catalog(self):
        # Two plural forms deliberately exercise runtime metadata even though
        # the fixture's target output code is vi. A separate vi test uses its
        # native one-form catalogue.
        c=Catalog(locale='en')
        c.fuzzy=False
        c.add('Add','plain',locations=[('manual/x.rst',1)])
        c.add('Add','empty-context',context='',locations=[('manual/x.rst',2)])
        c.add('Add','brush',context='Brush',locations=[('manual/x.rst',3),('manual/z.rst',1)])
        c.add('Add','strip',context='Strip',locations=[('manual/y.rst',1)])
        c.add(('item','items'),('one-item','many-items'),context='Count',locations=[('manual/y.rst',2)])
        c.add('Plain text.','Nội dung thử.',locations=[('manual/x.rst',4)])
        return c

    def write(self):
        p=self.po.with_suffix('.temporary')
        with p.open('wb') as f: write_po(f,snapshot_contexts(self.catalog),width=4096)
        p.replace(self.po)
        # Atomic replacement also makes ordinary timestamp+size detection
        # reliable on the native APFS test volume.
        os.utime(self.po,ns=(time.time_ns(),time.time_ns()))

    def compile(self):
        before=time.monotonic()
        out=io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(compiler._main_shard(self.cfg),0)
        log=out.getvalue()
        print('NATIVE compiler elapsed=%.4fs %s' % (time.monotonic()-before,log.strip().replace('\n',' | ')))
        self.assertEqual(self.source_before,{p.name:fingerprint(p) for p in self.src.glob('*.rst')})
        return log

    def mo(self,name):
        return self.cfg.shard_lc_dir/(name+'.mo')

    def translations(self,name):
        with self.mo(name).open('rb') as f: return gettext.GNUTranslations(f)

    def mo_state(self):
        return {p.relative_to(self.cfg.shard_lc_dir).as_posix(): fingerprint(p) for p in self.cfg.shard_lc_dir.rglob('*.mo')}

    def assert_contexts(self):
        x,y,z=(self.translations(n) for n in ('x','y','z'))
        self.assertEqual(x.gettext('Add'),'plain')
        self.assertEqual(x.pgettext('','Add'),'empty-context')
        self.assertEqual(x.pgettext('Brush','Add'),'brush')
        self.assertEqual(x.pgettext('Strip','Add'),'Add')
        self.assertEqual(y.pgettext('Strip','Add'),'strip')
        self.assertEqual(y.pgettext('Brush','Add'),'Add')
        self.assertEqual(z.pgettext('Brush','Add'),'brush')
        self.assertEqual(y.npgettext('Count','item','items',1),'one-item')
        self.assertEqual(y.npgettext('Count','item','items',2),'many-items')

    def test_full_compile_maps_and_snapshot(self):
        self.compile(); self.assert_contexts()
        cache=compiler._read_cache(self.cfg.cache_path)
        self.assertEqual(cache[compiler.CacheKey.VERSION],4)
        key=message_key('Add','Brush')
        self.assertEqual(cache[compiler.CacheKey.MSGID_TO_DOCS][key],{'x','z'})
        self.assertEqual(cache[compiler.CacheKey.MSGID_TO_DOCS][message_key('Add','Strip')],{'y'})
        self.assertIn(key,cache[compiler.CacheKey.DOC_TO_MSGIDS]['x'])
        self.assertNotIn(key,cache[compiler.CacheKey.DOC_TO_MSGIDS]['y'])
        old=load_po(str(self.cfg.snapshot_path))
        self.assertEqual(compiler._msgid_to_translation(old),compiler._msgid_to_translation(self.catalog))
        self.assertEqual(old.get('Add',context='').string,'empty-context')
        state=self.mo_state()
        self.assertIn('tier 1',self.compile())
        self.assertEqual(state,self.mo_state())

    def test_partial_context_change_only_two_referenced_shards(self):
        self.compile(); before=self.mo_state()
        self.catalog.get('Add',context='Brush').string='brush-updated'
        self.write(); log=self.compile()
        self.assertIn('partial',log)
        self.assertEqual(self.cfg.snapshot_path.read_bytes(), self.po.read_bytes())
        after=self.mo_state()
        self.assertEqual({n for n in before if before[n]!=after[n]},{'x.mo','z.mo'})
        self.assertEqual(self.translations('x').pgettext('Brush','Add'),'brush-updated')
        self.assertEqual(self.translations('z').pgettext('Brush','Add'),'brush-updated')
        self.assertEqual(self.translations('y').pgettext('Strip','Add'),'strip')
        self.assertEqual(self.translations('x').gettext('Add'),'plain')

    def test_plural_value_only_change(self):
        self.compile(); before=self.mo_state()
        self.catalog.get('item',context='Count').string=('one-item','updated-plural')
        self.write(); self.compile()
        after=self.mo_state()
        self.assertEqual({n for n in before if before[n]!=after[n]},{'y.mo'})
        self.assertEqual(self.translations('y').npgettext('Count','item','items',2),'updated-plural')

    def test_fuzzy_removal_and_reference_move(self):
        self.compile()
        original=load_po(str(self.cfg.snapshot_path))
        self.catalog.get('Add',context='Brush').flags.add('fuzzy')
        self.assertIn(message_key('Add','Brush'),compiler._changed_msgids_vs_snapshot(self.catalog,original))
        self.write(); self.compile()
        self.assertEqual(self.translations('x').pgettext('Brush','Add'),'Add')
        self.assertEqual(self.translations('z').pgettext('Brush','Add'),'Add')
        self.assertEqual(self.translations('y').pgettext('Strip','Add'),'strip')
        self.catalog.get('Add',context='Strip').locations=[('manual/z.rst',10)]
        self.write(); self.compile()
        self.assertEqual(self.translations('y').pgettext('Strip','Add'),'Add')
        self.assertEqual(self.translations('z').pgettext('Strip','Add'),'strip')
        self.catalog.delete('Add',context='Strip')
        self.write(); self.compile()
        self.assertEqual(self.translations('z').pgettext('Strip','Add'),'Add')

    def test_comment_and_line_number_only_changes(self):
        self.compile(); before=self.mo_state()
        msg=self.catalog.get('Add',context='Brush')
        msg.user_comments.append('translator note')
        msg.locations=[('manual/x.rst',33),('manual/z.rst',99)]
        self.write(); log=self.compile()
        self.assertIn('tier 3',log)
        self.assertEqual(before,self.mo_state())

    def test_legacy_v2_v3_migration_reconciles_bad_shard_preserves_environment(self):
        self.compile()
        env=self.cfg.doctree_dir/'environment.pickle'
        env.parent.mkdir(parents=True,exist_ok=True);env.write_bytes(b'fixture environment sentinel')
        saved=fingerprint(env)
        for version in (2,3):
            with self.subTest(version=version):
                cache=compiler._read_cache(self.cfg.cache_path)
                cache[compiler.CacheKey.VERSION]=version
                cache[compiler.CacheKey.OLD_MAP]={'Add':'wrong collapsed baseline'}
                cache.pop(compiler.CacheKey.RUNTIME_META,None)
                if version==2:cache.pop(compiler.CacheKey.LAYOUT_HASH,None)
                compiler._write_cache(self.cfg.cache_path,cache)
                self.assertIsNone(compiler._read_cache(self.cfg.cache_path))
                self.assertIsNotNone(compiler._read_cache(self.cfg.cache_path,allow_legacy=True))
                # Simulate the old compiler having emitted the wrong MO for x.
                self.mo('x').write_bytes(self.mo('y').read_bytes())
                log=self.compile()
                self.assertIn('semantic identity migration',log)
                self.assert_contexts()
                self.assertEqual(compiler._read_cache(self.cfg.cache_path)[compiler.CacheKey.VERSION],4)
                self.assertEqual(saved,fingerprint(env))

    def test_corrupt_cache_recovery(self):
        self.compile(); self.cfg.cache_path.write_bytes(b'not a pickle')
        self.assertIsNone(compiler._read_cache(self.cfg.cache_path))
        self.compile(); self.assert_contexts()
        self.assertEqual(compiler._read_cache(self.cfg.cache_path)[compiler.CacheKey.VERSION],4)
        self.cfg.cache_path.write_bytes(pickle.dumps({'version':[]}))
        self.assertIsNone(compiler._read_cache(self.cfg.cache_path,allow_legacy=True))

    def test_search_preserves_context_and_every_plural_slot(self):
        entries=read_po_file(self.po)
        records=deduplicate_by_msgid(build_records(entries,{},'vi','manual/','.rst','.html'))
        adds=[r for r in records if r.msgid=='Add']
        self.assertEqual({(r.msgctxt,r.msgstr) for r in adds},{(None,'plain'),('','empty-context'),('Brush','brush'),('Strip','strip')})
        p=[r for r in records if r.msgctxt=='Count']
        self.assertEqual({(r.msgid,r.msgstr) for r in p},{('item','one-item'),('items','many-items')})
        self.assertTrue(all(r.msgstr_plural==('one-item','many-items') for r in p))
        self.assertEqual(len({r.semantic_key for r in adds}),4)

    def test_real_vietnamese_one_form_and_sphinx_fixture(self):
        c=Catalog(locale='vi');c.fuzzy=False
        c.add('Plain text.','Nội dung thử.',locations=[('manual/x.rst',4)])
        c.add(('item','items'),('mục',),context='Count',locations=[('manual/x.rst',4)])
        self.catalog=c;self.write();self.compile()
        t=self.translations('x')
        self.assertEqual(t.npgettext('Count','item','items',1),'mục')
        self.assertEqual(t.npgettext('Count','item','items',2),'mục')
        conf=self.src/'conf.py'
        conf.write_text('project="Identity fixture"\nroot_doc="x"\nhtml_theme="basic"\n'
            'language="vi"\ngettext_compact=False\ngettext_auto_build=False\n'
            'locale_dirs='+repr([str(self.cfg.shard_root)])+'\n',encoding='utf-8')
        out=self.root/'fixture-html';doctrees=self.root/'fixture-doctrees'
        proc=subprocess.run([sys.executable,'-m','sphinx','-b','html','-d',str(doctrees),str(self.src),str(out)],capture_output=True,text=True)
        print('NATIVE Sphinx fixture:\n'+proc.stdout+proc.stderr)
        self.assertEqual(proc.returncode,0)
        self.assertIn('Nội dung thử.',(out/'x.html').read_text(encoding='utf-8'))


if __name__=='__main__':unittest.main(verbosity=2)
