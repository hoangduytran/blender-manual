"""Real JSON/filesystem receipt unit tests; no Sphinx dependency."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[2]/'tools'
sys.path.insert(0,str(TOOLS))
from common import durability
from translations import compiler_receipt as r


def cache(values=None, docs=None, hashes=None, raw='a', meta='m'):
    return dict(version=4, raw_hash=raw, semantic_hash=raw, layout_hash='layout',
                old_map=values or {}, doc_to_msgids=docs or {}, doc_hashes=hashes or {},
                runtime_metadata=meta)


class CompilerReceiptTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='stage7b02-receipt-')
        self.addCleanup(self.temp.cleanup)
        root=Path(self.temp.name)
        self.cfg=SimpleNamespace(language='vi',po_path=root/'input.po',cache_dir=root/'cache',
                                 shard_lc_dir=root/'mo')
        self.cfg.po_path.write_text('A');self.cfg.shard_lc_dir.mkdir()
        self.path=r.receipt_path(self.cfg)
        self.old=cache({'brush':'A','plain':'P'},{'x':{'brush','plain'},'y':{'brush'}}, {'x':'A','y':'A','z':'0'})
        self.new=cache({'brush':'B','plain':'P'},{'x':{'brush','plain'},'y':{'brush'}}, {'x':'B','y':'B','z':'0'},'b')

    def read(self): return json.loads(self.path.read_text())

    def test_actual_delta_and_no_render_ack(self):
        with r.transaction(self.cfg,self.old) as tx:
            tx.start_references(); tx.unresolved('brush','missing.rst'); tx.end_references()
            tx.prepare({'x','y'},'partial','b')
            self.assertEqual(self.read()['status'],'prepared')
            for slug in ('x','y'):
                target=self.cfg.shard_lc_dir/(slug+'.mo')
                self.assertEqual(r.before_mutation(target),slug)
                target.write_bytes(b'new');r.record_mutation('created',slug)
            result=tx.finish(tx.before_cache(self.new))
        self.assertEqual(result['mo_shards'],{'created':['x','y'],'modified':[],'removed':[]})
        self.assertEqual(result['affected_documents'],['x','y'])
        self.assertEqual(result['semantic_changed_documents'],['x','y'])
        self.assertEqual(result['changed_effective_translations'],[{'identity':'brush','before':'A','after':'B'}])
        summary=result['unresolved_source_references']
        self.assertEqual(r.load_unresolved(self.cfg.cache_dir,summary),[{'identity':'brush','reference':'missing.rst'}])
        self.assertEqual((summary['count'],summary['classes']['invalid'],summary['reused']),(1,1,False))
        self.assertNotIn('rows',self.read()['unresolved_source_references'])
        self.assertEqual(result['render_status'],'not_tracked')
        self.assertNotIn('rendered_generation',result)
        self.assertIsNone(r.active())

    def test_noop_after_cold_and_unchanged_receipt_not_rewritten(self):
        with r.transaction(self.cfg,None) as tx:
            tx.prepare({'x','y','z'},'full','a'); c=tx.before_cache(self.old); tx.finish(c)
        with r.transaction(self.cfg,c) as tx:
            self.assertTrue(r.cache_ready(c,exact=True)); rec=tx.finish(c)
        self.assertEqual(rec['affected_documents'],[])
        self.assertEqual(rec['unconsumed_intent_documents'],['x','y','z'])
        self.assertEqual(rec['changed_effective_translations'],[])
        self.assertFalse(rec['effective_document_translations_changed'])
        st=self.path.stat()
        with r.transaction(self.cfg,c) as tx:tx.finish(c)
        self.assertEqual((st.st_ino,st.st_mtime_ns),(self.path.stat().st_ino,self.path.stat().st_mtime_ns))

    def test_completed_receipt_intent_survives_next_cache_hit(self):
        with r.transaction(self.cfg,self.old) as tx:
            tx.prepare({'x','y'},'partial','b')
            c=tx.before_cache(self.new);first=tx.finish(c)
        self.assertEqual(first['unconsumed_intent_documents'],['x','y'])
        with r.transaction(self.cfg,c) as tx:
            second=tx.finish(c)
        self.assertEqual(second['affected_documents'],[])
        self.assertEqual(second['unconsumed_intent_documents'],['x','y'])
        self.assertEqual(second['render_status'],'not_tracked')

    def test_reference_move_and_header_only_changes(self):
        moved=cache({'brush':'A','plain':'P'},{'x':{'plain'},'y':{'brush'},'z':{'brush'}}, {'x':'P','y':'A','z':'A','empty':'0'})
        self.assertEqual(r.document_delta(self.old,moved),{'x','z'})
        empty=cache(self.old['old_map'],self.old['doc_to_msgids'],{**self.old['doc_hashes'],'new':'0'})
        self.assertEqual(r.document_delta(self.old,empty),set())
        metadata=cache(self.old['old_map'],self.old['doc_to_msgids'],{'x':'M','y':'M','z':'M'},meta='new')
        self.assertEqual(r.document_delta(self.old,metadata),{'x','y'})

    def test_input_race_and_unplanned_write_rejected(self):
        with r.transaction(self.cfg,self.old) as tx:
            with self.assertRaisesRegex(RuntimeError,'without durable intent'):r.before_mutation(self.cfg.shard_lc_dir/'x.mo')
            tx.prepare({'x'},'partial','b')
            with self.assertRaisesRegex(RuntimeError,'without durable intent'):r.before_mutation(self.cfg.shard_lc_dir/'y.mo')
            p=self.cfg.po_path.with_suffix('.new');p.write_text('B');os.replace(p,self.cfg.po_path)
            with self.assertRaisesRegex(RuntimeError,'PO changed'):tx.before_cache(self.new)
        self.assertEqual(self.read()['status'],'prepared')
        with r.transaction(self.cfg,self.old) as tx:
            self.assertTrue(r.force_reconcile());self.assertFalse(r.cache_ready(self.old))
            self.assertEqual(tx.recovery,{'x'})

    def test_process_exit_after_mutation_preserves_plan(self):
        snippet='''import os,sys
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,sys.argv[1])
from translations import compiler_receipt as r
root=Path(sys.argv[2]);cfg=SimpleNamespace(language='vi',po_path=root/'input.po',cache_dir=root/'cache',shard_lc_dir=root/'mo')
with r.transaction(cfg, None) as tx:
    tx.prepare({'x','y'},'partial','b')
    target=cfg.shard_lc_dir/'x.mo';r.before_mutation(target);target.write_bytes(b'B')
    os._exit(79)
'''
        proc=subprocess.run([sys.executable,'-c',snippet,str(TOOLS),str(self.cfg.po_path.parent)])
        self.assertEqual(proc.returncode,79)
        self.assertEqual(self.read()['status'],'prepared')
        self.assertEqual((self.cfg.shard_lc_dir/'x.mo').read_bytes(),b'B')
        with r.transaction(self.cfg,self.new) as tx:
            self.assertEqual(tx.recovery,{'x','y'})
            tx.prepare({'x','y','z'},'full','b'); rec=tx.finish(tx.before_cache(self.new))
        self.assertEqual(rec['mo_shards'],{'created':[],'modified':[],'removed':[]})
        self.assertEqual(rec['affected_documents'],['x','y'])
        self.assertEqual(rec['recovery_status'],'reconciled_interruption')
        self.assertTrue(rec['reconciliation_required'])

    def test_corrupt_receipt_reconciles_and_symlink_refused(self):
        self.path.parent.mkdir();self.path.write_text('broken')
        with r.transaction(self.cfg,self.old) as tx:
            self.assertTrue(r.force_reconcile());tx.prepare({'x','y','z'},'full','a')
            self.assertEqual(self.read()['recovery_documents'],['x','y','z'])
        self.path.unlink();self.path.symlink_to(self.cfg.po_path)
        with self.assertRaisesRegex(RuntimeError,'Linked'):r.Receipt(self.cfg,self.old)
        self.assertEqual(self.cfg.po_path.read_text(),'A')

    def test_atomic_write_failure_preserves_previous_and_cleans_temp(self):
        durability.durable_json(self.path,{'a':1});before=self.path.read_bytes()
        with patch.object(durability.os,'replace',side_effect=OSError('injected failure')):
            with self.assertRaises(OSError):durability.durable_json(self.path,{'a':2})
        self.assertEqual(self.path.read_bytes(),before)
        self.assertEqual(list(self.path.parent.iterdir()),[self.path])

    def test_language_isolation_and_unsafe_paths(self):
        with r.transaction(self.cfg,self.old) as tx:
            for slug in ('../x','/x','a//b','a/./b','a\\b'):
                self.assertFalse(r.safe_slug(slug))
            tx.prepare({'x'},'partial','b')
        fr=SimpleNamespace(**vars(self.cfg));fr.language='fr'
        with r.transaction(fr,self.old) as tx:
            self.assertFalse(tx.interrupted);tx.prepare({'y'},'partial','b')
        self.assertEqual(self.read()['planned_shards'],['x'])
        self.assertEqual(json.loads(r.receipt_path(fr).read_text())['planned_shards'],['y'])

if __name__=='__main__':unittest.main(verbosity=2)
