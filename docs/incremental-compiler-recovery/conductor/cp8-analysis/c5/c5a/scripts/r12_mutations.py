"""Auditor R12: protection-off proofs for the single writer and its JSON normalisation."""
import subprocess, sys
from pathlib import Path
wt = Path(sys.argv[1]); py = sys.argv[2]
G = 'tools/resources/image_geometry.py'
CASES = [
    ('R12-1 planted second writer in watcher', 'tools/livehtml/watcher.py',
     '                    publish_geometry(root, *geometry)\n',
     '                    publish_geometry(root, *geometry)\n                    save_manifest(root / GEOMETRY, *geometry)\n'),
    ('R12-1 keep_shared rule disabled', G, '    if keep_shared:\n', '    if False:\n'),
    ('R12-2 normalisation removed (unchanged record rewritten)', G,
     '    save_manifest(root / GEOMETRY, old, json.loads(json.dumps(new)))', '    save_manifest(root / GEOMETRY, old, new)'),
]
TESTS = ['tests/resources', 'tests/livehtml', 'tests/build_config', 'tests/architecture', 'tests/test_common_utils.py']
for name, rel, old, new in CASES:
    path = wt / rel; text = path.read_text()
    assert text.count(old) == 1, (name, old)
    path.write_text(text.replace(old, new))
    try:
        r = subprocess.run([py, '-m', 'pytest', '-q', '-n', '4', '-p', 'no:cacheprovider', '-rf', *TESTS],
                           cwd=wt, capture_output=True, text=True)
    finally:
        path.write_text(text)
    lines = r.stdout.strip().splitlines()
    failed = '; '.join(l.removeprefix('FAILED ') for l in lines if l.startswith('FAILED'))
    print(f"{'KILLED' if r.returncode else 'SURVIVED'} | {name} | {lines[-1] if lines else r.stderr[-200:]} | {failed}")
