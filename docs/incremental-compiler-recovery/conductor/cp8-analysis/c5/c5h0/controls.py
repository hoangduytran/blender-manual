"""C5h-0 controls (v2, review-c5h0 S1): each keeps the page-sync line, so the test's line lookup succeeds and the
order assertion must kill it; the negative-control case must still pass. argv: worktree, python."""
import subprocess, sys
from pathlib import Path
W = Path(sys.argv[1]); PY = sys.argv[2]
F = 'tools/translations/mihr_english.py'
IMPORT = 'from translations.private_git import fsync_path\n'
WRITE = '    _write_page(app, doc, pickle.loads(serialized), stage / S.PAGE)\n'
PAGE_REPLACE = '    _replace(stage / S.PAGE, targets[S.PAGE], before[S.PAGE])\n'
CASES = [
    ('W1 fsync_path a no-op in mihr_english (line kept)',
     [(IMPORT, IMPORT + 'fsync_path = lambda path, **kwargs: None  # control W1\n')]),
    ('W2 the page synced only after its rename (line kept)',
     [(WRITE, "    _sync_late, fsync_path = globals()['fsync_path'], (lambda path, **kwargs: None)  # control W2\n" + WRITE),
      (PAGE_REPLACE, PAGE_REPLACE + '    _sync_late(targets[S.PAGE])  # control W2\n')]),
    ('W3 another staged file synced at the page line (line kept, other path synced)',
     [(IMPORT, IMPORT + '_real_fsync_path = fsync_path\nfsync_path = lambda path, **kwargs: _real_fsync_path(path.with_name("tree"))  # control W3\n')]),
]
TEST = 'tests/translations/test_mihr_english.py::test_the_staged_page_is_synced_before_its_rename'
for name, edits in CASES:
    f = W / F; original = f.read_text(); text = original
    for old, new in edits:
        assert text.count(old) == 1, name; text = text.replace(old, new)
    f.write_text(text)
    try:
        r = subprocess.run([PY, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', TEST], cwd=W, capture_output=True, text=True)
        failed = [l.split('::')[-1] for l in r.stdout.splitlines() if l.startswith('FAILED')]
        by_order = 'renamed before its data was synced' in r.stdout
        lookup = 'expected one page-sync call' in r.stdout or 'StopIteration' in r.stdout
        print((name, 'KILLED' if r.returncode else 'SURVIVED', failed, 'by the order assertion' if by_order else 'NOT by order',
               'lookup failure' if lookup else 'lookup ok'), flush=True)
    finally:
        f.write_text(original)
print(subprocess.run(['git', 'status', '--short'], cwd=W, capture_output=True, text=True).stdout)
