# Pre-commit review: C6E-N5 (base d97a5c820; prepared, not committed)
- Patch sha256 30a23db7811192bfb794e40b98487eb92b6f51bbfa17769a632d883b723da517; one file, test-only.
- Run (run-locked build, 21:16–21:17): the fresh-interpreter suites under -n 4: 56 passed, 1 skipped (as before);
  collection 1802 (unchanged).
- N1 deselected offender (-k plain): 1 passed, exit 0. N2 selected: refused, exit 4, same message.
  NC (check moved back to modifyitems): N1 refused again, exit 4. Control file moved to trash; diff equals patch.
- §3a retirement: the modifyitems refusal is superseded by the collection_finish one, in place; no leftover hook.
- Commit-field gate ok, rc=0.
