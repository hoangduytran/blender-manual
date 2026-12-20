# Independent review: M7 driver cleanup and signal fix (driver.py v6)

- Reviewed: `S/cp8/m7/driver.py` v6 (sha256 `dfe32c8aab4418e127db45fab800fe1e1825e9c6bd6212340229c4abd121efa2`), checked against `driver.v5-pre-cleanup-fix.py`.
  `diff v5 v6` is byte-identical to `cleanup-fix.diff`.
- Also read: `cleanup-fix.md`, `cleanup-repro.txt`, `cleanup_dryrun.py`, `cleanup-dryrun*.txt`, `run-locked.sh`, `lock.zsh`,
  `row.zsh`, `wt-head/tests/conductor/soak.py`, `wt-head/tools/launcher.py`, and CPython 3.14.10 `subprocess.py`
  (`/opt/homebrew/Cellar/python@3.14/3.14.10/.../subprocess.py`, the file the pyenv 3.14 interpreter imports).
- The driver was not edited. My probes and their outputs are in `S/cp8/review-m7-cleanup/`.

## Verdict: ACCEPT WITH FIXES

The diagnosis is correct, and v6 closes the incident's two failure modes. The re-run is clean. One blocking
finding remains before any counted re-run: a stop during a soak or a warm build leaves a process group orphaned.
This happens because the driver's SIGTERM skips the cleanup of the soak and of the launcher. That gap predates
v6, but `cleanup-fix.md` claims the opposite. Fixing B1 is small, since the signal the children already handle
is SIGINT. With B1 fixed and S1 to S3 applied or explicitly accepted, the stop path is sound.

## 1. Diagnosis checked against CPython 3.14.10 `subprocess.py`

| Claim | Source | Holds |
|---|---|---|
| `wait()` without timeout holds `_waitpid_lock` across a blocking `waitpid` | `_wait`, lines 2080-2087: `with self._waitpid_lock:` then `_try_wait(0)` → `os.waitpid(pid, 0)` (2042) | yes |
| The handler runs inside that `waitpid`, in the same thread, still holding the lock | PEP 475: `os.waitpid` runs the Python handler on EINTR, then retries. The incident traceback (counted2.out) shows `cleanup` called from `_try_wait` line 2042 | yes |
| `poll()` in the handler returns None | `_internal_poll`, line 2014: `if not self._waitpid_lock.acquire(False): return None` | yes |
| `wait(120)` in the handler cannot reap | `_wait` with a timeout, lines 2063-2076: a non-blocking `acquire(False)` that always fails, a sleep loop, then `TimeoutExpired` | yes |
| killpg on a group whose only member is a zombie gives EPERM on Darwin | My probe (`probe.txt`): SIGTERM, SIGKILL and signal 0 each gave `PermissionError errno=1`; after the reap, `ProcessLookupError errno=3` | yes |

A precision point, not a defect: this is not a deadlock in the strict sense. The nested wait spins on a
non-blocking acquire, and the spin is bounded by its timeout. The effect is the one the author describes: a
120 s stall, then an uncaught EPERM that skipped `restore_pristine()`.

v6 relies on the same PEP 475 behaviour, and correctly so. When the handler returns normally, `waitpid` is
retried in the main thread, which reaps the leader. When the handler raises, the exception leaves through the
`with`, which releases the lock.

## 2. Re-run evidence (mine, through the build lock)

| Run | Where | Result |
|---|---|---|
| v6 dry run, all 5 scenarios, `run-locked.sh build` at 20:23Z | `review-m7-cleanup/dryrun-v6.txt` | ALL PASS, identical to `cleanup-dryrun.txt`: exit 143, 2.1 / 5.1 / 2.1 / 0.6 / 2.3 s, catalogue restored, no leftovers, no traceback |
| Negative control, v5 with trap_exits, `run-locked.sh build` at 20:28Z | `review-m7-cleanup/dryrun-v5-negative.txt` | Reproduces the incident: exit 1 after 122.1 s, `TimeoutExpired`, then `PermissionError: [Errno 1]` from `killpg(SIGKILL)` |
| My probe: v6 stop against a soak-shaped tree, plus zombie killpg, without the lock (seconds, trivial load) | `review-m7-cleanup/probe.txt`, scripts `probe.py`, `soak_like.py`, `row_like.zsh` | See B1. Zombie-only group: EPERM for SIGTERM, SIGKILL and 0; after the reap, ESRCH |

- Hashes at the time of the re-run: driver.py `dfe32c8a…`, cleanup_dryrun.py `e735a34a…`,
  driver.v5 `94e3b120…`.
- No `sleep 300`, `sleep 371` or `while :` process was left afterwards (`pgrep`, 20:30Z). The dry-run folders
  were moved to S/trash by the harness.

## 3. Findings

### Blocking

**B1. A stop during a soak or a warm build orphans a process group. The fix document claims the opposite.**
(`driver.py:111`, `:112`; `cleanup-fix.md` "Unchanged")
- `cleanup()` sends SIGTERM to the run-locked group. That group holds run-locked's zsh, row.zsh's zsh and the
  soak's Python. Non-interactive zsh has no job control, so all three share one process group.
- `soak.py` installs no SIGTERM handler: `grep signal.signal` finds none in wt-head, wt-base or wt-warn. Its
  `try: soak.run() finally: soak.cleanup()` (soak.py:611-614) therefore never runs on SIGTERM. The process dies
  at once.
- The LiveHTML process it started is in its own session (soak.py:174-175, `start_new_session=True`), so neither
  the driver's SIGTERM nor its SIGKILL escalation reaches it. It keeps running after run-locked's TERM trap
  (lock.zsh:61) has released the lock. A later measure-lock holder then measures with an orphaned LiveHTML
  loading the machine.
- The warm-build step has the same shape. `launcher.py:256` starts the Sphinx build in its own session. Its
  group cleanup sits in a `finally` (257-273) that a default SIGTERM skips.
- The `cleanup-fix.md` line "the soak's own cleanup, which restores catalogues itself on SIGTERM" is not true.
  Only SIGINT (KeyboardInterrupt) reaches that `finally`. row.zsh:30 already resets SIGINT to SIG_DFL in the
  execv wrapper, for exactly this reason.
- Reproduced (`probe.txt`) with the real v6 `call()`/`cleanup()` and a soak-shaped tree: a run-locked-like zsh
  with TERM and INT traps → row-like zsh → the same execv wrapper → a Python child that has a session-detached
  child and a `try/finally`.
  - v6 SIGTERM stop: `rc=143 seconds=2.5 session_child_alive=True soak_finally_ran=False`.
  - The same tree stopped by SIGINT to the group: `rc=130 seconds=2.6 session_child_alive=False soak_finally_ran=True`.
- The incident itself landed in the pre-soak load wait, and the dry run's children are single-group, so neither
  exercised this path.
- Fix:
  - (a) `cleanup()` sends **SIGINT** to the group. run-locked traps INT the same way (`exit 130`, releasing the
    lock), and soak.py and launcher.py then run their own cleanup.
  - (b) `KILL_AFTER_S` must exceed the soak's own worst-case stop. `Soak.stop()` waits 120 s, sends SIGKILL, then
    waits 30 s (soak.py:184-189). Take 200 s or more. Otherwise the escalation's SIGKILL interrupts the soak's
    cleanup and recreates the orphan.
  - (c) Correct the `cleanup-fix.md` claim.
  - (d) Add a dry-run scenario with this tree: a session-detached grandchild, and a `finally` that must run.
  - Optionally (e): after the reap, log any process whose command line names the clone, so that a remaining
    orphan becomes visible instead of silent.

### Should-fix

**S1. A stop that lands inside `Popen()` leaks an untracked child group.** (`driver.py:126-127`, `:115-116`)
- `child` is assigned only after `Popen.__init__` returns. A signal that lands after the fork, while
  `_execute_child` reads the exec error pipe or while `__init__` runs on to its end, finds `child is None`.
  `cleanup()` then raises `SystemExit` at that point.
- `Popen.__init__`'s `except:` (subprocess.py:1048-1075) only closes pipes; it neither kills nor reaps. A new
  run-locked session therefore runs on with no driver and takes the lock.
- The window is milliseconds per step, and v5 had it too. The brief asks whether any path can still orphan a
  group, and this one can.
- Fix: no signal mask, because the child would inherit it across fork and exec. Instead, make the handler
  record-only while a child is starting:
  - set a global `starting = True` before `Popen`;
  - in `cleanup()`, if `starting`, only set `stop_signal` and return;
  - after `child = Popen(...)`, set `starting = False`;
  - if `stop_signal` is then set, call `signal_group(child, <stop signal>)`, start the timer, and fall through to
    the ordinary `child.wait()` and `check_stop()`.

**S2. A first signal in the first lines of `finally` can still skip the restore.** (`driver.py:272-275`)
- If `run_phase` returns normally, or raises an ordinary exception, `stop_signal` is still None.
- A SIGINT arriving after line 273 (SIGTERM is already ignored) but before line 274 runs `cleanup()`. With
  `child is None`, that raises `SystemExit` out of the `finally`, and `restore_pristine()` is skipped.
- The window is a few bytecodes, but it is a "skip the restore" path.
- Fix: nest it.
  ```python
  finally:
      try:
          signal.signal(signal.SIGTERM, signal.SIG_IGN)
          signal.signal(signal.SIGINT, signal.SIG_IGN)
      finally:
          restore_pristine()
  ```
  By then `stop_signal` is set, so any later signal returns at line 106-107 without raising.

**S3. The dry run does not exercise `main()`'s `finally`.**
- `cleanup_dryrun.py:64-67` re-implements the `try/finally` instead of calling `driver.main()`. The `except
  SystemExit` log at driver.py:268-271, the order of the `SIG_IGN` calls and the real restore call site are
  therefore untested.
- Fix: one scenario that calls `d.main()` with `sys.argv` set and `d.run_phase` replaced by a stub that calls
  `d.call(...)`.
- Combine it with B1(d).

### Notes

**N1. Tolerating EPERM (`driver.py:98`) is sound here, but should not be silent.**
- The leader is the driver's own zsh, same uid, in a session the driver created. POSIX `kill` returns EPERM only
  when **no** member could be signalled. While the leader lives, EPERM cannot happen, so EPERM means the leader
  is a zombie, which the main thread's `wait()` reaps at once.
- It could hide a real permission problem only if the leader were gone and the group's only live members ran
  under another uid, for example a sudo-run tool. The harness avoids that, since it uses `/bin/sleep` and
  `/bin/kill`.
- Suggest writing the tolerated errno to stderr in `signal_group`, so that the timer's SIGKILL leaves a trace
  when it achieves nothing.

**N2. The escalation timer cannot hit a reused pid or pgid in practice.** (`driver.py:112-114`)
- Before the reap, the zombie or live leader holds the pid, and the group holds the pgid.
- Only the main thread reaps. Right after the reap, `check_stop()` (line 132) raises, the `finally` restores six
  small files, and the interpreter exits. The daemon timer dies with it.
- Hygiene: keep the timer in a global and `cancel()` it in `call()`'s `finally` after the reap. The safety would
  then no longer depend on how quickly the process exits.
- A side effect after B1: when the leader exits while group members remain (for example a soak still in its
  cleanup), the driver exits and the timer never fires. That is acceptable once the soak's own bounded stop runs
  (B1(a)).

**N3. Waits are bounded.**
- The main `wait()` ends at the latest when the SIGKILL arrives, `KILL_AFTER_S` after the stop. The exception is
  a leader in uninterruptible I/O, which is outside the driver's control.
- The restore is six byte-compares and at most six `copy2` calls of PO files on local disk.
- `SIG_IGN` during the restore is safe and bounded: no child is started after it, and SIGKILL still works for
  an operator.
- A consequence to document: after the first stop, Ctrl-C and SIGTERM do nothing (line 106-107). Forcing an
  exit takes SIGKILL, which skips the restore (catalogue-verify then applies).

**N4. SIGHUP is not handled, as in v5.**
- Closing a terminal that the driver is attached to kills the driver with no restore.
- The child group survives, because it is in its own session.
- If the driver may run attached to a terminal, add SIGHUP to the handled signals, or launch it under
  `nohup`/`setsid`.

**N5. An interrupted copy is repaired, provided the driver survives.**
- A stop during `restore_pristine()` at line 197 interrupts `copy2`. The `finally` restore compares bytes and
  rewrites, as `cleanup-fix.md` says.
- A SIGKILL of the driver during a copy leaves a truncated catalogue. That case is for the clone verification,
  not the driver.

**N6. Wording.** The log at line 270 says "child group signalled, reaped" even when the stop arrived between
steps with no child. It is harmless.

---

# Separate item: lock re-entry guard (R103-1, R103-3, R103-4)

- **Reviewed:** `lock.zsh` sha256 `68bf34be16b508b0ec99d5472cf56ed82ee763fd02c9fb29846955e63df1fa42`.
  - The live `S/cp8/lock.zsh` and the mirror `R/tests/project_files/cp8-lock/lock.zsh` are byte-identical, and
    `shasum -c SHA256SUMS.txt` is all OK.
  - The test reviewed is `test-reentry.zsh` sha256 `15eb6bd8…eae1`.
  - The baselines are `lock.v-pre-reentry.zsh` (`f44c7274…`) and `lock.v-reentry1.zsh` (`390262f0…`).
- **Version change during the review:**
  - At 20:25:23 the file changed from 390262f0 to 68bf34be.
  - My first re-run of the test (20:25:22, `review-m7-cleanup/test-reentry-rerun.out`, 3 cases, PASS) ran
    against 390262f0.
  - Everything below is for 68bf34be.
- **Evidence** (all in `S/cp8/review-m7-cleanup/`):
  - `test-reentry-rerun-v2.out`: the 5-case test, re-run at 20:26:22Z, PASS.
  - `lock-probe.txt` (P1-P5) and `lock-probe2.txt`: my probes, each on a private sed copy, verified to differ
    from the live file only in the 3 path lines.

## Verdict: ACCEPT, with two test fixes (L-S1, L-S2)

## Answers to the three questions

**1. Can a legitimate caller inherit the marker and be refused wrongly?** Not in any realistic path of this
setup. One narrow case remains (L-N1).
- The marker is exported in the holder's environment, so only **descendants** of the holder ever see it.
- A sibling, an agent's Bash shell, or the M7 driver itself does not see it, because none of them descends from
  the holder. Probe P5, a sibling started while the lock was held: `sibling-marker=unset`. It queued normally and
  got the lock after the holder released.
- run-locked's traps (lock.zsh:74-77) only call `cp8_lock_release` and never acquire, so the
  cleanup paths cannot be refused.
- R103-4 removes the false refusals that 390262f0 had. A marker now refuses only when it equals the pid in
  `$CP8_LOCK/owner` **and** that pid is alive. Each other case printed the warning, dropped the marker and
  acquired, rc 0:
  - P3: a dead pid;
  - P4: a background child that outlived its holder;
  - lock-probe2: an alive pid that is not the owner (my shell's `$$`);
  - test case 3: pid 1.
- The incident shape, run through private copies of `run-locked.sh` and a fake run-suite (`lock-probe2.txt`):
  - the inner acquire is refused at once;
  - run-locked records `exit 97`;
  - the outer lock is released (`lock after: free`);
  - no ticket is left.

**2. Is the marker cleared or scoped correctly after `cp8_lock_release`?** Yes in 68bf34be. In 390262f0 it was
not, and that mattered.
- In 390262f0, any non-empty marker refused. A shell that released and then re-acquired would have exited 97,
  and so would any child it started after the release, because its own live pid was still in the marker.
- In 68bf34be, R103-3 unsets the marker in `cp8_lock_release`. Probe P1 shows the same shell re-acquiring after
  a release (`after-release held=unset`, `REACHED`). Probe P2 and test case 5 show a child started after the
  release acquiring.
- Children started *during* the hold keep their own inherited copy, because the unset cannot reach them. R103-4
  covers them: once the holder has released, the owner no longer matches and the marker is dropped.
- The unset is unconditional, so it also runs in the EXIT trap of a refused nested shell. That is harmless,
  since it only touches that shell's own copy.
- Same-shell re-entry, a holder that calls `cp8_lock_acquire` twice: it exits 97, and its EXIT trap then
  releases the lock, because `P == $$`. That is correct, since the holder is exiting.

**3. Does the test's private sed copy exercise the same code?** Yes, with two caveats (L-S1, L-S2).
- The three `sed` expressions rewrite only the top-level `CP8_LOCK=`, `CP8_QUEUE=` and `CP8_TRASH=` assignments.
- I diffed the copy against the live file: exactly 3 lines differ, and every function reads those variables
  only. The function bodies are therefore byte-identical to the reviewed file.

## Findings

**L-S1 (should-fix). The test guards neither the source nor the isolation of its copy.** (test-reentry.zsh:6)
- It copies the **live** `$S/cp8/lock.zsh`, not the reviewed file, and does not check its hash. Today the two
  are identical, but a later edit would make the PASS describe a different file.
- If an anchor stops matching (an indented or renamed assignment), the copy silently keeps the real
  `suite.lock.d` and `suite.queue.d`, and the test then takes the **real** shared lock.
- Fix: after the `sed`, assert that `diff | grep -c '^>'` is 3 and that the copy no longer contains
  `suite.lock.d` or `suite.queue.d`; otherwise abort. Print the sha256 of the source in the output.

**L-S2 (should-fix). Case 3 does not test what its comment says.** (test-reentry.zsh:16-19)
- The comment says pid 1 is "alive but not the owner". For uid 501, `/bin/kill -0 1` fails with EPERM and
  exits 1, so the guard treats pid 1 as **not alive**.
- With no owner file, the owner comparison fails first anyway. The branch for "alive, but not the owner"
  is therefore never exercised in isolation, and neither is "the owner, but dead".
- Fix:
  - use the test shell's own `$$` for "alive, not the owner";
  - add "the owner, but dead": write a dead pid into a private `owner` file. The expected outcome is a warning
    and a drop, then the ordinary wait on that stale lock, so give it a short timeout.
- Also add the incident-shape case through private copies of `run-locked.sh` and a run-suite stub. Copied into
  the work directory, their `${0:A:h}/lock.zsh` resolves to the private lock, as my `lock-probe2.txt` shows.

**L-N1 (note). One remaining false refusal.**
- A descendant of a live holder that the holder does **not** wait for (a detached background job, or an orphan
  such as the LiveHTML in B1) gets 97 instead of queueing behind the holder, if it acquires while the holder
  still holds.
- This is acceptable: it is rare, it is loud (an exit code and a message), and refusing is the safe failure for
  a process tree under the lock.

**L-N2 (note, pre-existing). run-locked hides the 97 from its own exit status.**
- `run-locked.sh` exits with the status of its last command, `tail -3` (0). A refused re-entry is visible only
  as the `exit 97` line in the output file (`lock-probe2.txt`: `outer rc=0`).
- The M7 driver reads that line (`exit_code()`), but other callers should know.

**L-N3 (note).** The refusal message hard-codes the advice "run run-suite.sh directly, not inside
run-locked.sh". It is right for the incident, but misleading for any other nesting. Consider naming the
command instead: `$*` is available in `cp8_lock_acquire`.

---

# v7 re-verification

- **Reviewed:** `driver.py` sha256 `ad10cf0d8dfa5f34f5a753c5200683dc05e144426082785c8986f714ee5df65f`.
  - All ten entries of `S/cp8/m7/cleanup-v7.sha256` check OK, among them `cleanup_dryrun.py` `4601e2a5…`,
    `dryrun-fixtures/soak_like.py` `ff8d35e0…` and `row_like.zsh` `d9aa5063…`.
  - `cleanup-fix-v7.diff` (`d1e7ea3a…`) was read in full.
- **Evidence** (in `S/cp8/review-m7-cleanup/`). Each run was a separate, non-nested `run-locked.sh build` call:
  - `dryrun-v7.txt` (20:41Z): the v7 dry run, 8 scenarios, **ALL PASS**. Every figure matches
    `cleanup-dryrun-v7.txt`.
  - `dryrun-v7-neg-v6.txt` (20:47Z): the v6 negative control on `soak_shaped` and `starting_window`, **both FAIL
    as claimed**.
    - soak_shaped: `soak_finally_ran=False detached_child_alive=True`, one leftover.
    - starting_window: four leftovers, with the finally not run.
    - The harness's exact-pid cleanup removed them all, and `pgrep` found nothing afterwards.
  - The v5 control was not repeated. I ran it earlier (`dryrun-v5-negative.txt`), and v5 has not changed
    (sha `94e3b120…`).
  - `probe-v7.txt`, my own probe (`probe_v7.py`, `soak_slow.py`): the real v7 `call()` against a soak whose
    SIGINT cleanup takes 6 s. It ran through a run-locked-like zsh, and also through a **private copy of the real
    `run-locked.sh`** on a private lock.

## Verdict: ACCEPT WITH FIXES (none blocking)

B1 and S1-S3 are closed. N1-N4 and N6 are addressed. Two new should-fix gaps are small and do not block a re-run:
- V7-S1, a narrow double-SIGINT window;
- V7-S2, leftover processes are visible only in driver.log.

## 1. Are B1 and S1-S3 closed?

**B1: closed.**
- `STOP_SIGNAL_TO_GROUP = SIGINT` (driver.py:95) goes through `stop_group()` (112-118).
- `KILL_AFTER_S = 240` (94) is above the soak's own worst-case stop of 120 + 30 s. The launcher's own group
  wait is 2 × 0.5 s (launcher.py:76).
- The question that mattered was whether the zsh layers wait for a slow soak cleanup before their INT trap
  exits. My probe shows they do, in both shapes:
  - `driver call() returned SystemExit(143) after 8.0s; soak still running then: False`, with the soak's
    finally finishing at +8.0 s;
  - with the real run-locked.sh, `lock dir present at that moment: False`.
- So the driver reaps only after the soak's cleanup, and the lock is released only after it.
- The escalation timer is cancelled after the reap (`call()`'s `finally`, 157-158).
- `cleanup-fix.md` now has the correction (lines 55-60). See V7-N3 for the stale "Fix" section above it.

**S1: closed.**
- `starting` is set around `Popen()` (146-150). The handler returns without raising while it is set (129-130).
- `call()` then calls `stop_group(child)` (152-153) and waits as usual.

**S2: closed.**
- The `SIG_IGN` loop sits in an inner `try`, and `restore_pristine()` is in its `finally` (309-316).
- Once the first handler has run, `stop_signal` is set, so any later signal returns at 126-127 and cannot raise
  out of the restore.

**S3: closed.**
- `main_real` calls the real `d.main()`, with only `run_phase` stubbed (cleanup_dryrun.py:60-64).
- It exercises:
  - the real handler installation for SIGTERM, SIGINT and SIGHUP;
  - the stop log (`stop_logged=True`);
  - the nested `finally`;
  - `leftover_processes()`.

## 2. New gaps

**V7-S1 (should-fix). A double stop of the group is possible.** (driver.py:150-153, 112-118)
- The handler can run after `starting = False` (line 150) but before the check at line 152. It then sees
  `child` set and calls `stop_group(proc)` itself, and line 152 calls `stop_group(child)` again.
- The result is a **second SIGINT** to the group and a second timer. Only the second timer is kept in
  `escalation`, so the first is never cancelled.
- A second SIGINT can raise `KeyboardInterrupt` inside soak.py's own `finally` (for example during
  `Soak.stop()`'s `wait(120)`). That aborts the soak's cleanup and recreates the B1 orphan.
- The window is a few bytecodes, once per step.
- Fix: make `stop_group` idempotent, for example `if escalation is not None: return` at its top. A stop happens
  at most once per process.

**V7-S2 (should-fix). Leftovers are only logged, as "log but don't signal".** (driver.py:163-166, 314-316)
- Not signalling is the right call: it matches the project's rule against pattern-based kills, and the
  processes may still be in a bounded cleanup.
- With the zsh layers waiting (above), a leftover after the reap means something exceptional:
  - the 240 s SIGKILL escalation fired, so the soak was killed mid-cleanup and its LiveHTML is orphaned;
  - or the soak's own escalation failed.
- Today that only reaches driver.log and stdout. The exit code is still 143, so the Conductor's re-run gate
  cannot see it.
- Fix:
  - write a `D/LEFTOVER` file with the `pgrep` lines (like `BLOCKED`);
  - make the next driver start refuse while that file exists, or exit with a distinct code.
- Coverage limit: `pgrep -fl '{D}/rm-'` only finds processes whose **command line** names a clone. LiveHTML's
  does (`<clone>/tools/launcher.py liveall`). Sphinx or worker processes started with `cwd=<clone>` and
  relative arguments may not. Say so in the docstring, or also match on `lsof -d cwd`.

**V7-N1 (note). SIGHUP now overrides `nohup`.** (driver.py:297-300)
- The handler replaces an inherited `SIG_IGN`. A driver started with `nohup` to survive a closed terminal will
  now **stop**, cleanly, when the terminal closes.
- That is safe, but it may not be what the operator intended.
- Suggest installing the SIGHUP handler only when `signal.getsignal(signal.SIGHUP) is not signal.SIG_IGN`.
- Overriding an inherited `SIG_IGN` for SIGINT on purpose is correct, so that children get the default
  disposition at exec, as the comment at 297-298 says. SIGHUP has no such reason.

**V7-N2 (note). A stop recorded during `starting` still lets that `Popen` start a child.** It is SIGINTed at
once (152-153), which is correct, if slightly wasteful. A `Popen` that raises after a recorded stop exits with
its own exception (code 1), not 143. The restore still runs. Negligible.

**V7-N3 (note, doc).** `cleanup-fix.md` §"Fix" (lines 38-53) still describes v6:
- "sends SIGTERM", "after `KILL_AFTER_S` (120 s)";
- "Unchanged: run-locked's TERM trap", while v7 relies on the **INT** trap.

The correction paragraph at 55-60 is accurate, but the section above it reads as current. Retitle it "v6", or
update it to v7.

## 3. Do the new scenarios exercise the real code?

**`soak_shaped`: yes.**
- It runs the real v7 `call()` and `cleanup()` against a model of the real tree:
  - a zsh with run-locked's TERM and INT traps;
  - row_like.zsh, which uses row.zsh's exact execv wrapper with SIGINT reset to SIG_DFL;
  - a Python child with a session-detached child and a `try/finally`.
- It fails on v6 and passes on v7.
- Limit: the outer layer is a run-locked *model*, not run-locked.sh. My `probe-v7.txt` closes that gap, using a
  private copy of the real run-locked.sh with a slow cleanup.

**`starting_window`: yes, at the S1-relevant point, though not literally inside `_execute_child`.**
- `LatePopen.__init__` (cleanup_dryrun.py:74-78) sends SIGTERM to the driver after `super().__init__()` has
  returned. The handler runs during the following `time.sleep(0.2)`.
- At that moment the child exists and `d.starting` is True, and `call()` has not yet assigned `child`. That is
  exactly the state S1 is about: after the fork, before the assignment.
- It does not land inside the real `_execute_child` error-pipe read. The driver's behaviour there is identical,
  because the handler only checks `starting`, which is True throughout `Popen()`.
- The monkeypatch replaces `subprocess.Popen` in the shared module, and the harness restores it in a `finally`.
- The v6 control proves the scenario is sensitive: `soak_finally_ran=False`, four leftovers.
- It does not cover the window of V7-S1, between line 150 and line 152. That needs no scenario once
  `stop_group` is idempotent.

**`main_real`: yes**, with the limits noted under S3.
- Its leftover pattern `{tmp}/rm-` matches no fixture process, because the soak-like process's arguments name
  `tmp/soak-marker`, not `tmp/rm-*`. So the WARNING branch at 315-316 is never exercised.
- Optional: put the marker under `tmp/rm-warn/`, and add a variant in which the soak's finally outlives the
  driver, to see the warning fire.

---

# v8 re-verification

- **Reviewed:** `driver.py` sha256 `0e5f723b2fd7b4ec6fc42562383303f1e28203b0c9d1ef2ce4bf703c22bc710b`.
  - All twelve entries of `S/cp8/m7/cleanup-v8.sha256` check OK, among them `cleanup_dryrun.py` `c48e8ad4…`,
    `dryrun-fixtures/n1probe.py` `59520c50…` and `cleanup-fix.md` `d92f76c4…`.
  - `cleanup-fix-v8.diff` and `cleanup-dryrun-v8.diff` were read in full.
- **Evidence** (in `S/cp8/review-m7-cleanup/`). Each run was a separate, non-nested `run-locked.sh build` call:
  - `dryrun-v8.txt`: the v8 dry run, 10 scenarios, **ALL PASS**. The figures match `cleanup-dryrun-v8.txt`,
    including `double_stop group_SIGINTs=1 escalation_timers=1` and `leftover exit=99 … next_start_exit=98`.
  - `dryrun-v8-neg-v7.txt`: driver.v7.py fails both new scenarios.
    - double_stop: `escalation_timers=2`. In my run the SIGINT count was 1, against the author's 2; see V8-N3.
    - leftover: `exit=143`, no LEFTOVER, next start 0.
  - `probe-v8.txt` (`probe_v8.py`): false-leftover probes against the real v8 `main()`, with a temporary D and a
    stub phase that is a normal run with no stop.
  - Live check at 20:52Z: no process has its cwd in, or names in its arguments, the real `S/cp8/m7/rm-*`.
    No `D/LEFTOVER` exists. A first real start is therefore not refused. The full `lsof -d cwd` scan took 0.19 s.

## Verdict: ACCEPT WITH FIXES (none blocking)

V7-S1, V7-S2, V7-N1 and V7-N3 are closed. No new race in the stop path.

The new leftover detection errs toward **false positives**: unrelated processes produce exit 99 and then 98.
That is the safe direction: it blocks and asks a person, and never signals. But it should be narrowed before
unattended counted runs (V8-S1). Its external commands also need a timeout (V8-S2).

## Claimed fixes

- **V7-S1: closed.** `stop_group` returns when `escalation` is already set (driver.py:121-123).
  - The handler and `call()` both run in the main thread. The handler reaches `stop_group` only for the first
    signal, and `call()` only after `stop_signal` is set, so the check-then-set cannot interleave harmfully.
  - A signal arriving inside `stop_group` returns at the `stop_signal` guard.
  - The `double_stop` scenario calls `cleanup()`, then `stop_group()` directly. It models the interleaving
    rather than racing it, which is adequate for an idempotence property.
- **V7-S2: closed as designed.**
  - LEFTOVER is written, logged and never signalled. The driver exits 99, and later starts refuse with 98.
  - The `leftover` scenario uses a process found only by its cwd, so it proves the `lsof` branch.
- **V7-N1: closed.**
  - `signal.getsignal(SIGHUP) is not signal.SIG_IGN` works: `getsignal` returns the `Handlers.SIG_IGN` member,
    which prints as `1`.
  - `cleanup-n1-probe-v8.txt`: plain → handler installed; under nohup → left as inherited.
  - The restore loop now ignores only the signals that were handled.
- **V7-N3: closed.** The §"Fix" heading (cleanup-fix.md:38) now reads "as of v6 (superseded …)", and §v7 and §v8
  were added.

## Questions

**Is the `lsof` and `pgrep` detection sound? False leftovers.** Yes. It reports any process standing in, or
naming, `D/rm-*`, whoever started it. Reproduced in `probe-v8.txt`: each was a *normal* run with no stop, and an
unrelated process that the driver did not start.
- `reviewer_cwd`: a process with its cwd in `rm-head` gave `normal run exit=99 LEFTOVER=True`, and the next start
  gave `exit=98`. That start was refused even though the process was gone by then.
- `rm_src_cwd`: a process with its cwd in **`rm-src`**, the source clone the driver never uses, gave the same:
  99, then 98. The prefix `D/rm-` (driver.py:179) matches `rm-src`, and any other `rm-*` name.

Real-world sources:
- an agent or operator shell `cd`'d into a clone;
- `shasum -c` during catalogue verification, which runs in the clone;
- a `git -C D/rm-head …`, or a `tail -f D/rm-head/...`, running at the moment the driver exits;
- an editor or LSP that has a clone open.

`pgrep -f` false positives (a transient command naming a clone path) follow by construction. My `sh -c` probe of
it did not trigger, only because `sh` exec'd `sleep` and dropped the comment. Excluding the driver's own pid
(driver.py:194) is correct. If the driver were ever started with its cwd inside a clone, its own `lsof` child
would list itself.

**Missed leftovers.** Only a process whose arguments **and** cwd both avoid the clone paths is missed, as the
docstring says (driver.py:17).
- LiveHTML is caught both ways: `<clone>/tools/launcher.py` in its arguments, and `cwd=checkout`.
- launcher.py's Sphinx children run with `cwd=PROJECT_ROOT`, the clone, so they are caught.
- Zombies have no cwd and are not reported, which is harmless.
- A `/tmp/...` spelling of a path, against `/private/tmp/...`, would slip past `pgrep`, but not `lsof`, which
  reports resolved paths.

**Does exit 98 block the next start safely?** Yes.
- The check is the first statement of `main()` (driver.py:327-331). It runs before the handlers, `run_phase`,
  the sampler, the watchdog, the restore and the leftover scan.
- A refused start therefore changes nothing except one driver.log line. It does not re-scan, and it does not
  rewrite LEFTOVER.
- A first run is not blocked today: there is no `D/LEFTOVER`.
- The dry runs use a temporary D, so they cannot leave a real LEFTOVER behind.
- Recovery is `command mv D/LEFTOVER S/trash/…`, which is compatible with the `rm` denial.

## Findings

**V8-S1 (should-fix). Narrow the detection, so that unrelated processes do not block the next start.**
(driver.py:176-195)
- (a) Match only the three clones the driver runs in: `D/rm-base`, `D/rm-head` and `D/rm-warn`, each followed by
  either `/` or the end of the path. Not `rm-src`.
- (b) Take two samples about 3 s apart, and report only pids present in both. That removes transient commands
  and shells, and any process still finishing its own bounded exit.
- (c) Optional, more precise: give every child an ownership marker. `call()` passes `M7_DRIVER_RUN=<pid>-<start>`
  in `env`, LiveHTML and Sphinx inherit it, and detection also reads `ps -Eww -o pid=,command=` for that tag. A
  real orphan is then identified as ours whatever its cwd or arguments, and a stranger's shell never matches.
- Until this is done, expect an occasional false 99 or 98 when someone works inside a clone at the moment the
  driver exits. It fails safe.

**V8-S2 (should-fix). `pgrep` and `lsof` have no timeout.** (driver.py:181, :185)
- They run inside `main()`'s `finally` with SIGTERM, SIGINT and SIGHUP **ignored**.
- `lsof` is known to block on unresponsive mounts, and `/Volumes/…` is an external disk. A hang there would hang
  the driver indefinitely, and only SIGKILL would end it. It is a new "wait forever" path, even though the
  restore has already finished.
- A missing binary or an error raises from the `finally`.
- Fix:
  - pass `timeout=30` to both, and run `lsof` with `-b -w`;
  - on a timeout or an `OSError`, write LEFTOVER with "detection incomplete: <reason>" and exit 99, so that it
    fails safe.

**V8-N1 (note). Exit 99 can hide a crash.**
- `raise SystemExit(LEFTOVER_EXIT)` inside the `finally` replaces any exception in flight, such as a traceback
  from a real error in `run_phase`. Python prints nothing for a `SystemExit`, so the original error is lost.
- Fix: log `sys.exc_info()` into LEFTOVER and driver.log before raising. Or write LEFTOVER, then re-raise the
  original exception when one exists.

**V8-N2 (note). LEFTOVER is checked on every exit, including a normal finish.** That is correct: an orphan is an
orphan. Combined with V8-S1, though, a clean counted run can end with 99.

**V8-N3 (note, harness). `double_stop` counts SIGINTs from a zsh trap.**
- Two SIGINTs arriving close together can merge into one delivery. My v7 negative control saw
  `group_SIGINTs=1` where the author's saw 2; the scenario still failed on `escalation_timers=2`.
- The timer count is the robust discriminator. Make it the pass/fail criterion, and treat the SIGINT count as
  information only.

**V8-N4 (note).** No new race in the stop path:
- the refusal check precedes all signal handling;
- the LEFTOVER write happens with signals already ignored;
- the escalation timer is cancelled at the reap, before the scan.

---

# v9 re-verification

- **Reviewed:** `driver.py` sha256 `910027848886c006366259d13cebb0029a48822441eec3431918750ddd36addb`.
  - Every entry of `S/cp8/m7/cleanup-v9.sha256` checks OK.
  - `cleanup-fix-v9.diff` and the new scenario bodies in `cleanup_dryrun.py` were read.
- **Evidence** (in `S/cp8/review-m7-cleanup/`). Each run was a separate, non-nested `run-locked.sh build` call:
  - `dryrun-v9.txt`: the v9 dry run, 13 scenarios, **ALL PASS**, with figures matching `cleanup-dryrun-v9.txt`:
    - `leftover`: 99, by cwd and by cmdline, with the replaced exception logged, then 98;
    - `unrelated_rm_src`: 0, no LEFTOVER;
    - `transient`: 0, 2 scans;
    - `scan_timeout`: 99, "detection incomplete".
  - `dryrun-v9-neg-v8.txt`: driver.v8.py on `leftover unrelated_rm_src transient scan_timeout`.
    **all 4 FAIL as claimed**: `leftover` (replaced exception not logged), `unrelated_rm_src` (99, LEFTOVER written), `transient` (99, no second scan), and `scan_timeout` (exit 0, no detection-incomplete record). Afterwards there were no fixture processes and no real `D/LEFTOVER`.
  - `probe-v9.txt` (`probe_v9.py`): the real v9 `scan_once`, `_ere_escape` and `_scan_command`, run against Ds
    full of metacharacters.

## Verdict: ACCEPT (notes only; no should-fix left)

V8-S1, V8-S2, V8-N1 and V8-N3 are closed. The three focus questions are answered below.

## Focus questions

**1. Is the ERE escaping of D correct?** Yes, for the `pgrep` path. The `lsof` path has a theoretical gap only.
- `_ere_escape` (driver.py:190-191) escapes every POSIX ERE special: `. [ ] ( ) { } * + ? | ^ $ \`.
- macOS `pgrep` takes an extended regex.
- `probe-v9.txt`, with D = `v9 ere.a+b*c?(x)[y]{2}|z^$\w` (a space and every metacharacter):
  - args naming `D/rm-head/…` and `D/rm-head` at the end are found;
  - `D/rm-src/…`, `D/rm-headX/…`, and a **lookalike** D in which `.` is replaced by `X` are **not** found. The
    lookalike proves `.` is literal.
- The whole-segment suffix `(/|[[:space:]]|$)` works as intended.
- If escaping were ever wrong, `pgrep` would exit 2 and `_scan_command` would turn that into "detection
  incomplete" and exit 99. It fails safe.
- **V9-N1 (note):** the cwd check (`value == r or value.startswith(r + '/')`) compares against `lsof -F` output.
  `lsof` escapes a backslash in names, so with a `\` in D, a process standing in `rm-head` was **not** found by
  cwd. Without the backslash, and with the real D, it was found. The real D contains no backslash, so this
  cannot happen in M7. If D ever could, compare against the unescaped name, or `realpath` the cwd through
  `/proc`-less means.

**2. Can the two-scan rule miss a real leftover that respawns under a new pid?** Yes, in principle. In M7 that
is acceptable.
- A process only counts if the **same pid** is in both scans, 3 s apart (driver.py:228-237). A crash-looping
  worker whose instances each live under 3 s is missed, if its parent neither names nor stands in a clone.
- The orphans this check exists for have stable pids, though: LiveHTML `liveall`, which both names and stands in
  the clone, and launcher.py, which supervises Sphinx with `cwd=` the clone. A supervisor that respawns children
  is itself a stable, matching process, and is caught.
- A pid reused within 3 s by an unrelated process that also matches is negligible.
- **V9-N2 (note):** document it in the docstring ("a process present in only one scan is not seen" is already
  there, at lines 17-19). If it ever matters, match the second scan on (cwd, command) instead of pid. That trades
  some transient false positives back in.

**3. Is any part of the scan still unbounded?**
- Each `pgrep` and `lsof` call is `subprocess.run(…, timeout=30)` (driver.py:194-204). A timeout or an `OSError`
  becomes `DetectionIncomplete`, so LEFTOVER says "detection incomplete" and the driver exits 99.
- `probe-v9.txt`: a hanging command gave `DetectionIncomplete(... timed out after 1 s) after 1.0s`.
- The worst case is two scans of 2 × 30 s, plus the 3 s gap: about 123 s with signals ignored. That is bounded.
- The first scan being empty skips the second (line 233).
- `lsof -b -w` exited 0 in 15 of 15 calls, so `ok_codes=(0,)` does not cause spurious "detection incomplete".
- **V9-N3 (note), one residual:** after a timeout, `subprocess.run` kills the child, then calls `wait()` with no
  bound. A child stuck in uninterruptible kernel sleep cannot die until its syscall returns, so that `wait()`
  could still block. `-b` is exactly the `lsof` option that avoids such blocking kernel calls (stat, readlink,
  and so on), and `pgrep` makes none. I would not change the code for this.

## Other checks

- **V8-N1:** `sys.exc_info()` inside the inner `finally` of main()'s nested shape does return the exception in
  flight. My probe: `phase raised: RuntimeError | normal: none`. The `leftover` scenario shows
  `replaced_exception_logged=True`, and `scan_timeout` shows `normal_end_logged=True`.
- **V8-N3:** `double_stop` now passes or fails on `escalation_timers`, and the v7 control fails on
  `escalation_timers=2`.
- **The new scenarios exercise the real code.**
  - `unrelated_rm_src`: three groups in or naming `rm-src` and `rm-headx`, run through the real `main()`.
  - `transient`: a 1.5 s process inside `rm-head`. The real `scan_once` runs twice; the process is in the first
    scan only.
  - `scan_timeout`: `LSOF_CMD` is stubbed with `sleep 5` and the timeout is 1 s; the real `_scan_command` runs.
  - All of them pass on v9, and the v8 driver fails them.
- **The live state is unchanged:** there is no `D/LEFTOVER`, and nothing is in the real measured clones.

## Round summary

| Round | Verdict | Blocking or should-fix left |
|---|---|---|
| v6 | ACCEPT WITH FIXES | B1 blocking; S1-S3 |
| v7 | ACCEPT WITH FIXES | V7-S1, V7-S2 |
| v8 | ACCEPT WITH FIXES | V8-S1, V8-S2 |
| **v9** | **ACCEPT** | **none** (notes V9-N1..N3) |
