"""Reviewer mutants R1-R5, R9 (adapted where the fix moved the text) and the fixes' own controls, in the L3 tree."""
import subprocess, sys
from pathlib import Path
W = Path(sys.argv[1]); PY = sys.argv[2]
LIVE = ['tests/livehtml', 'tests/translations/test_prewarmed_sphinx.py']
SCR = ['tests/test_common_scratch.py']
GIT = ['tests/translations/test_environment_git_abandoned.py', 'tests/translations/test_environment_git_retention.py',
       'tests/translations/test_environment_git_compaction.py', 'tests/translations/test_mihr_repository.py']
MUT = [
 ('R1 renderers without descriptors', 'tools/livehtml/watcher.py',
  'PrewarmedRenderer(self.config, code, env, pass_fds=self.descriptors)', 'PrewarmedRenderer(self.config, code, env, pass_fds=())', LIVE),
 ('R2 server without descriptors', 'tools/livehtml/watcher.py',
  'launcher.spawn(argv, dict(os.environ), pass_fds=descriptors) if endpoint', 'launcher.spawn(argv, dict(os.environ)) if endpoint', LIVE),
 ('F9 unsynchronized server holds the session lock (orphan would block every later session)', 'tools/livehtml/watcher.py',
  "                          else launcher.spawn(argv, dict(os.environ)))", "                          else launcher.spawn(argv, dict(os.environ), pass_fds=descriptors))", LIVE),
 ('R3 no sweep at run_live start', 'tools/livehtml/watcher.py',
  '        discard_abandoned_scratch(SERVING_SOCKET_PARENT, SERVING_SOCKET_PREFIX)\n', '', LIVE + SCR),
 ('R4 PermissionError means dead', 'tools/common/scratch.py',
  '    except PermissionError:\n        return True', '    except PermissionError:\n        return False',
  SCR + GIT[:1] + ['tests/translations/test_prewarmed_sphinx.py']),
 ('R5 no uid check', 'tools/common/scratch.py',
  'stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()', 'stat.S_ISDIR(info.st_mode)', SCR + ['tests/livehtml']),
 ('R9 git lock files without S_ISREG', 'tools/translations/mihr_repository.py',
  '            if S_ISREG(info.st_mode) and info.st_mtime < limit:', '            if info.st_mtime < limit:', GIT),
 ('F1 (L3b B2) no session lock without synchronized Find', 'tools/livehtml/watcher.py',
  '        descriptors = (descriptor,)\n', '        descriptors = ()\n', LIVE),
 ('F2 English edit renderer without descriptors', 'tools/livehtml/watcher.py',
  'renderer = english_edits.start(self.config, self.launcher, code, pass_fds=self.descriptors)\n            if renderer:\n                self.edit_renderers',
  'renderer = english_edits.start(self.config, self.launcher, code)\n            if renderer:\n                self.edit_renderers', LIVE),
 ('F3 English worker drops its descriptors', 'tools/translations/prewarmed_sphinx.py',
  'pass_fds=(worker.fileno(), *pass_fds), start_new_session=True,', 'pass_fds=(worker.fileno(),), start_new_session=True,', LIVE),
 ('F4 (S5) collect_unreachable removes every tmp pack again', 'tools/translations/mihr_repository.py',
  "        with self.locked(exclusive=True):\n            before = len(self.pack_files())",
  "        with self.locked(exclusive=True):\n            for path in self.packs.glob(TEMPORARY_PACKS):\n                path.unlink()\n            before = len(self.pack_files())", GIT),
 ('F5 (S3) scratch removal error propagates', 'tools/common/scratch.py',
  "            except OSError as exc:\n                failed.append(folder)", "            except KeyboardInterrupt as exc:\n                failed.append(folder)", SCR),
 ('F6 (S3) repository removal error propagates', 'tools/translations/mihr_repository.py',
  "                except OSError as exc:\n                    failed.append(f'{path}: {exc}')", "                except KeyboardInterrupt as exc:\n                    failed.append(f'{path}: {exc}')", GIT),
 ('F7 (S3) pack-edge removal error propagates', 'tools/translations/environment_git.py',
  "                except OSError as exc:   # kept", "                except KeyboardInterrupt as exc:   # kept", GIT),
 ('F8 (S3) a vanished entry stops the scratch sweep', 'tools/common/scratch.py',
  "        except FileNotFoundError:\n            pass  # removed meanwhile", "        except KeyboardInterrupt:\n            pass  # removed meanwhile", SCR),
]
for name, rel, old, new, tests in MUT:
    f = W / rel; text = f.read_text()
    assert text.count(old) == 1, (name, text.count(old))
    f.write_text(text.replace(old, new))
    try:
        r = subprocess.run([PY, '-m', 'pytest', '-q', '-x', '-p', 'no:cacheprovider', *tests], cwd=W, capture_output=True, text=True, timeout=1800)
        last = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-300:]
        print(f"{name}: {'KILLED' if r.returncode else 'SURVIVED'} ({last})", flush=True)
    finally:
        subprocess.run(['git', 'checkout', '--', rel], cwd=W, check=True)
r = subprocess.run(['git', 'diff', '--stat'], cwd=W, capture_output=True, text=True); print('worktree vs index after restore:', r.stdout or 'clean')
