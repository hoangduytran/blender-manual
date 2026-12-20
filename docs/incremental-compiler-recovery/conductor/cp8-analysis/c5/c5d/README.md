# CP8 C5d (M3): the pending-state model moves to `compiler_receipt`, and the last import cycle is gone

Commit 18e50140af365faea2dae58f8bf8f84671080290, on top of 675557e4e.

The changes follow the Conductor's option D ruling and the owner's principle "consolidate responsibilities, not names":
- `compiler_receipt` owns the pure pending-state model: its schema, validation and every transition.
- The receipt fields become `compiler_keys.ReceiptField.INVALIDATION_STATE` and `.MIHR_FRAGMENT_BASE`. Their stored spellings are unchanged.
- `pending_invalidations` keeps the render lock, the tickets and the receipt rewrite.
- `_docs` and `_integer` stay private.
- Counters: CYCLE_EDGES 2 → 0, ALLOWED_FEEDBACK_EDGES 1 → 0, RETIRED floor 64 → 80. The patch carried +16 against its own base of 62 → 78, and it was rebased onto D-1/D-2's floor of 64.

## Evidence
- **Exact-commit run** (`exact-suite-18e50140a.txt`): 1750 = 1748 + 2 skipped, 0 uncommitted paths. That is 1712 + 38, from `test_pending_state_model.py`.
- **Lock proof** (`lock-proof.txt`): LOCKS is byte-identical, and `render_lock`, `ticket`, `ticket_locked` and `acknowledge` are AST-identical.
- **Controls:** K1–K3 and K5–K7 are killed. K4 is an equivalent mutant for `str` inputs and predates C5d.
- **The author's first focused run had 17 failures** (`focused-run1-17failed.txt`): the module alias `p.FIELD` had been missed. It is fixed, and that is recorded in `pre-commit-review.md`.
- **Independent review: ACCEPT** (`../../../audits/review-cp8-c5d.md`).
  - A seeded differential battery (200k slugs, 30k model cases, 3k end-to-end acknowledge/reopen calls on real receipt files) gave byte-identical output for the base and the patch.
  - Non-blocking findings F-1 to F-3 are in DEFERRED-MAINTENANCE.md.
