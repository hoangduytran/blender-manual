# F1 (clean LiveHTML shutdown) audit checklist, from Hoang 10:53

Each item needs evidence: file:line, a test, or a mirror artefact.

## Design
- F1-a: a separate increment with its own independent review. No other change is mixed in.
- F1-b: it reuses the existing stop-request Event and clean-exit path, following the serve_docs signal pattern (cite the lines).
  No new shutdown or recovery framework, class or registry. The duplicate-mechanism grep comes back empty.
- F1-c: the SIGINT and SIGTERM handlers only request a stop (set the Event, record the signal) and do no other work in the handler.
  There is no KeyboardInterrupt raised into arbitrary code.
- F1-d: the previous handlers are saved and restored on every exit path (try/finally). A test checks signal.getsignal before and after.
- F1-e: every blocking call that could delay shutdown is listed and bounded:
  - socket accept and serve, queue get, join, wait, subprocess wait, Git, the compiler and the renderer;
  - each has a timeout or a wake-up path;
  - no unbounded join remains.
- F1-f: pending invalidations, durable acknowledgements, historical pins and recovery guarantees are preserved.
  An interrupted or incomplete render transaction is never acknowledged.
- F1-g: full exception information is kept (logged with exc_info). SocketIO errors are not suppressed, and CPython is not patched.
  Third-party WARNING and above stays visible.
- F1-h: standards apply: named constants for timeouts and exit codes, enums where there are states, type hints, and no bare except.

## Child processes
- F1-i: the child scope is unchanged. Group-wide Ctrl-C is qualified while a renderer, compiler or Git child is active.
  The watcher treats an interrupted child as failed, never as completed: no acknowledgement and no pin advance.
- F1-j: the remaining child-process limitations are recorded.

## Qualification matrix
- F1-k: SIGINT and SIGTERM × {startup, idle, socket creation, compilation, rendering, publication, Git persistence, maintenance}. That is 16 cells, each with its outcome recorded.
- F1-l: repeated signal (a second Ctrl-C), a stuck child with bounded handling, negative controls, restart recovery, and shutdown latency.
  - Negative controls: the old behaviour restored, handlers not restored, the Event not set, acknowledgement on interrupt — each must fail.
  - Restart recovery: the next session recovers pending work.
  - Latency must be measured with run-locked.sh measure, at load ≤ 2.5.
- F1-m: the SIGKILL recovery tests pass unchanged.

## Commit gates
- F1-n: the usual gates:
  - pre-commit §1-§7;
  - the seven-field summary;
  - the exact-commit run through run-suite.sh with 0 uncommitted paths;
  - the diff equals the mirror;
  - the architecture report has no PROBLEM line.
- F1-o: large diagnostic evidence goes in a separate documentation commit.
- F1-p: the decision is recorded in §Q.

## Other items from the 10:53 message
- Legacy socket directories: only through the 04:05 reversible quarantine (dry run, per-directory recheck, manifest, restore verified),
  during a verified inactive window with no live LiveHTML processes (LQ-1). No permanent deletion.
- Test-runner lock duplication (R75-5): consolidate into one sourced test-tooling file, not a production mechanism.
- No Full Manual run, cutover, merge into main or historical pin deletion.
