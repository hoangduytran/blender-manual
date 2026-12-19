"""Review V1: the inverted single-writer guard fails on writes planted in the real tree."""
import subprocess, sys
from pathlib import Path
wt = Path(sys.argv[1]); py = sys.argv[2]
CASES = [
    ('alias import + shutil.copyfile in watcher', 'tools/livehtml/watcher.py',
     'from common.utils import touches_any\n',
     'from common.utils import touches_any\nfrom resources.image_geometry import GEOMETRY as RECORD\n\n\n'
     'def _planted(root, source):\n    import shutil\n    shutil.copyfile(source, root / RECORD)\n'),
    ('variable-bound path + os.remove in managed_command', 'tools/resources/managed_command.py',
     'from resources.image_geometry import publish_geometry, startup_geometry\n',
     'from resources.image_geometry import GEOMETRY, publish_geometry, startup_geometry\n\n\n'
     'def _planted(root):\n    import os\n    path = root / GEOMETRY\n    os.remove(path)\n'),
    ('loop over ROOT_RECORDS deleting in warm_start', 'tools/incremental_build/warm_start.py',
     'FILE_SIGNATURE_FIELDS = 5\n',
     'FILE_SIGNATURE_FIELDS = 5\n\n\ndef _planted(root):\n    for name in ROOT_RECORDS:\n        (root / name).unlink()\n'),
    ('file-name literal in prepared_tree', 'tools/resources/prepared_tree.py',
     'def save_manifest(path, old, new):\n',
     'def _planted(root):\n    (root / ".stage6-image-geometry.json").write_text("{}")\n\n\ndef save_manifest(path, old, new):\n'),
]
for name, rel, old, new in CASES:
    path = wt / rel; text = path.read_text()
    assert text.count(old) == 1, (name, old)
    path.write_text(text.replace(old, new, 1))
    try:
        r = subprocess.run([py, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', '-rf',
                            'tests/resources/test_image_geometry.py::SingleWriterTests'], cwd=wt, capture_output=True, text=True)
    finally:
        path.write_text(text)
    lines = r.stdout.strip().splitlines()
    failed = '; '.join(l.removeprefix('FAILED ')[:160] for l in lines if l.startswith('FAILED'))
    print(f"{'KILLED' if r.returncode else 'SURVIVED'} | {name} | {lines[-1] if lines else r.stderr[-200:]} | {failed}")
