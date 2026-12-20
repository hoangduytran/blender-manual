# Independent re-review: C5i-d round 3 (S1, the disjoint-record stale test)

Verdict: **ACCEPT**. S1 and N1 are resolved. No findings.

## Scope
- Patch `S/cp8/deferred/c5i-d3/patch.patch`, sha256 a86853913db5b5ac1200c58c96f55989bc8683e300a780f09b073d047311b709 (verified).
- Base dc05e2a07c9786d39bc9759fe80c3ec4ef1d9fa2. That base already contains ca29bb1d1, the C5i-d change. `git apply --check` is clean.
- The patch touches only `tests/translations/test_po_io.py` (+23/−3):
  - a new test, `test_a_stale_change_to_another_record_is_refused`;
  - a reworded docstring for the first stale test.

## Method
I worked in a detached worktree of my own. The lock owner file was absent.
- `pytest tests/translations/test_po_io.py`: **15 passed**.
- pyflakes is clean.
- pycodestyle at 120 columns reports only `:57` E501, which predates this patch (it is present at a074575c4 and at the base).
- `git diff --check` is clean.
- I mutated `po_delta.py` myself, then restored it and checked with `cmp`.

## Mutants
| Mutant | Result |
|---|---|
| **M1b**: the baseline clause in `accept` is removed | **Killed**: 1 failed, `test_a_stale_change_to_another_record_is_refused` |
| **M1**: the message clause is replaced by `False` | **Killed**: 1 failed, `test_a_stale_change_is_refused_when_its_generation_bytes_come_back` |
| M1c: the stale check is switched off entirely | Killed: 3 failed, all three stale tests |

The new test is the same scenario as my round-2 `disjoint_probe.py`: Brush and Plain are edited against one generation, and the first is accepted. It asserts that the second is refused as "stale", and that `source is first.source`. It also asserts the catalogue state: Brush is `'Một'` and Plain is still `'Bình thường.'`. The docstring states the mechanism correctly: `before` is still the trusted message, so only the baseline check refuses.

## Earlier findings
| ID | Status |
|---|---|
| C5id2-S1 | **Resolved**: M1b is killed |
| C5id2-N1 | **Resolved**: the first test's docstring now says that both checks would refuse it, that the baseline check fires first, and that each check is pinned by its own test |
| C5id-B1 | Still resolved: M1 is killed |
