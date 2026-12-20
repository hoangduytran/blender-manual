# Independent review: CP8 C5 logging L3e (serve_docs `debug_log` shim → stdlib logger)

```
Scope:    L3/L3e/patch.patch sha256 45e01a3cb8b777f51b97efd2edb0e7563039c6861bea7abd5cf4bdbfbcd08681 (verified),
          stacked on L3/L3c/patch.patch sha256 bc72eb2ddbc490dbac88a2032674d2ec5a195b310c1332c2143f697456e437c6
          (verified), worktree at origin e3a681813. L3e files: tools/serve_docs.py,
          tests/architecture/test_architecture.py (RETIRED_SYMBOLS + floor), tests/search/test_serve_docs_logging.py (new).
Worktree: $S/cp8/l3e-review/wt (detached e3a681813; `git apply --3way` L3c → applied cleanly; `git apply --check`
          then apply L3e). Mutants ran in an isolated copy ($S/cp8/l3e-review/mut).
Method:   my own AST match of every debug_log call in the base against every _logger call after (astmatch.py);
          an AST comparison of every top-level function with log calls masked (flow.py and an inline check of main);
          history of the same messages before the shim (git show 1a0b50593); grep of soak, acceptance and benchmark
          tools for serve_docs text; importer scan of serve_docs over tools/, build_files/ and manual/; the author's
          9 negative controls re-implemented in my harness, plus 11 of my own mutants (mutants.txt); architecture
          report (base = e3a681813+L3c vs after); pyflakes; full suite with the load recorded.
Rules:    .cursor/rules/*.mdc, independent-review, pre-commit-review §2/§3a, robustness-guidelines.
```

## Verdict

**Accept after fixes.** Nothing blocks. The migration is complete and exact:
- all 23 calls are accounted for on the AST;
- control flow, exit codes and the `--quiet` gates are unchanged;
- the stdlib logger is right for a process that never runs inside Sphinx;
- no parser depends on the old text;
- the suite is green.

Two should-fix items:
- S-1: most of the restored failure messages that the owner asked for are untested; five of my mutants survive.
- S-2: one level regressed against the pre-shim behaviour.

## Findings

| id | sev | where | problem | evidence |
|---|---|---|---|---|
| S-1 | **should-fix** | `tests/search/test_serve_docs_logging.py` | Of the 6 ERROR sites, only the held port has a test. "A failed bind", "an invalid build configuration" and "port still in use after --kill/--restart" are claimed in the commit message but untested. The search-unavailable WARNING, now moved into `main`, is untested too. My mutants survive: R1 (Cannot bind → DEBUG), R2 (config error → DEBUG), R4 (search warning removed), R5 (both "still in use" → DEBUG), R11 (warning emitted before `configure_process_logging`). The owner's directive names exactly these failure messages, so a future regression would pass silently. Two cheap subprocess cases close most of it: `--host 192.0.2.1` (EADDRNOTAVAIL, so `lsof` finds nothing and bind fails → "Cannot bind", exit 1), and a `--build-config` or environment that raises `BuildConfigError` (exit `CONFIGURATION_ERROR`). | `mutants.txt` |
| S-2 | **should-fix (low)** | `serve_docs.main`, `--resume` branch | "No state file found at %s; using current defaults." is DEBUG. Before the shim (1a0b50593) it was `logging.warning`. It fires only when the operator explicitly asked for `--resume`, and the server then starts silently with other options (port, languages, build dir). The record calls it "stays DEBUG", but every message was DEBUG under the shim, so "stays" is not a reason. Restore WARNING (or INFO), or record why the operator should not see it. | `git show 1a0b50593 -- tools/serve_docs.py`: `-logging.warning("No state file found …")` |
| S-3 | note | test 1 (`…banner_at_info…`) | `for line in child.stderr` has no deadline: if the child stays alive without ever printing the banner, the test blocks forever (no pytest-timeout in `pytest.ini`). Today the child either prints the banner or exits (EOF ends the loop), so this is latent. `_free_port()` releases the port before the child binds it: a small TOCTOU window under `-n 4`, which would fail as "already in use" (a clean failure, not a hang). A reader thread with `TIMEOUT_SECONDS`, or `selectors` on the pipe, would bound it. | reading |
| S-4 | note | test 2 (held port) | It depends on `lsof` finding the holder (`_find_pids`). Without `lsof` the path is bind → "Cannot bind", and the test would fail on its expected message. That is fine on the macOS-only target; worth a comment. | `_find_pids` |
| S-5 | note | `make liveall` (`launcher.cmd_liveall`) | The launcher prints its own "Live-reload is on…" and "Press Ctrl-C to stop." on stdout, and serve_docs now prints its banner, including the same two lines, on stderr: the operator sees them twice. This is cosmetic, and the pre-shim behaviour was the same. | `tools/launcher.py` ~l.470–473 |
| S-6 | note | `tests/manual_warm_benchmark.py` l.737 | `counters['warnings']` matches `'WARNING:'`/`'ERROR:'`. The L2 `LOG_FORMAT` prints `WARNING MainProcess[…] name:`, so project-logger warnings, including L3e's new ERROR and WARNING records, are not counted. This predates L3e (L2 format) and L3e does not make it worse. It is outside this lane: raise it with the benchmark owner. | reading |

## 1. The 23 calls, matched on the AST (my own script)

- The base (e3a681813 + L3c) has **23** `debug_log(...)` calls. After L3e there are **25** `_logger.*` calls: the
  23 plus L3c-1's 2 reload-marker records.
- 22 calls match one-to-one on message and arguments, in the same function. The 23rd (the import-time
  "PO search engine not available") moved, by design, into `main` as a WARNING with `_SEARCH_IMPORT_ERROR`.
- None is lost. `debug_log` no longer occurs in any production module (grep over `tools/`, `build_files/`,
  `manual/conf.py`).
- **Levels: INFO 13, ERROR 6, WARNING 2, DEBUG 2**, as stated.
- Compared with the levels before the shim (commit 1a0b50593, which replaced `logging.*` with the shim), every
  message that existed then returns to its old level, except "No state file found" (WARNING → DEBUG; S-2).
- Promotions from the shim's DEBUG are all to the pre-shim level, or are justified (the `api/search` error →
  ERROR with traceback).
- **Per-request query at DEBUG: right.** It is per request, at user-typed query volume, and the query text is
  user input that should not reach a normal log. The per-request access log stays under `--quiet` in
  `DocsHandler.log_message`, as before.

## 2. Exit codes, `--quiet`, control flow, newlines

- An AST comparison with every log call masked shows every top-level function and class equal between base and
  after, except `main`.
- `main` is equal once the new `if _SEARCH_IMPORT_ERROR is not None:` block is removed. The `try` around the
  search import differs only by the stored exception.
- Exit codes and both `if not args.quiet:` gates are unchanged.
- The three dropped `\n` characters are in "Serving Blender manual" (leading), "Press Ctrl-C to stop." (trailing)
  and "Shutting down." (leading). In `LOG_FORMAT` a newline would split a record into a prefixed and an
  unprefixed line, so dropping them is right; no parser keys on them (§5).

## 3. Logger name, Sphinx exclusion, search warning

- `__name__` is `__main__` when serve_docs runs as a script, which is how `build_commands.SERVE_DOCS_SCRIPT`,
  the Makefile and the launcher start it. `__main__` is in `PROJECT_LOGGER_NAMESPACES`, so the records print at
  INFO by default.
- L3c-1's "Removed … stale reload marker(s)" and "Reload marker kept" records move from `sphinx.__main__` to
  `__main__`, with the same level and text. Nothing parses the logger name (Q1's evidence quoted it only as
  observation).
- **The stdlib logger is right.**
  - No module in `tools/`, `build_files/` or `manual/` imports `serve_docs` (AST scan: zero importers).
  - `test_architecture.py` asserts `serve_docs` is not Sphinx-side (`assertNotIn('serve_docs', sphinx_side)`).
  - check i's `test_i_a_stdlib_logger_inside_sphinx_fails` guards the converse.
  - With the `sphinx.util.logging` import gone, serve_docs no longer imports Sphinx itself. Its search modules
    keep their Sphinx-namespace loggers; they are not in scope.
  - When imported by tests, the logger is `serve_docs`, which is not a project namespace. The tests account for
    this: test 3 uses `caplog` on `serve_docs._logger.name`.
- **The search-unavailable warning** now comes right after `configure_process_logging()` in `main`, so it is
  printed once with the process format. Before, it was emitted at import with no handler, at DEBUG, and never
  shown. This is correct. Keeping the exception object holds its traceback for the life of the process, which is
  negligible. It is untested (S-1, R4/R11).

## 4. Soak, benchmark and acceptance parsers

- **`tests/conductor/soak.py`:**
  - It reads `STAGE6 batch started`, `PROFILE`, `LiveHTML environment Git retention`, `MIHR partition …`,
    `Render lock … waited`, `no targets are out of date` and `Managed build verified`.
  - None of these comes from serve_docs's shim messages.
  - `log_bytes` and batch counts are taken after an offset recorded once the server is up, so the larger banner
    does not enter the per-save windows.
- **`tests/manual_acceptance_metrics.py`:** reads `COMPILER_RECEIPT`, `STAGE6 resources`, `STAGE7` and
  `STAGE6 prewarmed render accepted` lines. Unaffected.
- **`tests/manual_warm_benchmark.py`:** `WATCHER_FAILURE` plus the `WARNING:`/`ERROR:` count (S-6). Unaffected
  by L3e.
- **`tests/manual_livehtml_browser.py` and `tests/manual_livehtml_lifecycle.py`:** the marker file and
  `STAGE6 batch complete`. Unaffected.
- **"Serving Blender manual":** no tool or test parses it other than the new test.
  `tools/launcher.py` prints its own banner (S-5).
- `print(` lines in `serve_docs.py` are unchanged; the `--reload` client's stdout line stays.

## 5. The three new tests

- **Test 1 (real subprocess).**
  - Runs without `PYTHONPATH` and without `BF_VERBOSE`, on `tmp_path`, with `--stage6-external-watch` (no PO
    watcher).
  - The port comes from `_free_port()`, never a fixed one.
  - It sends SIGTERM to its own child only, with `kill`/`wait` in `finally`.
  - It filters records to `__main__`, so stray records from other loggers (`sphinx.search.index_loader` INFO,
    seen in the author's NC1 output) do not break it.
  - Remaining risks: S-3.
- **Test 2 (held port).** A listening socket on port 0 holds the port. The child exits by itself, under a
  60-second `subprocess.run` timeout. S-4.
- **Test 3 (search error).** In-process `ThreadedHTTPServer` on port 0, a daemon thread, and
  `shutdown`/`join`/`server_close` in `finally`. The client timeout is 8 s.
- No `serve_docs.py` process was left after any of my runs (`ps` after the mutant runs and after the full suite).

## 6. Negative controls and mutants

- **The author's 9**, re-implemented in my harness (`mutants.txt`), are all **KILLED**:
  - NC1 (banner at DEBUG), NC6 (leading newline back) and NC7 (Shutting down at DEBUG): test 1.
  - NC2 (port-in-use at DEBUG): test 2.
  - NC3 (`exc_info` dropped) and NC4 (`api/search` error at DEBUG): test 3.
  - NC5 (Sphinx adapter back): tests 1 and 2.
  - NC8 (shim restored) and NC9 (global retirement dropped): `test_h_retired_symbols` and
    `test_h_the_retired_list_never_shrinks`, plus collateral failures across the architecture suite.
- **My 11 mutants: 3 killed, 8 survived.**
  - Killed: R8 (Missing build output → INFO), R9 (port-in-use exit code → OK), R10 (logger named `serve_docs`
    instead of `__main__`).
  - Survived, test gaps (S-1): R1, R2, R4, R5, R11.
  - Survived, unasserted by design: R3 ("Terminated pid" → DEBUG), R6 (`--quiet` gate removed on "Killed.
    Exiting."), R7 (per-request query → INFO). R7 is worth one `caplog` assertion that no INFO record comes per
    request, since the volume argument rests on it.

## 7. Gates

- **Full suite**, repo root, no path arguments (`python3 -m pytest -q -n 4 -p no:cacheprovider -rf -rs`):
  - **1624 collected** (1613 + 8 + 3).
  - Result: **1622 passed, 2 skipped (the known two), 0 failed**, 48 subtests passed, 457.0 s.
  - Load average (1/5/15 min):

    | | time | 1 min | 5 min | 15 min |
    |---|---|---|---|---|
    | Start | 09:44:56 | 3.99 | **9.89** | 17.50 |
    | End | 09:52:34 | 56.80 | **48.99** | 34.39 |

  - I waited from about 09:26 until the 5-minute load fell to 10 or below.
  - Other agents' Sphinx and pytest runs pushed the load to about 49 during the run. All three new tests,
    including the subprocess ones, still passed: evidence that they are robust under load.
  - No `serve_docs.py` process from this worktree remained afterwards.
- **Architecture report**, base (e3a681813 + L3c) vs after: identical. 131 modules, 451/349 edges, the same 2
  SCCs, private uses 27 (22 names), 0 `PROBLEM` lines. `sphinx.util.logging` is external, so the edge count does
  not move.
- **pyflakes:** clean on `serve_docs.py` and both new test modules.
- **check_prints:** the tool is not in this repository (the author ran it from elsewhere). I did not rerun it.
  The grep for `print(` in `serve_docs.py` shows an unchanged set.

## 8. §3a fields

- The commit message has all seven fields, and the owner reference (03:06).
- "Removed: the shim (23 calls rewritten, none lost)" matches my AST match.
- "Permanent behavioural coverage … Added" correctly lists only what is tested. The narrative paragraph claims
  ERRORs for "a failed bind and an invalid build configuration", which have no test (S-1).
- "Remains" names LOG-2 (L3f) and `index_builder`'s prints.
- Suggest that "Remains" also records the S-2 level decision, if it is kept.

## Cleanup

- The worktree was removed with `git worktree remove --force`.
- The isolated mutant copy, base archive, scripts and logs were moved to `$S/trash/l3e-review-*`.
- The main checkout was not touched, apart from this mirrored review file.
- I signalled no process.

---

## Verification of fixes (revision 2)

```
Patch:    L3/L3e/patch.patch sha256 fa6d4169353d2b8b3d0cadf4a3f74cc2bc5692ea1fee8699d23e281750b7162d (verified), applied
          on 0639a9e6f + F2/patch.patch (813f16fd…). Files: tools/serve_docs.py, tests/architecture/test_architecture.py,
          tests/search/test_serve_docs_logging.py (9 tests).
Worktree: $S/cp8/l3e2-review/wt (detached); mutants in an isolated copy.
```

**Verdict: accept.**
- S-1, S-2, S-3 and R7 are resolved.
- One should-fix remains in the new test fixture (V-1): small, and safe today. Fix it before the commit, or
  record it.
- S-4, S-5 and S-6 stay notes.

| Earlier finding | Status | Evidence (re-run by me) |
|---|---|---|
| S-1 failure messages untested | **resolved** | My R1 (Cannot bind → DEBUG), R2 (config error → DEBUG), R4 (search warning removed), R5 (both "still in use" → DEBUG) and R11 (warning before `configure_process_logging`) are now all **KILLED**. The tests that kill them: `…failed_bind…`, `…invalid_build_configuration…`, `…unavailable_search_engine…`, `…port_still_in_use…[--kill/--restart]`. |
| S-2 state-file level | **resolved** | WARNING again; `test_resume_without_a_state_file_is_a_warning`; my R12 (back to DEBUG) KILLED. |
| S-3 unbounded read | **resolved** | `_Lines`: a daemon reader thread and a queue, each wait under `TIMEOUT_SECONDS`, failing with the text read so far. The child is killed in `finally` if it is still alive. |
| R7 per-request volume | **resolved** | The search-error test asserts that no INFO record is logged per request and that the query line is DEBUG; my R7/R13 (query → INFO) KILLED. |
| S-4 lsof dependency | recorded | Comment in `test_a_port_in_use…`. |

**My mutants, re-run** (`mutants.txt`; 58 tests: the logging file, F2's bind test, `test_logging_cli_and_search`,
the reload-marker tests, `test_server_shutdown`):
- 11 of 13 killed: R1, R2, R4, R5, R7, R8, R9, R10, R11, R12, R13.
- The 2 survivors are by design and unasserted: R3 ("Terminated pid" → DEBUG) and R6 (`--quiet` gate removed on
  "Killed. Exiting.").
- The AST match is re-run: 23 calls, none lost, no `debug_log` left. Levels are now INFO 13, ERROR 6, WARNING 3,
  DEBUG 1 (the state-file message moved from DEBUG to WARNING).

### Can the stubs signal a real process?

- In `test_a_port_still_in_use_after_stopping_its_listener_is_an_error`, no.
  - `_find_pids` returns `[424242]` and `_kill_pids` is replaced by `list.extend`, so `os.kill` is never reached.
  - `_wait_for_port_release` returns False, so `main` exits before the bind.
  - `main` has no other `os.kill` before that point; `_reload_listener` runs only for `--reload`.
- **V-1 (should-fix): the fixture is safe only by accident of order.**
  - `main_run` stubs nothing process-related by default.
  - `test_resume_without_a_state_file_is_a_warning` passes `--resume`, which sets `args.restart = True`. It is
    safe only because `--langs zz` makes the build configuration fail before `existing = _find_pids(args.port)`.
  - I probed this in the isolated copy. The same call with `--langs en` reaches `_find_pids(8000)` (the
    configured default port) and then `_kill_pids(...)`.
  - With the real functions, that would SIGTERM whatever listens on port 8000, for example the owner's own
    live server. The same holds for any later test that passes a valid configuration with `--resume`,
    `--restart` or `--kill`.
  - Fix: in `main_run`, stub `_find_pids` to return `[]` and make `_kill_pids` and `_reload_listener` raise
    unless a test overrides them. Process-touching collaborators are then safe by default, as the fixture's own
    comment claims ("its collaborators that touch processes or the network are replaced").
- In-process `main()` also mutates `sys.argv` (monkeypatched) and adds or removes a handler on the module logger
  in `finally`. Both are restored.

### Gates

- **Full suite, serialised** via `run-suite.sh` (lock and 5-minute load ≤ 10; R74-1):
  - **1642 collected. Result: 1640 passed, 2 skipped (the known two), 0 failed**, 50 subtests passed, 203.0 s,
    exit 0.
  - Load average (1/5/15 min): start 5.18/5.94/13.77 (10:46), end 6.64/6.20/12.19 (10:50).
- No `serve_docs.py` process of this worktree remained.
- pyflakes is clean on `serve_docs.py` and the test module.
- **Duplicate test** (code-retirement, duplicate tests): F2's `test_serve_docs_bind_failure.py` and L3e's
  `test_a_failed_bind_is_an_error_and_a_failed_exit` now test the same failure. Once both have landed, retire
  the F2 test or fold its no-traceback assertion into L3e's test.
- The §3a "Permanent behavioural coverage" line should list the six new tests, and "Remains" no longer needs an
  S-2 entry.

Cleanup: the r2 worktree was removed with `git worktree remove --force`; the copies are in `$S/trash`. No
process was signalled.

---

## Verification (revision 3)

```
Patch:    L3/L3e/patch.patch sha256 2a7b9eab44120967877f17fdd4f8550d06297579ce1baa5d0b75196f0f27da74 (verified), applied
          with `git apply --3way` on 5260af70e in my own detached worktree ($S/cp8/review-logchk/base). Files:
          tools/serve_docs.py, tests/architecture/test_architecture.py, tests/search/test_serve_docs_logging.py (10 tests),
          tests/search/test_serve_docs_bind_failure.py (deleted).
Method:   read the test module and main(); a pytest plugin of my own (killguard.py) that, for every test of the module,
          replaces os.kill (any signal other than 0 to a pid that is not a Popen child of the test) and subprocess.run
          of `lsof` with a raising probe; 3 mutants of my own in an isolated copy; --collect-only on base and patch.
```

**Verdict: accept after fixes.** V-1, the §3a corrections and the counts are confirmed. One should-fix (V3-1): the
retired F2 test asserted that no traceback is printed, and L3e's replacement does not. It is a one-line fix.

| Item | Status | Evidence (re-run by me) |
|---|---|---|
| V-1 fixture safe by default | **resolved** | `main_run` (test_serve_docs_logging.py:182–207) stubs `_find_pids` → `[]`, and `_kill_pids`/`_reload_listener` → `_refuse_signal`, which raises `_WouldSignal`. `test_main_run_signals_no_real_process` (l.210) first asserts that the stubs are in place, then runs `--langs en --resume` with `_find_pids` → `[424242]`, and expects `_WouldSignal`: main stops at `_kill_pids` (serve_docs.py l.1695). **Probe:** all 10 tests under my killguard plugin: `10 passed`, `KILLGUARD HITS: []`. No in-process test reaches a real `os.kill` or the real `lsof`. The only real signals are the banner test's SIGTERM/kill to its own Popen child. The only real `lsof` runs inside the two subprocess children (`test_a_port_in_use…`, `test_a_failed_bind…`), which pass neither `--kill`, `--restart` nor `--resume`, so they only report. In main, `_wait_for_port_release` reaches `_find_pids` through the module global, so it gets the stub as well. |
| §3a coverage list | **resolved** | "Added" names the INFO banner; the held-port, failed-bind, configuration and port-still-in-use ERRORs (the parametrized pair); the search-unavailable WARNING; the resume WARNING; the api/search ERROR; the retirement; and "In-process runs of main() can signal no real process" (V-1). |
| §3a Remains | **resolved** | It has no S-2 entry: LOG-2 (L3f), index_builder's prints, S-5 and S-6 only. |
| F2-3 duplicate test | **resolved, with V3-1** | `tests/search/test_serve_docs_bind_failure.py` is deleted, and "Removed"/"Superseded" record it. **NC18** (pre-F2 order, `super().__init__` first in `ThreadedHTTPServer.__init__`) re-run by me: **KILLED** by `test_a_failed_bind_is_an_error_and_a_failed_exit` (no "Cannot bind" record). L3e's test asserts the exit code (`FAILURE`) and the error report (exactly one ERROR after the missing-output WARNING, text `Cannot bind to 192.0.2.1:<port> — `). It also asserts more than F2 did: the level, and that nothing else is logged. It does **not** assert the absence of a traceback (V3-1). |
| Counts | **verified** | `--collect-only` on 5260af70e: **1641**. With the patch: **1650** (+10 in test_serve_docs_logging.py, −1 for the retired bind test). |

### V3-1 · should-fix · `tests/search/test_serve_docs_logging.py::test_a_failed_bind_is_an_error_and_a_failed_exit`

- F2's retired test asserted `'AttributeError' not in stderr and 'Traceback' not in stderr`. L3e's test parses only
  lines in record format (`_records`), so a traceback printed **after** the report is invisible to it. Python also
  exits with 1 (= `ExitCode.FAILURE`) on an uncaught exception.
- **My mutant V-TB** (`_logger.error("Cannot bind …"); raise` in place of `sys.exit(ExitCode.FAILURE)`): **SURVIVES**
  L3e's test. With F2's deleted test restored in the copy, the same mutant is **KILLED**. The retirement therefore
  lost one assertion of the behaviour that survives (code-retirement §4: "transfer it to the survivor").
- **My mutant V-EXC** (`exc_info=True` on the bind report): also survives. This is a minor one; a traceback on an
  expected OSError would be noise, not a correctness failure.
- **Fix:** add `assert 'Traceback' not in result.stderr, result.stderr` to the L3e test (it kills both mutants).

### Rebase to r4 (746b8a12…, on 9aa951936)

`git diff --no-index` of the r3 patch I reviewed against r4, with hunk headers and index lines ignored, shows only:
- context lines from the new base (L3c-3's `SHARED_THEME_STAGE_PREFIX` entry in place of the `debug_log` entries, and
  the `parse_process_id` import);
- the floor line (`-RETIRED_SYMBOLS_FLOOR = 54` / `+55`, previously 51/52).

No `+` or `-` line of the change itself differs. V3-1 applies to r4 unchanged.

Cleanup: worktrees removed with `git worktree remove --force`; the copies are in `$S/trash`. I signalled no process
other than one serve_docs child that my own first probe run had started and left blocked: the probe also guarded
the test's own `send_signal`; the corrected plugin allows Popen children.
