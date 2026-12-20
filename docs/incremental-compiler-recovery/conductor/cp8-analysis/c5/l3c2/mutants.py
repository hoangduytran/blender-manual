"""L3c-2 negative controls and mutants: each edits one file in the worktree, runs the focused tests, restores."""
import subprocess, sys
from pathlib import Path
W = Path(sys.argv[1]); PY = sys.argv[2]
IB = 'tools/search/index_builder.py'; SA = 'build_files/extensions/shared_assets.py'; SC = 'tools/common/scratch.py'
TESTS = ['tests/search/test_index_stage_lifecycle.py', 'tests/assets/test_shared_assets.py', 'tests/test_common_scratch.py']
CASES = [
 ('N4 write_index stages a loose NamedTemporaryFile beside the index', IB,
  'stream = NamedTemporaryFile(dir=stage.path,', 'stream = NamedTemporaryFile(dir=out_path.parent,'),
 ('N5 the index sweep ignores the owner lock (removes every own folder)', SC,
  '                fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)\n', '                pass\n'),
 ('N6 theme refresh goes back to unlink plus copy2', SA,
  '            atomic_copy(src_abs, shared_file, scratch=stage.path)\n',
  '            ensuredir(shared_file.parent)\n            if shared_file.exists() or shared_file.is_symlink():\n                shared_file.unlink()\n            shutil.copy2(src_abs, shared_file)\n'),
 ('N7 the theme sweep is dropped', SA,
  '    discard_abandoned_scratch(shared_root, SHARED_THEME_STAGE_PREFIX)\n', ''),
 ('M1 the index sweep call is removed', IB,
  '    discard_abandoned_scratch(out_path.parent, SEARCH_INDEX_STAGE_PREFIX)\n', ''),
 ('M2 theme scratch= is the published tree (staging inside _static)', SA,
  'atomic_copy(src_abs, shared_file, scratch=stage.path)', 'atomic_copy(src_abs, shared_file, scratch=shared_file.parent)'),
 ('M3 the theme stage is not cleaned up', SA,
  '        if stage is not None:\n            stage.cleanup()\n', '        pass\n'),
 ('M4 the index stage is entered without with (never cleaned up)', IB,
  '    with OwnedScratch(out_path.parent, SEARCH_INDEX_STAGE_PREFIX) as stage:\n',
  '    stage = OwnedScratch(out_path.parent, SEARCH_INDEX_STAGE_PREFIX)\n    if True:\n'),
 ('M5 the theme stage is made for every build (not lazily)', SA,
  '    stage = None\n    try:\n',
  '    ensuredir(shared_root)\n    stage = OwnedScratch(shared_root, SHARED_THEME_STAGE_PREFIX)\n    try:\n'),
 ('X6 (review S2) the theme sweep runs only in the lazy branch', SA,
  '    discard_abandoned_scratch(shared_root, SHARED_THEME_STAGE_PREFIX)\n    refreshed = 0\n    stage = None\n    try:\n        for src_abs, rel in _html_static_sources(app):\n            shared_file = shared_static / rel\n            if shared_file.exists() and filecmp.cmp(src_abs, shared_file, shallow=False):\n                continue\n            if stage is None:  # only a refresh needs one; most builds change no theme file\n                ensuredir(shared_root)\n',
  '    refreshed = 0\n    stage = None\n    try:\n        for src_abs, rel in _html_static_sources(app):\n            shared_file = shared_static / rel\n            if shared_file.exists() and filecmp.cmp(src_abs, shared_file, shallow=False):\n                continue\n            if stage is None:  # only a refresh needs one; most builds change no theme file\n                ensuredir(shared_root)\n                discard_abandoned_scratch(shared_root, SHARED_THEME_STAGE_PREFIX)\n'),
 ('X7 (review S1) the index temporary is made 0644 before publication', IB,
  '        if before_publish is not None:\n            before_publish()\n',
  '        os.chmod(tmp, 0o644)\n        if before_publish is not None:\n            before_publish()\n'),
]
for name, rel, old, new in CASES:
    path = W / rel; text = path.read_text()
    assert text.count(old) == 1, name
    path.write_text(text.replace(old, new))
    try:
        r = subprocess.run([PY, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', *TESTS], cwd=W, capture_output=True, text=True)
    finally:
        path.write_text(text)
    failed = [l.split(' - ')[0] for l in r.stdout.splitlines() if l.startswith('FAILED')]
    print(f'== {name}: {"KILLED" if failed else "SURVIVED"} ({r.stdout.strip().splitlines()[-1]})')
    for f in failed: print('   ', f)
