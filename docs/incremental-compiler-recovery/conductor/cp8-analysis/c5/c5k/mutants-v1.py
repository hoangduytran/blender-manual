"""C5k mutants: each must make tests/resources/test_client_configuration_publication.py fail.

Run in a disposable worktree (argv[1]) holding the C5k patch; every file is restored."""
import subprocess, sys
from pathlib import Path
W = Path(sys.argv[1]); PY = sys.argv[2]
F = W / 'tools/resources/managed_command.py'
FIX = 'write=args.command != LauncherCommand.SNAPSHOT and root.is_dir())'
MUTANTS = [
    ('M1 existing-root condition removed', 'write=args.command != LauncherCommand.SNAPSHOT)'),
    ('M2 condition inverted', 'write=args.command != LauncherCommand.SNAPSHOT and not root.is_dir())'),
    ('M3 search-index exempted from the condition',
     'write=args.command != LauncherCommand.SNAPSHOT and (root.is_dir() or args.command == LauncherCommand.SEARCH_INDEX))'),
]
original = F.read_text(); assert original.count(FIX) == 1
for name, text in MUTANTS:
    F.write_text(original.replace(FIX, text))
    try:
        r = subprocess.run([PY, '-m', 'pytest', '-q', '-p', 'no:cacheprovider',
                            'tests/resources/test_client_configuration_publication.py'],
                           cwd=W, capture_output=True, text=True)
        failed = [l for l in r.stdout.splitlines() if l.startswith('FAILED')]
        print((name, 'KILLED' if r.returncode else 'SURVIVED', failed), flush=True)
    finally:
        F.write_text(original)
print(subprocess.run(['git', 'status', '--short'], cwd=W, capture_output=True, text=True).stdout)
