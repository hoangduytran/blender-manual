# CP8 C5 LOG-CHK: check i sees root logging calls and Sphinx loggers outside Sphinx

Commit 82e161cab413d6b12bd067f68819d3075f3fbd7e (parent 534c13e92).

## What it does
- Check i now treats a module-level `logging.<level>(...)` call as both configuration and use of the root logger.
- It rejects a Sphinx logger in a module outside conf's import closure.
- The docstring lists the forms the check cannot detect, among them `import logging.handlers` followed by `logging.info`, and a parameter shadowing a name, which gives a false positive.
- The review notes are pinned by tests:
  - N1: the whole `_LOGGING_ROOT_CALLS` set;
  - N2: a late, nested import;
  - R66 R5: a late, nested logger assignment.

## Evidence
- **Exact-commit run** (run-suite.sh): 0 uncommitted paths; 1681 collected = 1679 passed + 2 skipped; exit 0.
- **Negative controls:** 10 of 10 fail.
- **check_prints:** 0 / 81 / 172.
- **Timing:** the architecture-analysis figures (`timing-*.txt`) are indicative only. They were taken before R75-1 and outside measure mode.

## Open
- N4 (L3b N5): the load sensitivity of `test_runs_quickly` is not fixed here. It is mitigated by the serialised runner and by LG-1, and is tracked in §Q for S2.
- R78-3: `check_prints` resolves `manual/conf.py` under its own repository, not under the scanned root. The fix belongs in the private `.cursor` checker.

Review: `../../../audits/review-cp8-logging-logchk.md` (accept).
