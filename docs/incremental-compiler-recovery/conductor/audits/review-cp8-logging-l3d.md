# Independent review: CP8 C5 logging L3d (failed-batch tracebacks; upkeep failures as warnings)

```
Scope:    patch tests/project_files/c5-logging/L3/L3d/patch.patch, sha256 f7bb5cc59e0be6a9…1f853.
          The master copy in $S/cp8/logimpl/L3/L3d/ is identical. It was written on d8c2bdacb and applied
          with --3way, cleanly, to e3a681813, which adds only R66-1 (test_architecture.py) and docs.
          Files: tools/livehtml/watcher.py, tools/livehtml/maintenance.py, tests/livehtml/test_watcher.py.
Reviewer: independent lane. I worked in a fresh detached worktree, $S/cp8/l3d-review/wt, removed at the end.
          I did not use the author's nc_l3d.zsh; I re-implemented its 8 controls and added 9 mutants.
Verdict:  ACCEPT. No blocking or should-fix finding; four notes, none needing action in L3d.
```

## 1. Contract lines unchanged; each failure counted once
- **The contract line is unchanged.** `print(f'{FAILED_BATCH_MESSAGE}{error}', flush=True)` keeps the same
  text on stdout. For background failures, `{error}` is now an exception object, but `str(exc)` gives
  exactly the string that `step` used to return, so the line is byte-identical.
- **Parsers.**
  - `manual_warm_benchmark.watcher_failures` counts lines that contain `'STAGE6 failed batch'`.
  - `manual_shared_acceptance.py:316` only asserts `"failed batch" in log`, which is presence, not a count.
- **The new record cannot match either parser.** Its message is `'Batch error traceback (%s)'` with the
  exception's type name. It goes to stderr in the format `common.process_logging.LOG_FORMAT`. Neither
  the message nor the logger name contains "failed batch".
- **The traceback text adds frame source lines and the exception text.** These could match only if an
  exception message itself contained the contract text. No code raises with `FAILED_BATCH_MESSAGE`; the
  text appears only in the one print.
- **Other readers.** I grepped every `STAGE6` reader in tests, tests/conductor and the docs evidence
  scripts. They all match other markers: batch started/complete, render acknowledged, resources, and
  native discovery. None counts failed batches.
- **Tests.** `test_the_merged_log_parser_still_counts_each_failure_once` checks the count with a formatted
  record that includes its traceback. NC6 and my R6 (contract text in the record) are both killed by it.
- **No double report.** Foreground failures now call `_print_failed_batch` only, with no second
  increment. My R1 (calling `_report_failed_batch` there, which counts twice) is killed by 3 existing
  failure-recovery tests.

## 2. Counter order
- **The order matches the base:** count, then abandon, then report.
  - Foreground: `counters += 1`, then `snapshots.abandon(...)`, then `_print_failed_batch(exc)`.
  - Maintenance paths: `_report_failed_batch` counts, then prints.
- **When `abandon` raises,** the exception propagates before any report, exactly as in the base, and the
  failure is already counted. `test_a_failure_is_counted_even_when_abandoning_its_snapshots_raises` pins
  this. NC8 (counter after abandon) and my R2 (report before abandon) are both killed.

## 3. `SearchMaintenance.step` now returns exceptions
- **Producers.** `step` appends `exc` only in its `except` branch. `barrier()` returns `step(...)`.
  `close()` discards the result, as its documentation says. No other branch appends anything, so the
  returned list never mixes types.
- **Consumers.** I grepped tools and tests. There are exactly three, all in `watcher.Coordinator`, and all
  pass each element to `_report_failed_batch`:
  - `poll_maintenance` (`for error in self.maintenance.step(...)`);
  - `close()` (`barrier()`);
  - the batch path (`barrier()` before render inputs change).
- `_report_failed_batch` formats `{error}` (`str`), passes `type(error).__name__` and passes
  `exc_info=error`. All of these are valid for an exception.
- No test or tool consumed the old strings.
- Tests: NC3 (returning `str(exc)` again) and R5 (dropping background errors in `poll_maintenance`) are
  both killed.

## 4. Logger choice and configuration
- **Never inside Sphinx.** `livehtml.watcher` is imported only by `tools/launcher.py:533`, inside the
  live-command path, and nowhere in build_files or `manual/conf.py`. Check i's own computation
  (`sphinx_side_modules`) gives `livehtml.watcher` = False and `livehtml.maintenance` = False. A stdlib
  logger is therefore the correct choice, and no `-W` concern can arise.
- **Configuration.** `livehtml` is one of `project_logger_namespaces`. Configuration happens once, in
  `launcher.py:530` (`configure_process_logging()`), before the import at line 533.
- **Nothing is configured at import.** My R8 (a `logging.basicConfig()` at watcher import) is killed by
  check i (`test_i_logging`, `test_i_a_stdlib_logger_inside_sphinx_fails`, and the entry-point test).
- **Check i and the report.**
  - `logging_violations` and `all_violations` are both `[]`.
  - The architecture report is identical to the author's l3d and l3dbase reports, apart from their
    header line.
  - pyflakes is clean on all 3 files. `os`, `ENV_MIHR_SYNC_FIND` and `ENV_FLAG_ON` are still used
    (watcher.py lines 674 and 1381), so removing the gate leaves no unused import.

## 5. The removed upkeep line
- **No reader.** `git grep -i upkeep` over `*.py`, `*.sh`, `*.zsh`, `*.js` and Makefile finds only the new
  test and unrelated docstrings. Nothing finds `STAGE6 after-batch`, including the find-replace repo.
- **The soak tool is unaffected.** `tests/conductor/soak.py` matches `LiveHTML environment Git compaction
  (\w+): {...}`, the success line of the compaction, not the failure line.
- The failure now goes to stderr as a WARNING with its traceback. The batch still completes, and the
  test asserts `STAGE6 batch complete` and that no `upkeep` text appears on stdout.

## 6. Negative controls and mutants
Each ran on BatchFailureLoggingTests and the whole of `test_watcher`, plus
`tests/test_manual_warm_benchmark.py` for NC6 and `tests/architecture` for R7 and R8. Files were restored
after every mutant, and I checked the staged diff afterwards.

| Mutant | Result |
|---|---|
| NC1 traceback gated on synchronized Find again | KILLED |
| NC2 exc_info dropped from the batch record | KILLED |
| NC3 maintenance returns `str(exc)` again | KILLED |
| NC4 upkeep back to a stdout STAGE6 line | KILLED |
| NC5 upkeep record at DEBUG | KILLED |
| NC6 record repeats the contract text | KILLED |
| NC7 contract line dropped | KILLED |
| NC8 counter after abandon | KILLED |
| R1 foreground failure counted twice | KILLED (3 existing recovery tests) |
| R2 report before abandon | KILLED |
| R3 upkeep warning without traceback | KILLED |
| R4 batch record at WARNING | KILLED |
| R5 `poll_maintenance` drops background errors | KILLED |
| R6 record message carries `FAILED_BATCH_MESSAGE` + error | KILLED |
| R7 `sphinx.util.logging` logger in the watcher | SURVIVED (N1) |
| R8 `logging.basicConfig()` at watcher import | KILLED (check i) |
| R9 a superseded publication's exception reported too | SURVIVED (N2) |

## 7. Full suite
- **Load:** the run started at 09:29:47 GMT with a 5-minute load of **9.85** (1-minute 2.53). I waited for
  the 5-minute load to drop to ≤ 10 first. Other sessions raised it to 39.6 by the end (09:36:47).
- **Result:** **1616 passed, 2 skipped** (the matrix opt-in and the re-wrap skip), 0 failed, exit 0,
  419.2 s.
- **Collected: 1618** (1613 + 5 new tests).
- The author's run was at load 17, above the threshold. This run supersedes it on that point.

## 8. Records (§3a)
- `commit-message.txt` and `pre-commit-review.md` carry all seven fields.
- What they say matches the code: the single print-and-log routine, the removed `traceback.print_exc` and
  its import, the removed upkeep print, `str(exc)` replaced by the exception, the 5 tests, and the counter
  order kept.
- "Remains" names serve_docs (L3e), LOG-2 (L3f), the watcher's other non-contract prints, and the contract
  markers (L7).

## Findings
| ID | Severity | Where | Note |
|---|---|---|---|
| N1 | note | `tests/architecture` check i | Check i does not reject a **Sphinx** logger in code outside Sphinx (R7 survives). LR-1 says such code uses `logging.getLogger`. L3d complies, so this is a gap in the checker, not in L3d. It belongs with the open check-i items (the L3b review's N1 and N2). |
| N2 | note | `SearchMaintenance.step` | Dropping a superseded update's exception is not pinned by a test (R9 survives). The behaviour is unchanged by L3d; only the element type changed. |
| N3 | note | `SearchMaintenance.step` | A publication that returns `completed is False` blocks its language but reports nothing: no failed-batch line, no record. This predates L3d and is outside its scope (exceptions only). It may deserve a WARNING in a later logging step. |
| N4 | note | `_print_failed_batch` | The ERROR record goes to stderr and the contract line to stdout, so the two streams interleave only in merged logs. The print is flushed before the record, so in a merged stream the line comes first. No parser depends on adjacency. |

No conflicting instruction and no architectural blocker were found.

## Verdict
**ACCEPT.**
- The contract line and the one-count-per-failure property hold for both parsers.
- The counter order matches the base, including when `abandon` raises.
- All three consumers of `step` handle exceptions.
- The watcher's stdlib logger is correct, because the module never runs inside Sphinx, and the
  configuration stays in the launcher entry point.
- Nothing read the removed upkeep line.
- All 8 author controls are killed, and 7 of my 9 mutants. The 2 survivors are gaps that predate L3d
  (N1, N2).
- Full suite: 1616 passed, 2 skipped, 1618 collected, started at a 5-minute load of 9.85.

Reviewer artefacts (scratch): `$S/cp8/l3d-review/{mut.py,mut.txt,full.txt,arch-l3d.txt}`.
