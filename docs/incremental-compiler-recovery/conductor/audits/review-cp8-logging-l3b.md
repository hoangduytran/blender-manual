# Independent review: CP8 C5 logging L3b (V4 logging isolation fixture, V5 exemption condition)

```
Scope:    uncommitted L3b = $S/cp8/logimpl/L3/L3b/patch.patch (4 test files, +210/−2) on 7d5993e13
          The mirror tests/project_files/c5-logging/L3/L3b/ is byte-identical to the masters. The applied
          --name-status equals files.txt.
Verdict:  ACCEPT. No blocking finding; two notes on V5 coverage (N1, N2) and one on an untested restore (N3).
Reviewer: independent lane (cp8 l3b-review), 2026-12-20 08:00–08:45
```

## Method
- **Worktrees.** Disposable detached worktrees of 7d5993e13:
  - `$S/cp8/l3b-review/wt`, with `git apply --index patch.patch`;
  - `$S/cp8/l3b-review/base`, unpatched for the base suite run, then patched for my negative-control reruns, so
    that `wt` was never mutated during the suite runs.
- **What I read.** The full patch, `pre-commit-review.md`, `negative-controls.txt` with its driver `nc_l3b2.zsh`,
  `full-on-06bb78140.txt` (the truncated "2 failed" run) and `combined-evidence.txt`.
- **What I ran.**
  - The full suite three ways, sequentially, keeping the complete output (`--durations=15`) and the load before and
    after each run: L3b, base, L3b again, then L3b in a single process (`-p no:xdist`, which puts every test in one
    process: the strongest test for state left between tests).
  - A microbenchmark of the fixture.
  - A timing comparison of check i, base against L3b.
  - My reruns of NC1–NC7, plus 5 extra mutants.
  - 12 V5 false-positive and false-negative probes.
- **Where the outputs are.** All under `$S/cp8/l3b-review/`: `full-l3b-1.txt`, `full-base-1.txt`,
  `full-l3b-2.txt`, `full-l3b-serial.txt`, `nc-reviewer.out` and `mut/v5_mutants.{py,out}`.

## 1. The unidentified failures, and the full runs
| Run | Tree | Start → end | Load before → after (1-min average) | Result | Time |
|---|---|---|---|---|---|
| 1 | L3b | 08:02:35 → 08:07:34 | 27.4 → 16.8 | **1559 passed, 2 skipped; 1561 collected**, rc 0 | 298 s |
| base | 7d5993e13 | 08:07:37 → 08:12:42 | 16.8 → 9.9 | 1554 passed, 2 skipped; 1556 collected, rc 0 | 304 s |
| 2 | L3b | 08:12:45 → 08:18:52 | 9.8 → 33.8 | **1559 passed, 2 skipped; 1561 collected**, rc 0 | 366 s |
| serial | L3b, one process (`-p no:xdist`) | 08:19:05 → 08:31:50 | 26.6 → 9.2 | **1559 passed, 2 skipped**, rc 0 | 764 s |

- **No failure in any run.** The 2 skips are the known ones in every run. 1561 = 1556 base + 5 new tests.
- **The author's "2 failed" (`full-on-06bb78140.txt`) cannot be attributed.** The `FAILED` names were truncated, so
  the evidence is gone. I can bound it but not identify it:
  - **Timing.** The only wall-clock assertion in the unit suite is `test_architecture::test_runs_quickly` (5.0 s).
    The Conductor's own L3a run failed it at 5.1 s under load 42, and the author's run overlapped NC and
    combined-evidence runs. L3b's added check-i work is negligible: over 3 runs each, check i takes 1.89–1.93 s on
    base and 1.90–1.98 s on L3b; `logging_violations` takes 0.54–0.55 s against 0.56 s. So L3b does not
    meaningfully raise the risk of that test.
  - **Ordering or state leaked by the fixture.** Not reproduced: two xdist runs and the single-process run (every
    test in one interpreter, which maximises any state carried between tests) are clean.
  - The likeliest explanation is load timing, but the record must keep saying "unidentified" (as it does), not
    "explained".
- **Cost.**
  - `snapshot()` + `restore()` costs 41 µs per test (19 loggers; load ~26). Across 1561 tests that is about 64 ms
    for the whole suite, about 16 ms per xdist worker. That is below the noise.
  - Suite times (298 / 304 / 366 s) are dominated by machine load, which ran from 10 to 34. No overhead from the
    fixture can be resolved, which is consistent with the microbenchmark.
  - Part of the cost is that each `setLevel` clears the logging manager's cache (19 per restore); this is still
    negligible.

## 2. Restore safety
- **pytest's handlers.**
  - `restore()` touches root handlers only to remove handlers carrying the owner's `_OWNED` mark that were added
    since the snapshot.
  - pytest's `LogCaptureHandler`s (the report handler and caplog) live only on the root and carry no mark, so they
    are never removed or replaced.
  - My mutant R11, which removes all root handlers, is killed by 3 tests, including
    `test_a_foreign_root_handler_is_kept`.
- **caplog.**
  - `caplog.at_level(logger=…)` and `caplog.set_level(logger=…)` change only the named logger's level.
  - The autouse function fixture is set up before the test's requested fixtures, so it is torn down after caplog's
    finalizer. Both restore the same pre-test level, in a consistent order.
  - L3a's caplog test passes with the fixture (combined evidence: 21 passed).
- **Broader-scoped Sphinx applications.**
  - The only one is `test_mihr_rst_edit.py:54`, a module-scoped `project` fixture with a real Sphinx app.
  - pytest instantiates higher-scope fixtures before the autouse function fixture, so the snapshot already contains
    that app's `sphinx` handlers, and the restore keeps them.
  - Later per-test apps (`native()`) are undone between tests, as intended. That module passes in all four runs.
- **xdist.** The state is per process and the fixture is per test, so there is no cross-worker interaction. The
  serial run shows the same result as the 4-worker runs.
- **What is not covered** (none is touched by any test today; `grep` over tests/ finds no `logging.disable`,
  `basicConfig`, `addHandler` or `setLevel` outside the new files):
  - loggers outside `LOGGER_NAMES` (child loggers such as `translations.x`, third-party loggers);
  - the global `logging.disable` level;
  - foreign root handlers that a test adds itself.

  This is acceptable scope. The module docstring states it implicitly. Consider stating it explicitly.

## 3. The V5 rule: false positives and false negatives (`mut/v5_mutants.out`)
**Correct:**
- A stdlib `getLogger` in an exempt CLI is flagged.
- Each Sphinx form is flagged: `from sphinx.util.logging import getLogger as x`, `from sphinx.util import logging
  as x` (also at function scope), and `import sphinx.util.logging`.
- A helper module (one without `__main__`) in an exempt package is flagged. This is by design: the exemption is
  per package prefix.

**No false positive:**
- a parameter named `logging`;
- another library's `getLogger` (`structlog.getLogger`);
- `logging.getLogger` inside a docstring or comment.

On the real tree the rule finds nothing.

**False negatives** (all absent from the tree today):
- **FN4 · `logging.warning(...)` / `logging.info(...)`, the module-level functions.** They log through the root
  logger, and **they call `basicConfig()` implicitly** when the root has no handler. In an exempt CLI this is
  exactly the "obtains a logger" case V5 targets. In any non-exempt library module, it is a configuration outside
  the owner that check i's configuration rule does not see either. This is the realistic one (N1).
- **FN3** `logging.root` used as a logger; **FN5** `logging.Logger("x")`; **FN6** `logging.getLoggerClass()("x")`.
  These are rare.
- **FN1/FN2** `from sphinx import util; util.logging.getLogger` and `import sphinx.util; sphinx.util.logging.getLogger`.
  These are contrived.

## 4. Negative controls (`nc-reviewer.out`)
**Rerun by me:** NC1–NC7 all fail as required.

| NC | Result |
|---|---|
| NC1 | 2 failed |
| NC2 | 2 failed |
| NC3 | 1 failed |
| NC4 | 1 failed |
| NC5 | the guard test fails |
| NC6 | the check-i negative control fails |
| NC7 | the check-i negative control fails |

**My extra mutants:**

| Mutant | Result |
|---|---|
| R8, level not restored | killed |
| R9, filters not restored | killed |
| R10, `sphinx.<ns>` twins not in the snapshot | killed |
| R11, restore removes every root handler | killed (3 tests) |
| R12, root level not restored | **survives**: no test changes the root level (N3) |

## 5. The seven §3a fields: accurate
- **Introduced:** the helper, the fixture, 4 isolation tests and the V5 rule with its negative control are listed
  correctly.
- **Superseded / Removed:** none. Correct: no earlier mechanism restored logging state.
- **Remains:** L3c, L3d, L3e and L3f. Correct.
- **Temporary:** none. **Coverage preserved:** yes, with additions. **Duplication:** none. The Sphinx forms extend
  `_LoggingNames` rather than adding a second walker, which I confirmed.
- §4.1 states the unidentified 06bb78140 failures honestly. Keep that wording.

## Findings
- **N1 · note (should be fixed when check i is next touched).** `test_architecture.py::_LoggingNames` and
  `logging_sites`. The module-level convenience calls `logging.debug/info/warning/error/exception/critical/log(...)`
  are neither "obtains a logger" (V5) nor configuration (check i). They do both: they use the root logger, and they
  run `basicConfig()` when the root has no handler. Add them to `obtains_logger` and to the configuration sites
  outside the owner.
- **N2 · note.** The other V5 gaps (FN1–FN3, FN5, FN6) belong in check i's "Not detectable here" docstring list.
- **N3 · note.** `logging_isolation.restore` restores the root level, but no test changes it (R12 survives). Either
  plant a root-level change in `test_an_entry_point_configuration_and_a_sphinx_setup_are_undone`, or drop the line
  as unneeded.
- **N4 · note.** `tests/logging_isolation.py` imports the private `_OWNED` from `common.process_logging`.
  - This is acceptable for a test helper, since the private-use baseline covers only tools/.
  - A public name, such as `is_owned_handler()` in the owner, would avoid the coupling.
- **N5 · note: a pre-existing hazard, not L3b's.** `test_architecture::test_runs_quickly` (5.0 s) is the suite's only
  wall-clock unit assertion. It fails under load around 40, as in the Conductor's L3a run. Consider recording it
  as load-sensitive, or giving it a load-aware budget, so that a timing failure is never confused with a
  regression.

## Verdict
**ACCEPT.** The fixture is safe for pytest's handlers, caplog, module-scoped Sphinx applications and xdist. It cost
nothing measurable, and it produced no failure in two parallel runs and one single-process run. V5 works for the
stated forms. N1–N5 are notes, with N1 recommended for the next check-i increment.
