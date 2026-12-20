"""Disposable demonstration: a completed pin can become a non-ancestor of every other kept ref.

Receipt rolled back to an older completed pin (rollback / restored receipt); the next
commit_authoritative starts from that pin, so the later completed pins leave HEAD's history.
argv: <repo root> <work dir>
"""
import sys
from pathlib import Path
root, work = Path(sys.argv[1]), Path(sys.argv[2])
sys.path[:0] = [str(root / 'tools'), str(root / 'tests' / 'translations'), str(root / 'tests')]
from test_environment_git import workspace  # noqa: E402
from test_environment_git_retention import _history, _exists  # noqa: E402
def ancestors_of_other_refs(store, sha):
    refs = store._git('for-each-ref', '--format=%(objectname)').stdout.decode().split()
    return [r for r in refs if r != sha and store._git('merge-base', '--is-ancestor', sha, r, check=False).returncode == 0]
for keep in (None, 1, 0):
    tmp = work / f'keep-{keep}'
    tmp.mkdir(parents=True)
    store, native = workspace(tmp)
    p1, p2, p3 = _history(store, native, 3)
    # The receipt is rolled back to p1 (an older completed pin); the next save starts from it.
    after, _ = store.commit_authoritative(p1, None, {'one': 20}, compiler={'generation': 20}, serving=None)
    print(f'keep={keep}: HEAD={after[:8]} p2 kept by other refs: {len(ancestors_of_other_refs(store, p2["revision"]))}, '
          f'p3: {len(ancestors_of_other_refs(store, p3["revision"]))}')
    report = store.retain({after}, keep=keep, minimum_packs=1)
    print(f'  retain -> {report}; p2 exists={_exists(store, p2["revision"])} p3 exists={_exists(store, p3["revision"])}')
