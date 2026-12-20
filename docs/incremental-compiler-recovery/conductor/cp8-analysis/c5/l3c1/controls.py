"""L3c-1 negative controls and mutants (v2, after review-l3c1): each must make the marker tests fail.

Run in a disposable worktree (argv[1]: 7d5993e13 plus the L3c-1 patch); every file is restored after each."""
import subprocess, sys
from pathlib import Path
W = Path(sys.argv[1]); PY = sys.argv[2]
F, D = 'tools/serve_docs.py', 'tools/common/durability.py'
WARN = '        if owner is None:\n            _logger.warning("Reload marker kept: no process id in %s", path)\n            continue\n'
CASES = [
    ('N1 sweep ignores liveness', F, '        if process_exists(owner):\n            continue\n', ''),
    ('N2 sweep not called at listener start', F, '            discard_stale_reload_markers(marker.parent)\n', ''),
    ('N3 marker written in place again at start', F, '            _write_reload_marker(marker)\n        while True:',
     '            marker.write_text(str(os.getpid()), encoding=MARKER_ENCODING)\n        while True:'),
    ('N3b staged name without the writer id', F, 'prefix=f"{marker.name}.{pid}.")', 'prefix=f"{marker.name}.")'),
    ('M1 liveness inverted', F, '        if process_exists(owner):\n', '        if not process_exists(owner):\n'),
    ('M2 a marker without a process id is removed', F, WARN,
     '        if owner is None:\n            _logger.warning("Reload marker kept: no process id in %s", path)\n            owner = 0x7fffffff\n'),
    ('M3 no check that the marker is still the one read', F,
     '            continue  # replaced since it was read\n', '            pass\n'),
    ('R1 uid check removed (review R-3a)', F, ' or info.st_uid != os.getuid()', ''),
    ('R5 resident restart writes in place (review R-3b)', F,
     '                # Restart the serving loop without losing the committed view.\n                _write_reload_marker(marker)\n',
     '                # Restart the serving loop without losing the committed view.\n'
     '                marker.write_text(str(os.getpid()), encoding=MARKER_ENCODING)\n'),
    ('P1 content parsed by int (R-1/R-2)', F, 'owner = _process_id(path.read_text(encoding=MARKER_ENCODING))',
     'owner = int(path.read_text(encoding=MARKER_ENCODING))'),
    ('P2 writer parsed by int', F, 'owner = _process_id(named["writer"])', 'owner = int(named["writer"])'),
    ('P3 no lower bound (0 accepted)', F, '    if 0 < pid <= _PID_MAX:', '    if pid <= _PID_MAX:'),
    ('P4 no upper bound (overflow)', F, '    if 0 < pid <= _PID_MAX:', '    if 0 < pid:'),
    ('P5 sign and spaces accepted', F, '    if not (text.isascii() and text.isdigit()):\n        return None\n    pid = int(text)',
     '    try:\n        pid = int(text)\n    except ValueError:\n        return None'),
    ('P6 isascii dropped', F, 'if not (text.isascii() and text.isdigit()):', 'if not text.isdigit():'),
    ('S1 suffix any hex length (R-4)', D, "TEMPORARY_SUFFIX = f'[0-9a-f]{{{2 * _TEMPORARY_NAME_BYTES}}}'",
     "TEMPORARY_SUFFIX = '[0-9a-f]+'"),
    ('S2 port/writer by \\d', F, "r'[0-9]+(?:\\.(?P<writer>[0-9]+)\\.'", "r'\\d+(?:\\.(?P<writer>\\d+)\\.'"),
]
TESTS = ['tests/search/test_reload_marker_lifecycle.py', 'tests/search/test_server_shutdown.py',
         'tests/translations/test_durability.py']
for name, rel, old, new in CASES:
    f = W / rel; original = f.read_text(); assert original.count(old) == 1, name
    f.write_text(original.replace(old, new))
    try:
        r = subprocess.run([PY, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', *TESTS], cwd=W, capture_output=True, text=True)
        failed = [l.split('::')[-1].split(' - ')[0] for l in r.stdout.splitlines() if l.startswith('FAILED')]
        print((name, 'KILLED' if r.returncode else 'SURVIVED', failed[:5], len(failed)), flush=True)
    finally:
        f.write_text(original)
print(subprocess.run(['git', 'status', '--short'], cwd=W, capture_output=True, text=True).stdout)
