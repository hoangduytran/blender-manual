# F1: clean LiveHTML shutdown. Independent delta review, round 84

Reviewer: independent lane (read-only; own worktrees only). Date 2026-12-20. Earlier rounds: `review-f1.md`, `review-f1-r2.md`.

```
Scope:   patch.patch sha256 6e7cb13c…caf83 (verified); round84-delta.diff.txt sha256 80ba983d…c938 (verified).
         Applied on the origin tip dc05e2a07 (includes C5d) with `git apply -3`: watcher.py and source_snapshots.py
         applied cleanly, the other files directly. tests/translations/test_render_acknowledgement_native.py merges
         with C5d's change and passes.
Method:  Read the delta: shutdown_signals.session_step/raised_through, watcher.run_child/except Exception,
         source_snapshots docstring, the new stub-session tests, and the records (architecture-review §5.5, B20,
         L10, L11, §11; qualification round 84; pre-commit-review; nc/summary M0–M19; tools/mutations.zsh).
         Read the round-83 startup cell log, watcher-1.log.txt:45-55.
         Ran the collection and the focused set, a classification probe, and 6 mutants.
Worktree (removed afterwards): $S/cp8/review-f1/wt3 = dc05e2a07 + patch. A base worktree was used only for the count.
Evidence: $S/cp8/review-f1/{r3-focused.txt, r3-mutants.txt, probes/r3_classify.py, probes/r3_classify.out}
```

## Verdict: **ACCEPT**

R90-1 (MN1) is resolved, and S2(a) is correct for every path the current code can reach. What remains is non-blocking: one record-wording correction (F-1) and one cleanup suggestion (F-2).

## Counts and runs

| Check | Result |
|---|---|
| `pytest --collect-only -q`, dc05e2a07 | 1750 |
| `pytest --collect-only -q`, dc05e2a07 + patch | **1788** (= 1750 + 38). Verified. |
| Focused set: `tests/livehtml`, `tests/translations/test_render_acknowledgement_native.py`, `tests/architecture` | **271 passed, 7 subtests passed** (97 s). Includes the C5d-merged render test. |

Lock: at the start of the session the owner file read `build` (another agent, not `measure`). It was gone by the time the focused run started.

## 1. S2(a): `session_step` / `raised_through`

**Mechanism:**
- `run_child` records a frame only for a negative status after a stop request (`watcher.py`, `run_child`). The frame is the one `session_step` returns: the frame whose caller is `run_live`'s own code object.
- On a worker thread, no `run_live` frame is on the stack, so nothing is recorded.
- `except Exception` asks `raised_through(exc, stopped_steps)`, i.e. whether one of those frame objects is in the exception's traceback chain. It then clears the list and either logs or re-raises.

**Frame identity is sound.** CPython keeps one `PyFrameObject` per live `_PyInterpreterFrame` once it has been materialised. The `f_back` walk materialises it, and `tb_frame` is that same object. The list holds a strong reference, so the frame object cannot be freed and its id reused while the comparison can still happen.

**Startup cells keep their classification.** In `q/cells/rm-startup-sigint-group/watcher-1.log.txt:48-55` the traceback is `run_live:1559` → `build:1219` → `RuntimeError: Sphinx en exited -2`. `run_child` ran below `LanguageRenders.build` (`build` → `render` → `run_sphinx` → `run_child`), so `session_step` returns the `build` frame, and the exception passes through it: still the stop's outcome. The `sigterm-pid` row has the same shape. The stub test `test_a_startup_step_failing_because_the_stop_stopped_its_child_is_the_stop_outcome` pins it. Not re-running those cells is justified.

**Probe (`probes/r3_classify.py`, a stand-in session function with the real `session_step`/`raised_through`):**

| Case | What it models | Result | Direction |
|---|---|---|---|
| OK | Step raises because of its stopped child | stop outcome | correct |
| P3 | Child in a pool thread; failure re-raised on the main thread via `future.result()` | not the stop (0 recorded) | conservative: covered by L11 (parallel pool) |
| P4 | `run_live`-level `raise New from exc` wrapping a stop outcome | not the stop | conservative: `run_live`'s own statements, as §5.5 says |
| P2 | Step tolerates its stopped child, then raises an *unrelated* error in the **same call** | **counted as the stop** | false positive: see F-1 |

**Other behaviour:**
- A plain `raise` re-raise, inside the step or in `run_live`, keeps the original traceback, so it is classified the same way.
- `raise X from stop_exc` *inside* the step passes through the step, so it counts as the stop.
- Chained causes are never inspected, only the raised exception's own traceback. This is correct and conservative.

**F-1 · note (records) · same-step false positive remains.**
- **Scenario:** a step calls `run_child`, the child is ended by the stop, the step tolerates the negative status, and then raises an unrelated error before returning. That error is logged as the stop's outcome and the session exits 0.
- **Not reachable today.** I checked every `run_child` caller in `watcher.py`:
  - The MO compile (`:1085-1087`) raises at once.
  - The renders (`:1206-1221`, via `run_sphinx`) raise `Sphinx … exited` at once.
  - The search index (`:1338-1343`) either raises at once or returns `False` when superseded, ending the step.
- **Wording:** architecture-review §5.5 (lines 99-101) says round 83 took "a different failure later in the same step … for the stop's outcome", which reads as if round 84 removed that. It narrowed it to the *same call*; a later step, `run_live`'s own statements and other threads are now excluded. Reword §5.5 to say a same-call failure after a tolerated stopped child would still be attributed to the stop, and that no current step reaches this case. No code change is required.

**F-2 · note · frames are dropped only on the `except Exception` path.**
- The claim that "the recorded frames are dropped right after the decision" holds for that path only. On the `except KeyboardInterrupt` path and the normal path, `stopped_steps` keeps its frames until `run_live` returns. Example: a batch child stopped inside `Coordinator.process`, followed by the safe point's `KeyboardInterrupt`.
- They then form a reference cycle: `run_live`'s frame → closure cell → list → step frame → `f_back` → `run_live`'s frame. Cyclic GC collects it.
- Effect is nil in practice, because the session is ending, and it holds no file descriptors: the `with` blocks close those regardless.
- Optional: put `stopped_steps.clear()` in the outer `finally` so the records' claim is literally true.

**Threads:** `stopped_steps.append` from a pool thread cannot happen any more (`session_step` returns None), which removes round 83's maintenance-child contamination. `list.append` on the main thread is the only writer.

## 2. MS2a, MS2b, MN1 (R90-1) and controls M16–M19

All surviving mutants from my round-83 review are now killed. I re-ran them on dc05e2a07 + patch, against `tests/livehtml/test_shutdown_signals.py`:

| Mutant | Result | Killed by |
|---|---|---|
| MS2a `if status < 0:` | 1 failed | `test_a_child_crashing_by_a_signal_without_a_stop_request_fails_the_session` |
| MS2b `if stop_requested.is_set():` | 1 failed | `test_a_child_failing_by_itself_after_the_stop_request_fails_the_session` |
| **MN1 (R90-1)** `snapshots.close()` in `run_live` | 1 failed | `test_a_stopped_session_bounds_the_close_of_its_mihr_records`; control `…_ending_without_a_stop_closes_its_records_unbounded` |
| MR3a: record `run_child`'s own frame (my own) | 1 failed | |
| MR3b: `raised_through` looks only at the first traceback entry (my own) | 1 failed | |
| MR3c: `session_step` returns `run_live`'s frame, so everything counts as the stop (my own) | 1 failed | |

The author's `nc/summary.txt` shows M0 at 50 passed and M1–M19 each failing. M16–M19 match `tools/mutations.zsh:66-73` (M16 `bool(stopped_steps)`, M17, M18, M19 = MN1).

**R90-1 is resolved.** `run_live`'s wiring of the bounded close is now pinned by a stub-session test and its negative control.

## 3. Records

| Item | Status |
|---|---|
| N1 in-flight wording | Corrected: `source_snapshots.close` docstring and architecture-review B20 now say about five Git commands, then the publication, then a repack under the blocking `flock`; k × 120 s plus a lock wait; the atexit join in the L8 window; the post-drain compaction outside the 5 s. |
| Non-zero exit at the bound | Stated in the docstring (`:raises:`), the `run_live` comment and B20 ("harnesses expecting 0 must allow it"). |
| L10 ("stuck" rows on macOS) | Present, accurate. Cites my SIGSTOP/SIGTERM probe and the unit test covering SIGKILL escalation. |
| L11 (stopped children outside `run_child`, conservative) | Present: (b)–(d) and the parallel pool (= my P3). |
| RC-2 note on reused cells | Present in qualification.md ("Reused cells and RC-2"). |
| Module docstring | Corrected: "Moved out of … then changed by S1 and N3; round 84 adds `session_step` and `raised_through`". |
| Base naming | Records qualify round 84 on `675557e4e`. This review ran on dc05e2a07, as requested, and the Conductor's exact-commit run is still pending (pre-commit-review §8). Make sure that run names dc05e2a07. |

## Earlier findings

| Finding | Status |
|---|---|
| R83 S2 residual (a) | Resolved by S2(a), apart from the same-call case (F-1, records only). |
| R83 S2 residuals (b)–(d) | Recorded as L11. |
| R83 MS2a / MS2b / MN1 (R90-1) | Resolved, mutants killed. |
| R83 N1 wording; non-zero exit at the bound | Resolved. |
| R83 "stuck" wording | Resolved as L10. |
| R83 RC-2 note | Resolved. |
| R83 module docstring | Resolved. |
| B1, B2, S1, S3, N2–N6 | Remain resolved. Focused set green on dc05e2a07. |
