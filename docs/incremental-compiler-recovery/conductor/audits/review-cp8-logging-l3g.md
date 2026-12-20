# Independent review: CP8 C5 logging L3g (a held search publication is a WARNING)

```
Scope:    L3/L3g/patch.patch sha256 4a0f02b5a115c5117b1fdcd71544f201ba677c29b58251abc040b87e75efe92d (verified), on
          5260af70e + L3e r3 + L3f r3 + LOG-CHK (3ebe0246…), all applied with `git apply --3way` in my own worktree
          $S/cp8/review-logchk/wt. Files: tools/livehtml/maintenance.py, tests/livehtml/test_maintenance_logging.py (new,
          3 tests).
Method:   read SearchMaintenance.step/barrier/close, Coordinator.publish_search and poll_maintenance (watcher.py),
          IncrementalCompiler cache persist() (every `return False`); grep for consumers of the message and of
          WARNING lines; `sphinx_side_modules` membership; the author's 5 negative controls re-implemented, plus 7
          mutants of my own, run against the new tests, test_architecture.py and tests/livehtml/test_watcher.py; the
          architecture report and check_prints from the worktree root; the full-stack suite (see review-logchk.md §5).
```

## Verdict

**Accept after fixes.** It is correct, minimal, and in line with the architecture:
- the stdlib logger is right for `livehtml.maintenance`, which is outside conf's import closure;
- the record has no traceback, since there is no exception;
- there is no stdout line and no failed-batch counter, so the watcher's contract is unchanged;
- the superseded `False` and success paths stay silent.

There are two should-fix items, both small:
- **S-1** (comment and record accuracy);
- **S-2** (the logger's name is not pinned).

## Findings

| id | sev | where | problem | evidence |
|---|---|---|---|---|
| S-1 | should-fix | `maintenance.py` `SearchMaintenance.step`, the new comment; `architecture-review.md` "case 1" | The comment says that `False` means "the cache could not be installed". `IncrementalCompiler`'s cache `persist()` returns False only when this generation no longer owns the receipt (`token != self.token`), when the PO input changed (`_is_current_input`, before or after the rename), or, in compact mode, on a `recovery.REPLAY_ERRORS` replay. I/O failures and unsafe paths **raise** (and are then the watcher's failed batch). So both of `publish_search`'s `False` cases are mostly **supersession races** that the next PO event resolves; only the compact replay error is a real failure. The WARNING remains defensible, since the Conductor chose it and the record is per batch, not per request. Correct the comment and the record, so that a reader does not look for a disk problem. Consider naming the race in the message ("superseded or not current"). | incremental_compiler.py l.138–179 |
| S-2 | should-fix (low) | `tests/livehtml/test_maintenance_logging.py` | The tests filter on `maintenance._logger.name`, so the logger's identity is not pinned. My **G11** (`logging.getLogger()`, the root logger) and **G6** (`getLogger('maintenance')`, outside the project namespaces) both **survive** all 3 tests, `test_architecture.py` and `test_watcher.py`. The root logger, or a non-project name, would bypass `PROJECT_LOGGER_NAMESPACES` (records shown at INFO). Add `assert maintenance._logger.name == 'livehtml.maintenance'`. | `mutants-l3g.txt` |
| N1 | note | exception path | My **G8** (the same WARNING also logged on the exception path, which is a duplicate of the watcher's failed-batch report) **survives**: no test asserts that the exception path logs nothing from `maintenance`. A `caplog` check in an exception case would pin "an exception is the watcher's failed batch, not this", which the module docstring of the test states. | `mutants-l3g.txt` |
| N2 | note | repetition | While the same update stays pending and keeps returning False (a token that has moved on, before the watcher sees the PO event), each `retry=True` batch logs one more WARNING. This is bounded by batches, and it ends when the pending update is replaced (superseded → silent). Acceptable. | `watcher.poll_maintenance`, `persist()` |
| N3 | note | §3a "Remains" | It records accurately that the two `False` causes are not distinguished. With S-1, its wording ("cache not installed") should change the same way. | commit message |

## 1. Correctness

- **Placement.** The record is emitted only on `completed is False` **and** `self.pending.get(language) is update`.
  It comes before `blocked.add`, so it is one record per collected result.
  - A superseded False: no record, not blocked (unchanged).
  - Success: `del pending[...]`, no record.
  - An exception: returned to the watcher, which counts it and prints the failed-batch line (L3d), with no record
    from `maintenance` (N1).
- **Threading.** `step` runs on the owning watcher thread (the class docstring); the logging call adds no shared
  state.
- **Control flow.** It is unchanged: an AST comparison shows only the added `Expr` and the docstring's text.
  `retry` still clears `blocked`, which test 1 asserts (my G12, the language not blocked, is killed).
- **Consumers.**
  - No test or tool parses the message (grep: only maintenance.py and the new test).
  - `manual_warm_benchmark` counts `'WARNING:'`, which `LOG_FORMAT` records do not contain (L3e review S-6), so its
    counters do not move.
  - stdout is unchanged, so the `STAGE6 batch complete` and failed-batch contracts are untouched.
  - `tests/livehtml/test_watcher.py`'s False-path tests do not assert on stderr; they pass.

## 2. Logging architecture

- `livehtml.maintenance` is not in `sphinx_side_modules` (checked on the stack's graph), so the stdlib
  `logging.getLogger(__name__)` is right (LR-1).
- My G5 (the Sphinx adapter) is killed by LOG-CHK's new rule on the real tree. This is the rule's first real use, and
  it works.
- `livehtml` is a project namespace, so the record prints through the owner's handler.
- No `exc_info`, since there is no exception (NC4/G4 killed).
- Nothing is suppressed, and no third-party warning is affected.
- There is no `print`, so no `# stdout-contract` marker is needed.

## 3. Negative controls and mutants (`mutants-l3g.txt`)

| Mutant | Result |
|---|---|
| G1 (NC1) warning removed | KILLED (test 1) |
| G2 (NC2) at DEBUG | KILLED (test 1) |
| G3 (NC3) also on the superseded False | KILLED (test 2) |
| G4 (NC4) `exc_info=True` | KILLED (test 1) |
| G5 (NC5) Sphinx adapter logger | KILLED (`test_i_logging`, real tree) |
| G6 logger named `'maintenance'` | **SURVIVED** (S-2) |
| G7 also on success | KILLED (test 3) |
| G8 also on the exception path | **SURVIVED** (N1) |
| G9 the update instead of the language as argument | KILLED (test 1) |
| G10 logged twice | KILLED (test 1) |
| G11 root logger | **SURVIVED** (S-2) |
| G12 language not blocked | KILLED (test 1) |

Each mutant ran against test_maintenance_logging.py, test_architecture.py and test_watcher.py, in the isolated copy,
and was restored (`diff -q` against the worktree after the runs).

## 4. Tests

- They use a real one-worker executor, wait on the future, and call `close()` or `executor.shutdown(wait=True)` in
  `finally`. No thread is left behind.
- Test 2 shuts the executor down directly instead of calling `close()`, deliberately: `close()` would schedule the
  newer update.
- They assert the raw `msg`/`args` and `exc_info is None`. That is good: it pins lazy formatting.

## 5. §3a fields

- All seven fields are present.
- **Introduced** (the logger, one WARNING, 3 tests), **Superseded** (the silent block), **Removed** (nothing else) and
  **Temporary** (none) are accurate.
- **Remains** needs the S-1 wording correction.
- **Coverage:** added, as listed.
- There is nothing to retire: no shim, no wrapper.

## 6. Gates

- **Architecture report:** identical to the base (L3e + L3f) and to LOG-CHK: 131 modules, 451/349 edges, 2 SCCs, 27
  private uses. `logging` is external, so no edge is added.
- **check_prints:** identical (28/83/172); no print was added.
- **pyflakes:** clean on maintenance.py and the new test.
- **Full suite of the whole stack:** 1660 collected, 1658 passed, 2 skipped, 0 failed (see review-logchk.md §5).
- **Rebase:** L3g's patch is unchanged in the r4 stack (sha 4a0f02b5…).

Cleanup: worktrees removed; the copies are in `$S/trash`. I signalled no process.
