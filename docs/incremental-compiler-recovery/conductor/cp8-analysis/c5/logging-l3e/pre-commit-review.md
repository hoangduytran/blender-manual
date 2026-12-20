# C5 logging L3e: pre-commit review

## Revision 5: the review's V3-1, on e980f5a5c (L3c-3 pushed; same code tree as 9aa951936)
- **V3-1:** `test_a_failed_bind_is_an_error_and_a_failed_exit` asserts `'Traceback' not in result.stderr`.
  - The reviewer's mutants are now NC19 (V-TB: log, then `raise`) and NC20 (V-EXC: `exc_info=exc` on the report).
  - Both fail on the new assertion: the traceback appears in stderr.
- **Negative controls:** 20 of 20 fail (`e6nc`), and every mutation was reverted.
- **Patch:** `git diff HEAD`, 4 files, +339/−78. **Collected:** base 1663 (`base-collect.txt`), minus F2's test,
  plus 10, gives 1672. **Architecture report:** no PROBLEM line. RETIRED floor 55, as in revision 4.
- **check_prints (auditor R78-2).** All four increments were rescanned with one checker,
  `.cursor/skills/translation-workflow/check_prints.py`, from the main checkout. `../check_prints_record.zsh` writes
  a header into each record: root, HEAD, uncommitted count and the checker's sha256. Each scan ran from the
  worktree root with explicit paths `tools build_files manual/conf.py`.

  | Tree (worktree) | Record | ERROR | WARN | legitimate |
  |---|---|---|---|---|
  | e980f5a5c, clean (`basee980`) | `L3e/check_prints-base-e980f5a5c.txt` | 28 | 83 | 172 |
  | + L3e (`e6`) | `L3e/check_prints-L3e.txt` | 4 | 83 | 172 |
  | + L3f (`f5`) | `L3f/check_prints-L3f.txt` | 0 | 81 | 172 |
  | + LOG-CHK (`chk4`) | `LOG-CHK/check_prints-LOG-CHK.txt` | 0 | 81 | 172 |
  | + L3g (`g4`) | `L3g/check_prints-L3g.txt` | 0 | 81 | 172 |

  **Why the reviewer saw 28/83/172 on the stack.** With no path arguments, the checker scans its defaults under
  its own repository, which `_find_repo_root(Path(__file__))` resolves to the main checkout, whatever the working
  directory. So the run scanned the main checkout at e980f5a5c, which is the base.
  - `L3g/check_prints-L3g-checker-defaults.txt` (run in `g4` without paths) and
    `L3g/check_prints-main-checkout-defaults.txt` are identical to the clean-base scan, apart from the path
    prefix.
  - The 28 errors are the base's: in `serve_docs`, the `debug_log` definition and its 23 calls (24), which L3e
    retires; and `index_builder`'s 4 prints, which L3f converts. This confirms the auditor's reading. None is
    a real error in the stack.
  - **A caveat for every run:** the checker always computes the Sphinx side from its own repository's
    `manual/conf.py` import closure, not from the scanned tree's. Here the two have the same code tree (e980f5a5c).
  - My earlier records passed `conf.py`, which does not exist at the root and was silently skipped. The figures
    are the same with `manual/conf.py`.


## Revision 4: rebased onto L3c-3 (9aa951936; first applied on 0ab5f056d, which has the same code tree)
- **Base:** 9aa951936 = L3c-3, on C5e-1 7bc5d4d18 + da7a8a307. `patch.patch` is `git diff HEAD` (4 files, +336/−78),
  made in `l3e5` on 0ab5f056d. `git diff 0ab5f056d 9aa951936 -- tools tests build_files conf.py` is empty, and the
  whole stack applies to 9aa951936 (`stack9aa`).
- **serve_docs merge:** `tools/serve_docs.py` merged cleanly with C5e-1's `_find_pids`/`_reload_listener` edits
  (`parse_process_id`). L3e changes neither function; the V-1 fixture replaces both.
- **RETIRED_SYMBOLS:** this was the one conflict. C5e-1 and L3c-3 added `_record_page_writes`,
  `serve_docs::_process_id` and `SHARED_THEME_STAGE_PREFIX` (floor 54), and L3e adds the global `debug_log`. Both
  sets are kept, and the floor is now **55**.
- **Collected:** parent 1663 (`base-collect.txt`), minus F2's bind test, plus L3e's 10, gives **1672**. This matches
  `pytest --collect-only` in `l3e5`.
- **Negative controls:** 18 of 18 fail again (`l3e5nc`). Focused tests: 99 passed (architecture, serve_docs logging,
  reload-marker lifecycle).
- **check_prints:** 4/83/172. **Architecture report:** no PROBLEM line.
- **Full suite:** the Conductor runs the exact-commit suite. Revision 3's run is in `full.txt` (1648 + 2 = 1650 on
  5260af70e).

## Revision 3: rebased onto 5260af70e (F2 committed), with the review's V-1, §3a and F2-3
- **Base:** 5260af70e (F2 on c9408b06f). `patch.patch` is `git diff HEAD` (4 files, +336/−78). It applied cleanly;
  L3c-2 (60780cfae) shares no file with L3e.
- **V-1:** the `main_run` fixture now replaces `_find_pids` (no listener), and `_kill_pids` and `_reload_listener`
  (they raise `_WouldSignal`) by default, so no test, in any order, can signal a real process.
  `test_main_run_signals_no_real_process` first asserts that the replacements are in place, then runs
  `--langs en --resume` with a found listener and expects `_WouldSignal`. NC17 removes the replacements, and the
  test fails at that first assertion, before `main()` runs, so nothing is signalled.
- **§3a:** the block below lists the six revision 2 tests and the V-1 test. "Remains" has no S-2 entry.
- **F2-3:** F2's `tests/search/test_serve_docs_bind_failure.py` is retired here. L3e's bind test covers the same
  case, asserts the ERROR record, and needs no `BF_VERBOSE`. NC18 restores the pre-F2 constructor order, and
  L3e's bind test fails, so F2's fix stays guarded.
- **Negative controls:** 18 of 18 fail as required, and every mutation was reverted.
- **Full suite:** through `run-suite.sh` (R74-1/R75-1); see §4.

## Revision 2: rebased onto 0639a9e6f + F2, and the review's fixes (`review-logl3e.md`: accept after fixes)
- **Base now:** 0639a9e6f (L3c and L3d are in it) + F2 (`../F2/patch.patch`, staged in the worktree index). The
  `--3way` application of the earlier L3e patch onto 0639a9e6f was clean.
  - F2 is the Conductor's ruling (a): the review's bind case exposed a pre-existing `AttributeError` in
    `ThreadedHTTPServer.server_close`, which F2 fixes in its own increment. L3e is stacked on it.
  - `patch.patch` (3 files, +314/−33) is the L3e diff alone, on top of 0639a9e6f + F2.
- **S-1, the untested failure messages.** Six new tests, all in `tests/search/test_serve_docs_logging.py`:
  - a real failed bind (`--host 192.0.2.1`, a subprocess, skipped if that address is assignable): exit
    `FAILURE`, then the missing-output WARNING, then one ERROR starting "Cannot bind to 192.0.2.1:<port> — ";
  - in-process runs of `main()`, where `configure_process_logging` is recorded instead of run, and
    `_find_pids`/`_kill_pids`/`_wait_for_port_release` are stubs, so no real process is signalled:
    - an invalid build configuration (`--langs zz`): exit `CONFIGURATION_ERROR`, one ERROR, after configuration;
    - the search-unavailable WARNING: exactly one, and it comes right after the configuration call (kills R4 and
      R11);
    - "Port … still in use; aborting." after `--kill` and after `--restart`: one ERROR each, exit `FAILURE`
      (kills R5).
  - The reviewer's mutants R1, R2, R4, R5 and R11 are now NC10–NC14, and each fails.
- **S-2.** "No state file found … using current defaults." under `--resume` is back to WARNING, its level before
  the shim (1a0b50593). New test; NC15.
- **Notes:**
  - **S-3:** test 1 reads stderr through a reader thread, and every wait has a deadline (`_Lines.until`). A child
    that neither prints the banner nor exits fails the test instead of hanging.
  - **R7:** the search-error test asserts that a request logs no INFO record, and that the query line is DEBUG.
    NC16 (query at INFO) fails it.
  - **S-4:** the held-port test now says, in a comment, that it relies on `lsof`; without it the bind-failure
    path would be taken.
  - **S-5**, recorded, not changed: under `make liveall` the launcher prints its own "Live-reload is on …" and
    "Press Ctrl-C to stop." on stdout, while serve_docs prints its banner, including those two lines, on stderr.
    It is cosmetic, and it was the same before the shim.
  - **S-6**, recorded, for the benchmark owner: `tests/manual_warm_benchmark.py:737` counts `'WARNING:'` and
    `'ERROR:'`, which `LOG_FORMAT` records do not contain. This predates L3e (L2's format), and L3e does not make
    it worse.
- **Unchanged since revision 1:** the 23-call AST match, levels apart from S-2 (now INFO 13, ERROR 6, WARNING 3,
  DEBUG 1), exit codes, `--quiet` gates and the global `debug_log` retirement.
- **Results:**
  - Negative controls: 16 of 16 fail as required.
  - Full suite: see §4.
  - Revision 1's run on d8c2bdacb + L3c is kept as `full-on-d8c2bdacb.txt`.
  - L3f's patch still applies to this L3e (`git apply --check`).

## Revision 1 (below; levels and tests as amended above)

- **Architecture:** `architecture-review.md` in this folder, written before the code, and `../architecture-review.md`
  §L3e.
- **Base:** d8c2bdacb, which contains L3c-1, plus the L3c patch as revised after its review. That patch is
  `l3c-base.patch` here (sha256 `bc72eb2d…`), staged in the worktree index. `patch.patch` is the L3e diff alone, on top
  of it.
  - **Stacked, not side by side.** L3c and L3e both edit `RETIRED_SYMBOLS` and its floor, so side by side they would
    conflict on the floor line.
  - Stacked, `debug_log` can be retired globally.
  - L3e must be committed after L3c. If L3c changes again, L3e is re-applied onto it and re-validated.

## 1. Complete diff read (`patch.patch`, 3 files, +186/−33)
**`tools/serve_docs.py`**
- `import logging`. `_logger = logging.getLogger(__name__)` replaces the Sphinx adapter (`sphinx.util.logging`); a
  comment gives the reason: not Sphinx side, check i, LR-1. The `debug_log` shim is deleted.
- **The 23 shim calls**, from the inventory in the architecture record, become `_logger` calls with the same format
  string and the same arguments. `shim-call-match.txt` matches them on the AST: 23 in, none lost; INFO 13, ERROR 6,
  WARNING 2, DEBUG 2.
  - **INFO:** the banner ("Serving …", the language URLs, "Search: …", "Live-reload on", "Press Ctrl-C", "Thread
    pool", the PO-watcher stage line), "Terminated pid", "Killed. Exiting.", "No process listening", "Shutting down."
    and the build/html fallback hint.
  - **WARNING:** "Missing build output for: …" and "PO search engine not available".
  - **ERROR:**
    - `serve_docs: <BuildConfigError>`, which exits with `CONFIGURATION_ERROR`;
    - "Port %s still in use; aborting." ×2 and "Port %s is already in use. Use --kill or --restart.", which exit
      with `FAILURE`;
    - "Cannot bind to …", which exits with `FAILURE`;
    - "api/search error: %s", now with `exc_info`.
  - **DEBUG:** the per-request "api/search query=…" line and the state-file fallback.
- **The newlines.** The leading `\n` of "Serving …" and "Shutting down." and the trailing `\n` of "Press Ctrl-C to
  stop." are dropped. Inside a `LOG_FORMAT` record they left the prefix alone on a line, or an empty line.
- **The import-time "PO search engine not available"** is kept in `_SEARCH_IMPORT_ERROR` and logged as a WARNING in
  `main`, right after `configure_process_logging()`. At import time there is no handler yet. `_SEARCH_AVAILABLE` is
  unchanged.
- **Unchanged:** every exit code, every `--quiet` gate and the control flow. L3c-1's two reload-marker records are
  not touched, but their logger name changes with the module's logger, from `sphinx.__main__` to `__main__`.

**`tests/architecture/test_architecture.py`**
- `RETIRED_SYMBOLS` gains a global `debug_log` entry, with a comment, owned by `serve_docs`. L3c's four qualified
  entries stay, because the floor only rises.
- `RETIRED_SYMBOLS_FLOOR` goes from 51 to 52.

**`tests/search/test_serve_docs_logging.py`** (new, 3 tests)
- **The banner.** The real `serve_docs.py` runs as a subprocess, as `make` runs it: without `PYTHONPATH` or
  `BF_VERBOSE`, on `tmp_path` as the build root, with `--langs en`, a free port and `--stage6-external-watch` (no PO
  watcher).
  - It reads stderr up to "Press Ctrl-C to stop.", then sends SIGTERM.
  - It asserts the exact `__main__` records: the WARNING for missing output, 7 INFO banner lines and INFO
    "Shutting down.".
  - stdout is empty and the exit code is 0.
- **A held port.** A test socket holds the port. The test asserts exactly one ERROR, "Port … is already in use. Use
  --kill or --restart.", exit `ExitCode.FAILURE`, and an empty stdout.
- **A failed search request**, in-process. `DocsHandler` runs on port 0 with `serving=None`. `load_index_for` and
  `run_parallel_search` are replaced by a generator that raises.
  - The client's event is unchanged: `{"error": …, "done": true, "total": 0}`.
  - The module's logger gets exactly one record at WARNING or above: an ERROR whose `exc_info` is the raised
    exception.

## 2. Inventory of additions
- **Architecture report:** identical to the base (`arch-report-base-l3c2.txt` against `arch-report-l3e.txt`). The
  `sphinx` import was external, so no module edge changes.
- **Parsers:** a grep of `tools`, `tests`, `build_files`, the Makefile and `make.bat` for every changed text finds no
  reader. The only hits are plan documents and earlier qualification evidence. `tests/conductor/test_bench_txn.py:183`
  matches "still in use", but it is about `bench_txn`'s own message.
- **Volume:** with BF_VERBOSE unset, one server start prints 6 + N INFO lines for N languages (7 here, with 1
  language). Requests and saves print nothing new.

## 3. Nothing superseded left behind
- **check_prints** (`.cursor` checker, `--all`, absolute paths):
  - base (d8c2bdacb + L3c): 24 ERROR / 93 WARN / 171;
  - L3e: **0** / 93 / 171.
  - The 24 removed are exactly serve_docs's wrapper (1) and calls (23).
  - **Correction to the L3c review:** its 24 remaining errors were all serve_docs's. The four `index_builder` prints
    (N5) are among the 93 WARNs, not the errors.
- `grep -rn debug_log tools build_files`: nothing.
- pyflakes is clean on the changed files. No added line is over 120 characters, and there is no debugging statement
  or commented-out code.

### 3a. Code-retirement audit (revision 3; it replaces the revision 1 block)
```
Introduced:        serve_docs stdlib logger; INFO banner and lifecycle records; WARNING missing-output, search-
                   unavailable and resume-without-state records; ERROR port, bind, configuration, still-in-use and
                   api/search (exc_info) records; _SEARCH_IMPORT_ERROR (reported after configuration); RETIRED global
                   debug_log (floor 55 on 9aa951936); tests/search/test_serve_docs_logging.py (10 tests).
Superseded:        serve_docs's debug_log shim and the Sphinx adapter it used; the import-time report of a missing
                   search engine; the leading/trailing newlines in three messages; F2's bind test
                   (tests/search/test_serve_docs_bind_failure.py), whose case L3e's bind test covers with the ERROR
                   record and without BF_VERBOSE (review F2-3).
Removed:           the debug_log definition (its 23 calls rewritten, none lost); the sphinx.util.logging import;
                   tests/search/test_serve_docs_bind_failure.py (F2-3; F2's ownership-order fix stays guarded: NC18
                   restores the old order and L3e's bind test fails).
Remains, and why:  LOG-2 by ruling (b) (L3f); index_builder's 4 print() calls (L3f); the launcher's duplicate
                   "Press Ctrl-C" (S-5, cosmetic); manual_warm_benchmark's 'WARNING:' count (S-6, benchmark owner).
Temporary or experimental code remaining:  none.
Permanent behavioural coverage preserved:  yes. Revision 1: the banner at INFO in the process format, the held-port
                   ERROR and exit code, the api/search ERROR with its traceback and unchanged client event (and, since
                   revision 2, no INFO record per request), and the global retirement (check h). The six tests of
                   revision 2 (review S-1, S-2):
                   1. test_a_failed_bind_is_an_error_and_a_failed_exit
                   2. test_an_invalid_build_configuration_is_an_error
                   3. test_an_unavailable_search_engine_is_one_warning_after_the_configuration
                   4. test_a_port_still_in_use_after_stopping_its_listener_is_an_error[--kill]
                   5. test_a_port_still_in_use_after_stopping_its_listener_is_an_error[--restart]
                   6. test_resume_without_a_state_file_is_a_warning
                   Revision 3 (review V-1): test_main_run_signals_no_real_process.
Unnecessary complexity or duplication:  reduced: the last of the five debug_log shims is gone, and the duplicated
                   bind test with it (F2-3).
```

## 4. Validation
1. **Full suite, revision 3** (`full.txt`, run by `$S/cp8/run-suite.sh`): **1648 passed + 2 skipped = 1650 collected**, exit 0, in
   205 s. HEAD is 5260af70e, with 4 uncommitted paths, which are the L3e patch. The base 5260af70e collects 1641
   (`base-collect.txt`); L3e adds 10 tests and retires F2's 1, giving 1650. Load (1, 5, 15 min): 5.98/6.11/8.95
   before, 8.94/7.21/8.75 after.
   - Revision 2, on 0639a9e6f + F2: 1640 passed + 2 skipped = 1642, exit 0 (`full-rev2-on-0639a9e6f-F2.txt`).
   The base (0639a9e6f + F2) collects 1633; the 9 new L3e tests make up the difference. The 5-minute load was 9.83
   at the start and 60.16 at the end, because other lanes' runs started during it. This run predates the shared
   suite lock (auditor R74-1).
   - Revision 1, on d8c2bdacb + L3c: 1622 passed + 2 skipped = 1624, exit 0 (`full-on-d8c2bdacb.txt`).
2. **Negative controls** (`negative-controls.txt`, with the complete pytest output of each; `nc_l3e.zsh`; on l3enc =
   d8c2bdacb + L3c + this patch). All 9 fail as required, and every mutation was reverted:

| NC | Mutation | Fails |
|---|---|---|
| NC1 | banner at DEBUG | the banner test |
| NC2 | port in use at DEBUG | the held-port test |
| NC3 | `exc_info` dropped from `api/search error` | the search test |
| NC4 | `api/search error` at DEBUG | the search test |
| NC5 | the Sphinx adapter back (`sphinx.__main__`) | the banner and held-port tests |
| NC6 | the leading `\n` back | the banner test |
| NC7 | "Shutting down." at DEBUG | the banner test |
| NC8 | a `debug_log` shim restored | check h |
| NC9 | the global retirement dropped | check h (floor) |

3. **Qualification.** No Reduced Manual run.
   - The subprocess test is a real server start, so the banner volume is measured there: 7 INFO lines and 1 WARNING
     for one language on an empty build root.
   - No line is added per request or per save, so save latency is not on this path.
   - The Conductor's soak can confirm the banner in the logs (`grep 'Serving Blender manual'`).

## 5. Independent review
Due before commit. Points to check:
- the 23 calls against the inventory (auditor R65), on the AST;
- the levels against the architecture record;
- that no exit code or `--quiet` gate changed;
- the logger-name change for L3c-1's records.

## Correction (reviewer V1): check_prints figures
`check_prints` classifies the Sphinx side only when run from the worktree root. Run from there, the figures are 28 → 4 errors (the 4 left are index_builder's prints, retired in L3f), from the worktree roots (`check_prints-root-*.txt`), not 24 → 0. The L3c review's N5 count was right; my earlier "correction" of it was wrong. The removed set (the delta) is unchanged.
