# C3f rebased onto 70e7c3016 (C5b 197a202a7, RET-5 ecf66bb89)

Worktree: `$S/cp8/c3f/wt2`, detached at 70e7c3016 (`git worktree add --detach`). No branch was made.
`$S/cp8/c3f/wt` (f75f32827) is kept unchanged.
Patch: `rebase/patch-wt2.patch` = `git -C wt2 diff 70e7c3016`. 36 files, +447/−743; nothing staged.

## Applying the patch

`git apply --3way phase2/patch.patch` applied 35 files cleanly. `tools/livehtml/watcher.py` merged
without conflict: its 3 hunks (import; docstring at 977; lines 1090–1091) are byte-identical to the
f75f32827 patch.

The one conflict was `tests/architecture/test_architecture.py`, resolved by keeping both sides:
- `RETIRED_SYMBOLS`: C5b's `resources.sphinx_static_assets::configure` entry, followed by the 9 C3f
  entries.
- `RETIRED_SYMBOLS_FLOOR`: C5b 15, plus 9, gives **24**.

Afterwards I unstaged the index with `git reset`, so the worktree has unstaged changes only.

## Change made in wt2 after the rebase (coordinator item 2, M9)

In `tests/translations/test_mihr_bounds.py`:
- `DOCUMENT_LIMIT = 64` is a literal, with a comment saying the value is the owner's decision.
- `PAGES` is built from that literal, as 65 pages.
- `test_the_document_limit_is_64` asserts `MAX_MIHR_DOCUMENTS == 64`.
- The two document-bound tests slice by the literal, so they pin the behaviour at 64 and 65 pages.

Mutant M9 (`MAX_MIHR_DOCUMENTS: int = 12`) was run in the disposable copy
`$S/cp8/c3f/phase2/mut9/tree`: an rsync of wt2 without `.git`, marked `.c3f-disposable-mutants`.
- It is **killed**: 3 tests fail (`test_the_document_limit_is_64`,
  `test_documents_within_the_limit_compile_and_one_more_falls_back_to_native`,
  `test_pending_mo_tracking_is_disabled_beyond_the_document_limit`). Output: `mut9/m9-mutant.txt`.
- The constant was restored afterwards; the copy's `constants.py` is identical to wt2's.

## Official architecture report (`tests/architecture/test_architecture.py` as a script)

| | 70e7c3016 | wt2 (C3f rebased) |
|---|---|---|
| modules | 129 | 129 |
| runtime module edges | 429 | **428** |
| top-level edges | 325 | 324 |
| runtime SCCs | (2), (14) | **(2), (14)** |
| PROBLEM lines | 0 | 0 |

The edge C3f removes is the same as before the rebase: `mihr_multi_occurrences → common.constants`.
Files: `arch-report-70e7c3016.txt`, `arch-report-wt2.txt`. The architecture tests pass in the full
suite.

## Full suite (owner command, no path arguments, in wt2)

The first run below was made before the review fixes; the final run is at the end of this file.


`python -m pytest -q -n 4 -p no:cacheprovider -rf -rs`
- Result: **1,437 passed, 2 skipped: 1,439 collected**.
- Load was 16.3 at the end (another agent's suites were running concurrently).
- The 2 skips are the same as before: `test_incremental_matrix` (env-gated) and
  `test_mihr_english_translated:235`.
- File: `full-suite-wt2.txt`.

## Reconciling against 1,529, test by test

`collected-70e7c3016.txt` (1,529) and `collected-wt2.txt` (1,440, after the review fixes) come from
`--collect-only`, sorted.
- **Removed: 177.** `removed.txt` is byte-identical to the pre-rebase `suite/removed.txt`. Every id is
  mapped in `coverage-map.md`:
  - §A: 79 paragraph-table cases.
  - 79 renamed marker twins.
  - §C: 15 MarkersReconciliationTests.
  - §B: 2 table-only tests.
  - §D: 2 renames.
- **Added: 88.** These are the pre-rebase 86 (`suite/added.txt`, coverage map §A twins, §D, §F) plus
  two new tests:
  - `test_mihr_bounds.py::DocumentBoundTests::test_the_document_limit_is_64`, the M9 pin;
  - `test_mihr_markers_native.py::test_the_spliced_page_must_contain_the_body_sphinx_writes`, for
    review SF3.
- 1,529 − 177 + 88 = 1,440.

Between f75f32827 (1,514) and 70e7c3016 (1,529), C5b and RET-5 added 15 tests and removed none:
3 in `test_architecture.py`, 2 in `livehtml/test_watcher.py` and 10 in
`resources/test_sphinx_static_assets.py`. None of them is in `removed.txt`, and all 15 pass in wt2.

## Final full suite (after the review fixes, in wt2)

The owner command, run in wt2 from 03:08:14 to 03:12:29, after the last change in wt2 at 03:07:
- Result: **1,438 passed, 2 skipped: 1,440 collected** (= 1,529 − 177 + 88).
- Load went from 5.1 to 10.7 during the run.
- The skips are the same two as before.
- File: `full-suite-wt2-final.txt`.
