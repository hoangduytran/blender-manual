"""Review F1: each of the eight surviving mutations, applied alone, must now fail the focused suites."""
import subprocess, sys
from pathlib import Path
wt = Path(sys.argv[1]); py = sys.argv[2]
G = 'tools/resources/image_geometry.py'
CASES = [
    ('M14 startup changes empty (startup_geometry)', G,
     'if previous.get(key, MISSING_IMAGE) != current.get(key, MISSING_IMAGE)}', 'if False}'),
    ('M13 published_images ignored (image_delta)', G, 'elif published_images is not None:', 'elif False:'),
    ('M11 launcher keeps unresolved build root', 'tools/launcher.py',
     '            args.build_root = probe.build_root\n', '            pass\n'),
    ('M10 STATIC_PUBLICATION wrong', 'tools/resources/prepared_tree.py',
     "STATIC_PUBLICATION = PUBLICATION_PREFIX + STATIC_DIR.removeprefix('_')", "STATIC_PUBLICATION = 'existing-statics'"),
    ('M2 drop other-language records (geometry_snapshot)', G,
     'new: Record = {key: value for key, value in old.items() if _is_other_owner(key, codes)}', 'new: Record = {}'),
    ('M4 removed image keeps record (save_geometry_changes)', G, 'new.pop(key, None)', 'pass'),
    ('M5 no suffix-less ancestor (touches_any)', 'tools/common/utils.py',
     'path.is_relative_to(root) or (not path.suffix and root.is_relative_to(path))', 'path.is_relative_to(root)'),
    ('M6 directory event not expanded (save_geometry_changes)', G,
     'wanted.update((owner, name) for owner, name in images if owner == code)', 'pass'),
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
