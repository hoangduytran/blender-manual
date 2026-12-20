# Independent review: CP8 C5 F2 (serve_docs bind failure masked by `AttributeError`)

```
Scope:    c5-logging/F2/patch.patch sha256 813f16fd7cbab164ee4a99c13a0d8c38fcf36a143f66fdb582af63d66cdc2c97 (verified) on
          0639a9e6f: tools/serve_docs.py (ThreadedHTTPServer.__init__ order), tests/search/test_serve_docs_bind_failure.py (new).
Worktree: $S/cp8/f2-review/wt (detached 0639a9e6f; git apply --check, then apply). Mutants in an isolated copy.
Method:   read ThreadedHTTPServer and every use of its attributes; read socketserver.TCPServer.__init__ (Python 3.14);
          history (git show 59931b4d1, git log -S); bind probe of the TEST-NET addresses; the new test against the
          base serve_docs.py; negative control and 6 own mutants (mutants.txt); architecture report; pyflakes; full suite.
Rules:    .cursor/rules/*.mdc, independent-review, pre-commit-review §2/§3a, robustness-guidelines.
```

## Verdict

**Accept.** The fix is minimal, correct and complete for the construction path. The test fails on the base for
the right reason and passes on the fix. No finding is above note level.

## Findings

| id | sev | where | problem | evidence |
|---|---|---|---|---|
| F2-1 | note | test, `probe` port | The port comes from binding 127.0.0.1:0 and closing it. If another process takes that port before `_find_pids` (lsof) runs, serve_docs takes the "already in use" path: still exit 1, but without the "Cannot bind" text, so the test fails cleanly (it does not hang). The window is tiny. | reading |
| F2-2 | note | `ThreadedHTTPServer.server_close` | No test notices whether `server_close` still shuts the pool down: my mutant F4 (pool shutdown dropped) survives. This gap predates F2, and an idle pool owns no thread, so nothing leaks on the bind path. Listed for completeness. | `mutants.txt` |
| F2-3 | note | L3e interplay | Once L3e lands, its `test_a_failed_bind_is_an_error_and_a_failed_exit` covers the same failure (ERROR level, no `BF_VERBOSE`). This F2 test then partly duplicates it. Keep both until L3e lands; L3e could then retire or merge this one (code-retirement: duplicate tests). | L3e r2 tests |

## 1. Attributes and ordering

- `TCPServer.__init__` does three things in order: `BaseServer.__init__`, then `socket.socket(...)`, then
  `try: server_bind(); server_activate() except: self.server_close(); raise`.
- The override `server_close` reads `self._pool` and `self.dom_streams`. Both are now assigned before
  `super().__init__`, as is `serving_owner`, which only `get_request` and `service_actions` read.
- Those two methods, the handlers, `process_request` and `_on_request_done` all run only from `serve_forever`,
  which needs a constructed server. `shutdown()` uses `BaseServer` state set by `BaseServer.__init__`.
- `dom_script`, `dom_worker` and the real `dom_streams` are set by `main` after construction. The handlers read
  them only during serving, so they play no part in the constructor path.
- Pre-assigning these attributes changes nothing on the success path:
  - `ThreadPoolExecutor` starts its threads only on the first `submit`, so no thread starts before the bind.
  - The attributes are the same objects with the same values; only the order of the assignments changes.
- On a failed bind, `server_close` now calls `_pool.shutdown(wait=True)` on an idle executor, which returns at
  once, and `dom_streams` is `None`. Nothing leaks.
- If `socket.socket()` itself fails, before the `try`, `server_close` is not called. The idle executor holds no
  thread, so this is not a leak either.
- **Origin confirmed:** at 59931b4d1, `server_close` already called `self._pool.shutdown` and `_pool` was
  assigned after `super().__init__`.

## 2. The test

- **Bind probe on this host:** 192.0.2.1, 198.51.100.1 and 203.0.113.1 all fail with errno 49 (EADDRNOTAVAIL),
  so the skip guard does not fire here. The guard is evaluated at collection and only skips; it can never start
  a real server.
- **On the base it fails for the right reason:** with the base `serve_docs.py` the run fails at
  `'AttributeError' not in result.stderr`. The exit code is 1 in both versions, as the commit message says:
  uncaught exceptions also exit with 1. So the traceback assertion is the one that discriminates, and it is
  present.
- **On the fix it passes:** 1 passed (1.56 s).
- It sets `BF_VERBOSE=1` because the report is still DEBUG on this base; the commit's "Remains" records this
  correctly.
- It runs without `PYTHONPATH`, uses the 60 s `subprocess.run` timeout, and writes only into `tmp_path`: nothing
  is persisted before the bind.
- **No process left behind:** the child exits by itself. No `serve_docs.py` process of this worktree remained
  after the focused runs, the mutants or the full suite (`ps`).

## 3. Negative control and mutants (`mutants.txt`, 46 tests: the new test, `test_server_shutdown`, `test_serving_generation`, `test_revalidated_http11`)

- **KILLED:**
  - NC (the base order: `super()` first);
  - F1 (only `_pool` after `super()`);
  - F2 (only `dom_streams` after `super()`: `server_close` reads it);
  - F5 ("Cannot bind" report removed);
  - F6 (bind-failure exit code → OK).
- **SURVIVED:**
  - F3 (only `serving_owner` after `super()`): an equivalent mutant, since `server_close` does not read it;
  - F4 (pool shutdown dropped from `server_close`): F2-2.
- The author's NC1 is consistent with my run.

## 4. Gates

- **Full suite, serialised** with `$S/cp8/run-suite.sh` (shared lock, 5-minute load ≤ 10; auditor R74-1):
  - **1633 collected. Result: 1631 passed, 2 skipped (the known two), 0 failed**, 50 subtests passed, 196.2 s,
    exit 0, HEAD 0639a9e6f with the patch.
  - Load average (1/5/15 min): start 5.16/6.75/16.14 (10:43), end 5.46/6.01/13.84 (10:46).
  - An earlier run of mine began at 10:18, before the R74-1 rule arrived, without the lock but with the
    5-minute load at 9.83. It also passed (1631 passed, 2 skipped, 532 s), but other agents' runs overlapped it
    (end load 58/60/42). The serialised run above is the one of record.
- **Architecture report**, base 0639a9e6f vs F2: identical. 131 modules, 451/349 edges, 0 `PROBLEM` lines.
- **pyflakes:** clean.

## 5. §3a fields and the case-collision incident

- All seven fields are present and accurate.
- "Remains" correctly defers the ERROR level to L3e.
- "Unnecessary complexity: none; no guard was added" is right: a reorder is better than a `getattr` guard in
  `server_close`.
- The history line names 59931b4d1, plus cd46bfb0e and dfc780046 for the later attributes. I verified it.
- **Case-collision incident** (pre-commit-review §"Note on where these records were written"):
  - Recorded honestly.
  - The mirror folder now holds only the F2 records (`ls`: arch reports, check_prints, commit message, `files.txt`,
    `full.txt`, NC script and output, the patch, the pre-commit review). No stray top-level repo files remain.
  - `patch.patch` touches only the two intended files.
  - The negative control was rerun after the move.
  - Lesson for later lanes: use sibling paths that differ by more than case (this review used `f2-review/`).

## Cleanup

- The worktree was removed with `git worktree remove --force`.
- The base archive, the mutant copy and the logs were moved to `$S/trash/f2-review-*`.
- No process was signalled.
