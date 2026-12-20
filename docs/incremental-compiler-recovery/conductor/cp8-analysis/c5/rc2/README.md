# CP8 RC-2 (M5): a killed render's proof folder is removed by the next process

Commit 9996d1818b60a068cb7c04bec92a15124d4b68c5, on top of b93a55a18.

## The source of the abandoned folders
- **RC-3, `/tmp/manual-view-*` (12 folders): from pre-L3 code.**
  - Nine come from the L2 interrupt qualification at 04:38–04:43. Each `watcher-<phase>.log` names its folder.
  - Three are empty folders from Dec 17–18.
  - Current code sweeps its own owned view folders.
- **RC-2, `$TMPDIR/manual-render-proof-*` (193 folders): a current leak.**
  - `render_acknowledgement.run_sphinx` made each proof folder with `TemporaryDirectory`, which a killed render never cleans up.

## The fix
- The proof folder is a `common.scratch.OwnedScratch` (the L3 owner rule).
- A cached, once-per-process `discard_abandoned_render_proofs()` runs before the first translated render.
- Folders without an owner file are never swept. The legacy folders go through the 04:05 reversible quarantine instead; that record follows separately.

## Evidence
- Exact-commit run (`exact-suite-9996d1818.txt`):
  - 1701 collected = 1699 passed + 2 skipped;
  - 0 uncommitted paths;
  - that is 1698 + 3 (`tests/translations/test_render_proof_scratch.py`).
- Author's full run on the base plus patch: `full.txt` (1697 on a0e684815).
- Negative controls N1–N5: `controls/`.
- Independent review: ACCEPT (`../../../audits/review-cp8-rc2.md`).
  - The reviewer also killed N6 and checked liveness across fork and spawn.
  - The notes are non-blocking.
