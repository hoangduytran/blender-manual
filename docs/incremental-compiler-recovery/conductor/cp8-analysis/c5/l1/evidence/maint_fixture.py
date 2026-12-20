"""Disposable fixture for maintenance_interrupt.py: a store with 40 pins, a rollback branch, and a receipt."""
import json, sys
from pathlib import Path
root, work = Path(sys.argv[1]), Path(sys.argv[2])
sys.path[:0] = [str(root / 'tools'), str(root / 'tests' / 'translations'), str(root / 'tests')]
from test_environment_git import workspace
from test_environment_git_retention import _history
store, native = workspace(work)
pins = _history(store, native, 40)
after, _ = store.commit_authoritative(pins[9], None, {'one': 99}, compiler={'generation': 99}, serving=None)
(work / 'receipts' / 'vi.compile-receipt.json').write_text(json.dumps({'environment_git': dict(revision=after, compiler={'generation': 99})}))
print(store.parent, len(pins) + 1)
