# F1 — clean LiveHTML shutdown: architecture review (before implementation)

Owner decision 2026-12-20 10:53 (F1 approved as its own increment); RC-1 added by the Conductor (10:54+).
Base: `origin/feature/new_make_for_foreign_languages` = `c9408b06f`, rebased to `c1c7ef8c3` at 13:20 (no F1 file changed upstream). Worktree: `$S/cp8/f1/wt` (detached).
Checklist: `tests/project_files/f1/f1-audit-checklist-1055.md`. Each section names the items it answers.

## 1. Problem (F1-c)
`run_live` installs no SIGINT/SIGTERM handler.
- **SIGINT** (a user's Ctrl-C, and `tests/conductor/soak.py:181-190`, which sends SIGINT to the whole group):
  Python's default handler raises `KeyboardInterrupt` at whatever bytecode the watcher's main thread is at.
  Confirmed hazard: inside CPython 3.14 `SocketIO.__init__` (`socket.py:707-708`) it leaves a half-built object
  whose finalizer prints `AttributeError ... '_sock'` (proposal, repro ≈ 21 % of interrupts inside `makefile`).
  It can equally land between a `serving_call` request and its reply, inside a renderer constructor after
  `Popen`, or inside any library code that is not exception-safe.
- **SIGTERM** (default action): the watcher dies at once. No `finally` runs: the HTTP server, the prewarmed
  renderers' groups and the control folder are left to their own owner-loss checks.

Required: both signals only *request* the stop; the session leaves through its existing clean-exit path at
the next safe point; every main-thread wait that could delay that is bounded; nothing that was interrupted is
acknowledged.

How we know it works: fresh-interpreter tests (SIGINT and SIGTERM, handlers restored, no `KeyboardInterrupt`
escapes, 0 `'_sock'` messages under a signal storm, interrupted children never acknowledged), each with a
negative control; then the 16-cell Reduced Manual matrix (§9).

## 2. Existing implementations found (F1-b)
Searched `tools/`, `tests/conductor/`: `signal.signal`, `KeyboardInterrupt`, `threading.Event`, `stop`, `STOP_REQUEST`.
| What | Where | Role in F1 |
|---|---|---|
| Stop request of a running session | `watcher.request_stop` (`watcher.py:746-762`) touches `control/STOP_REQUEST`; `Routing.route` sets `Batch.stop` (`:185`); `Coordinator.process` returns False (`:484`) → loop `break` | the cooperative stop the watcher already has; a signal now asks for the same thing |
| Clean-exit decision | `clean_exit` / `in_batch` + `except KeyboardInterrupt: clean_exit = not in_batch` (`watcher.py:1500-1503, 1660-1666`); `english_edits.shutdown_baselines(clean=)` | **reused** as the one exit path of a signalled stop |
| Signal pattern: install, then restore the previous handlers in `finally` | `serve_docs._serve_until_stopped` (`serve_docs.py:1501-1533`; `_request_stop` `:1399`) | **followed** |
| Stop at a safe point by raising `KeyboardInterrupt` from the owner's own loop, not from a signal | `ThreadedHTTPServer.service_actions` (`serve_docs.py:1295-1299`, owner loss) | **followed**: the watcher raises it only at its own safe points |
| Child stop with group escalation | `launcher._run_render_process` finally (`launcher.py:236-253`); `launcher.terminate_all` (`:288-304`) | **reused** to stop a child once the stop is requested |
| Owner-loss exit of the HTTP server | `serve_docs` `--serving-owner` → `service_actions` (`os.getppid() != owner`) and `_watcher_alive` (`:800-802`) | **reused** for RC-1 |
No second implementation of any of these is added. No new class, registry, module, switch or persisted state.

## 3. Authoritative owners
- Session lifetime, its stop request and its clean exit: `livehtml.watcher.run_live` (composition root).
- Handler install/restore: a context manager next to the existing `request_stop` in `livehtml.watcher`
  (`shutdown_requests`), entered by `run_live` only. The watcher is the only LiveHTML entry; serve_docs keeps
  its own (different semantics: its handler raises into `serve_forever`, which is a safe point for it).
- Child waits: `launcher.run` / `launcher._run_render_process` (the one child runner): they gain an optional
  `stop` Event. With `stop=None` (every one-shot caller) behaviour is byte-for-byte the old one.
- HTTP server's owner liveness: `serve_docs` `--serving-owner` (unchanged code); the watcher now passes it in
  both modes (RC-1).

## 4. Callers / imports / direction (F1-b)
- `watcher.py` adds `import signal` (stdlib). `launcher.py` adds `import threading` only for the type in a
  signature (stdlib). No new internal import, no new edge, no cycle change.
- `run_child = partial(launcher.run, pass_fds=descriptors, stop=stop_requested)`: every compile
  (`smart_mo_compile`), conventional render (`run_sphinx` → `run`) and search-index child of the session
  (`watcher.py:1081, 1202-1215, 1334`) sees the stop. `tests/livehtml/test_live_session_ownership.py`'s
  fake `run(argv, env, *, check)` is not affected (it replaces `launcher.spawn` and `LanguageRenders`).

## 5. Design (F1-b, F1-c, F1-d)
1. `shutdown_requests()` (context manager): creates one `threading.Event` and a list of received signal
   numbers; installs one handler for `SHUTDOWN_SIGNALS = (SIGINT, SIGTERM)` that **only** appends the signal
   number and sets the Event; yields both; restores every previous handler in `finally` (a `None` previous
   handler — one not installed from Python — is restored as `SIG_DFL`, the only value `signal.signal` accepts).
   - Deadlock rule: `Event.set` takes the Event's lock. The handler runs on the main thread, so the main
     thread must never hold that lock: outside the handler the Event is only read with `is_set()` (lock-free).
     Other threads (language-build pool, maintenance worker) also only call `is_set()`.
   - The handler never raises. The first signal never logs; the second logs one WARNING (item 6, R81-3); later
     ones only record (review N2: this replaces the earlier "never logs").
   - Re-entrancy (review S1, round 83): whether a call is the first is decided **before** its `append`, so a
     nested signal landing after the append can no longer make the outer call skip `set()`; only a first call
     takes the Event's lock, so a nested one inside `Event.set` (lock held, flag not yet set) never waits on its
     own thread. Regression tests inject the nested delivery at both points (trace hook, `_NESTED`).
   - Module (review B2, round 83): `tools/livehtml/shutdown_signals.py`, moved unchanged out of `watcher.py`
     (architecture-technique-guidelines §11/§13, oversized-module rule). It imports only the standard library;
     `watcher` imports `shutdown_requests` and `STOPPED_STEP_MESSAGE` from it: one livehtml→livehtml edge, no
     cycle. Pure-move proof: `move-proof.txt` (AST and source identical, the watcher side adds only the import),
     then the round-83 fixes as a separate diff (`after-move-fixes.diff.txt`: S1, N2, N3, N4).
2. `run_live` enters it first in its session `with` (before the session lock, the abandoned-folder sweep and
   the control-socket `OwnedScratch`), so every phase of the session is covered and the previous handlers are
   restored after the last cleanup step.
3. **Safe points** (`stop_at_safe_point()`, a local closure): `if stop_requested.is_set(): raise KeyboardInterrupt`,
   leaving through the existing `except KeyboardInterrupt` → `finally` path. Placed:
   - start of the session body and after each startup step (before preparation, after each startup language
     render, each settle attempt, before the environment bootstraps, each prime, before spawning the server);
   - every iteration of the serving-READY loop;
   - the top of every main-loop iteration and after an idle `events.get` timeout (before priming/baselines).
   No safe point inside `Coordinator.process`: a batch is never split by the watcher itself.
4. **Clean-exit decision.** `in_batch` (`watcher.py:1503,1660-1662`) is retired: `KeyboardInterrupt` can no longer
   arrive inside a batch. Its replacement: `interrupted_batch = stop_requested.is_set()` right after
   `coordinator.process(batch)`. A stop signalled while a batch ran may have stopped that batch's children, so
   the exit is not clean (the due baselines are not refreshed, exactly as `clean_exit = not in_batch` did).
5. **A step that fails because the stop stopped its child.** Startup work is not inside `Coordinator.process`'s
   `except Exception`, so a child stopped during startup would surface as `RuntimeError('Sphinx … exited -15')`.
   Review S2 (round 83) and S2(a) (round 84): only that case is the stop's outcome. When a child run through
   `run_live`'s `run_child` ends by a signal (negative status) once the stop was requested, the runner records
   the session **step** it belongs to: the call `run_live` itself made that is on the current thread's stack
   (`shutdown_signals.session_step`; None on a worker thread). The exception is the stop's outcome only if it
   left through such a step (`raised_through`: that frame is in its traceback); then it is logged at WARNING
   **with `exc_info`** and the session ends as an interrupted exit, status 0. The recorded frames are dropped
   right after the decision. Any other exception (a later step's, `run_live`'s own statements', a worker
   thread's, or any while no stop was requested) propagates unchanged after the cleanup (launcher exit
   non-zero, full traceback). Round 83 recorded bare statuses (`stopped_children`), never cleared: a different
   failure later in the same step, or after a maintenance child was stopped, was taken for the stop's outcome
   (review S2(a)). Round 84 narrows that case to the step's own call, it does not remove it (review r3 F-1): a
   step that tolerates its stopped child and then raises an unrelated error within the same call is still taken
   for the stop. No current `run_child` caller does so (the MO compile and the renders raise at once; the search
   index raises or returns `False`). Review r3 F-2: the frames are cleared on the `except Exception` path only;
   elsewhere they live until `run_live` returns (a GC-collected cycle, no descriptors held). Tests: the stopped-child startup step; an unrelated failure while a stop is requested; a
   later step's failure after a stopped child (S2(a)); a child killed by a signal without a stop (MS2a); a
   child failing by itself after the stop (MS2b). Mutants M14, M16, M17, M18.
6. **Logging (F1-g).** On leaving, `_logger.info('LiveHTML stop requested by %s', 'SIGINT, SIGINT')` (all signals
   received, so a repeated Ctrl-C is visible). No print; no `# stdout-contract` line changes.
   Auditor R81-3 (12:22): the second signal, from the handler, logs one WARNING (`REPEATED_STOP_MESSAGE`)
   naming the step the main thread is in (`waiting_step(frame)`: the innermost frame and the innermost frame of
   this project's code that called it) and saying that every wait is bounded (longest ≈120 s, B11) and that
   SIGKILL forces the exit. No escalation. Logging from the handler takes only the logging handler's `RLock`
   (re-entrant on the main thread; another thread holds it for one record at most), never the Event's lock; the
   one case it cannot handle, a signal inside a blocked write to stderr (`RuntimeError: reentrant call`), falls
   back to `os.write(2, …)` of the same line, so nothing is raised into the interrupted code. Review N4: in
   fact `logging.Handler.emit` catches that `RuntimeError` itself (`handleError`: the record is dropped, with a
   "--- Logging error ---" report when `logging.raiseExceptions`); the raw write runs only if that report fails
   the same way. Documented in the docstring. Review N3: the frame walk compares `co_filename` with the
   project prefixes computed once at import; no path resolution inside the handler. Later signals log
   nothing more (the final INFO tally counts them). R81-4: the saved handlers are
   `dict[signal.Signals, PreviousHandler]`, `PreviousHandler` being the public spelling of typeshed's private
   `signal._HANDLER`.
7. **RC-1.** The unsynchronized HTTP server is started with `--serving-owner <watcher pid>` too. It already
   exits through `service_actions` once `os.getppid()` changes (≤ `serve_forever` poll interval, 0.5 s) and
   answers 503 meanwhile. `pass_fds` stays as it is (only the synchronized server holds the session lock):
   with the lock, a restart right after a SIGKILL would be refused for that ≤0.5 s window; that change is not
   needed for RC-1 and is out of scope.

## 6. Every blocking operation that can delay shutdown, with its bound (F1-e)
Main thread unless noted. "Stop-aware" = returns within `CHILD_STOP_POLL_SECONDS` (0.1 s) of the stop request.
| # | Operation | Where | Bound after F1 |
|---|---|---|---|
| B1 | session lock | `lock(SESSION_LOCK, nonblocking=True)` | non-blocking (fails at once) |
| B2 | native watcher start / stop | `EventStream.__enter__` ready wait; `__exit__` join | 10 s; join 5 s then `RuntimeError` (`WATCHER_START_TIMEOUT_SECONDS`, `WATCHER_STOP_TIMEOUT_SECONDS`); watchfiles `rust_timeout` 1 s, `stop_event` |
| B3 | idle wait for events | `events.get(timeout=wait)` → `queue.get(timeout)` | ≤ `IDLE_POLL_SECONDS` 1 s (0.25 s prime gap, 0.05 s maintenance) |
| B4 | serving READY loop | `serving_call(READY)` + 0.01 s retry | safe point each iteration; one call ≤ `CONTROL_TIMEOUT_SECONDS` 45 s (socket timeout); loop ≤ `SERVING_READY_TIMEOUT_SECONDS` 45 s |
| B5 | any `serving_call` (9 sites) | `serving.py:110-124` | connect/send/recv each ≤ 45 s (socket timeout) |
| B6 | MO compile child (in the group) | `run_child(smart_mo_argv)` → `launcher.run` | stop-aware: SIGTERM, ≤ `_CHILD_TERMINATE_GRACE_SECONDS` 5 s, then SIGKILL (`terminate_all`). It also gets the group SIGINT. |
| B7 | conventional Sphinx render (own session) | `run_sphinx` → `launcher.run` → `_run_render_process` | stop-aware: group SIGTERM, 0.5 s, group SIGKILL, 0.5 s (existing escalation) |
| B8 | search-index child (main thread or maintenance worker) | `publish_search` → `run_child` | stop-aware, as B6 |
| B9 | prewarmed translated render / English edit (worker in its own session) | `PrewarmedRenderer.run`, `EnglishRenderer.run` socket reads | ≤ `RENDERER_TIMEOUT_SECONDS` 45 s per read (not stop-aware: the request completes or times out; see L3) |
| B10 | warm compiler `IncrementalCompiler.compile/prime` (in-process) | `build`, `prime` | its own work (in-process, no wait); not stop-aware (L4) |
| B11 | Git commands (MIHR repository, environment Git) | `git_commands.run_git` | ≤ `GIT_TIMEOUT_SECONDS` 120 s per command (killed on timeout); the group SIGINT also reaches them |
| B12 | MIHR startup decision wait | `LiveSnapshots` decided-wait (`source_snapshots.py:306`) | its timeout parameter |
| B13 | maintenance barrier / close | `SearchMaintenance.barrier` `wait([future])`, `executor.shutdown(wait=True)` | the in-flight publication: B8 (stop-aware) + B5 + B11 |
| B14 | renderer close | `PrewarmedRenderer.close` | 0.5 s per signal + 2 s final wait |
| B15 | HTTP server stop | `launcher.terminate_all([server])` | 5 s then SIGKILL |
| B16 | shutdown baselines (clean exit only) | `environment_authority.bootstrap` | B11 per Git command |
| B17 | shared output lock in `build` | `lock(root/LOCK_FILENAME, shared=True)` | only the same thread takes it exclusively (`prepare`); never contended in a session |
| B18 | compaction thread | `compact_environment_git_in_background` | daemon thread, never joined (no unbounded join) |
| B19 | language-build pool (opt-in parallel) | `ThreadPoolExecutor` `with` exit | its tasks: B6–B9 |
| B20 | MIHR records at session end (`LiveSnapshots.close`, `source_snapshots.py`; review N1, round 83) | capture pool and per-language queues: `shutdown(wait=True)` (each an unbounded `Thread.join`), every queued record (Git, B11 each), then one compaction (B11) | after a stop **signal**: `close(timeout=WATCHER_STOP_TIMEOUT_SECONDS)` (5 s, the `EventStream.__exit__` pattern: bounded wait, then `RuntimeError`), measured with a marker queued behind the records as `drain` does; unfinished records not yet started are cancelled (recovered as after a kill: the published ref names the older generation; the orphaned index copies are swept by the next process, `MihrRepository` index sweep); a record already in flight is not stopped (round 84 correction, review r2): its snapshot commit (about five Git commands), its publication (more Git commands) and its repack under the repository's **blocking** exclusive `flock`, each Git command ≤ 120 s, so k × 120 s plus a lock wait; `concurrent.futures`' atexit hook joins it after the handlers are restored (the L8 window). The `_compact(COMPACT_LOOSE)` after a drain that finished in time is outside the 5 s. When the bound is hit, `close` raises in `run_live`'s `finally` and **the signalled session exits non-zero** (intended: its records are incomplete; harnesses expecting 0 must allow it). A cooperative `launcher.py stop` keeps the unbounded close (outside F1). Tests: `test_a_stopping_session_closes_its_records_within_the_bound`, its negative control, M15 |
Before round 83 the record said no unbounded `join()` remained; that was wrong (B20, review N1). Now: B2 (5 s),
B13 (bounded by its task), B18 (not joined), B20 (5 s, then the in-flight record per language: a few Git
commands, ≤ 120 s each, and a lock wait).
Worst case after a signal, in a batch: the current non-stop-aware step (B9 ≤ 45 s, B10, B11 ≤ 120 s), then
stop-aware children ≈ 1–5.5 s, then B20 ≤ 5 s, then at interpreter exit the in-flight record per language
(concurrent; a few Git commands ≤ 120 s each and the repository lock),
then B16 (clean exit only; B11 per command).
Worst case after a stop request, idle: ≤ 1 s. During a batch: the current non-stop-aware step (B9 ≤ 45 s,
B10, B11 ≤ 120 s), then stop-aware children end within ≈ 1–5.5 s.

## 7. Transactions, acknowledgements, pins, recovery (F1-f, F1-i)
- A render is acknowledged only in `render_acknowledgement.run_sphinx` after `status == 0` (or the child's own
  `PARTIAL_RENDER_STATUS` 75 report). A child stopped by the stop request ends with `-SIGTERM`/`-SIGKILL`
  (or exits 1/130 on the group SIGINT): `run_sphinx` returns the status before any acknowledgement, `build`
  raises `RuntimeError('Sphinx … exited …')`, `Coordinator.process` counts a failed batch and **keeps it
  pending** (`pending_*` untouched; snapshots `abandon`ed, so no pin is recorded or advanced).
- A compile child stopped: `mo_status` ≠ 0 → `RuntimeError('MO compilation failed')`, same path.
- A Git child interrupted by the group SIGINT: `run_git` reports the failure; the recording raises; the pin
  is not advanced (existing SIGKILL-safe design: pins and receipts are written only after their content).
- Pending invalidations (durable tickets, `pending_invalidations`) are only cleared by acknowledgement; nothing
  above clears them. Historical pins are never touched by F1.
- In-memory pending work (`Coordinator.pending_*`) is lost at exit exactly as after a SIGKILL; restart
  recovery (warm receipt mismatch → preparation; `render_settled`/`verified_search_seed` → settle renders)
  is the existing guarantee and is qualified in §9 (restart rows).
- SIGKILL: no code runs; F1 changes nothing there. The existing SIGKILL recovery tests run unchanged (F1-m).

## 8. Child processes (F1-i, F1-j)
Scope unchanged: `launcher.spawn` / `launcher.run` children without `start_new_session` (HTTP server, MO
compile, index builder, Git) stay in the watcher's group; a user's Ctrl-C still reaches them. Renderers keep
their own sessions (as today) and are stopped by the watcher (B7, B14).
Limitations to record (not fixed by F1):
- L1 A child starting while the group SIGINT arrives can die inside `site` (`Fatal Python error:
  init_import_site`), and serve_docs can get `BrokenPipeError` replying to a stopping watcher: noise in the
  log of a group-wide Ctrl-C; each is a failed step, never an acknowledgement.
- L2 The group SIGINT also reaches the HTTP server and Git; their own default handling applies (serve_docs
  `KeyboardInterrupt` in `serve_forever`; Git exits non-zero, with the empty message noted for L5).
- L3 Prewarmed and English renderer requests (B9) are not stop-aware: up to 45 s per read.
- L4 In-process warm compilation (B10) and Git (B11, ≤ 120 s) are not stop-aware.
- L5 A second Ctrl-C does not escalate (owner: handlers only request); the force path is SIGKILL, which the
  harnesses already use (`soak.py`: 120 s, then SIGKILL) and whose recovery guarantees are unchanged.
- L6 Whether group children should stop on one cooperative request instead of the same SIGINT stays an owner
  scoping question (proposal, "More stop-time evidence").
- L7 (trade-off, accepted by the auditor in round 82) Idle shutdown now waits for the next safe point: up to
  `IDLE_POLL_SECONDS` (1 s); the lock wait in `queue.get(timeout)` is not cut short by the signal. Measured
  (R81-1, interleaved pairs in one `measure` call, `qualification.md`): see the latency table; before F1 a
  SIGINT exited in ≈0.18 s and a SIGTERM in ≈0.02 s with no cleanup at all. Shortening it (a smaller poll, or a
  wake-up file descriptor) is an owner decision; F1 keeps the tuned 1 s.
- L8 (R82-2) A signal that arrives after the session has restored the previous handlers meets them. Cause,
  confirmed: `shutdown_requests` is the outermost context of `run_live`'s `with`, so the handlers already cover
  all of `run_live`'s cleanup and are restored as its very last step; what follows is the launcher's return and
  interpreter finalization (atexit joins of executor threads, logging shutdown). In the round-80 repeated-SIGINT
  row (3 × SIGINT 100 ms apart, rendering) the session's own tally read `SIGINT x1` and its cleanup's Git child
  was interrupted by the second group SIGINT (`Git hash-object failed:`, L2/L5); the third SIGINT met the restored
  default handler during finalization: status -2, nothing left running, restart recovered. F1 now logs the tally
  at the restore point (`STOP_SIGNALLED_MESSAGE`), so the log counts exactly the signals the session handled.
  Keeping the handlers past `run_live` would mean installing them in the launcher's `main` and would still leave
  the finalization window; the requirement to restore the previous handlers is kept. Not a recovery or
  acknowledgement risk: the session has finished its cleanup when it happens.
- L9 (R82-1, revised round 83) On the default fast path a PO-only edit compiles in process (warm compiler, B10,
  not stop-aware, L4), so no compile child exists then. The native MO compiler runs as a child only when the
  warm compiler declines (`watcher.py` Coordinator `build`, `smart_mo_argv` through `run_child`); round 83
  qualified a group Ctrl-C live with that child active and with it stuck (`qualification.md`, review N6).
  Remaining limit: the in-process compile itself is bounded by its own work, not by the stop.
- L10 (round 84, review r2) "Stuck" live rows on macOS: a child stopped with SIGSTOP and SIGTERM at its
  default disposition dies at once when SIGTERM arrives (the reviewer's probe: rc -15 in 0.001 s; SIGINT stays
  pending). So the live `*-stuck*` rows exercise the stop-aware wait and `terminate_all`'s SIGTERM step only;
  the 5 s → SIGKILL escalation is covered by the unit test whose child ignores SIGTERM and SIGINT
  (`test_a_stop_request_stops_a_stuck_child_within_its_bound`) and by the stub sessions' `STUCK` child.
- L11 (round 84, review S2(b)-(d)) Stopped children that do not run through `run_child` are not recognised as
  the stop's: Git through `run_git`, MIHR staging and the environment bootstraps. A Ctrl-C during a startup
  Git command, MIHR staging or a bootstrap therefore ends with a `RuntimeError` traceback and a **non-zero
  exit**, though the user asked for the stop. The same holds for (c) a group child that catches SIGINT and
  exits positive (1 or 130), (d) a pool worker that read `is_set()` before the main thread's handler ran, and
  a child of the opt-in parallel language pool (its thread is not `run_live`'s). All of these fail in the
  conservative direction: reported as failures, never acknowledged, the work stays pending. Routing those
  children through the session's runner is outside F1's child-process scope (unchanged by the owner).

## 9. Tests and qualification (F1-d, F1-k, F1-l, F1-m)
Unit (fresh interpreter, `subprocess` of `sys.executable`; no fixed ports; signals only to processes the
test started):
- T1 `shutdown_requests`: SIGINT and SIGTERM set the Event, record the signal, raise nothing; previous
  handlers (`signal.getsignal`) identical after exit, also after an exception; repeated signals idempotent.
  Negative controls: default handler raises `KeyboardInterrupt`; a variant that does not restore is detected.
- T2 `run_live` in a fresh interpreter with stubs (as `test_live_session_ownership`): SIGINT/SIGTERM during
  startup and idle → returns 0 through the clean-exit path, server terminated, handlers restored;
  a signal during a batch → not clean (no shutdown baseline). Negative control: base behaviour.
- T3 `launcher.run(stop=)`: a stuck child (ignores SIGTERM/SIGINT) in the group and in its own session is
  stopped within the bound, returns non-zero; `stop=None` unchanged.
- T4 interrupted child → `run_sphinx` returns non-zero and writes no acknowledgement; negative control:
  status 0 acknowledges.
- T5 stress: repeated SIGINT while `serving_call` is polled: 0 `'_sock'` messages with the handler;
  negative control with the default handler shows them.
- T6 RC-1: owner killed with SIGKILL → unsynchronized server with `--serving-owner` exits; negative
  control without it survives. `run_live` passes `--serving-owner` in both modes.
Qualification (Reduced Manual copies only, `run-locked.sh`): SIGINT and SIGTERM × {startup, idle, socket
creation, compilation, rendering, publication, Git persistence, maintenance} (16 cells), repeated SIGINT, stuck
child, restart recovery after each cell, SIGKILL row, `'_sock'` count, latency base vs F1 (`measure`).

## 10. Configuration, persistence, concurrency
- New switch: none. New persisted format: none. New constants: `SHUTDOWN_SIGNALS`, `CHILD_STOP_POLL_SECONDS`
  (launcher, private `_CHILD_STOP_POLL_SECONDS`), log message constant.
- Concurrency: one Event, written by the signal handler (main thread), read with `is_set()` from the main
  thread and worker threads. No new lock.

## 11. New concepts and why each is necessary
- `shutdown_requests` (context manager, ~25 lines): the install/restore pair must wrap the whole session and
  be testable on its own (F1-d); serve_docs' inline pair raises in its handler, which is what F1 must avoid,
  so it cannot be reused as is.
- `session_step`, `raised_through` (`shutdown_signals.py`, round 84, ~20 lines, review S2(a)): attribute a
  failure to the step whose child the stop ended, using the interpreter's own frames and traceback; no new
  state beyond the per-session list of step frames, dropped at the decision. A bare status list (round 83)
  cannot tell the stopped step's failure from a later one.
- `launcher.run(..., stop=)` and `_wait_for_child` helper: without them a render or compile child in its own
  session would hold shutdown until it finished — unbounded for a stuck child (today Ctrl-C interrupts that
  wait). It reuses the existing group escalation and `terminate_all`.

## 12. Code-retirement assessment
Surviving implementation: `run_live`'s `except KeyboardInterrupt` → `finally` clean-exit path (now reached only
from the watcher's own safe points).
| Path | Status |
|---|---|
| `watcher.run_live` `except KeyboardInterrupt: clean_exit = not in_batch` | kept as the one exit; `in_batch` **removed** (replaced by `interrupted_batch`) |
| `launcher._run_render_process` "or the wait is interrupted" | kept (one-shot callers, `stop=None`); the stop request is a second trigger of the same escalation |
| `launcher.cmd_liveall` `except KeyboardInterrupt` (`launcher.py:476`) | kept: one-shot liveall, no socket calls in its main thread, out of F1 scope (proposal §4) |
| `serve_docs._serve_until_stopped` `except KeyboardInterrupt` | kept: serve_docs' own safe-point exit |
| `EventStream(raise_interrupt=False)` | kept: watchfiles must not raise from its thread |
Compatibility code added: none. Experimental code: none. Tests deleted: none.

## 13. RC-1 decision (Conductor's added item)
- How started: `launcher.spawn(argv, env)` (same group, direct child of the watcher). Synchronized: with
  `--serving-socket` and `--serving-owner <pid>` and the session descriptors. Unsynchronized: neither.
- Watcher killed: SIGINT to the group → the server gets it too and exits. SIGINT/SIGTERM to the watcher pid →
  before F1 the SIGTERM default kills the watcher without `finally`, so an unsynchronized server **survives**
  (after F1, `finally` → `terminate_all`). SIGKILL → no code runs in the watcher: an unsynchronized server
  **survives** today (holding the port; F2's bind error at the next start).
- Fix: pass `--serving-owner` in both modes; the server's existing `service_actions` owner check stops it.
  SIGKILL is handled only because the server notices that its parent changed; no `finally` is claimed.
- Fits F1 (one argv line, existing mechanism, same file). Tests: T6 with negative control.
