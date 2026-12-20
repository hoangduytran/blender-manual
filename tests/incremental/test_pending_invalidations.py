"""Cross-process persistence contract; actual Sphinx integration is stage 04."""
from dataclasses import asdict
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TOOLS=Path(__file__).resolve().parents[2]/'tools'
sys.path.insert(0,str(TOOLS))
from translations import compiler_receipt as r, pending_invalidations as p
from translations.compiler_keys import ReceiptField

# Run compiler-receipt operations and acknowledge in separate real processes.
WORKER=r'''
import json,os,sys
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,sys.argv[1])
from common import durability
from translations import compiler_receipt as r,pending_invalidations as p
root=Path(sys.argv[2]);lang,op,mode=sys.argv[3:6]; raw=sys.argv[6]
cfg=SimpleNamespace(language=lang,po_path=root/(lang+'.po'),cache_dir=root/'cache',shard_lc_dir=root/(lang+'-mo'))
cfg.shard_lc_dir.mkdir(exist_ok=True)
cp=cfg.cache_dir/(lang+'.test-semantic.json')
if op=='compile':
    if not cfg.po_path.exists() or cfg.po_path.read_text()!=raw: cfg.po_path.write_text(raw)
    old=json.loads(cp.read_text()) if cp.exists() else None
    val={'brush':'A' if raw=='A' else 'B','detail':'C' if raw=='C' else 'A'}
    docs={'x':['brush','detail'],'y':['brush'],'z':['detail']}
    hashes={d:''.join(val[k] for k in keys) for d,keys in docs.items()}
    new=dict(version=4,raw_hash=raw,semantic_hash=raw,layout_hash='layout',old_map=val,doc_to_msgids=docs,doc_hashes=hashes,runtime_metadata='m')
    with p.render_lock(cfg),r.transaction(cfg,old) as tx:
        if old is None or tx.interrupted or old['raw_hash']!=raw:
            planned=set(hashes) if old is None or tx.interrupted or mode=='force_full' else r.document_delta(old,new)
            tx.prepare(planned,'full' if old is None or tx.interrupted or mode=='force_full' else 'partial',raw)
            for d in sorted(planned):
                path=cfg.shard_lc_dir/(d+'.mo');data=hashes[d].encode()
                if not path.exists() or path.read_bytes()!=data:
                    existed=path.exists();slug=r.before_mutation(path);path.write_bytes(data)
                    r.record_mutation('modified' if existed else 'created',slug)
                    if mode=='die_mo': os._exit(79)
            new=tx.before_cache(new);durability.durable_json(cp,new)
            if mode=='die_cache': os._exit(79)
        else: new=old
        tx.finish(new)
        if mode=='die_compiled': os._exit(79)
elif op=='ticket':
    from dataclasses import asdict
    print(json.dumps(asdict(p.ticket(cfg))))
elif op=='ack':
    token=json.loads(raw);ticket=p.RenderTicket(**token['ticket']); docs=token['docs']
    if mode in ('die_before','die_after'):
        real=os.replace
        def crash(src,dst):
            if Path(dst)==r.receipt_path(cfg):
                if mode=='die_before': os._exit(80)
                real(src,dst);os._exit(80)
            return real(src,dst)
        os.replace=crash
    p.acknowledge(cfg,ticket,docs,success=mode!='fail')
'''

class PendingTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(prefix='stage7b03-pending-');self.addCleanup(t.cleanup);self.root=Path(t.name)
    def run_child(self,op,raw='',mode='ok',lang='vi',code=0):
        proc=subprocess.run([sys.executable,'-c',WORKER,str(TOOLS),str(self.root),lang,op,mode,raw],capture_output=True,text=True)
        self.assertEqual(proc.returncode,code,proc.stdout+proc.stderr)
        return proc.stdout
    def compile(self,g,mode='ok',lang='vi',code=0): self.run_child('compile',g,mode,lang,code)
    def receipt(self,lang='vi'): return self.root/'cache'/(lang+'.compile-receipt.json')
    def state(self,lang='vi'): return json.loads(self.receipt(lang).read_text())[ReceiptField.INVALIDATION_STATE]
    def ticket(self,lang='vi'): return json.loads(self.run_child('ticket',lang=lang))
    def ack(self,t,docs=None,mode='ok',lang='vi',code=0):
        self.run_child('ack',json.dumps({'ticket':t,'docs':t['documents'] if docs is None else docs}),mode,lang,code)
    def initial(self):
        self.compile('A');a=self.ticket();self.ack(a);self.assertEqual(self.state()['pending'],{});return a
    def test_failed_render_restart_and_cache_hit(self):
        a=self.initial();self.compile('B','die_compiled',code=79)
        b=self.ticket();self.assertEqual(b['documents'],['x','y'])
        self.assertEqual(self.state()['rendered_generation'],a['generation'])
        before=self.receipt().read_bytes();self.ack(b,['x'],mode='fail')
        self.assertEqual(self.receipt().read_bytes(),before)
        mos={f.name:(f.stat().st_ino,f.stat().st_mtime_ns,f.read_bytes()) for f in (self.root/'vi-mo').glob('*.mo')}
        self.compile('B');self.assertEqual(self.ticket(),b)
        self.assertEqual(mos,{f.name:(f.stat().st_ino,f.stat().st_mtime_ns,f.read_bytes()) for f in (self.root/'vi-mo').glob('*.mo')})
        self.ack(b);self.assertEqual(self.state()['pending'],{});self.assertEqual(self.state()['rendered_fingerprint'],'B')
    def test_older_ack_preserves_newer_same_document(self):
        self.initial();self.compile('B');b=self.ticket();self.compile('C');c=self.ticket()
        self.assertEqual(c['documents'],['x','y','z']);self.ack(b)
        self.assertEqual(self.state()['pending'],{'x':c['generation'],'z':c['generation']})
        self.assertEqual(self.state()['compiled_fingerprint'],'C');self.assertEqual(self.state()['rendered_fingerprint'],'B')
        self.ack(c);self.assertEqual(self.state()['pending'],{});self.assertEqual(self.state()['rendered_fingerprint'],'C')
        self.ack(b,code=1)
    def test_partial_success_does_not_advance_watermark(self):
        a=self.initial();self.compile('B');b=self.ticket();self.ack(b,['x'])
        self.assertEqual(self.ticket()['documents'],['y']);self.assertEqual(self.state()['rendered_generation'],a['generation'])
        self.ack(self.ticket());self.assertEqual(self.state()['rendered_fingerprint'],'B')
    def test_death_during_mo_write_and_after_cache(self):
        for mode in ('die_mo','die_cache'):
            with self.subTest(mode=mode):
                lang='vi' if mode=='die_mo' else 'fr'
                self.compile('A',lang=lang);self.ack(self.ticket(lang),lang=lang)
                self.compile('B',mode,lang,79)
                st=self.state(lang);self.assertEqual(st['compiled_fingerprint'],'A');self.assertEqual(set(st['pending']),{'x','y'})
                self.run_child('ticket',lang=lang,code=1)
                self.compile('B',lang=lang);t=self.ticket(lang);self.assertEqual(t['documents'],['x','y'])
                self.ack(t,lang=lang);self.assertEqual(self.state(lang)['rendered_fingerprint'],'B')
    def test_ack_interrupted_before_and_after_replace(self):
        self.initial();self.compile('B');b=self.ticket();before=self.receipt().read_bytes()
        self.ack(b,mode='die_before',code=80);self.assertEqual(self.receipt().read_bytes(),before)
        self.ack(b,mode='die_after',code=80);self.assertEqual(self.state()['pending'],{})
        self.ack(b);self.assertEqual(self.state()['rendered_fingerprint'],'B')
    def test_corrupt_nested_state_reconciliation_and_stale_epoch(self):
        self.initial();self.compile('B');b=self.ticket();data=json.loads(self.receipt().read_text());data[ReceiptField.INVALIDATION_STATE]['pending']={'x':999}
        self.receipt().write_text(json.dumps(data));self.run_child('ticket',code=1)
        self.compile('B');c=self.ticket();self.assertNotEqual(c['epoch'],b['epoch']);self.assertEqual(c['documents'],['x','y','z'])
        self.ack(b,code=1);self.ack(c);self.assertEqual(self.state()['pending'],{})
    def test_missing_receipt_and_legacy_migration(self):
        self.initial();self.compile('B');b=self.ticket();self.receipt().unlink()
        self.compile('B');c=self.ticket();self.assertNotEqual(c['epoch'],b['epoch']);self.assertEqual(c['documents'],['x','y','z'])
        self.ack(c);data=json.loads(self.receipt().read_text());data.pop(ReceiptField.INVALIDATION_STATE);self.receipt().write_text(json.dumps(data))
        self.compile('B');d=self.ticket();self.assertEqual(d['documents'],['x','y','z']);self.assertNotEqual(d['epoch'],c['epoch'])
    def test_language_isolation_and_outside_ticket(self):
        self.initial();self.compile('B');b=self.ticket();self.compile('A',lang='fr');before=self.receipt('fr').read_bytes()
        self.ack(b,lang='fr',code=1);self.ack(b,['z'],code=1);self.ack(b)
        self.assertEqual(self.receipt('fr').read_bytes(),before)
        self.assertFalse(self.receipt('en').exists())
    def test_broad_plan_does_not_create_unnecessary_pending(self):
        self.initial();self.compile('B',mode='force_full');b=self.ticket()
        self.assertEqual(b['documents'],['x','y']);self.ack(b)
        self.compile('B');self.assertEqual(self.ticket()['documents'],[])
        self.assertEqual(self.state()['compiled_generation'],b['generation'])
    def test_no_render_ack_in_compilation(self):
        self.compile('A');s=self.state();self.assertEqual(s['rendered_generation'],0)
        self.assertIsNone(s['rendered_fingerprint']);self.assertEqual(set(s['pending']),{'x','y','z'})

if __name__=='__main__':unittest.main(verbosity=2)
