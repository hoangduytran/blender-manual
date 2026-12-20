# Pre-commit review: CP8 C6-e r3 (base cb9a9cbf2 = 7237f0349 + d6c8b9259 + 18247ee44 + cb9a9cbf2)

- Worktree S/cp8/deferred/c6-e3/wt (detached at cb9a9cbf2). Test-only: tests/fresh_interpreter.py (new),
  tests/conftest.py (registers it), the marker on 3 tests in 2 files. Architecture review: architecture-review.md
  (r2 choice, plus the r3 section).
- Review r2 fixes: B1 (session kill on time-out, stderr in the message), S1 (xfail refused at collection),
  N1 (child mode by an option only the plugin passes; the environment variable is gone), N3 (skip read from the
  child's JUnit report), N2 (documented in the module docstring).
- Controls (controls.txt; one `run-locked.sh build` run, not nested):
  - F1 -n 4 and F2 serial: 56 passed, 1 skipped (the re-wrap skip, with its reason from the JUnit report).
  - N1 a raw `_thread` alive at the fork: fails ("a fork ran with more than one OS thread").
  - N2 a forked child hung past a 20 s limit: fails ("did not finish ... its session was killed"); the recorded
    pids (forked child 27388, its pytest parent 27387) are both gone 2 s later. The control would have killed only
    those pids had they been alive.
  - N3 marker switched off: the tests fork in-process under -n 4; Python warns (15 warnings) while they pass.
  - N4 a marked test with `xfail(strict=True)`: collection stops, "fresh_interpreter cannot be combined with
    xfail", pytest exit 4. The temporary control file was moved to S/trash.
  - N5 `BF_TEST_FRESH_INTERPRETER=1` exported under -n 4: 6 passed, no fork warning (isolation stays on).
  - All files restored (cmp); `git status` shows only the patch's paths.
- tests/architecture: 65 passed. Collection 1802 at this base, unchanged by the patch. pyflakes clean; no line
  over 120; `git diff --check` clean.
- Commit-fields gate: gate.txt.
