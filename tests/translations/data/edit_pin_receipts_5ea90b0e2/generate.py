"""Regenerate the fixtures of ``test_mihr_edit_pins.py`` test 12 with the code of commit 5ea90b0e2.

Usage (from the checkout)::

    mkdir /tmp/c5ea && git archive 5ea90b0e2 tools | tar -x -C /tmp/c5ea
    python3 tests/translations/data/edit_pin_receipts_5ea90b0e2/generate.py /tmp/c5ea OUT_DIR

Commit 5ea90b0e2 is the last one where ``pending_invalidations`` owned the
edit-pin rules (CP8 C4b moved them to ``environment_authority``). With that
commit's code, it compiles a two-document catalogue, acknowledges it, records
a complete receipt pin (and a fragment base), and records an English edit pin
over it with ``record_edit_pin_locked``. It writes the receipt before the edit
(``before.json``), after it (``after.json``) and the edit's arguments
(``inputs.json``) into *OUT_DIR*. The epoch is fixed so that the output does
not depend on the run. Not collected by pytest (no ``test_`` prefix).
"""

import json
from pathlib import Path
import sys
from types import SimpleNamespace
import tempfile
import uuid

root = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2])
sys.path.insert(0, str(root / 'tools'))
uuid.uuid4 = lambda: uuid.UUID('0123456789abcdef0123456789abcdef')
from common import durability  # noqa: E402
from translations import compiler_receipt as receipts  # noqa: E402
from translations import environment_authority as authority  # noqa: E402
from translations import pending_invalidations as pending  # noqa: E402

if not Path(pending.__file__).resolve().is_relative_to(root):
    raise SystemExit(f'Not the exported code: {pending.__file__}')
if not hasattr(pending, 'record_edit_pin_locked'):
    raise SystemExit('This commit no longer records edit pins in pending_invalidations')
with tempfile.TemporaryDirectory(prefix='edit-pin-receipts-') as name:
    work = Path(name)
    cfg = SimpleNamespace(language='vi', po_path=work / 'vi.po', cache_dir=work / 'cache', shard_lc_dir=work / 'vi-mo')
    cfg.shard_lc_dir.mkdir(parents=True)
    cfg.po_path.write_text('A')
    values = {'brush': 'A', 'detail': 'A'}
    documents = {'x': ['brush', 'detail'], 'y': ['brush']}
    hashes = {doc: ''.join(values[key] for key in keys) for doc, keys in documents.items()}
    cache = dict(version=4, raw_hash='A', semantic_hash='A', layout_hash='layout', old_map=values,
                 doc_to_msgids=documents, doc_hashes=hashes, runtime_metadata='m')
    with pending.render_lock(cfg), receipts.transaction(cfg, None) as tx:
        tx.prepare(set(hashes), 'full', 'A')
        for doc in sorted(hashes):
            shard = cfg.shard_lc_dir / f'{doc}.mo'
            slug = receipts.before_mutation(shard)
            shard.write_bytes(hashes[doc].encode())
            receipts.record_mutation('created', slug)
        cache = tx.before_cache(cache)
        durability.durable_json(cfg.cache_dir / 'vi.test-semantic.json', cache)
        tx.finish(cache)
    token = pending.ticket(cfg)
    pending.acknowledge(cfg, token, token.documents, success=True)
    token = pending.ticket(cfg)
    path = receipts.receipt_path(cfg)
    receipt = json.loads(path.read_text())
    parent = {'parent': '/store/vi', 'revision': '1' * 40, 'compiler': authority.compiler_identity(token),
              'kind': authority.PIN_COMPLETE}
    receipt[authority.RECEIPT_PIN] = parent
    receipt[pending.FRAGMENT_BASE] = {'fragment': 'base'}
    durability.durable_json(path, receipt)
    before = path.read_bytes()
    pin = {'parent': '/store/vi', 'revision': '2' * 40, 'compiler': authority.compiler_identity(token)}
    sources = {'y': {'y.rst': [1, 2, 3]}}
    with pending.render_lock(cfg):
        pending.record_edit_pin_locked(cfg, token, parent, pin, sources)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'before.json').write_bytes(before)
    (out / 'after.json').write_bytes(path.read_bytes())
    (out / 'inputs.json').write_text(json.dumps({'parent': parent, 'pin': pin, 'sources': sources}, indent=1,
                                                sort_keys=True) + '\n')
