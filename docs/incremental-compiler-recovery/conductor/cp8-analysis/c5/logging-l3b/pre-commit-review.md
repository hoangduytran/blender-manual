# C5 logging L3b: pre-commit review (on origin HEAD 7d5993e13)

- **Architecture:** `../architecture-review.md` §L3b and `architecture-review.md` in this folder, both written
  before the code.
- **Where it was built:** first on 06bb78140 (worktree `l3b`), then applied to 7d5993e13 (`l3b2`). `git apply --3way`
  applied cleanly; L5's `test_architecture.py` hunks do not overlap.
- **Independence:** L3b is independent of L3a, and the two stack in either order.
- **Scope:** tests only. Nothing under `tools/`, `build_files/` or `conf.py` changes.

## 1. Complete diff read (`patch.patch`, 4 files, +210/−2)
**`tests/logging_isolation.py` (new, test helper).** It saves and restores the logging state that one test can leave
for the next (review V4).
- `snapshot()` records, for `sphinx`, each `PROJECT_LOGGER_NAMESPACES` logger and each `sphinx.<ns>` twin: the
  level, `propagate`, `disabled`, handlers and filters. It also records the root level and the owned root handlers.
- `restore()` puts all of that back. It removes only the root handlers marked `_OWNED` that were added since the
  snapshot.
- pytest's own root handlers are never touched; pytest adds and removes them around each phase.

**`tests/conftest.py`.**
- It imports `logging_isolation` after the tools path is set.
- It adds an autouse fixture, `_isolated_logging_state` (snapshot before each test, restore after it), beside the
  existing `_isolated_sphinx_translations`.

**`tests/test_logging_isolation.py` (new, 4 tests).**
- An in-process `configure_process_logging()` (with the owned handler and `BF_VERBOSE=1`), plus a real
  `sphinx.util.logging.setup`, plus a planted filter and `disabled` flag, are all undone exactly. Root level and
  handlers are restored too.
- A foreign root handler is kept.
- The fixture is active on every test.
- The L3a finding: after a Sphinx setup that is then undone, a `sphinx.*` record is neither translated nor swallowed.

**`tests/architecture/test_architecture.py`, check i (review V5).**
- `_SPHINX_LOGGING` and `_SPHINX_UTIL` are added.
- `_LoggingNames` gains `sphinx_modules`, `sphinx_get_logger` and `sphinx_root`. These cover
  `from sphinx.util.logging import getLogger [as x]`, `from sphinx.util import logging [as x]` and
  `import sphinx.util.logging [as x]`.
- It also gains `is_sphinx_get_logger` and `obtains_logger`.
- `logging_sites` gains the `exempt_logger` site kind.
- `logging_violations` reports `Logger obtained in <module::scope>, lines […]: <key> is exempt … only while it
  obtains no logger …`.
- The check-i docstring states the rule.
- New negative-control test: `test_i_an_exempted_module_that_obtains_a_logger_fails`.
  - It plants 4 exempt modules, giving 4 problems, one for each import form: a stdlib alias in `utils_maintenance`
    (the reviewer's M16 form), `getLogger as get` and `import sphinx.util.logging` in `check_source`, and a
    function-scope `from sphinx.util import logging as sl` in `reduced_manual.fixture`.
  - It also plants one non-exempt module, `resources.prepared_tree`, which gives no problem of this kind.
- No collection or ceiling changes. On the real tree the rule finds nothing: no exempted module imports `logging`.

## 2. Inventory of additions
- 1 test helper module, 1 autouse fixture, 5 tests (4 isolation tests and 1 check-i negative control), and 1 check-i
  rule.
- **Architecture report** (`arch-report-l3b2.txt`): identical to 7d5993e13's (`../L3a-r2/arch-report-l5base.txt`),
  apart from the header. Only tests changed.

## 3. Nothing superseded left behind
- Nothing is superseded. The fixture replaces no earlier mechanism: no test restored logging state before.
- pyflakes is clean on all 4 files. No debugging statement, no commented-out code, and no added line over 120
  characters.

### 3a. Code-retirement audit
```
Introduced:        tests/logging_isolation.py (snapshot/restore); conftest autouse _isolated_logging_state;
                   tests/test_logging_isolation.py (4 tests); check i: obtained-logger rule for
                   LOGGING_MAIN_EXEMPTIONS with the Sphinx getLogger forms, and its negative-control test.
Superseded:        none.
Removed:           none.
Remains, and why:  L3c, L3d; L3e after the lifecycle lane's L3c-1; L3f (ruling (b)) after L3e
                   (../architecture-review.md).
Temporary or experimental code remaining:  none.
Permanent behavioural coverage preserved:  yes; added: logging state isolation between tests, and the exemption
                   condition "while it obtains no logger" is now enforced.
Unnecessary complexity or duplication:  none. The Sphinx import forms extend the existing _LoggingNames rather
                   than adding a second walker.
```

## 4. Validation (on 7d5993e13)
1. **Full suite** (`full.txt`, on 7d5993e13): **1559 passed + 2 skipped = 1561 collected**. The base collects 1556, and
   L3b adds 5 tests; collected = passed + skipped.
   - **On 06bb78140, before the rebase, the first run had 2 failures that I could not identify**
     (`full-on-06bb78140.txt`: 2 failed, 1556 passed, 2 skipped, 1560 collected).
     - My recording command kept only the last 8 lines, which cut the `FAILED` names. That truncation was my mistake.
     - The run overlapped my L3b negative-control run and the combined-evidence runs (other worktrees).
   - **The rerun of the same tree, with the complete output kept** (`full-on-06bb78140-rerun-complete.txt`), was
     clean: 1558 passed + 2 skipped. The 7d5993e13 run was clean too.
   - So I cannot rule out an intermittent failure, under load, that L3b's fixture causes or exposes. The reviewer
     should know that. From now on, full outputs are kept whole.
2. **Negative controls** (`negative-controls.txt`, `$S/cp8/logimpl/tools/nc_l3b2.zsh`, on l3b2nc = 7d5993e13 +
   patch). All 7 fail as required, and every mutation was reverted. The run before the rebase is
   `negative-controls-on-06bb78140.txt`, with the same result.

| NC | Mutation | Result |
|---|---|---|
| NC1 | handlers not restored | 2 tests fail |
| NC2 | `sphinx` logger not in the snapshot | 2 fail |
| NC3 | owned root handler not removed | 1 fails |
| NC4 | `propagate` not restored | 1 fails |
| NC5 | fixture not autouse | the guard test fails |
| NC6 | V5 rule removed | the check-i negative control fails |
| NC7 | Sphinx `getLogger` forms not recognised | the check-i negative control fails |

3. **Combined evidence** (`combined-evidence.txt`): L3a's test-order failure is cured by L3b's fixture.
   - The tree is 06bb78140 + L3a (revision 1) + L3b, with L3a's assertion put back to `getMessage()`. The run is
     `test_mihr_paragraph_parents.py`, then the scratch test, in one process.
   - With the fixture: 21 passed.
   - With the fixture made non-autouse: the scratch test fails with `WARNING: 1 abandoned …`, as in
     `../L3a/full-run0-failed.txt`.
   - L3a revision 2 keeps the raw `msg % args` assertion anyway: it is correct with or without L3b.

## 5. Independent review
Due from the reviewer lane before commit.

## 6. Qualification
None needed: tests only.
