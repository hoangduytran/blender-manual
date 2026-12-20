# F1: clean LiveHTML shutdown. Independent fix-verification review, round 83

Reviewer: independent lane (read-only; own worktrees only). Date 2026-12-20. Earlier round: `review-f1.md`.

```
Scope:   tests/project_files/f1/patch.patch, sha256 49d1cdb7…d90e (verified), applied on 5259d3ba1 (origin).
         Files: tools/livehtml/shutdown_signals.py (new), watcher.py, launcher.py, source_snapshots.py,
         tests/livehtml/test_shutdown_signals.py (new), tests/livehtml/test_source_snapshots.py,
         tests/livehtml/test_live_session_ownership.py, tests/translations/test_render_acknowledgement_native.py.
Method:  Read the whole diff. Read source_snapshots._persist/close, mihr_repository.stale_temporaries/commit_snapshot/compact/locked,
         and the round-83 records (move-proof, after-move-fixes, nc/summary, qualification, q/cells/*).
         Ran the collection, the focused set, my own AST comparison, the S1 probes, 6 mutants, and a Darwin
         SIGSTOP probe.
Worktrees (removed afterwards):
         $S/cp8/review-f1/wt2   = 5259d3ba1 + patch
         $S/cp8/review-f1/base2 = 5259d3ba1
Evidence: $S/cp8/review-f1/{r2-focused.txt, r2-mutants.txt, probes/race_r2.py, probes/race_r2.out,
          probes/race_inside_set.py, probes/race_inside_set.out}
```

## Verdict: **ACCEPT**

B1, B2 and S1 are resolved and verified. S2 and N1 are resolved as designed. The non-blocking items below can be recorded, or fixed in a follow-up without re-review:
- three test gaps (surviving mutants);
- two record wording corrections;
- residual S2 classification limits, all of which fail in the conservative direction.

## Counts and runs

| Check | Result |
|---|---|
| `pytest --collect-only -q`, 5259d3ba1 | 1701 |
| `pytest --collect-only -q`, 5259d3ba1 + patch | **1734** (= 1701 + 33). Verified. |
| Focused: `tests/livehtml`, the render test, `tests/architecture` (lock mode `suite`, not `measure`) | **266 passed, 7 subtests passed** (113 s) |

## Item by item

1. **B1: resolved.** The storm harness imports `serving_call` from `common.serving_control` (`test_shutdown_signals.py:561-562, :600`). Both storm tests pass on the final tree.

2. **B2: resolved.** The move is pure, apart from the two declared fixes.
   - **My AST comparison:** I compared each of the 9 names, docstrings stripped, between the round-1 patched `watcher.py` and the new `livehtml/shutdown_signals.py`:
     - 7 are identical: `SHUTDOWN_SIGNALS`, `PreviousHandler`, `STOP_SIGNALLED_MESSAGE`, `REPEATED_STOP_MESSAGE`, `STOPPED_STEP_MESSAGE`, `signal_tally` and `_log_repeated_stop`.
     - `shutdown_requests` differs only by the S1 lines (`is_first`).
     - `waiting_step` differs only by the N3 prefix test.
     - This matches the records' split: `move-proof.txt` shows the pure move, and `after-move-fixes.diff.txt` holds exactly those two code changes plus docstrings.
   - **No cycle:** `shutdown_signals` imports only the standard library. The new edge is livehtml.watcher → livehtml.shutdown_signals and points downward. `tests/architecture` passes.
   - **Note:** the module docstring says "Moved unchanged", which is not literally true after S1 and N3. Say "moved, then S1/N3 applied".
   - **Note:** the log records now come from the logger `livehtml.shutdown_signals`, not `livehtml.watcher`. Both sit under `livehtml`; the qualification signatures match on message text, so nothing breaks.

3. **S1: resolved.** `shutdown_signals.py:81-86`: `is_first = not received` is decided before the append.
   - My `race_r2.py` probe injects a nested second delivery before `if is_first:` (the round-1 failure point), before the append, and before `requested.set()`. All three give `{"set": true, "received": 2}`.
   - My `race_inside_set.py` probe nests the delivery inside `Event.set` (lock held, `_flag` not yet set). It gives no deadlock, `set: true`, and one WARNING naming `Event.set`.
   - The author's `test_a_nested_second_signal_never_loses_the_stop_nor_deadlocks[after-append|inside-set]` covers both cases.
   - The mutants are killed: my MS1 (decide after the append) and MR10 (`if not requested.is_set(): set()`), plus the author's M11 and M12.

4. **S2: resolved as designed.**
   - **Mechanism:**
     - `run_child` (`watcher.py:1434-1438`) records a child status only if it is negative *and* the stop was requested.
     - `except Exception` (`:1701-1708`) swallows only if at least one child was recorded; otherwise it re-raises, and the launcher exits non-zero with the full traceback.
     - The tests cover the stopped startup step (WARNING, status 0) and the unrelated failure (`RuntimeError` propagates, cleanup ran).
   - **Residual classification paths** (non-blocking, all except (a) conservative):
     - **(a)** `stopped_children` is never cleared, and the maintenance worker's `run_child` can append to it too. Once one child has been stopped, a different exception raised before the next safe point in the same step is still logged as the stop's outcome. The window is one step, because every later statement reaches a safe point first.
     - **(b)** Children killed by the group SIGINT that do not run through `run_child` are not "stopped children": Git through `run_git`, MIHR staging, and the environment bootstraps. A Ctrl-C during a startup Git command therefore ends with a `RuntimeError` traceback and a non-zero exit. That is conservative (reported as a failure, never acknowledged), but a user's Ctrl-C produces it. None of the qualified startup cells hit this, because they stopped sphinx-build. Record it as a limitation.
     - **(c)** A group child that exits *positive* on SIGINT (catches `KeyboardInterrupt` and returns 1 or 130) is not recorded either, with the same conservative outcome.
     - **(d)** A pool worker could check `is_set()` before the main thread's handler has run. The main thread is normally woken by EINTR first, so this is unlikely, and it is also conservative.
   - **Test gaps (surviving mutants):**
     - **MS2a:** `if status < 0:` without the stop check survives (50 passed). A child that crashes by a signal with *no* stop request (SIGSEGV, OOM SIGKILL) would then be swallowed with exit 0. The real code is correct; no test pins the condition.
     - **MS2b:** `if stop_requested.is_set():` (any status) survives. A child's own positive failure after a stop would then be swallowed.
     - Suggested fix: one stub-session case with a child killed by a signal and no stop (must propagate), and one with a positive child failure after a stop (must propagate).

5. **S3: resolved.**
   - MR5 (no safe point before the spawn) is killed: 2 failed, by `test_a_signal_just_before_the_server_spawn_starts_no_server`.
   - MR10 is killed: 1 failed.
   - nc/summary shows M0 at 45 passed and M1–M15 all failing as required.

6. **N1: bound real; recovery equivalent to a kill; two wording corrections.**
   - **The bound is real.** `close(timeout)` (`source_snapshots.py:330-357`) works like this:
     - one marker per executor;
     - `wait(markers, timeout)`;
     - `shutdown(wait=False, cancel_futures=True)`, with no join;
     - `RuntimeError` if a record is unfinished.
     - `run_live` passes `WATCHER_STOP_TIMEOUT_SECONDS` (5 s) only after a stop request.
     - The default `close()` is the old four statements, unchanged.
     - The author's M15 is killed (by `test_a_stopping_session_closes_its_records_within_the_bound` plus its negative control).
     - Note: `capture` has `CAPTURE_WORKERS = 4`, so its marker is not a FIFO barrier. That is harmless: capture reads are awaited synchronously when staging, and none is outstanding at close.
   - **Recovery is the same as after a kill.**
     - A cancelled `_persist` never runs. The observed and published refs stay at the older commit, and its staged `.idx` copy stays behind (its `finally` unlink never runs).
     - `MihrRepository.stale_temporaries` removes such a copy once its pid is dead, via `remove_stale_temporaries`.
     - A SIGKILL at the same moment leaves exactly the same state: queued in-memory records lost, staged copies left. So the claim holds.
     - Pre-existing caveat, not F1's: the only callers of `remove_stale_temporaries` are in `EnvironmentGit.retain` (`environment_git.py:882, 906`). Sessions without environment Git leave orphaned `.idx` copies, after a kill as much as after a cancelled close.
   - **Correction 1 (non-blocking): "the record already running finishes … bounded by its Git command (`GIT_TIMEOUT_SECONDS`)" is understated.** An in-flight `_persist` runs:
     - `commit_snapshot`: `hash-object` and `update-index` per file, then `write-tree`, `rev-parse` and `commit-tree`;
     - then `state` and `publish` (more Git commands);
     - then `_compact(SESSION_COMPACT_LOOSE)`: `repack` under the **blocking** exclusive repository `flock` (`owned_lock`, no timeout).

     Each Git command is ≤ 120 s, but the record as a whole is k × 120 s plus a lock wait. It is joined by `concurrent.futures`' atexit hook after the handlers are restored, which is the L8 window. Also, the `_compact(COMPACT_LOOSE)` that follows a successful 5 s drain in `close(timeout)` is outside the 5 s. Correct the docstring and the B-table row.
   - **Correction 2:** when the bound is hit, a signalled session exits **non-zero** (the `RuntimeError` raised in `run_live`'s `finally`). That is intended, but harnesses and the soak expect 0, so state it in qualification.md.
   - **Test gap, MN1:** wiring `snapshots.close()` without the timeout in `run_live` survives (50 passed). The stub session has no snapshots. The bound is unit-tested on `LiveSnapshots` only. Add an assertion that `run_live` passes the timeout once stopped.

7. **N6/L9: plausible; nothing acknowledged.**
   - Spot-checked the `result.json` and logs of `rm-compilation-sigint-group-rejected` and `rm-compilation-stuck-compiler-rejected`:
     - the trigger saw a live `smart_mo_compile` child;
     - the batch failed (`MO compilation failed: vi`, `not published (render failed)`);
     - `false_acknowledgement` is false and `acknowledged_with_page` is false;
     - the rendered count was unchanged after the stop (4620 → 4620) and advanced at restart (→ 4621, edit served);
     - clean state after the stop and after the restart; `catalogue_restored`; exit 0.
   - The header-date trick that makes the warm compiler decline is plausible: `incremental_compiler._compile_locked` returns None, and the native child runs through `run_child`.
   - **Correction:** the "stuck" rows are not stuck against SIGTERM on macOS. My probe shows that a SIGSTOPped Python child with the default SIGTERM disposition dies at once (rc -15 in 0.001 s), while SIGINT stays pending. So `stuck-compiler` (1.1 s) and round 2's `rm-rendering-stuck` exercise the stop-aware wait plus `terminate_all`'s SIGTERM. They do **not** exercise the 5 s → SIGKILL escalation, which only the unit test with `SIG_IGN` covers (`test_a_stop_request_stops_a_stuck_child_within_its_bound`). Word the record accordingly.

8. **Cell re-run decision: justified, with one addition to the record.**
   - **S2:** in round 2 only the two startup cells logged `stopped_step` (I checked every `result.json`). Those are exactly the cells re-run. For every other cell the new classification has no input.
   - **N1:** every reused cell's whole signal-to-exit latency is ≤ 1.81 s. The exception is `rm-rendering-stuck-worker` at 45.6 s, which is the B9 wait *before* cleanup. So their unbounded close finished well inside the new 5 s bound, and the bounded close would have behaved identically.
   - **S1, N3, N4:** these affect only nested or second signals. Those were re-run: the repeat rows.
   - **Addition:** the reused live rendering, compilation and publication cells ran on c1c7ef8c3. They predate RC-2 (9996d1818), which changed `render_acknowledgement.run_sphinx` (proof folder → `OwnedScratch`). The acknowledgement decision (`if status: return status` before any acknowledgement) is unchanged. The F1 render test with the real `launcher.run(stop=)` passes on the final tree (part of my 266). So the reuse holds, but qualification.md should state this RC-2 delta and its argument explicitly.

## Earlier findings

| Finding | Status |
|---|---|
| B1 | Resolved (test import). Verified. |
| B2 | Resolved (move into `shutdown_signals.py`; AST-verified). |
| S1 | Resolved (`is_first`). Probes and the author's test agree. |
| S2 | Resolved: classification via `stopped_children`. Residual (a)–(d) above; test gaps MS2a and MS2b. |
| S3 | Resolved: MR5 and MR10 killed. |
| N1 | Resolved: bounded close. Two wording corrections; test gap MN1. |
| N2 | Resolved (docstrings and records reworded). |
| N3 | Resolved (prefixes computed once). Note: a relative `co_filename` (a script started as `tools/launcher.py`) is not matched, so the message falls back to the innermost frame only. Cosmetic. |
| N4 | Resolved (docstring describes what `logging` actually does). |
| N5 | NC records now M0–M15. I did not re-inspect whether the `.diff.txt` files still truncate. |
| N6 | Resolved: live compile-child rows. "Stuck" wording correction above. |

## Recommended follow-ups (non-blocking)
1. Tests that kill MS2a, MS2b and MN1.
2. Correct the N1 in-flight bound wording, and record the non-zero exit when the 5 s bound is hit.
3. Record S2 residual (b), a Ctrl-C during startup Git, as a limitation.
4. In the qualification records, add the "stuck" wording and the RC-2 note on the reused cells.
