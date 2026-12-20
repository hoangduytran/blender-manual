# F1 — clean LiveHTML shutdown: pre-commit review

Base `675557e4e` (round 84, after the fix-verification review `review-f1-r2.md`, ACCEPT; earlier bases `c9408b06f`, `c1c7ef8c3`, `5259d3ba1`). The patch applied to `675557e4e` unchanged before the round-84 edits: upstream since `5259d3ba1` touches none of F1's files. Worktree `$S/cp8/f1/wt` (detached, uncommitted; the Conductor commits).
`$S` = `/private/tmp/claude-501/s/796286061145/scratchpad`. Mirror: `R/tests/project_files/f1/`.
Each section names the checklist items (`f1-audit-checklist-1055.md`) it answers.

## §1 The complete diff (F1-a, F1-n)
`patch.patch` (sha256 in `patch.sha256`), `files.txt`:
| File | Change |
|---|---|
| `tools/livehtml/shutdown_signals.py` | new (review B2): `shutdown_requests` and its constants/diagnostics, moved unchanged from `watcher.py` (`move-proof.txt`), then S1/N2/N3/N4 (`after-move-fixes.diff.txt`) |
| `tools/livehtml/watcher.py` | imports `shutdown_requests`, `STOPPED_STEP_MESSAGE`; `run_live`: handlers for the whole session, safe points, `interrupted_batch` (replaces `in_batch`), `run_child` with `stop=` recording stopped children (S2), stopped-step logging only for them, bounded MIHR close after a signal (N1), `--serving-owner` for every server (RC-1) |
| `tools/livehtml/source_snapshots.py` | `LiveSnapshots.close(timeout=None)` (review N1) |
| `tests/livehtml/test_source_snapshots.py` | 2 tests: bounded close, and its negative control (unbounded close waits) |
| `tools/launcher.py` | `run(..., stop=)`, `_run_render_process(..., stop=)`, `_wait_for_child`, `_CHILD_STOP_POLL_SECONDS` |
| `tests/livehtml/test_shutdown_signals.py` | new: 35 tests (fresh interpreters), with negative controls (round 83: +2 nested-signal S1/MR10, +2 spawn safe point MR5, +2 S2; round 84: S2(a), MS2a, MS2b, MN1 and its control) |
| `tests/translations/test_render_acknowledgement_native.py` | `render(runner=)` + 1 real-Sphinx test: a stopped render is never acknowledged; the retry is |
| `tests/livehtml/test_live_session_ownership.py` | docstrings only (the unsynchronized server's owner check, RC-1) |
Nothing else. F1 and RC-1 only (RC-1 was added to F1 by the Conductor at 10:54, after the architecture record
confirmed it fits: one argv line, the server's existing owner check). Independent review: still to be done
(required: concurrency and recovery change); not performed by the implementer.

## §2 Inventory of additions, each justified (F1-b, F1-h)
| Item | Why necessary | Why no existing one serves |
|---|---|---|
| `shutdown_signals.shutdown_requests()` (context manager; moved from `watcher.py`, review B2) | install SIGINT/SIGTERM handlers for the whole session and restore the previous ones on every path; testable alone (F1-d) | serve_docs' pair (`serve_docs.py:1505-1532`) raises `KeyboardInterrupt` from its handler (`_request_stop`, `:1399`), the very thing F1 removes; it is the pattern followed, not a reusable function |
| `SHUTDOWN_SIGNALS`, `STOP_SIGNALLED_MESSAGE`, `STOPPED_STEP_MESSAGE`, `REPEATED_STOP_MESSAGE` (`shutdown_signals.py`) | named constants (no magic values) | — |
| `PreviousHandler` type alias (`shutdown_signals.py`) | R81-4: the exact type of a saved handler | typeshed's `signal._HANDLER` is private |
| `signal_tally`, `waiting_step`, `_log_repeated_stop` (`shutdown_signals.py`; N3: project prefixes computed at import) | R81-3: one WARNING on the second signal naming the waited step; `signal_tally` also replaces the inline tally of the final INFO line (one formatter, two uses) | no frame-description helper exists in tools/ |
| `stop_at_safe_point()` (local closure in `run_live`) | converts the request into the existing `except KeyboardInterrupt` exit at the session's own safe points | same idea as `ThreadedHTTPServer.service_actions` (`serve_docs.py:1295-1299`) for the server; no shared helper exists |
| `interrupted_batch` (`run_live`) | a stop during a batch is not a clean exit (no shutdown baseline) | replaces `in_batch`, which can no longer be set when a `KeyboardInterrupt` arrives |
| `run_child` + `stopped_steps` (`session_step`, `raised_through` in `shutdown_signals.py`), and `except Exception` only for a failure leaving through such a step (`run_live`, review S2, S2(a)) | a startup step whose child the stop stopped would otherwise end the process with a traceback; it is logged with `exc_info` and stays pending | without a stop request it re-raises unchanged |
| `LiveSnapshots.close(timeout=)` (review N1) | bounds the MIHR records at a signalled session end (B20) | reuses the `EventStream.__exit__` pattern (bounded wait, then `RuntimeError`) and `drain`'s marker; `WATCHER_STOP_TIMEOUT_SECONDS` |
| `launcher.run`/`_run_render_process` `stop=`; `_wait_for_child`; `_CHILD_STOP_POLL_SECONDS` (`launcher.py:80, 218-309`) | bounds every child wait of the session (compile, render, search index) after a stop; before F1 Ctrl-C interrupted these waits | reuses the existing group escalation (`launcher.py:260-277`) and `terminate_all` (`:313-`); no second runner |
| `--serving-owner` for the unsynchronized server (`run_live`) | RC-1 | the server's existing owner check (`serve_docs.py:1295-1299`, `:800-802`) |
New modules: one, `livehtml/shutdown_signals.py` (review B2: F1's own concept moved out of the oversized watcher;
stdlib imports only). New classes: none. New switches: none. New internal imports: `watcher` → `shutdown_signals`
(livehtml → livehtml); `concurrent.futures.wait` in `source_snapshots`; `threading` in launcher. Persisted fields: none.
Recovery mechanisms: none new. Cycle count: unchanged (architecture report, §4).
Duplicate-mechanism grep (F1-b): `grep -rn "signal.signal(" tools/` → serve_docs (its own), prewarmed_sphinx
(its worker's `SIG_IGN` before its group kill), shutdown_signals (`shutdown_requests`). No second stop/recovery registry.

## §3 Nothing superseded left behind; code-retirement audit (§3a)
```
Introduced:   watcher.shutdown_requests, SHUTDOWN_SIGNALS, STOP_SIGNALLED_MESSAGE, STOPPED_STEP_MESSAGE;
              run_live stop_at_safe_point, interrupted_batch; launcher.run/_run_render_process stop=,
              launcher._wait_for_child, _CHILD_STOP_POLL_SECONDS; --serving-owner for every server.
Superseded:   the asynchronous KeyboardInterrupt (default SIGINT handler) and the default SIGTERM action
              inside a LiveHTML session.
Removed:      run_live in_batch.
Remains, and why: run_live except KeyboardInterrupt (the one exit, reached from safe points only);
              _run_render_process interrupted-wait escalation and cmd_liveall except KeyboardInterrupt
              (one-shot paths, stop=None, out of scope per proposal §4); serve_docs' handlers (its own
              safe point); EventStream raise_interrupt=False (watchfiles thread must not raise).
Temporary or experimental code remaining: none.
Permanent behavioural coverage preserved: yes; no test removed or loosened.
Unnecessary complexity or duplication: none.
```
Unused code: pyflakes clean on the changed files. No debug statements, no commented-out code, no hard-coded
paths (the tests use `tmp_path`, ephemeral ports, `/tmp/f1-storm-<pid>-<mode>.sock` removed in `finally`).

## §4 Validation (F1-d, F1-l, F1-m, F1-n)
- Static: `py_compile`, `pyflakes` clean (tools/launcher.py, tools/livehtml/watcher.py, the test file).
  `pylint -E`: one E0606 at `watcher.py:604` (`prior_resource_versions`), pre-existing (base `:596`), not F1's.
- Architecture: `tests/architecture` 50 passed; report `PROBLEM` lines: 0.
- Focused: tests/livehtml + test_serving_generation + managed-command/startup/geometry tests: 253 passed
  before the new tests; `test_shutdown_signals.py` 24 passed and the render test passed (see `nc/M0-unmutated.txt`).
- Full suite (run-suite.sh, uncommitted worktree): see `suite-wt.txt` (result in §8).
- Negative controls by mutation (`tools/mutations.zsh`, disposable worktree `$S/cp8/f1/mut`; outputs `nc/`):
  see §5.

## §5 Negative controls (F1-l)
| Mutation | What it removes | Result (must fail) |
|---|---|---|
| M0 unmutated | — | see `nc/summary.txt` (all pass) |
| M1 old behaviour | watcher.py and launcher.py of the base | fails (`nc/M1-old-behaviour.txt`) |
| M2 handlers not restored | the restore loop | fails |
| M3 Event not set | `requested.set()` | fails |
| M4 acknowledgement on interrupt | a stopped child reported as status 0 | fails, incl. the real-Sphinx render test |
| M5 server without owner | RC-1 argv | fails |
| M6 children not stop-aware | `stop=` on `run_child` | fails (stuck child) |
| M7 no main-loop safe point | idle exit | fails |
| M8 batch signal counted clean | `interrupted_batch` | fails |
| M9 every signal takes the Event lock | the first-signal-only `set()` | fails (deadlock test, 10 s bound) |
| M10 repeated signal silent (R81-3) | the second-signal WARNING | fails (`test_a_repeated_signal_logs_one_warning…`) |
| M11 first decided after the append (S1) | `is_first` before the append | fails (`test_a_nested_second_signal…[after-append]`) |
| M12 `if not requested.is_set(): requested.set()` (review MR10) | first-call-only lock | fails (`[inside-set]`: deadlock, 10 s bound) |
| M13 no safe point before the spawn (review MR5) | that safe point | fails (`test_a_signal_just_before_the_server_spawn…`) |
| M14 any failure after a stop is the stop's outcome (S2) | the attribution | fails (`test_an_unrelated_failure…`) |
| M15 close ignores its bound (N1) | `close(timeout)` | fails (`test_a_stopping_session_closes_its_records_within_the_bound`) |
| M16 a stopped child counts for any step (S2(a), round 83's design) | `raised_through` | fails (`test_a_failure_after_the_stopped_step_completed…`) |
| M17 any negative status is the stop's (review MS2a) | the stop check | fails (`test_a_child_crashing_by_a_signal_without_a_stop_request…`) |
| M18 any status after a stop is the stop's (review MS2b) | the negative-status check | fails (`test_a_child_failing_by_itself_after_the_stop_request…`) |
| M19 `run_live` closes the records unbounded (review MN1) | `close(timeout=…)` in `run_live` | fails (`test_a_stopped_session_bounds_the_close_of_its_mihr_records`) |
Round 84 (`nc/summary.txt`, mutated base `675557e4e`): M0 50 passed; M1–M19 each fail. `nc/<id>.diff.txt` now holds
each mutation in full (`diff -ruN` of `tools/` against the worktree; review N5); the old truncated diffs and the
stale `nc/run.txt` are gone from the current set (kept in `trash/`).
In-test negative controls: default handlers raise/end the process; the default SIGINT handler cuts the batch;
the default SIGTERM skips every cleanup; the default handler leaves half-built SocketIO (repro method); a server
without `--serving-owner` outlives its watcher's SIGKILL.

## §6 Child processes (F1-i, F1-j)
Scope unchanged: see `architecture-review.md` §8 (limitations L1–L6). Qualification: `qualification.md`.

## §7 Commit gates (F1-n, F1-o, F1-p)
- Seven-field summary: `commit-message.txt` (last line is the trailer).
- Exact-commit run through run-suite.sh with 0 uncommitted paths: the Conductor's, after the commit.
- Diff equals mirror: `patch.patch` and `patch.sha256` are refreshed by `tools/mirror.zsh` from `git diff`.
- F1-o: the qualification cells (logs, JSON) stay in the mirror; if committed, as a separate documentation commit.
- F1-p (§Q): proposed text for the Conductor, see `qualification.md` "§Q record".

## §8 Results (round 84, base `675557e4e`)
- Round 84 (review r2, ACCEPT; follow-ups): S2(a) attribution (`session_step`, `raised_through`); tests killing
  MS2a, MS2b, MN1 and S2(a)'s old design (M16–M19); records: N1 in-flight wording and non-zero exit at the bound
  (B20, `close` docstring), L10 "stuck" rows on macOS, L11 (S2(b)–(d)), RC-2 note on reused cells, module
  docstring ("moved, then S1/N3").
- Collect (`q/collect-wt-675557e4e-F1.txt`): `675557e4e` 1712 + F1 38 = **1750** measured. F1 per file:
  `test_shutdown_signals.py` 0 → 35, `test_source_snapshots.py` 12 → 14, `test_render_acknowledgement_native.py`
  12 → 13, `test_live_session_ownership.py` 6 → 6. Earlier: `c9408b06f` 1640 + 25; `c1c7ef8c3` 1694 + 25;
  `5259d3ba1` 1701 + 33 = 1734.
- Focused on `675557e4e` + patch (`tests/livehtml`, the render test, `tests/architecture`): 271 passed, 7 subtests
  (`nc/focused-on-675557e4e.txt`).
- Negative controls M0–M19 on `675557e4e` (`nc/summary.txt`): M0 50 passed; every mutation fails (M16–M19 each by
  exactly its new test).
- Full suite: last run on round 83 (`5259d3ba1` + patch: 1732 passed + 2 skipped, exit 0, `suite-wt.txt`); not
  re-run for round 84 (the Conductor's exact-commit run follows).
- Qualification (`qualification.md`): round-2 matrix on `c1c7ef8c3` + patch; round 83 re-runs and N6 rows on
  `5259d3ba1` + patch; round 84 re-runs none (reason recorded there). Latency: lat2/lat3 reuse (accepted).

## §9 Files touched and lane impact
`tools/livehtml/shutdown_signals.py` (new), `tools/livehtml/watcher.py`, `tools/livehtml/source_snapshots.py`,
`tools/launcher.py`, `tests/livehtml/test_shutdown_signals.py` (new), `tests/livehtml/test_source_snapshots.py`,
`tests/livehtml/test_live_session_ownership.py`, `tests/translations/test_render_acknowledgement_native.py`.
`source_snapshots.py` is MIHR's (C5 lanes): one method gains an optional `timeout`; the default call is unchanged.
A lane that edits `run_live` (its `except`/`finally`), `launcher.run` or `LiveSnapshots.close` after F1 lands
rebases on F1; the patch applies to `675557e4e`. Layering: `livehtml.shutdown_signals` imports only the
standard library; `livehtml.watcher` → `livehtml.shutdown_signals` is the only new edge; no cycle
(`tests/architecture` 50 passed).

## §10 Checklist map (f1-audit-checklist-1055.md)
| ID | Evidence |
|---|---|
| F1-a | §1 (files), `patch.patch`; independent review pending (Conductor) |
| F1-b | architecture-review §2, §5; §2 above (serve_docs pattern `serve_docs.py:1501-1533`, safe-point precedent `:1295-1299`); no new class/registry |
| F1-c | `shutdown_signals.py` `request_stop_on_signal` (first decided before the append, S1; first signal `set()`; second one WARNING); tests `test_a_shutdown_signal_only_requests_the_stop…`, `test_a_repeated_signal_inside_the_first_handler…`, storm test (0 `'_sock'`) |
| F1-d | `shutdown_signals.py` `shutdown_requests` `finally` (restore; `dict[signal.Signals, PreviousHandler]`, R81-4); tests check `signal.getsignal` before/after, after an exception, `SIG_DFL` case, and after `run_live` (`restored` in every session test); negative control M2 |
| F1-e | architecture-review §6 (B1–B19, each bound); no unbounded join (B2 5 s, B13 bounded by its task, B18 not joined); stop-aware child waits `launcher.py:218-309` |
| F1-f | architecture-review §7; render test (ticket and receipt unchanged after a stopped render, then acknowledged on retry); matrix acknowledgement check; M4 |
| F1-g | `run_live` stopped-step branch (WARNING with `exc_info`; any other failure propagates, S2), batch failures keep their L3d traceback; no SocketIO suppression, no CPython change |
| F1-h | constants `SHUTDOWN_SIGNALS`, messages, `_CHILD_STOP_POLL_SECONDS`; type hints on every new function; no bare `except` |
| F1-i | qualification "Group-wide Ctrl-C", "Never a false acknowledgement"; test `test_a_stuck_child_of_a_stopped_session…` |
| F1-j | architecture-review §8, L1–L8 |
| F1-k | qualification F1-k table (16 cells, all pass) |
| F1-l | qualification F1-l table, latency table; negative controls §5 (old behaviour M1, not restored M2, Event not set M3, ack on interrupt M4, +M5–M9) |
| F1-m | SIGKILL rows; suite (SIGKILL recovery tests unchanged, pass) |
| F1-n | §1–§8; `commit-message.txt`; architecture report PROBLEM lines 0; exact-commit run: Conductor |
| F1-o | evidence stays in the mirror (`q/cells`); commit it separately if at all |
| F1-p | proposed §Q text: `qualification.md` "§Q record" (the Conductor records it) |
