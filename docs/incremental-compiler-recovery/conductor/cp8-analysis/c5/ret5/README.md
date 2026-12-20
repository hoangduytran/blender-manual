# CP8 RET-5 (ecf66bb89): the marker-token contract test is self-contained

Auditor RET-5 and owner 2026-12-20 02:25 ("copy over the code, do not mixing with $NFIND_REPLACE code").

`tests/translations/test_mihr_markers.py` used to read find-replace's `handler_base.py` at test time, through `FIND_REPLACE_ROOT`, which defaulted to a hard-coded `/Volumes` path. When that file was absent, the test was skipped. The contract is now a set of golden tokens, computed once from find-replace commit 1cf9e549e733488b1035545d71b03b2ecb084748. The test always runs.

- `ecf66bb89-exact.txt`: full tree in a detached worktree of the exact commit. 1527 passed, 2 skipped; 1529 collected.
- `ret5-protection-off.txt`: run in a disposable worktree. With `TOKEN_HEX_DIGITS = 7` the contract test fails.
