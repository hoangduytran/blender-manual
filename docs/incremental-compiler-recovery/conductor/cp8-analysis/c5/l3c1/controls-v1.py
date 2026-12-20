"""L3c-1 negative controls (N1-N3) and mutants (M1-M3): each must make the marker tests fail.

Run in a disposable worktree (argv[1]: 06bb78140 plus the L3c-1 patch); serve_docs.py is restored after each."""
import subprocess, sys
from pathlib import Path
W = Path(sys.argv[1]); PY = sys.argv[2]
F = W / 'tools/serve_docs.py'
CASES = [
    ('N1 sweep ignores liveness', '        if process_exists(owner):\n            continue\n', ''),
    ('N2 sweep not called at listener start', '            discard_stale_reload_markers(marker.parent)\n', ''),
    ('N3 marker written in place again', '            _write_reload_marker(marker)\n        while True:',
     '            marker.write_text(str(os.getpid()), encoding=MARKER_ENCODING)\n        while True:'),
    ('N3b staged name without the writer id',
     'prefix=f"{marker.name}.{pid}.")', 'prefix=f"{marker.name}.")'),
    ('M1 liveness inverted', '        if process_exists(owner):\n', '        if not process_exists(owner):\n'),
    ('M2 a marker without a process id is removed',
     '                _logger.warning("Reload marker kept: no process id in %s", path)\n                continue\n',
     '                _logger.warning("Reload marker kept: no process id in %s", path)\n                owner = 0x7fffffff\n'),
    ('M3 no check that the marker is still the one read',
     '            continue  # replaced since it was read\n', '            pass\n'),
]
TESTS = ['tests/search/test_reload_marker_lifecycle.py', 'tests/search/test_server_shutdown.py']
original = F.read_text()
for name, old, new in CASES:
    assert original.count(old) == 1, name
    F.write_text(original.replace(old, new))
    try:
        r = subprocess.run([PY, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', *TESTS], cwd=W, capture_output=True, text=True)
        failed = [l.split('::')[-1] for l in r.stdout.splitlines() if l.startswith('FAILED')]
        print((name, 'KILLED' if r.returncode else 'SURVIVED', failed), flush=True)
    finally:
        F.write_text(original)
print(subprocess.run(['git', 'status', '--short'], cwd=W, capture_output=True, text=True).stdout)
