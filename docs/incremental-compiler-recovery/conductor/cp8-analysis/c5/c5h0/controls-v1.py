"""C5h-0 negative controls/mutants: each must make the English MIHR tests fail. argv: worktree, python."""
import subprocess, sys
from pathlib import Path
W = Path(sys.argv[1]); PY = sys.argv[2]
F = 'tools/translations/mihr_english.py'
SYNC = '    fsync_path(stage / S.PAGE)\n'
PAGE_REPLACE = '    _replace(stage / S.PAGE, targets[S.PAGE], before[S.PAGE])\n'
CASES = [
    ('C1 page sync removed', [(SYNC, '')]),
    ('C2 page synced after its rename', [(SYNC, ''), (PAGE_REPLACE, PAGE_REPLACE + '    fsync_path(targets[S.PAGE])\n')]),
    ('C3 another staged file synced instead', [(SYNC, '    fsync_path(stage / S.TREE)\n')]),
]
for name, edits in CASES:
    f = W / F; original = f.read_text(); text = original
    for old, new in edits:
        assert text.count(old) == 1, name; text = text.replace(old, new)
    f.write_text(text)
    try:
        r = subprocess.run([PY, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', 'tests/translations/test_mihr_english.py'],
                           cwd=W, capture_output=True, text=True)
        failed = [l.split('::')[-1].split(' - ')[0] for l in r.stdout.splitlines() if l.startswith('FAILED')]
        print((name, 'KILLED' if r.returncode else 'SURVIVED', failed), flush=True)
    finally:
        f.write_text(original)
print(subprocess.run(['git', 'status', '--short'], cwd=W, capture_output=True, text=True).stdout)
