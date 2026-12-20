# CP8 C5 logging L3a (8383c8cb3): abandoned-scratch removal failures are logged

`common.scratch.discard_abandoned_scratch` used to print two lines to stderr when an abandoned scratch folder could not be removed. They are now records of the `sphinx.common.scratch` logger:
- one record per folder that could not be removed, carrying the exception (`exc_info`);
- one summary record with the count.

**Why INFO.** Both records are INFO (Conductor ruling on review S1). A cleanup report must not fail a `-W` Sphinx build once L3c-2 runs the sweep inside Sphinx. The test `test_a_sweep_failure_inside_a_sphinx_build_never_fails_dash_w` holds this.

**Import cost.** `common.scratch` now imports `sphinx.util.logging` at module level: about 19 ms becomes about 40 ms (`import-cost.txt`, L3-R6).

**Records**
- `logging-l3-architecture-review.md`, `pre-commit-review.md`, `commit-message.txt`, `files.txt`
- `negative-controls.txt`: 7 of 7 fail as required
- `full.txt`, `arch-report-*`, `check_prints-*`
- Independent review: `../../../audits/review-cp8-logging-l3a.md`, accepted; S1 settled as INFO.
- `8383c8cb3-exact.txt`: the exact-commit suite.
  - First run, at load 42: 1 failed, `test_runs_quickly` at 5.12 s against its 5.0 s limit. This was load, not the change (auditor R66-1).
  - Rerun at load 11: 1556 passed, 2 skipped, 1558 collected.
