# CP8 C5 PE-1: `process_exists` is total: pre-commit review

- **Base:** d8c2bdacb. Worktree `PE1/wt`, uncommitted.
- **Patch:** `patch.patch` (sha256 abd1418d05037467), `files.txt`. 4 files, +26/−6.
- **Architecture review:** `architecture-review.md` (probe table, design, fold decision: separate item).

## §2 addition inventory

| Kind | Item | Why | Why not existing |
|---|---|---|---|
| Branch | `if pid <= 0: return True` | kill reads 0 and below as process groups | the function had no guard |
| Exception | `OverflowError` beside `PermissionError` | an id too large for kill stopped the caller's sweep | same "cannot be told" branch, widened |
| Tests | 2 parametrised tests (6 cases); one kept entry in each of 2 sweep tests | pin both branches at the function and at both callers | no test passed such ids |

No new module, function, constant, switch, allowlist entry or ceiling.

## SCC / architecture

No import changes. Architecture report head identical to the base (449 edges; SCCs 2 and 14; 27 private uses).

## §3a seven fields

1. Introduced: the two tests; one kept entry in each of `test_index_copies_of_dead_processes_are_removed_and_others_kept`
   and `test_a_stale_english_edit_stage_is_removed_and_nothing_else`.
2. Superseded: none.
3. Removed: none; one body.
4. Remains, and why: `prewarmed_sphinx._stage_owner_alive`'s `str.isdigit()` accepts digits `int()` refuses;
   a caller parse fix, proposed for C5e-1.
5. Temporary or experimental code remaining: none.
6. Permanent behavioural coverage preserved: yes.
7. Unnecessary complexity or duplication: none.

## Growth

+26/−6: 5 lines of code, 3 of docstring, the rest tests.

## Evidence

- Focused: `tests/test_common_scratch.py`, `test_prewarmed_sphinx.py`, `test_environment_git_abandoned.py`: 43 passed.
- Negative controls (`negative-controls.txt`): N1 no guard → `[-2000000000]` fails (0 and -1 pass by accident of
  kill, as recorded in the probe); N2 no OverflowError → 3 large-id cases and both caller sweeps fail; N3 base
  function → all 6 fail.
- Full tree (`full.txt`, load `full-load.txt`: 8.14 at the start, 16.61 at the end as other suites started):
  **1617 passed, 2 skipped, 48 subtests; 1619 collected** (base 1613 + 6). The 2 skips are the known ones.
- pyflakes clean on the four files.
