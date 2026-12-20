"""L3 fixture: the L1 store (40 pins, rollback branch, receipt) plus what a killed save leaves."""
import json, os, sys, time
from pathlib import Path
root, work = Path(sys.argv[1]), Path(sys.argv[2])
sys.path[:0] = [str(root / 'tools'), str(root / 'tests' / 'translations'), str(root / 'tests')]
from test_environment_git import workspace
from test_environment_git_retention import _history
from translations.environment_git import ENVIRONMENT_PACK_PREFIX, STAGING
from translations.git_commands import GIT_TIMEOUT_SECONDS
store, native = workspace(work)
pins = _history(store, native, 40)
after, _ = store.commit_authoritative(pins[9], None, {'one': 99}, compiler={'generation': 99}, serving=None)
(work / 'receipts' / 'vi.compile-receipt.json').write_text(json.dumps({'environment_git': dict(revision=after, compiler={'generation': 99})}))
store._git('update-ref', store.ref_prefix + STAGING + 'killed', pins[5]['revision'])
(store.build_dir / (ENVIRONMENT_PACK_PREFIX + 'killed')).mkdir()
lock = store.repo / store.ref_prefix / 'HEAD.lock'
lock.write_text('')
old = time.time() - GIT_TIMEOUT_SECONDS - 60
os.utime(lock, (old, old))
(store.store.indexes / '.vi.999999-x.idx').write_bytes(b'DIRC')
print(store.parent, len(pins) + 1)
