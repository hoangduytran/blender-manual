"""Actual native compiler + durable pending state, in isolated test catalogs.

Sphinx rendering is intentionally NOT acknowledged automatically by 03. The
acknowledgement contract is exercised with explicit test-only successes and
failures; actual Sphinx event integration is checkpoint 04.
"""
import json
from pathlib import Path
import subprocess
import sys
import unittest
from dataclasses import asdict

import test_gettext_identity_native as base
from translations import compiler_receipt as r, pending_invalidations as p
from translations.compiler_keys import ReceiptField

CHILD = r'''
import sys,os,json
sys.path.insert(0,sys.argv[1])
from common.build_config import MultiLanguageBuildConfig
from translations import smart_mo_compile as c, pending_invalidations as p
cfg=c.ShardRunConfig.from_build_config(MultiLanguageBuildConfig.from_json(sys.argv[2]),'vi')
op=sys.argv[3]
if op=='compile':
    rc=c._main_shard(cfg)
    if rc: sys.exit(rc)
    if sys.argv[4]=='die': os._exit(79)
elif op=='ack':
    args=json.loads(sys.argv[4]); token=p.RenderTicket(**args['ticket'])
    p.acknowledge(cfg,token,args['docs'],success=args['success'])
'''

class NativePendingTests(unittest.TestCase):
    setUp = base.NativeIdentityTests.setUp
    make_catalog = base.NativeIdentityTests.make_catalog
    write = base.NativeIdentityTests.write
    compile = base.NativeIdentityTests.compile
    mo = base.NativeIdentityTests.mo
    mo_state = base.NativeIdentityTests.mo_state
    translations = base.NativeIdentityTests.translations

    def child(self, op, arg, code=0):
        self.config.write_snapshots()
        proc=subprocess.run([sys.executable,'-c',CHILD,str(base.REPO/'tools'),str(self.config.invocation_snapshot_path),op,arg],capture_output=True,text=True)
        print('NATIVE child',op,'exit',proc.returncode,proc.stdout,proc.stderr)
        self.assertEqual(proc.returncode,code,proc.stdout+proc.stderr)
        self.assertEqual(self.source_before,{q.name:base.fingerprint(q) for q in self.src.glob('*.rst')})
        return proc.stdout

    def ack(self,t,success=True,docs=None):
        self.child('ack',json.dumps({'ticket':asdict(t),'docs':list(t.documents) if docs is None else docs,'success':success}))

    def state(self):
        rec=json.loads(r.receipt_path(self.cfg).read_text())
        print('NATIVE pending state',json.dumps(rec[ReceiptField.INVALIDATION_STATE],sort_keys=True))
        self.assertEqual(rec['render_status'],'not_tracked')  # legacy receipt field, never auto-ack
        return rec[ReceiptField.INVALIDATION_STATE]

    def initial(self):
        self.compile();a=p.ticket(self.cfg);self.assertEqual(set(a.documents),{'x','y','z'});self.ack(a)
        self.assertEqual(self.state()['pending'],{});return a

    def edit_b(self):
        self.catalog.get('Add',context='Brush').string='brush B';self.write()

    def test_actual_compile_then_failure_restart_noop_and_success(self):
        a=self.initial();self.edit_b();self.child('compile','die',79)
        b=p.ticket(self.cfg);self.assertEqual(b.documents,('x','z'))
        self.assertEqual(self.state()['rendered_generation'],a.generation)
        self.ack(b,False,['x']);self.assertEqual(p.ticket(self.cfg),b)
        before=self.mo_state();log=self.child('compile','normal')
        self.assertIn('tier 1',log);self.assertEqual(self.mo_state(),before);self.assertEqual(p.ticket(self.cfg),b)
        self.assertEqual(self.translations('x').pgettext('Brush','Add'),'brush B')
        self.ack(b);s=self.state();self.assertEqual(s['pending'],{});self.assertEqual(s['rendered_generation'],b.generation)

    def test_new_compiled_generation_survives_old_ack(self):
        a=self.initial();self.edit_b();self.child('compile','normal');b=p.ticket(self.cfg)
        self.catalog.get('Plain text.').string='Nội dung C.'
        self.catalog.get('Add',context='Strip').string='strip C';self.write()
        self.child('compile','normal');c=p.ticket(self.cfg)
        self.assertEqual(set(c.documents),{'x','y','z'});self.ack(b)
        s=self.state();self.assertEqual(s['pending'],{'x':c.generation,'y':c.generation})
        self.assertEqual(s['rendered_generation'],b.generation);self.assertEqual(s['compiled_generation'],c.generation)
        self.ack(c);self.assertEqual(self.state()['pending'],{})

    def test_missing_individual_mo_unchanged_po(self):
        a=self.initial();before=self.mo_state();self.mo('x').unlink()
        log=self.child('compile','normal');self.assertIn('reconciling 1 missing/stale shard',log)
        t=p.ticket(self.cfg);self.assertEqual(t.documents,('x',));self.assertGreater(t.generation,a.generation)
        self.assertEqual(self.mo_state()['y.mo'],before['y.mo']);self.assertEqual(self.mo_state()['z.mo'],before['z.mo'])
        self.assertEqual(self.translations('x').pgettext('Brush','Add'),'brush')
        self.ack(t);self.assertEqual(self.state()['pending'],{})

    def test_missing_receipt_and_corrupt_nested_state(self):
        a=self.initial();self.edit_b();self.compile();b=p.ticket(self.cfg)
        r.receipt_path(self.cfg).unlink();self.compile();c=p.ticket(self.cfg)
        self.assertNotEqual(c.epoch,b.epoch);self.assertEqual(set(c.documents),{'x','y','z'})
        with self.assertRaisesRegex(RuntimeError,'Stale'):p.acknowledge(self.cfg,b,b.documents,success=True)
        self.ack(c);data=json.loads(r.receipt_path(self.cfg).read_text());data[ReceiptField.INVALIDATION_STATE]['pending']={'x':-1};r.receipt_path(self.cfg).write_text(json.dumps(data))
        with self.assertRaisesRegex(RuntimeError,'Damaged'):p.ticket(self.cfg)
        self.compile();d=p.ticket(self.cfg);self.assertNotEqual(d.epoch,c.epoch);self.assertEqual(set(d.documents),{'x','y','z'})

    def test_legacy_receipt_import_conservative(self):
        self.compile();before=self.mo_state();path=r.receipt_path(self.cfg);data=json.loads(path.read_text());data.pop(ReceiptField.INVALIDATION_STATE);path.write_text(json.dumps(data))
        self.compile();self.assertEqual(self.mo_state(),before);self.assertEqual(set(p.ticket(self.cfg).documents),{'x','y','z'})
        self.ack(p.ticket(self.cfg));self.assertEqual(self.state()['pending'],{})

    def test_comment_only_preserves_empty_pending(self):
        a=self.initial();self.catalog.get('Add',context='Brush').user_comments.append('note only');self.write()
        before=self.mo_state();self.compile();t=p.ticket(self.cfg)
        self.assertEqual(t.documents,());self.assertEqual(self.mo_state(),before)
        self.assertEqual(self.state()['rendered_generation'],a.generation)
        self.assertGreater(t.generation,a.generation)

if __name__=='__main__':unittest.main(verbosity=2)
