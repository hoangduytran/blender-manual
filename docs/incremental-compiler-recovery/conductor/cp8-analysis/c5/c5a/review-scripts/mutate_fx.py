import subprocess, sys, os
from pathlib import Path
WT = Path('/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c5a-review/fx')
PY = '/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3'
G = 'tools/resources/image_geometry.py'
M = [
 ('M2 drop other-language records', G, 'new: Record = {key: value for key, value in old.items() if _is_other_owner(key, codes)}', 'new: Record = {}'),
 ('M4 removed image keeps record', G, 'new.pop(key, None)', 'pass'),
 ('M5 no suffix-less ancestor', 'tools/common/utils.py', 'path.is_relative_to(root) or (not path.suffix and root.is_relative_to(path))', 'path.is_relative_to(root)'),
 ('M6 directory event not expanded', G, 'wanted.update((owner, name) for owner, name in images if owner == code)', 'pass'),
 ('M10 STATIC_PUBLICATION wrong', 'tools/resources/prepared_tree.py', "STATIC_PUBLICATION = PUBLICATION_PREFIX + STATIC_DIR.removeprefix('_')", "STATIC_PUBLICATION = 'existing-statics'"),
 ('M11 launcher keeps unresolved build root', 'tools/launcher.py', '            args.build_root = probe.build_root\n', '            pass\n'),
 ('M13 published_images ignored', G, 'elif published_images is not None:', 'elif False:'),
 ('M14 startup changes empty', G, 'if previous.get(key, MISSING_IMAGE) != current.get(key, MISSING_IMAGE)}', 'if False}'),
 ('P1 keep_shared ignored', G, '    if keep_shared:\n        new = {key', '    if False:\n        new = {key'),
 ('P2 no JSON normalisation', G, 'save_manifest(root / GEOMETRY, old, json.loads(json.dumps(new)))', 'save_manifest(root / GEOMETRY, old, new)'),
 ('P3 managed_command passes keep_shared=False', 'tools/resources/managed_command.py', 'keep_shared=requested is not None', 'keep_shared=False'),
 ('G1 planted writer via variable (guard blind spot, expected to survive)', 'tools/resources/managed_command.py', '    if geometry is not None:\n', '    if geometry is not None:\n        _record = root / GEOMETRY_NAME\n        if False: _record.write_text("{}")\n'),
 ('G2 planted writer via aliased name', 'tools/resources/managed_command.py', '    if geometry is not None:\n', '    if geometry is not None:\n        if False: save_manifest(root / RECORD, {}, {})\n'),
 ('G3 planted shutil.copy writer', 'tools/resources/managed_command.py', '    if geometry is not None:\n', '    if geometry is not None:\n        if False: shutil.copyfile("x", root / GEOMETRY)\n'),
 ('G4 planted writer in a loop over names', 'tools/resources/managed_command.py', '    if geometry is not None:\n', '    if geometry is not None:\n        for _n in (GEOMETRY,):\n            if False: save_manifest(root / _n, {}, {})\n'),
 ('G0 planted direct writer (control, must be killed)', 'tools/resources/managed_command.py', '    if geometry is not None:\n', '    if geometry is not None:\n        if False: save_manifest(root / GEOMETRY, {}, {})\n'),
]
tests = os.environ.get('MUT_TESTS', 'tests/architecture tests/resources tests/livehtml tests/build_config tests/test_common_utils.py').split()
for name, f, old, new in M:
    p = WT / f; src = p.read_text()
    assert src.count(old) == 1, (name, src.count(old))
    p.write_text(src.replace(old, new))
    try:
        r = subprocess.run([PY, '-B', '-m', 'pytest', '-q', '-x', '-p', 'no:cacheprovider', '-n', '4', *tests], cwd=WT, capture_output=True, text=True)
        tail = r.stdout.strip().splitlines()[-1]
        failed = [l for l in r.stdout.splitlines() if l.startswith('FAILED')][:3]
        print(('KILLED ' if r.returncode else 'SURVIVED ') + name + ' | ' + tail + ' | ' + '; '.join(failed), flush=True)
    finally:
        p.write_text(src)
