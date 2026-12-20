# CP8 C5 L3b (7b0523258): resource and environment-stage temporaries of a killed process

This change follows the owner's decisions of 2026-12-20 02:03 §3 and 04:01 §3. It covers families R1–R5:
- shared-publication staging;
- `.link-*`;
- `.actual-static-*`, an `OwnedScratch` whose native worker inherits the owner descriptor;
- `atomic_copy` staging, which now always stays outside the published folder (`scratch=` is required);
- `.prewarmed-environment-<pid>-*`, removed when its watcher's pid is dead.

The `.serve_docs_reload.<port>` and `.searchindex.pkl.gz.*` families are left for L3c. So is the non-atomic `_sync_shared_theme_static`, recorded as a follow-up.

**Records**
- `architecture-review.md`, with corrections and the R5 addendum.
- `pre-commit-review.md`.
- `commit-message.txt`, `files.txt` and `scc-after.txt`.
- Independent review: `../../../audits/review-cp8-c5l3b.md`.
  - Round 1 accepted after fixes: B1, B2 (fixed in L3) and S1–S4.
  - Round 2 accepted the fixes, with a correction to the reviewer's own first R3 probe.

**Test runs**
- `full.txt`: the author's run: 1496 passed, 2 skipped, 1498 collected.
- `7b0523258-exact.txt`: the exact-commit suite: 1496 passed, 2 skipped, exit 0, 1498 collected.

**Evidence**
- `negative-controls*.txt`, `mutants*.py` and `fix/mutants.*`: 18 of 18 mutants killed after the fixes.
- `fix/qual.py`, `fix/qual.out` and `evidence/`: Reduced Manual rows A, B, B2, C, D and E. B2 kills the parent only. D and E run unsynchronized.
  - `fix/qual-run1-b2-invalid.out` is the invalid first run. It is kept and not counted.
  - The copied private MIHR stores are not committed.
