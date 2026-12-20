# Pre-commit review: CP8 D-1 rebased onto 5259d3ba1 (RC-2 pushed)

- Base: origin 5259d3ba13e6d1a0ff8ab2eeb74b96af1b1d7f08 (documentation only over 9996d1818; `git diff --stat 9996d1818 5259d3ba1 -- tools tests build_files manual/conf.py` is empty, so the runs below on 9996d1818 hold; the patch bytes are identical against both). Worktree: S/cp8/deferred/D1r/wt (detached).
- Patch: D1r/patch.patch. The original D-1 patch (ac545815…, accepted in review-d1.md) applied cleanly; the only
  addition is review finding D1-1: `'_source_changed_ns'` in RETIRED_SYMBOLS (owner translations.sphinx_ui, same
  form as the `mark_seed_discarded` precedent), RETIRED_SYMBOLS_FLOOR 62 -> 63.
- G-L check before tests: owner line `78769 suite` at 13:39:32 (not `measure`), so focused runs proceeded.
- Focused: test_managed_sphinx_ui, resources/test_managed_command, resources/test_sphinx_static_assets,
  tests/architecture: 96 passed, 16 subtests. pyflakes clean.
- LN-2 collection: base 9996d1818 1701, patched 1703 (+2, the two new tests).
- Negative controls (controls.txt): NC1 mtime reuse restored -> 1 failed; NC2 always rewrite -> 2 failed;
  NC3 `_source_changed_ns` redefined -> architecture retired-symbol failure; NC4 entry removed at floor 63 ->
  floor failure. Sources restored and checked with cmp.
- §3a retirement audit: commit-message.txt (seven fields). `_source_changed_ns` has no reference left outside the
  RETIRED_SYMBOLS entry. No sitecustomize patch target names sphinx_ui (LN-3 not triggered).
- Review notes D1-2 (mixed fuzzy settings sharing one managed root) recorded; no change: not a current workflow.
