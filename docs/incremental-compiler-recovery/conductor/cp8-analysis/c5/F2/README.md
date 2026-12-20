# CP8 C5 F2: a failed bind reaches serve_docs' own error path

Commit: 5260af70e82172f8061a29fa062a7c4dcb8eafb8, whose parent is c9408b06f.

**The defect.** When the bind failed, serve_docs crashed with an `AttributeError` raised from `server_close`. That method reads `_pool` and `dom_streams`, but both were assigned only after `super().__init__`. The defect dates from 59931b4d1.

**The fix.** Those attributes, and `serving_owner`, are now assigned before `super().__init__`. A failed bind therefore reaches serve_docs' own error report and exit code.

**Test.** `tests/search/test_serve_docs_bind_failure.py` binds to a TEST-NET address and asserts the error path. Against the base code it fails on the traceback assertion.

Files:
- `architecture-review.md`, `pre-commit-review.md`, `commit-message.txt` (the seven §3a fields), `files.txt`
- `negative-controls.txt` and `nc_f2.zsh`: the mutants
- `arch-report-*.txt` and `check_prints-*.txt`: base against patch
- `full.txt`: the author's full suite
- `exact-commit-suite.txt`: the exact-commit run through `run-suite.sh`. HEAD 5260af70e, 0 uncommitted paths, 1641 collected, 1639 passed, 2 skipped, exit 0. The 5-minute load was 6.02 at the start.
- The independent review is in `../../../audits/review-cp8-f2.md`. Verdict: accepted, notes only.
  - F2-1: a probe-port race, which would fail cleanly.
  - F2-2: dropping the pool shutdown leaves a mutant alive, a gap that predates F2.
  - F2-3: once L3e lands, its bind test duplicates this one, and L3e retires this file.
