import subprocess, sys
from pathlib import Path
W = Path(sys.argv[1]); PY = sys.argv[2]
T = 'tests/translations/test_prewarmed_sphinx.py'
F = 'tools/translations/prewarmed_sphinx.py'
M = [
 ('R5a renderer start does not sweep', "        discard_abandoned_environment_stages(self.doctree_dir)\n", ''),
 ('R5b owner liveness ignored', "if is_own_directory and not _stage_owner_alive(path.name, ENVIRONMENT_STAGE_PREFIX):", "if is_own_directory:"),
 ('R5c no real-directory check', "is_own_directory = S_ISDIR(info.st_mode) and info.st_uid == os.getuid()", "is_own_directory = True"),
 ('R5d prefix without the creator pid', "return f'{ENVIRONMENT_STAGE_PREFIX}{os.getpid()}{_PID_SEPARATOR}'", "return ENVIRONMENT_STAGE_PREFIX"),
]
for name, old, new in M:
    f = W / F; orig = f.read_text()
    assert orig.count(old) == 1, name
    f.write_text(orig.replace(old, new))
    try:
        r = subprocess.run([PY, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', T], cwd=W, capture_output=True, text=True)
        print(f"{'KILLED ' if r.returncode else 'SURVIVED'} {name}: {r.stdout.strip().splitlines()[-1]}", flush=True)
    finally:
        f.write_text(orig)
r = subprocess.run([PY, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', T], cwd=W, capture_output=True, text=True)
print('restored:', r.stdout.strip().splitlines()[-1])
