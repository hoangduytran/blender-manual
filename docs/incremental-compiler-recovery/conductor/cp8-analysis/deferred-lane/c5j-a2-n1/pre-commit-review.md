# Pre-commit review: C5J-A2-N1 (base d97a5c820; prepared, not committed)
- Patch sha256 1b3a50a81f19b7edd17740382ab1205497b5c0b8c7c236293db499680b983477; one file, test-only.
- Run (run-locked build, 21:16–21:17, run.out = batch3.out): tests/architecture 67 passed (65 + 2 new
  parametrised); collection 1804 (1802 + 2; LN-2 holds).
- NC1 (an inline target rewritten as `(endswith(a) or endswith(b))`): the completeness test fails for the read
  audit (and the semantics test, which loses the target). NC2 (an unread table of project files): the
  completeness test fails for the phase profiler. Restored; worktree diff equals the patch.
- LN-3 unchanged: every existing target still resolves. No profiler or product change.
- §3a retirement: nothing superseded or removed; `_targets` now wraps `_scan` (one reader, not two).
- Commit-field gate ok, rc=0.
