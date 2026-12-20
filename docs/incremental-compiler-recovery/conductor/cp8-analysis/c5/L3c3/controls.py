"""L3c-3 negative controls: each edits shared_assets.py in the worktree, runs tests/assets, restores the file.

argv: WORKTREE PYTHON
"""
import subprocess
import sys
from pathlib import Path

W, PY = Path(sys.argv[1]), sys.argv[2]
SA = W / 'build_files/extensions/shared_assets.py'
CASES = [
    ('K1 _seed_or_link back to a direct copy2 into the shared tree',
     '        atomic_copy(out_file, shared_file, scratch=stage.path())\n',
     '        ensuredir(shared_file.parent)\n        shutil.copy2(out_file, shared_file)\n'),
    ('K2 _apply_overrides back to unlink plus copy2',
     '            atomic_copy(override_file, target, scratch=stage.path())\n',
     '            if target.exists() or target.is_symlink():\n                target.unlink()\n'
     '            ensuredir(target.parent)\n            shutil.copy2(override_file, target)\n'),
    ('K3 _apply_overrides copies through the link (no unlink, direct copy2)',
     '            atomic_copy(override_file, target, scratch=stage.path())\n',
     '            shutil.copyfile(override_file, target)\n'),
    ('K4 the override stage inside the walked out_dir',
     '    with _LazyStage(out_dir.parent) as stage:\n', '    with _LazyStage(out_dir) as stage:\n'),
    ('K5 the _LazyStage sweep moved into path() (only on a first copy)',
     '        self._scratch = None\n        discard_abandoned_scratch(directory, SHARED_ASSETS_STAGE_PREFIX)\n',
     '        self._scratch = None\n'),
    ('K6 the stage is not cleaned up',
     '        if self._scratch is not None:\n            self._scratch.cleanup()\n', '        pass\n'),
    ('K7 the seed stage made eagerly for every dedup',
     '        self._scratch = None\n        discard_abandoned_scratch(directory, SHARED_ASSETS_STAGE_PREFIX)\n',
     '        self._scratch = None\n        discard_abandoned_scratch(directory, SHARED_ASSETS_STAGE_PREFIX)\n'
     '        self.path()\n'),
]
text = SA.read_text()
for name, old, new in CASES:
    assert text.count(old) == 1, name
    SA.write_text(text.replace(old, new))
    try:
        r = subprocess.run([PY, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', 'tests/assets'], cwd=W,
                           capture_output=True, text=True)
    finally:
        SA.write_text(text)
    failed = [line.split(' - ')[0] for line in r.stdout.splitlines() if line.startswith('FAILED')]
    tail = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr.strip()[-200:]
    print(f'== {name}: {"KILLED" if failed else "SURVIVED"} ({tail})')
    for line in failed:
        print('   ', line)
