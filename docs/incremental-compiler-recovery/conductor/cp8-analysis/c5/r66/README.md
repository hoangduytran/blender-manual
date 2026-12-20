# CP8 R66-1 (990e5614a): the architecture analysis walks each module once

**Problem (auditor R66-1).** `test_runs_quickly` failed under load. On a quiet machine the analysis takes about 1.9–2.0 s against its 5.0 s limit. Every module was already parsed only once, but the checks walked each module's syntax tree about 14 times per run.

**Change.**
- `build_graph` now makes one walk per module and fills three fields:
  - `Graph.nodes`: the module's nodes, in `ast.walk` order;
  - `Graph.docstrings`: its docstrings;
  - `Graph.reads`: the result of `module_reads`, cached for that graph only.
- The checks read these fields instead of walking the tree again. One exception: the small `_bound_names` walk over package `__init__` modules still runs.
- No check's logic, allowlist or ceiling changed. `TIME_LIMIT_SECONDS` stays at 5.0.

**Evidence.**
- The architecture report is byte-identical to the base (`report-*.txt`). Every check's result is identical (`compare.*`).
- The reviewer also compared all 19 analysis functions on the real tree and on a planted tree, and found them identical.
- Mutants: the author's 4 were killed; the reviewer killed 4 more, and 2 survived. The survivors expose test gaps that predate R66; the review records them.
- Time, at a quiet 5-minute load of about 9.3–9.9: median 1.895 s → 0.994 s, a 47.5 % reduction (reviewer). The author measured 44.8 %.

**Records.**
- `architecture-review.md`, `pre-commit-review.md`, `commit-message.txt`, `files.txt`.
- Profiles and prototype: `cprofile-loaded.txt`, `counts-*`, `r66_profile.py`, `r66_trim_prototype.py`, `prototype-quiet.txt`, `timing-quiet.txt`, `quiet-load.txt`.
- Independent review: `../../../audits/review-cp8-r66.md`, accepted. Its note N3 led to a correction in the commit message before the commit.
- `990e5614a-exact.txt`: the exact-commit suite, started at load 8.4. 1611 passed, 2 skipped, 1613 collected.
