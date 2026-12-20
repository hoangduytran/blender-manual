# CP8 C5 L2 (4a17fe984): the warm benchmark uses only a build root it created and owns

This closes FS-1 and FS-3, following owner decision 02:03 §3. It changes test tooling only, so no independent review was required.

- `architecture-review.md` and `pre-commit-review.md`: the gate records.
- `negative-controls.txt`: 6 mutants, all of which fail.
- `full.txt` and `4a17fe984-exact.txt`: the exact-commit suite gives 1543 passed, 2 skipped, 1545 collected.
- `evidence/`: end-to-end runs on a disposable Reduced Manual clone, covering a normal run, SIGTERM before and after the process-group fix, SIGKILL then restart, and reuse of a leftover root. It also holds before and after listings of `/tmp/manual-view-*`.
