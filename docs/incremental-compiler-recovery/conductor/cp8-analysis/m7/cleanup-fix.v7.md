# M7 driver cleanup fix (driver.py v7, after the v6 review). Awaiting re-verification; no re-run before it

Sections 1-4 describe v6 as reviewed (`S/cp8/review-m7-cleanup-fix.md`, ACCEPT WITH FIXES). The section "v7" at the end
lists the review's fixes and the new evidence; where v6 and v7 differ, v7 governs.

## What happened at the BLOCKED stop (19:38:52 UTC)
- The watchdog thread sent SIGTERM to the driver's own pid.
- The handler `cleanup()` ran in the main thread. The main thread was blocked inside `child.wait()` on run c04-A-C1-head,
  whose run-locked/row.zsh group was in its pre-soak load wait.
- After 120 s the handler raised `PermissionError: [Errno 1] Operation not permitted` from
  `os.killpg(child.pid, SIGKILL)`. `restore_pristine()` and `sys.exit()` never ran, and the driver died with a traceback
  (counted2.out).
- No harm resulted: no soak was running, so no catalogue had been edited. All three clones verify OK
  (catalogue-verify.txt), and no lock, queue ticket or process was left.

## Cause (reproduced: cleanup-repro.txt, and the negative control below)
The cause is none of the three suggested in the brief:
- **Not a pid we do not own.** The group is the driver's own child: `start_new_session=True`, same uid.
- **Not a sudo-aliased command.** `os.killpg` is a direct syscall; shell aliases do not apply.
- **Not only a wait that is too short.**

Two Python/macOS mechanisms combined:
1. **Non-reentrant Popen wait lock.**
   - The handler interrupted `Popen.wait()` in the same thread. That call holds the Popen's internal `_waitpid_lock`.
   - In the handler, `child.poll()` could not take the lock, so it returned None.
   - The handler then called `killpg(SIGTERM)`, which succeeded: the group died at once and its leader became a zombie.
   - `child.wait(120)` then spun for the full 120 s, trying to take the same lock its own thread holds. It never reaped
     the child and ended in `TimeoutExpired`.
   - Reproduced: "wait(3) TimeoutExpired after 3.0s although the child was killed at once", child state `Z`.
2. **EPERM from killpg on a zombie-only group (macOS).**
   - The escalation `killpg(SIGKILL)` targeted a group whose only member was the unreaped zombie leader.
   - On Darwin that returns EPERM, not ESRCH. Reproduced: "killpg zombie group SIGTERM/SIGKILL PermissionError [Errno 1]".
   - Because the exception was not caught, `restore_pristine()` was skipped.

The design flaw underneath both: the handler did blocking work (wait, reap, file restore) inside the signal handler, and
the catalogue restore depended on that work succeeding.

## Fix (driver.py; the old version is kept as driver.v5-pre-cleanup-fix.py; diff in cleanup-fix.diff)
- **`cleanup()` only records and signals.** It records the signal and sends SIGTERM to the running child's group
  through `signal_group()`, which ignores ProcessLookupError and PermissionError (gone, or zombie-only).
  - It starts a daemon timer that sends SIGKILL to the group after `KILL_AFTER_S` (120 s), through the same guarded
    helper.
  - It never waits, polls or touches files.
  - With no child running, it raises SystemExit at once.
  - A repeated signal while a stop is in progress is ignored.
- **The main thread reaps.** `call()` keeps its ordinary `child.wait()`. The signalled group exits, `wait()` reaps it,
  and `check_stop()` raises `SystemExit(128 + signal)`. `call()` also checks before starting a child, so no new step
  starts after a stop.
- **The restore runs whatever the exit path.** `main()` wraps the phase in `try/finally`. The `finally` sets SIGTERM and
  SIGINT to ignored, so a second signal cannot interrupt it, then runs `restore_pristine()`. A stop is logged in
  driver.log.
- Unchanged:
  - run-locked's TERM trap, which releases the lock;
  - the measurement, validity and decision code.
- **Correction (review B1):** v6 also claimed that "the soak's own cleanup restores catalogues itself on SIGTERM".
  That is false.
  - soak.py and launcher.py install no SIGTERM handler, so SIGTERM skips their `try/finally` cleanup.
  - The LiveHTML and Sphinx groups they start run in their own sessions, so they survive.
  - Only SIGINT (KeyboardInterrupt) reaches those `finally` blocks.
  - v7 therefore sends SIGINT to the group.

## Proof: dry run of the cleanup path only (cleanup_dryrun.py; no measure lock, no soak, no clone touched)
- Each scenario imports driver.py with `D` pointed at a temporary folder `m7/dryrun-*`. The folder holds fake pristine
  catalogues and fake rm-{base,head,warn} catalogues, with rm-warn's vi catalogue edited.
- The stop is delivered as the watchdog does it: SIGTERM to the driver's own pid from another thread.
- After each scenario the folder is moved to S/trash.

`cleanup-dryrun.txt` (driver.py v6):
| Scenario | Exit | Seconds | Catalogue restored | Left-over processes | Traceback |
|---|---|---|---|---|---|
| trap_exits: a run-locked-like zsh with a TERM trap and a foreground child | 143 | 2.1 | yes | none | no |
| ignores_term: the group ignores SIGTERM, so the SIGKILL escalation must act (KILL_AFTER_S = 3 in the dry run) | 143 | 5.1 | yes | none | no |
| between_steps: stop while no child runs | 143 | 2.1 | yes | none | no |
| zombie_group: stop when the child group is only an unreaped zombie | 143 | 0.6 | yes | none | no |
| double_signal: a second SIGTERM 0.2 s after the first | 143 | 2.3 | yes | none | no |

**Negative control** (`cleanup-dryrun-negative-control.txt`): the same trap_exits dry run against
driver.v5-pre-cleanup-fix.py reproduces the incident.
- It took 122.1 s and raised `TimeoutExpired`, then `PermissionError: [Errno 1]` from `killpg(SIGKILL)`, and exited 1.
- Its fake catalogue shows restored only because the dry-run harness's own `finally` restores it. v5's `cleanup()` did
  not.

## Still open
- **Independent review of driver.py v6 before any re-run** (Conductor arranging). Review inputs:
  - cleanup-fix.diff;
  - cleanup-repro.txt;
  - cleanup_dryrun.py;
  - cleanup-dryrun.txt;
  - cleanup-dryrun-negative-control.txt.
- **Edge case to review.** If a stop arrives while `restore_pristine()` from a previous run step is copying a file, the
  copy is interrupted by SystemExit, and the final `restore_pristine()` in `finally` redoes it. `shutil.copy2` is not
  atomic, but the final restore compares bytes and rewrites.

## v7: the review's fixes (driver.v6.py kept; diff in cleanup-fix-v7.diff)
| Item | Change in driver.py v7 |
|---|---|
| B1(a) | The handler sends **SIGINT**, not SIGTERM, to the child's group (`STOP_SIGNAL_TO_GROUP`). run-locked's INT trap releases the lock (`exit 130`). soak.py's `finally` runs `Soak.stop()`, which sends SIGINT to the session-detached LiveHTML group and restores the catalogues. launcher.py's `finally` stops its detached Sphinx group. |
| B1(b) | `KILL_AFTER_S` = 240 s. This is longer than `Soak.stop()`'s own bound (SIGINT, 120 s, SIGKILL, 30 s), so the escalation cannot cut the soak's cleanup short. |
| B1(c) | The false SIGTERM claim is corrected above. |
| B1(d) | New dry-run scenario `soak_shaped`: run-locked-like zsh (TERM and INT traps) → row-like zsh → the execv wrapper → a soak-like Python with a session-detached child and a `try/finally`. Fixtures are in `dryrun-fixtures/`, copied from the reviewer's `soak_like.py` and `row_like.zsh`. The only addition is one line in `soak_like.py` recording its own pid, so the dry run can clean up exact pids. |
| B1(e) | After the restore, `main()` logs any process whose command line still names an m7 clone. Such a process is logged only, never signalled. |
| S1 | `starting` is True while `Popen()` runs. A signal in that window is only recorded. Once `child` is assigned, `call()` signals the new group itself, then waits and reaps as usual. New scenario `starting_window`: SIGTERM is delivered inside `Popen.__init__`, after the fork. |
| S2 | The `SIG_IGN` lines sit in a nested `try`, with `restore_pristine()` in the inner `finally`. |
| S3 | New scenario `main_real` calls the real `driver.main()`, with `run_phase` stubbed to run the soak-shaped tree. It checks the exit code, the catalogue restore, the soak's `finally`, the detached child and the "stopped by signal" log line. |
| N1 | `signal_group()` writes the tolerated errno to stderr. The zombie scenario shows `SIGINT to group …: errno 1 (PermissionError) tolerated`. |
| N2 | The escalation timer is kept and cancelled in `call()`'s `finally`, after the reap. |
| N3 | Documented in the docstring and here: after the first stop, Ctrl-C, SIGTERM and SIGHUP are ignored. Only SIGKILL forces an exit, and it skips the restore, so run the catalogue check after one. |
| N4 | SIGHUP is now handled like SIGTERM and SIGINT. This was in the review's notes, not in the requested list; it is a small change. |
| N6 | The log line now reads "any running child group was sent SIGINT and waited for". |
| Also | Installing the handlers gives every child SIGINT at its default disposition, because a caught signal resets on exec, even when the driver was started with SIGINT ignored. |

### v7 dry run (`cleanup-dryrun-v7.txt`): ALL PASS
| Scenario | Exit | Seconds | Catalogue restored | Soak `finally` ran / detached child gone | Leftovers | Driver traceback |
|---|---|---|---|---|---|---|
| trap_exits | 143 | 2.1 | yes | n/a | none | no |
| ignores_term (escalation shortened to 3 s for this scenario only) | 143 | 5.1 | yes | n/a | none | no |
| between_steps | 143 | 2.1 | yes | n/a | none | no |
| zombie_group | 143 | 0.6 | yes | n/a | none | no |
| double_signal | 143 | 2.3 | yes | n/a | none | no |
| soak_shaped (B1) | 143 | 2.1 | yes | yes / yes | none | no |
| starting_window (S1) | 143 | 0.3 | yes | yes / yes | none | no |
| main_real (S3; the stop log line is present) | 143 | 2.1 | yes | yes / yes | none | no |

The soak-like fixture prints its own KeyboardInterrupt traceback. That is the expected path into its `finally`.

### Negative controls (`cleanup-dryrun-negative-controls-v7.txt`)
- **v6, soak_shaped: FAIL.** The soak's `finally` did not run and the detached child stayed alive. This is review B1,
  reproduced.
- **v6, starting_window: FAIL.** Four leftover processes, the soak's `finally` did not run, and the detached child stayed
  alive. This is review S1, reproduced.
- **v5, trap_exits: FAIL.** 122.1 s, `TimeoutExpired`, then `PermissionError: [Errno 1]`, exit 1. This is the incident,
  reproduced.
- After every scenario the dry run kills only the exact pids its fixture recorded, so the failing negative controls left
  no process behind (`pgrep` is empty afterwards). An earlier pattern-based kill was refused by the permission
  classifier and replaced by this exact-pid cleanup.
