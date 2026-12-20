# Independent re-review: C6-c round 3 (N5 and N3)

Verdict: **ACCEPT**. N5 and N3 are resolved. N4 is still open and non-blocking.

## Scope
- Patch `S/cp8/deferred/c6c3/patch.patch`, sha256 5b7b452a713b17775106804dab0a0fe0bac05ca463f171973ea236031bfb9f82 (verified).
- Base dc05e2a07c9786d39bc9759fe80c3ec4ef1d9fa2, which already carries aa30ccb49, the C6-c index. `git apply --check` is clean.
- Documentation only: 4 lines of `tests/conductor/README.md`.

## Checks (my own worktree)
- **N5 resolved.** The `marker_probe.py` and `manual_warm_benchmark.py` rows now read "retire only together with that test" (and "those tests" for the second), "(code-retirement §4)". This agrees with line 8 of the README and with the skill. The commit message says the "never retire" wording is superseded, and the README no longer contains it.
- **N3 resolved.** The `upgrade_rollback_rehearsal.sh` purpose is now the whole sentence from the script's lines 2–3.
- The column definition changed from "first line" to "first sentence". I re-derived the first sentence of every Python docstring and every `.sh` header comment. All 36 rows match. The only difference my script reported is `lane_compare.py`, and it comes from my script cutting the sentence at "e.g." (a false difference); the row is correct.
- Line counts, LEDGER and rp-scripts columns are unchanged. The total is still 36 / 8391.
- `git diff --check` is clean.

## Earlier findings
| ID | Status |
|---|---|
| C6c-S1 | resolved (round 2) |
| C6c-N1 | resolved (round 2) |
| C6c-N2 | resolved (round 2) |
| C6c-N3 | **resolved** |
| C6c2-N5 | **resolved** |
| C6c-N4 | open, non-blocking. The intro still does not say that `tests/manual_*/sitecustomize.py`, `tests/po_db/export_po_db.py` and `tests/translations/data/*/generate.py` are outside the index. |
