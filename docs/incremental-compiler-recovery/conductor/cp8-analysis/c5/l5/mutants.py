"""L5 mutants (the reviewer's four, plus the S2 and N3 fixes): each must make the architecture tests fail.

Run in a disposable worktree (argv[1]: dd3d91a77 plus the L5 patch); the file is restored after each."""
import subprocess, sys
from pathlib import Path
W = Path(sys.argv[1]); PY = sys.argv[2]
F = W / 'tests/architecture/test_architecture.py'
MUTANTS = [
    ('R1 revert the N7 fix', ' or target == resolve.flat_ext.get(head)):', '):'),
    ('R2 floor raised to 48', 'RETIRED_SYMBOLS_FLOOR = 47', 'RETIRED_SYMBOLS_FLOOR = 48'),
    ('R3 drop the REPEATABLE_SCHEMA_VERSION entry', "        ('REPEATABLE_SCHEMA_VERSION', 'common.constants'),\n", ''),
    ('R4 alias guard replaced by `if target:` (N4)',
     'if target and (alias.asname or target == head or target == resolve.flat_ext.get(head)):', 'if target:'),
    ('S2 package spelling not normalised in owner_of',
     'dotted = resolve.ext_spelling(ast.unparse(value)) if', 'dotted = ast.unparse(value) if'),
    ('N3 qualified write_gzip_pickle entry dropped',
     "    'ext._doctree_extract::write_gzip_pickle': Entry('ext._doctree_extract', _RETIRED, _PKZ_RETIRED),\n", ''),
]
original = F.read_text()
for name, old, new in MUTANTS:
    assert original.count(old) == 1, name
    F.write_text(original.replace(old, new))
    try:
        r = subprocess.run([PY, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', 'tests/architecture/test_architecture.py'],
                           cwd=W, capture_output=True, text=True)
        failed = [l.split('::')[-1] for l in r.stdout.splitlines() if l.startswith('FAILED')]
        print((name, 'KILLED' if r.returncode else 'SURVIVED', failed), flush=True)
    finally:
        F.write_text(original)
print(subprocess.run(['git', 'diff', '--stat'], cwd=W, capture_output=True, text=True).stdout)
