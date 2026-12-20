"""C5h negative controls and mutants: each edit must make at least one named test fail.

Usage: python controls.py <worktree>. Each mutant is applied by exact string replacement, the named tests run,
and the file is restored from its saved bytes (also on failure).
"""
import subprocess
import sys
from pathlib import Path

W = Path(sys.argv[1])
PY = sys.executable
D = 'tools/common/durability.py'
EG = 'tools/translations/environment_git.py'
EN = 'tools/translations/mihr_english.py'
MR = 'tools/translations/mihr_multi_render.py'
TD = 'tests/translations/test_durability.py'
TE = 'tests/translations/test_mihr_english.py'
TA = 'tests/architecture/test_architecture.py'

MUTANTS = [
    ('M1 before is None means anything goes', D,
     '    if previous_version(target) != before or stage.lstat().st_dev != device:',
     '    if before is not None and (previous_version(target) != before or stage.lstat().st_dev != device):',
     [TD]),
    ('M2 device check removed', D,
     '    if previous_version(target) != before or stage.lstat().st_dev != device:',
     '    if previous_version(target) != before:', [TD]),
    ('M3 identity check removed', D,
     '    if previous_version(target) != before or stage.lstat().st_dev != device:',
     '    if stage.lstat().st_dev != device:', [TD]),
    ('M4 fchmod dropped', D,
     '            os.fchmod(stream.fileno(), destination.stat().st_mode & PERMISSION_BITS)',
     '            destination.stat()', [TD]),
    ('M5 version taken before the rename', D,
     '    os.replace(stage, target)\n    return file_version(target)',
     '    version = previous_version(target)\n    os.replace(stage, target)\n    return version', [TD]),
    ('M6 write_native_environment without nofollow', EG, 'nofollow=True)', 'nofollow=False)', [TD]),
    ('M7 replace_file ignores nofollow', D,
     '            sync_directory(path.parent, nofollow=nofollow)', '            sync_directory(path.parent)', [TD]),
    ('M8 the stage is checked with file_version (C5h-0 option B)', D,
     'stage.lstat().st_dev != device:', 'FileVersion(*file_version(stage)).device != device:', [TD]),
    ('M9 the stage opened without exclusive create', D,
     "path.open('x', encoding='utf-8') if text else path.open('xb')",
     "path.open('w', encoding='utf-8') if text else path.open('wb')", [TD]),
    ('M10 English identity back to catalogue_capture.signature', EN,
     '    before = {name: previous_version(path) for name, path in targets.items()}',
     '    before = {name: (catalogue_capture.signature(path) if path.exists() else None) for name, path in targets.items()}',
     [TE + '::test_an_environment_argument_spelled_through_a_link_is_refused_before_any_write']),
    ('M11 English lane keeps a private rename (plant)', EN,
     'def builder_page(app, doc: str) -> str:',
     'def _planted(a, b):\n    os.replace(a, b)\n\n\nimport os\n\n\ndef builder_page(app, doc: str) -> str:',
     [TA + '::ArchitectureTests']),
    ('M12 multi lane keeps a private rename (plant)', MR,
     'def _write_stage(path, destination, writer, profile):',
     'def _publish(stage, target, before):\n    os.replace(stage, target)\n\n\ndef _write_stage(path, destination, writer, profile):',
     [TA + '::ArchitectureTests']),
    # Review of C5h: SF-1, SF-2, N2.
    ('M13 absent target: no parent check (SF-1)', D,
     "        if parent.resolve(strict=True) != parent:\n            raise RuntimeError(f'Linked render artifact: {target}')\n",
     '', [TD]),
    ('M14 stage_file without sync_fd (R1)', D,
     '        stream.flush()\n        sync_fd(stream.fileno())\n', '        stream.flush()\n', [TD]),
    ('M15 stage_file syncs before flush (R2)', D,
     '        stream.flush()\n        sync_fd(stream.fileno())\n',
     '        sync_fd(stream.fileno())\n        stream.flush()\n', [TD]),
    ('M16 English batch directory sync removed (R7)', EN,
     '    for directory in {targets[S.TREE].parent, targets[S.PAGE].parent, out}:\n        sync_directory(directory)\n',
     '', [TE + '::test_every_replaced_files_directory_is_synced_after_its_rename']),
    ('M17 English environment directory sync removed (R8)', EN,
     '        sync_directory(environment.parent)\n', '',
     [TE + '::test_every_replaced_files_directory_is_synced_after_its_rename']),
]


def run(tests):
    result = subprocess.run([PY, '-m', 'pytest', '-q', '-x', '-p', 'no:cacheprovider', *tests], cwd=W,
                            env={'PYTHONPATH': 'tools', 'PATH': '/usr/bin:/bin'}, capture_output=True, text=True)
    last = [line for line in result.stdout.splitlines() if line.strip()][-1:]
    failed = [line for line in result.stdout.splitlines() if line.startswith('FAILED')]
    return result.returncode, (failed[:2] or last)


for label, relative, old, new, tests in MUTANTS:
    path = W / relative
    saved = path.read_bytes()
    text = saved.decode()
    if text.count(old) != 1:
        print(f'{label}: NOT APPLIED (pattern count {text.count(old)})')
        continue
    try:
        path.write_text(text.replace(old, new))
        code, lines = run(tests)
    finally:
        path.write_bytes(saved)
    print(f"{label}: {'KILLED' if code else 'SURVIVED'} {lines}")
