# F1: clean LiveHTML shutdown. Independent review

Reviewer: independent lane (read-only; own worktrees only). Date 2026-12-20.

```
Scope:   tests/project_files/f1/patch.patch (sha256 35921e7a…94de, verified) applied on 11de7ad55 (C5e-2).
         Files: tools/livehtml/watcher.py, tools/launcher.py, tests/livehtml/test_shutdown_signals.py (new),
         tests/livehtml/test_live_session_ownership.py (docstrings), tests/translations/test_render_acknowledgement_native.py.
Method:  Read .cursor/rules/*.mdc plus the skills independent-review, robustness-guidelines, pre-commit-review,
         code-retirement and architecture-technique-guidelines §11/§13. Read the whole diff, plus run_live,
         Coordinator.process, render_acknowledgement.run_sphinx, launcher.terminate_all/spawn,
         serve_docs._serve_until_stopped/_request_stop/service_actions, source_snapshots.close and
         maintenance.close. Read the f1 records (architecture-review, pre-commit-review, qualification,
         nc/, q/cells, tools/mutations.zsh).
Worktrees (removed afterwards):
         $S/cp8/review-f1/wt   = 11de7ad55 + patch
         $S/cp8/review-f1/base = 11de7ad55
Evidence: $S/cp8/review-f1/{focused.txt, focused-with-import-fix.txt, nc-rerun.txt, mutants.txt, probes/race_append_len.py}
```

## Verdict: **ACCEPT WITH FIXES**

The design meets the owner's 10:53 terms:
- The handler only requests the stop, and the previous handlers are restored as the session's last step.
- The session leaves through the existing clean-exit path, at safe points the watcher chooses.
- Children are stop-aware through the existing escalation.
- No acknowledgement is written on an interrupt path.
- RC-1 reuses the server's own owner check.

Two blocking items must be fixed before the commit on 11de7ad55:
- **B1**: the patch's own tests fail on this base.
- **B2**: the patch adds a new concept to `watcher.py`, against the standards.

One should-fix (**S1**) is a real re-entrancy defect in the handler. It has a two-line fix and should go into the same commit.

## Counts and test runs (run by me)

| Check | Result |
|---|---|
| `pytest --collect-only -q`, base 11de7ad55 | **1698** |
| `pytest --collect-only -q`, 11de7ad55 + patch | **1723** (= 1698 + 25). The new file has 24; the render test file goes from 12 to 13. Claim verified. |
| Focused: `tests/livehtml`, `tests/translations/test_render_acknowledgement_native.py`, `tests/architecture`, on 11de7ad55 + patch | **2 failed, 256 passed**. See B1. |
| Same set, after the one-line import fix of B1 (reviewer's worktree only) | **258 passed, 7 subtests passed** (90 s) |

## Findings

### B1 · blocking · `tests/livehtml/test_shutdown_signals.py:468, :506` (`_STORM`)
**Problem:** The storm harness calls `livehtml.serving.serving_call`. C5e-2 (11de7ad55) moved `serving_call` to `common.serving_control`, and `livehtml.serving` no longer has it.

**Effect:** Both tests fail on the review base:
- `test_a_signal_storm_leaves_no_half_built_socketio`
- `test_negative_control_the_default_handler_leaves_half_built_socketio`

Each fails with `AttributeError: module 'livehtml.serving' has no attribute 'serving_call'`. The child then dies on the pending SIGALRM (rc -14).

**Cause:** The brief assumed that "C5e-2 only changes watcher.py's imports". That holds for `tools/`, but not for this test. The author qualified only on c1c7ef8c3 (`nc/focused-on-c1c7ef8c3.txt`, 257 passed).

**Fix (verified):**
- Replace the import with `from livehtml import watcher` and `from common.serving_control import serving_call`.
- Call `serving_call(endpoint, 'ready')`.
- After that, the whole focused set passes (258).

The qualification records must then name 11de7ad55 + the fixed patch as the qualified tree.

### B2 · blocking (standards) · `tools/livehtml/watcher.py:124-138, 785-861`
**Problem:** F1 adds a new, separable concept to `watcher.py`: translating OS signals into a stop request, plus the repeated-signal diagnostics. The added names are:
- `SHUTDOWN_SIGNALS`
- `PreviousHandler`
- `STOP_SIGNALLED_MESSAGE`
- `REPEATED_STOP_MESSAGE`
- `STOPPED_STEP_MESSAGE`
- `shutdown_requests`
- `signal_tally`
- `waiting_step`
- `_log_repeated_stop`

`watcher.py` grows from 1690 to 1818 lines.

**Rules broken:**
- `architecture-technique-guidelines.md` §11: "`watcher.py` … do not add new concepts to them — add a module and wire it in".
- The same file, §13, warning sign "New logic added to `watcher.py` instead of a focused module".
- `development-discipline.mdc`, "Oversized modules: add a module instead of growing `watcher.py`".

Neither the architecture review nor the pre-commit review addresses this rule. Placing the code "next to `request_stop`" (§3) is not a justification under it.

**Fix:** Move these items unchanged to a focused module, for example `tools/livehtml/shutdown_signals.py`. It would import only the standard library and `logging`. `run_live` keeps only the `with shutdown_requests()`, the safe points and `interrupted_batch`. The tests import from the new module.
- No new abstraction.
- No layer edge (livehtml → livehtml).
- No cycle.

If the Conductor disagrees, this needs an owner ruling, not a silent exception.

### S1 · should-fix (fix in the same commit) · `watcher.py:816-821` `shutdown_requests.request_stop_on_signal`
**Problem:** A re-entrancy race loses the stop request for the rest of the session. The handler does:
```
received.append(signum)
if len(received) == 1: requested.set()
elif len(received) == 2: _log_repeated_stop(...)
```
CPython runs Python signal handlers at eval-breaker checks. The generic `CALL` that runs `received.append` ends with one: the first invocation is unspecialized, as `dis(adaptive=True)` shows. So a second signal can be handled *between* the append and the `len()` test.

**Failure scenario:**
1. The first handler has appended (len 1).
2. The nested handler appends (len 2) and logs "stop already requested".
3. The outer handler resumes and sees len 2.
4. `requested.set()` is **never called**.

The consequences:
- The session keeps running.
- Every later SIGINT/SIGTERM appends (len ≥ 3) and does nothing.
- Only SIGKILL ends the session.
- The WARNING "stop already requested" is logged twice, and it is false both times.

**Evidence:** The probe `$S/cp8/review-f1/probes/race_append_len.py` injects the nested delivery at that exact line with a trace hook. It prints `{"injected": true, "received": 2, "set": false}` and two REPEATED_STOP warnings.

The window is sub-microsecond: two signals must arrive within one handler's first few bytecodes. It is reachable, for example when a terminal Ctrl-C to the group coincides with a supervisor's SIGTERM. It contradicts the docstring's re-entrancy claim.

**Fix:** Decide before the append, so that no ordering skips `set()` and no nested call enters `set()`:
```
first = not received
received.append(signum)
if first: requested.set()
elif len(received) == 2: _log_repeated_stop(received, frame)
```
- If the nested call lands before the append, both handlers call `set()` sequentially, never nested, which is harmless.
- If it lands inside the outer `set()`, it sees `first=False` and takes no lock.

Add a regression test built from the probe: a trace-injected nested call. Its negative control is the current code.

### S2 · should-fix · `watcher.py:1790-1795` (`except Exception` once the stop is set)
**Problem:** Once `stop_requested` is set, *any* `Exception` from the session body is logged as `STOPPED_STEP_MESSAGE` at WARNING, and `run_live` returns 0 (`:1818`). This includes exceptions with no connection to a stopped child:
- an integrity failure such as `RuntimeError('Cannot settle the startup generation …')`, raised for its own reason;
- a SocketIO `OSError` from a `serving_call` during startup.

**Failure scenario:** A SIGTERM arrives during the startup settle loop while settling genuinely fails. The log says the step was "ended by the stop request". The exit status is 0, so supervisors and `soak.py` cannot tell this apart from a clean stop.

The traceback is kept (`exc_info`, which includes chained causes), so no information is lost. But the classification and the exit status are wrong, which strains the owner's "do not suppress SocketIO errors".

**Suggested fix:** Keep the logging, but log at ERROR, or return a non-zero status when this branch ran. At minimum, word the message so it says "while a stop was requested" and does not claim the stop caused the failure.

### S3 · should-fix (test gaps) · `tests/livehtml/test_shutdown_signals.py`
I ran my own mutants on 11de7ad55 + patch (evidence in `mutants.txt`):
- **MR5:** I removed `stop_at_safe_point()` before the server spawn (`watcher.py:1735`). It **survives** (30 passed). No test signals between the end of startup and the server spawn.
- **MR10:** I changed the handler to `if not requested.is_set(): requested.set()`. This reintroduces the deadlock of a nested signal inside the first `Event.set()`: the Lock is held but the flag is not yet set. It **survives**:
  - NC9 only covers an unconditional `set()`;
  - `_REENTRY` holds `_cond` only after the Event is already set.
- **MR3:** I removed the `if not stop_requested.is_set(): raise` guard. It is killed (1 failed).

S1's regression test would also kill MR10. A signal-before-spawn case would kill MR5.

### N1 · note · blocking-wait inventory (architecture-review §6) is incomplete
`LiveSnapshots.close` (`source_snapshots.py:330-335`, called from `watcher.py:1806` during cleanup) runs three steps:
1. `ThreadPoolExecutor.shutdown(wait=True)` on the capture pool, then on each language queue. Each is an unbounded `Thread.join()`.
2. Draining every queued MIHR record.
3. A `_compact` Git run.

None of these is in B1–B19. The record's sentence "No unbounded `join()` remains in the shutdown path" is therefore inaccurate. The qualification itself shows the second SIGINT landing in "`Thread.join` in `LiveSnapshots.close`" (`rm-rendering-sigint-repeat`).

Each Git command is bounded (≤ 120 s), so every *operation* is bounded. The *total* cleanup after a signal is not: it is (queued records × Git) + compaction, plus B16's bootstrap Git commands. Add this row to the table, with a bound stated as per command × queue depth, so the owner's term "every blocking operation identified" is literally met.

### N2 · note · docstrings and records contradict the code
- The `shutdown_requests` docstring, first paragraph, says the handler "neither logs nor takes a lock". The third paragraph and the code log on the second signal.
- Architecture-review §5.1 says "The handler never logs", but §5.6 (R81-3) adds the logging.

Reword both.

### N3 · note · `watcher.py:841-852` `waiting_step`
This runs inside the signal handler on the second signal. It calls `Path(...).resolve()` (realpath/lstat syscalls) for every frame up the stack, and resolves `__file__` again each time. On the external volume this is slow I/O inside a handler. Compute the project root once, at import, and compare `co_filename` prefixes.

### N4 · note · `_log_repeated_stop` fallback
`StreamHandler.emit` catches the `RuntimeError: reentrant call` itself and routes it to `handleError`:
- With `logging.raiseExceptions = False`, the warning is dropped silently and the `os.write` fallback never runs.
- With True, `handleError`'s own stderr write re-raises, and only then does the fallback run, possibly after a partial "--- Logging error ---".

This is cosmetic, because nothing is raised into the interrupted code, which is the property that matters. Document it, or write the line with `os.write` directly.

### N5 · note · qualification records
- `nc/*.diff.txt` are truncated to 60 lines (`mutations.zsh`: `git diff | head -60`), so none of them shows the actual mutation. The mutations are defined only in `tools/mutations.zsh`. Record the mutation hunk itself.
- `nc/run.txt` is a stale earlier round: 24 tests, no M10. It disagrees with `nc/summary.txt` (25 tests, M0–M10). Label it as superseded.
- The qualified tree was c1c7ef8c3. B1 shows that rebasing onto 11de7ad55 was not neutral, so the exact-commit focused run must be on the final tree.
- Spot-checked cells (`result.json` for rm-rendering-sigint-group, rm-rendering-sigterm-pid, rm-idle-sigint-repeat and rm-compilation-stuck-compiler-nofast): consistent with the tables, with no contradictions found.

### N6 · note · compile-child qualification (owner term) is unit-only
The owner asked to qualify a group-wide Ctrl-C while a child compiler is active. In the live matrix no `smart_mo_compile` child ever exists: `rm-compilation-stuck-compiler-nofast` reports "stuck child: none seen". The compiler child path is covered only by T3, `test_a_stop_request_stops_a_stuck_child_within_its_bound[group-child]`, which uses the same `launcher.run(stop=)` path.

This is recorded honestly as L9. The Conductor should make sure the owner sees that this item is unit-qualified, not live-qualified.

## Checks that passed (verified by reading or running)

- **Handler semantics:**
  - The handler appends and sets, and never raises.
  - Every reader uses `is_set()` only. `_wait_for_child` polls every 0.1 s; workers never call `wait()` on the Event.
  - NC9 (unconditional `set`) is killed. I re-ran it: 1 failed.
- **Restore point:**
  - `shutdown_requests` is the outermost context of `run_live`'s `with`, so it covers the lock, the `OwnedScratch` and the whole `finally` cleanup.
  - Restore happens on every path, including the session-lock refusal.
  - `None` is restored as `SIG_DFL`.
  - A signal during cleanup only records and logs.
  - L8 (a signal after the restore meets the restored handler) is correctly described.
  - Same install/restore pattern as `serve_docs._serve_until_stopped`. No second stop or recovery mechanism: `request_stop`/`STOP_REQUEST` and the `except KeyboardInterrupt` → `finally` exit are reused.
- **No false acknowledgement:**
  - `run_sphinx` returns any non-zero status before `before_ack`/acknowledge (`render_acknowledgement.py:111-115`).
  - `PARTIAL_RENDER_STATUS` 75 comes only from `reconcile_generation`, never from a signal.
  - In the stop path of `_run_render_process`, `returncode` is None, so the group is killed and the status is negative. If the child had already exited 0, the status is 0. That is a completed render, correctly acknowledged.
  - The non-render path: `terminate_all` → negative status.
  - `Coordinator.process` returns False on `b.stop` before any work.
  - `interrupted_batch` makes a batch with a signal in it an unclean exit, so no shutdown baseline is written.
  - M4 and M8 re-run: killed (2 and 4 failures).
- **Owned processes and pid reuse:**
  - `terminate_all` uses `Popen.poll/terminate/kill`, which are safe against a reaped pid.
  - In the stop path, the render group is signalled while its leader is still unreaped, so the pgid cannot be reused.
  - The tests signal only their own children, and the RC-1 test checks `ps` before its cleanup SIGTERM.
- **RC-1:** `--serving-owner <watcher pid>` is passed in both modes (`watcher.py:1727`). The server is a direct child of the watcher (`launcher.spawn` in the same process), so `service_actions`' `getppid()` check is valid. The session lock stays with the synchronized server only. M5 is killed per the author's run. The unit test with its negative control passed in my run.
- **Exception fidelity:**
  - No bare `except` is added.
  - `exc_info=exc` keeps `__cause__` and `__context__`.
  - `except RuntimeError` in `_log_repeated_stop` is narrow.
  - CPython is not modified.
- **Bounds:**
  - B4/B5 (45 s socket timeout), B9 (`RENDERER_TIMEOUT_SECONDS` 45.0) and B11 (`GIT_TIMEOUT_SECONDS` 120) are confirmed in the source.
  - The `terminate_all` 5 s → SIGKILL path never ends in an unbounded `Popen.__exit__` wait.
  - The only remaining gap is the one in N1.
- **Architecture tests:** 50 passed in the focused run. There is no new internal import or private cross-module use: `_wait_for_child` and `_CHILD_STOP_POLL_SECONDS` are launcher-internal.

## Earlier findings

| Finding | Status |
|---|---|
| R81-3 (warning on the repeated signal) | Present (`REPEATED_STOP_MESSAGE`; M10 killed per summary). Its once-only property is broken by S1's race. |
| R81-4 (handler type) | `PreviousHandler`: resolved. |
| R82-1 (stuck children) | Resolved by T3 and the stuck cells. Compiler live gap: N6. |
| R82-2 (tally / L8) | Resolved: the tally is logged at the restore point. |

## Required before commit
1. B1: fix the import in the test, then re-run the exact-commit focused set on 11de7ad55.
2. B2: extract the signal concept into its own module.
3. S1: fix the race, with a regression test.

Recommended in the same round: S2 and S3, plus N1 and N2 in the records.
