"""C5k mutants (v2, after review-c5k N1/S1): each must make the six run_managed/announce test files fail.

Run in a disposable worktree (argv[1]) holding the C5k patch; every file is restored."""
import subprocess, sys
from pathlib import Path
W = Path(sys.argv[1]); PY = sys.argv[2]
MC, BC, LA = 'tools/resources/managed_command.py', 'tools/common/build_config.py', 'tools/launcher.py'
CALL = 'launcher.announce(config, write=args.command != LauncherCommand.SNAPSHOT, create_root=False)'
MUTANTS = [
    ('K8 preparing commands stop writing', MC, CALL,
     'launcher.announce(config, write=args.command == LauncherCommand.SEARCH_INDEX, create_root=False)'),
    ('K6 nothing written', MC, CALL, 'launcher.announce(config, write=False, create_root=False)'),
    ('K5 snapshot writes too', MC, CALL, 'launcher.announce(config, write=True, create_root=False)'),
    ('N1a managed path creates the root', MC, CALL,
     'launcher.announce(config, write=args.command != LauncherCommand.SNAPSHOT, create_root=True)'),
    ('N1b announce drops create_root', LA, 'config.write_snapshots(create_root=create_root)', 'config.write_snapshots()'),
    ('N1c to_json always creates parents', BC, '        if create_parents:\n            target.parent.mkdir',
     '        if True:\n            target.parent.mkdir'),
    ('N1d a missing root is not tolerated', BC, '            if create_root or self.build_root.is_dir():\n                raise',
     '            if True:\n                raise'),
    ('N1e any FileNotFoundError tolerated', BC, '            if create_root or self.build_root.is_dir():\n                raise',
     '            if create_root:\n                raise'),
]
TESTS = ['tests/resources/test_client_configuration_publication.py', 'tests/resources/test_managed_command.py',
         'tests/build_config', 'tests/livehtml/test_live_session_ownership.py']
for name, rel, old, new in MUTANTS:
    f = W / rel; original = f.read_text(); assert original.count(old) == 1, name
    f.write_text(original.replace(old, new))
    try:
        r = subprocess.run([PY, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', *TESTS], cwd=W, capture_output=True, text=True)
        failed = [l.split(' - ')[0] for l in r.stdout.splitlines() if l.startswith('FAILED')]
        print((name, 'KILLED' if r.returncode else 'SURVIVED', failed), flush=True)
    finally:
        f.write_text(original)
print(subprocess.run(['git', 'status', '--short'], cwd=W, capture_output=True, text=True).stdout)
