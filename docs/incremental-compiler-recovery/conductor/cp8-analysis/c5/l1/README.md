# CP8 C5 L1 (0eede759c): no pin deletion; startup maintenance packs refs

This change follows the owner's decisions of 2026-12-19 23:25 and 2026-12-20 02:03 §1, and auditor items R45-1 and R45-2.

**Records**
- `architecture-review.md`: written before the code.
- `pre-commit-review.md`: covers the §3a retirement assessment and how each review finding was resolved.
- Independent review: `../../../audits/review-cp8-c5l1.md`, accepted after fixes S1–S5. All fixes are in the commit.

**Test runs**
- `full.txt`: the author's full suite on a tree that also held L2.
- `0eede759c-exact.txt`: the exact-commit suite in a disposable worktree: 1535 passed, 2 skipped, 1537 collected.

**Evidence**
- `negative-controls.txt`: 7 mutants, all of which fail, run in a disposable worktree.
- `evidence/`:
  - `maintenance-interrupt.json`: 7 SIGKILLs on a fixture store of 41 pins, every pin kept;
  - `measure-pack-refs.jsonl`: indicative measurements;
  - the fixture and measurement scripts.
- Startup cost after saves: the reviewer measured +62 to +117 ms per language, on the critical path, in the same hour as base runs (n=15 ×2). Starts with nothing to pack are unchanged.
