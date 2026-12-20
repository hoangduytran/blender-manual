"""L3 negative controls: each mutant must make a permanent test fail. Run in the disposable worktree only."""
import subprocess, sys
from pathlib import Path
WT = Path(sys.argv[1])
PY = sys.executable
T = ['tests/test_common_scratch.py', 'tests/translations/test_environment_git_abandoned.py']
MUTANTS = {
    'M1 no flock probe': ('tools/common/scratch.py', "                fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)\n", "                pass\n"),
    'M2 no same-inode check': ('tools/common/scratch.py', "            if is_same_folder:\n                _remove_owner_last", "            if True:\n                _remove_owner_last"),
    'M3 missing owner = abandoned': ('tools/common/scratch.py', "        except OSError:\n            continue\n        with os.fdopen(fd, 'rb') as owner:", "        except OSError:\n            _remove_owner_last(folder); removed.append(folder); continue\n        with os.fdopen(fd, 'rb') as owner:"),
    'M4 follows links': ('tools/common/scratch.py', "            info = folder.lstat()\n", "            info = folder.stat()\n"),
    'M4b follows links, no inode check': ('tools/common/scratch.py', "            info = folder.lstat()\n        except FileNotFoundError:\n            continue\n        if not _is_private_folder(info):", "            info = folder.stat()\n        except FileNotFoundError:\n            continue\n        if not _is_private_folder(info) and False:"),
    'M5 creator keeps a swept folder': ('tools/common/scratch.py', "                if _is_same_file(fd, path / SCRATCH_OWNER):\n                    break", "                break"),
    'M6 ref locks without age': ('tools/translations/mihr_repository.py', "            if S_ISREG(info.st_mode) and info.st_mtime < limit:", "            if S_ISREG(info.st_mode):"),
    'M7 index copies without PID probe': ('tools/translations/mihr_repository.py', "            if named is None or process_exists(int(named['pid'])):", "            if named is None:"),
    'M8 staging under the shared lock': ('tools/translations/environment_git.py', "        with self._locked(exclusive=True):\n            staging = self._language_refs(STAGING)", "        with self._locked():\n            staging = self._language_refs(STAGING)"),
    'M9 no staging removal': ('tools/translations/environment_git.py', "        abandoned = self._discard_abandoned(has_staging)\n", "        abandoned = 0\n"),
}
for name, (path, old, new) in MUTANTS.items():
    file = WT / path
    original = file.read_text()
    assert original.count(old) == 1, name
    file.write_text(original.replace(old, new))
    try:
        result = subprocess.run([PY, '-m', 'pytest', '-q', '-x', '-p', 'no:cacheprovider', *T], cwd=WT,
                                capture_output=True, text=True, timeout=900)
    finally:
        file.write_text(original)
    last = result.stdout.strip().splitlines()[-1]
    print(f"{name}: {'KILLED' if result.returncode else 'SURVIVED'} ({last})", flush=True)
result = subprocess.run([PY, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', *T], cwd=WT, capture_output=True, text=True)
print('restored:', result.stdout.strip().splitlines()[-1])
