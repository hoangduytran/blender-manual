"""Actual compiler receipt acceptance in isolated catalogs, not production."""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_gettext_identity_native as base
from translations import smart_mo_compile as compiler
from translations import compiler_receipt as receipt
from common import durability
from common.semantic_identity import message_key


class NativeReceiptTests(unittest.TestCase):
    setUp = base.NativeIdentityTests.setUp
    make_catalog = base.NativeIdentityTests.make_catalog
    write = base.NativeIdentityTests.write
    compile = base.NativeIdentityTests.compile
    mo = base.NativeIdentityTests.mo
    mo_state = base.NativeIdentityTests.mo_state
    translations = base.NativeIdentityTests.translations

    def read(self):
        data = json.loads(receipt.receipt_path(self.cfg).read_text(encoding='utf-8'))
        print('NATIVE receipt '+json.dumps(data,ensure_ascii=True,sort_keys=True))
        return data

    def unresolved(self, record):
        return receipt.load_unresolved(self.cfg.cache_dir, record['unresolved_source_references'])

    def compile_read(self):
        self.compile(); result=self.read()
        self.assertEqual(result['status'],'compiled')
        self.assertEqual(result['render_status'],'not_tracked')
        self.assertEqual(result['input_fingerprint'],hashlib.sha256(self.po.read_bytes()).hexdigest())
        self.assertNotIn('rendered_generation',result)
        return result

    def mutate(self, text='brush B'):
        self.catalog.get('Add',context='Brush').string=text; self.write()

    def test_cold_and_noop(self):
        a=self.compile_read()
        self.assertEqual(a['mo_shards']['created'],['x','y','z'])
        self.assertIsNone(a['effective_document_translations_changed'])
        self.assertFalse(a['semantic_baseline_known'])
        before=self.mo_state();b=self.compile_read()
        self.assertEqual(before,self.mo_state())
        self.assertEqual(b['affected_documents'],[])
        self.assertEqual(b['unconsumed_intent_documents'],['x','y','z'])
        self.assertEqual(b['mo_shards'],{'created':[],'modified':[],'removed':[]})
        self.assertEqual(b['changed_effective_translations'],[])
        self.assertFalse(b['effective_document_translations_changed'])
        self.assertEqual(b['input_fingerprint'],a['input_fingerprint'])
        old=receipt.receipt_path(self.cfg).stat()
        self.compile_read();new=receipt.receipt_path(self.cfg).stat()
        self.assertEqual((old.st_ino,old.st_mtime_ns),(new.st_ino,new.st_mtime_ns))

    def test_context_change_and_unresolved_reference(self):
        self.catalog.get('Add',context='Brush').locations.append(('manual/missing.rst',4))
        self.write();self.compile_read();before=self.mo_state()
        self.mutate();b=self.compile_read();after=self.mo_state()
        self.assertEqual(b['compilation_mode'],'partial')
        self.assertEqual(b['semantic_changed_documents'],['x','z'])
        self.assertEqual(b['affected_documents'],['x','z'])
        self.assertEqual(b['mo_shards'],{'created':[],'modified':['x','z'],'removed':[]})
        self.assertEqual({k for k in before if before[k]!=after[k]},{'x.mo','z.mo'})
        key=message_key('Add','Brush')
        self.assertEqual(b['changed_effective_translations'],[{'identity':key,'before':'brush','after':'brush B'}])
        rows=self.unresolved(b)
        self.assertIn({'identity':key,'reference':'manual/missing.rst'},rows)
        # A full build: a missing document is a real diagnostic, not "outside scope".
        self.assertEqual(b['unresolved_source_references']['classes']['missing'],1)
        self.assertEqual(self.translations('x').pgettext('Brush','Add'),'brush B')
        self.assertEqual(self.translations('y').pgettext('Strip','Add'),'strip')
        again=self.compile_read()['unresolved_source_references']
        self.assertEqual(again['sha256'],b['unresolved_source_references']['sha256'])
        self.assertTrue(again['reused'])

    def test_comment_reference_move_and_fuzzy(self):
        self.compile_read();before=self.mo_state()
        m=self.catalog.get('Add',context='Strip');m.user_comments.append('comment only');self.write()
        b=self.compile_read();self.assertEqual(b['affected_documents'],[]);self.assertEqual(before,self.mo_state())
        m.locations=[('manual/z.rst',9)];self.write();c=self.compile_read()
        self.assertEqual(c['changed_effective_translations'],[])
        self.assertEqual(c['semantic_changed_documents'],['y','z'])
        self.assertEqual(c['mo_shards']['modified'],['y','z'])
        m.flags.add('fuzzy');self.write();d=self.compile_read()
        self.assertEqual(d['semantic_changed_documents'],['z'])
        self.assertEqual(d['changed_effective_translations'],[{'identity':message_key('Add','Strip'),'before':'strip','after':None}])
        self.assertEqual(self.translations('z').pgettext('Strip','Add'),'Add')

    def test_plural_and_orphan_only(self):
        self.compile_read()
        self.catalog.get('item',context='Count').string=('one-item','more-items');self.write();b=self.compile_read()
        self.assertEqual(b['semantic_changed_documents'],['y']);self.assertEqual(b['mo_shards']['modified'],['y'])
        self.assertEqual(self.translations('y').npgettext('Count','item','items',2),'more-items')
        self.catalog.add('Orphan','No document');self.write();c=self.compile_read()
        self.assertEqual(c['mo_shards']['created'],['__orphan__'])
        self.assertEqual(c['affected_documents'],[])
        self.assertFalse(c['effective_document_translations_changed'])
        self.assertIn({'identity':'Orphan','reference':''},self.unresolved(c))
        self.assertEqual(c['unresolved_source_references']['classes']['uncertain'],1)
        self.catalog.delete('Orphan');self.write();d=self.compile_read()
        self.assertEqual(d['mo_shards']['removed'],['__orphan__'])
        self.assertEqual(d['affected_documents'],[])

    def test_cli_cross_process_and_plain_cache_keys(self):
        self.config.write_snapshots()
        argv=[sys.executable,str(base.REPO/'tools/translations/smart_mo_compile.py'),
              '--language','vi','--build-config',str(self.config.invocation_snapshot_path)]
        for i in range(2):
            p=subprocess.run(argv,capture_output=True,text=True)
            print('NATIVE CLI:\n'+p.stdout+p.stderr)
            self.assertEqual(p.returncode,0)
        self.assertEqual(self.read()['affected_documents'],[])
        c=compiler._read_cache(self.cfg.cache_path)
        self.assertIsNotNone(c);self.assertTrue(all(type(k) is str for k in c))
        self.mutate();self.assertEqual(self.compile_read()['mo_shards']['modified'],['x','z'])

    def test_actual_process_death_after_first_shard_write(self):
        self.compile_read();before=self.mo_state();self.mutate()
        self.config.write_snapshots()
        child='''import os,sys
sys.path.insert(0,sys.argv[1])
from common.build_config import MultiLanguageBuildConfig
from translations import smart_mo_compile as c
from translations import compiler_receipt as r
from common import durability
cfg=c.ShardRunConfig.from_build_config(MultiLanguageBuildConfig.from_json(sys.argv[2]),'vi')
real=durability.replace_file
def fail(path,data,**options):
    real(path,data,**options)
    if path.suffix=='.mo':
        assert r.receipt_path(cfg).is_file()
        os._exit(79)
durability.replace_file=fail
sys.exit(c._main_shard(cfg))
'''
        p=subprocess.run([sys.executable,'-c',child,str(base.REPO/'tools'),str(self.config.invocation_snapshot_path)],capture_output=True,text=True)
        print('NATIVE injected exit:',p.returncode,p.stdout,p.stderr)
        self.assertEqual(p.returncode,79)
        prepared=self.read();self.assertEqual(prepared['status'],'prepared');self.assertEqual(prepared['planned_shards'],['x','z'])
        after=self.mo_state();self.assertEqual(sum(before[k]!=after[k] for k in before),1)
        result=self.compile_read()
        self.assertEqual(result['recovery_status'],'reconciled_interruption')
        self.assertEqual(result['recovery_documents'],['x','z'])
        self.assertEqual(result['affected_documents'],['x','z'])
        self.assertEqual(self.translations('x').pgettext('Brush','Add'),'brush B')
        self.assertEqual(self.translations('z').pgettext('Brush','Add'),'brush B')

    def test_language_locks_refuse_a_linked_lock_file(self):
        """C2 (D8): the compiler and render_lock no longer follow a symbolic link in place of the language lock."""
        from translations.pending_invalidations import render_lock
        self.compile_read()
        outside=self.cfg.cache_dir.parent/'outside-lock-target'; outside.write_text('kept')
        lock=self.cfg.lock_path; lock.unlink(missing_ok=True); lock.symlink_to(outside)
        with self.assertRaises(OSError):compiler._main_shard(self.cfg)
        with self.assertRaises(RuntimeError):
            with render_lock(self.cfg):pass
        self.assertEqual(outside.read_text(),'kept')

    def test_failure_after_cache_before_final_receipt(self):
        self.compile_read();self.mutate()
        with patch.object(receipt.Receipt,'finish',side_effect=RuntimeError('injected after cache')):
            with self.assertRaisesRegex(RuntimeError,'injected after cache'):compiler._main_shard(self.cfg)
        self.assertEqual(self.read()['status'],'prepared')
        before=self.mo_state();b=self.compile_read()
        self.assertEqual(before,self.mo_state())
        self.assertEqual(b['mo_shards'],{'created':[],'modified':[],'removed':[]})
        self.assertEqual(b['recovery_documents'],['x','z'])
        self.assertEqual(b['affected_documents'],['x','z'])

    def test_input_changes_during_mo_write_cannot_ack_newer_po(self):
        a=self.compile_read();self.mutate();real=durability.replace_file;changed=False
        def edit_after_write(path,data,**options):
            nonlocal changed
            real(path,data,**options)
            if path.suffix=='.mo' and not changed:
                changed=True;self.mutate('brush C')
        with patch.object(durability,'replace_file',side_effect=edit_after_write):
            with self.assertRaisesRegex(RuntimeError,'PO changed during compilation'):compiler._main_shard(self.cfg)
        self.assertTrue(changed);self.assertEqual(self.read()['status'],'prepared')
        self.assertEqual(compiler._read_cache(self.cfg.cache_path)['raw_hash'],a['input_fingerprint'])
        b=self.compile_read();self.assertEqual(b['recovery_documents'],['x','z'])
        self.assertEqual(self.translations('x').pgettext('Brush','Add'),'brush C')
        self.assertEqual(self.translations('z').pgettext('Brush','Add'),'brush C')

if __name__=='__main__':unittest.main(verbosity=2)
