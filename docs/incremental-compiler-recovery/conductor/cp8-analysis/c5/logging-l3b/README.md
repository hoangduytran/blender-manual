# CP8 C5 logging L3b (a57f6de0c): tests leave no logging state behind

This change touches tests only.

**V4.** `tests/logging_isolation.py` and an autouse fixture in `tests/conftest.py` save and restore, around every test:
- the logger state of `sphinx`, of each project namespace and of each `sphinx.<ns>` logger;
- the root level;
- the root handler that the project's logging owner installs.

pytest's own handlers are never touched.

**V5.** Architecture check i now requires the modules in `LOGGING_MAIN_EXEMPTIONS` to obtain no logger.

**Records**
- `architecture-review.md`, `pre-commit-review.md`, `commit-message.txt`, `files.txt`
- `negative-controls*.txt`: 7 of 7 controls fail as required
- `combined-evidence.txt`
- `full*.txt`. The author's first run reported 2 failures whose names were lost to truncated output, so they remain unidentified. Later runs were clean: the reviewer's three full runs, including one in a single process, and the author's reruns.
- Independent review: `../../../audits/review-cp8-logging-l3b.md`, accepted. Notes N1, N2 and N5 go to the R66 work on the architecture check; N3 and N4 go to logging L3c.
- `a57f6de0c-exact.txt`: the exact-commit suite, at load 7.1 at its start. 1611 passed, 2 skipped, 1613 collected.
