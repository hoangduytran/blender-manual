# Architecture review: C6E-N5 (base d97a5c820) — test-only

- DEFERRED-MAINTENANCE C6E-N5: the `fresh_interpreter` + `xfail` refusal (UsageError) stops the whole collection,
  even when the offending test is deselected.
- Change (tests/fresh_interpreter.py only): the refusal moves from `pytest_collection_modifyitems` (which runs
  before or beside the deselecting hooks) to `pytest_collection_finish`, which sees `session.items`, the final
  selection. The refusal itself, its message and its exit status (4, usage) are unchanged.
- Why not a per-test failure instead: a failure raised in the test's own setup would be judged by its xfail marker
  (reported XFAIL), hiding the refusal; a usage error cannot be absorbed that way.
- No production change.
