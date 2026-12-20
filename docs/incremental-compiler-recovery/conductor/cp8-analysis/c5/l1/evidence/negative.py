"""Negative controls for C5 L1 (after review fixes), run only in the disposable worktree given as argv[1]."""
import subprocess, sys
from pathlib import Path
wt = Path(sys.argv[1]); py = sys.executable
assert 'negwt' in str(wt)
EG = wt / 'tools/translations/environment_git.py'; MR = wt / 'tools/translations/mihr_repository.py'
R = 'translations/test_environment_git_retention.py'
mutations = {
 'M1 retain deletes every unprotected pin ref (count-based deletion back, keep=0)': (EG,
   "        packed = self.store.pack_refs()\n",
   "        for name, revision in self._pins().items():\n"
   "            if revision not in protected:\n"
   "                self._git('update-ref', '--no-deref', '-d', name, revision)\n"
   "        packed = self.store.pack_refs()\n",
   [R + '::test_completed_pins_off_head_survive_maintenance_after_a_receipt_rollback',
    R + '::test_maintenance_keeps_every_pin_packs_refs_and_repacks', R + '::test_startup_retention_keeps_every_completed_pin',
    'translations/test_environment_git_startup.py::test_startup_retention_keeps_the_base_of_an_edit_pin']),
 'M2 retain no longer packs refs': (EG, "        packed = self.store.pack_refs()\n", "        packed = 0\n",
   [R + '::test_maintenance_keeps_every_pin_packs_refs_and_repacks', R + '::test_startup_retention_keeps_every_completed_pin',
    R + '::test_nothing_happens_below_the_thresholds']),
 'M3 a stale packed-refs.lock is never removed (always skip)': (MR,
   "                if not is_stale_lock:\n                    return 0", "                if True:\n                    return 0",
   [R + '::test_a_packed_refs_lock_left_by_a_killed_process_is_removed']),
 'M5 protected-commit refusal removed': (EG,
   "            if missing:\n                raise ValueError(f'Protected environment commits are not retained: {sorted(missing)}')\n            repack",
   "            repack", [R + '::test_refuses_to_maintain_with_an_unretained_protected_commit']),
 'R1 pack_refs under the shared lock instead of the exclusive one (review L1-S1)': (MR,
   "        with self.locked(exclusive=True):\n            loose = sum(", "        with self.locked():\n            loose = sum(",
   [R + '::test_packing_waits_for_writers_and_leaves_their_lock_alone']),
 'S2 no age guard: any regular packed-refs.lock is removed (review L1-S2)': (MR,
   "S_ISREG(left.st_mode) and left.st_mtime < time.time() - GIT_TIMEOUT_SECONDS", "S_ISREG(left.st_mode)",
   [R + '::test_a_young_packed_refs_lock_skips_packing_without_failing']),
 'N3 every file under refs/ counts as a loose ref (review L1-N3)': (MR,
   "                if name.startswith('.') or name.endswith(LOCK_SUFFIX):\n                    continue\n                path = Path(folder, name)\n                try:\n                    is_ref = path.is_file() and not path.is_symlink() and OID.fullmatch(\n                        path.read_bytes().strip().decode('ascii', 'replace')) is not None\n                except OSError:\n                    continue  # moved or packed meanwhile\n                if is_ref:\n                    yield path",
   "                if not name.endswith(LOCK_SUFFIX):\n                    yield Path(folder, name)",
   [R + '::test_files_that_are_not_refs_do_not_force_packing']),
}
for name, (path, old, new, tests) in mutations.items():
    original = path.read_text()
    assert original.count(old) == 1, name
    path.write_text(original.replace(old, new))
    try:
        run = subprocess.run([py, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', *tests], cwd=wt / 'tests',
                             capture_output=True, text=True, timeout=300)
        tail = run.stdout.strip().splitlines()[-1]
        print(f'{name}: exit {run.returncode} -> {"KILLED" if run.returncode else "SURVIVED"}: {tail}', flush=True)
    finally:
        path.write_text(original)
run = subprocess.run([py, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', R], cwd=wt / 'tests', capture_output=True, text=True)
print('restored:', run.stdout.strip().splitlines()[-1])
print('Not testable here: the directory sync between the two pack-refs runs and after _set_aside_history '
      '(durability is argued, not tested; review R2 survives; power-loss validation is LEDGER P6).')
