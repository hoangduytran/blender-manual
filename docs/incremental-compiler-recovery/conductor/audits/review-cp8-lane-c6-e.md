# Independent review r2: CP8 C6-e (c6-e2, forking tests in a fresh interpreter)

- Patch: `S/cp8/deferred/c6-e2/patch.patch`. sha256 8c050df8…2086 verified. Base 0e105b8bc. It applies cleanly in my worktree `S/cp8/review-lane/c6e2`, which is now removed.
- Controls: run 20:36–20:38 through `run-locked.sh build`.
  - Output: `S/cp8/review-lane/c6e2-controls.out`.
  - Script: `S/cp8/review-lane/c6e2-controls.zsh`.
  - Probe: `S/cp8/review-lane/probe/fork_probe.py`, loaded in both the parent and the fresh child through `PYTEST_PLUGINS`.
  - Mapping probe: `S/cp8/review-lane/c6e2-extra/test_zz_fresh_mapping.py`. It was copied in temporarily and is not committed.

## Verdict: ACCEPT WITH FIXES

The patch removes the hazard: every fork now runs in a process with one OS thread, under `-n 4` too. One fix is needed before commit: a timeout leaves the hung forked child running (B1). Outcome mapping is wrong for xfail (S1). That does not affect the 12 marked nodes today, which use no xfail, but it should be guarded.

## Does it remove the risk under `-n 4`? Yes.

R1, both files under `-n 4` with the marker active:
- Result: 56 passed, 1 skipped.
- **All 14 forks logged `fresh=1 active_count=1 os_threads=1`**, in all 4 workers. Before this patch it was `os_threads=2` (r1 P1).
- Python's fork-with-threads warning no longer appears.
- No fork happens in an xdist worker.

The record's N1 (a raw `_thread` alive at the fork makes the test fail) checks the in-child warning hook. It works because the hook *records* the warning rather than relying on `-W`, which matches r1 B2.

## Is the outcome mapping faithful? Partly.

R2 ran the mapping probe twice: through the plugin, and directly in-process (`BF_TEST_FRESH_INTERPRETER=1`) as the reference.

| Case | In-process (reference) | Through the plugin | Faithful? |
|---|---|---|---|
| plain pass, and the body really runs in the child | PASSED | PASSED | yes |
| failure | FAILED | FAILED, with the child's output | yes |
| `pytest.skip` inside | SKIPPED, with its reason | SKIPPED, with the reason (prefixed twice, cosmetic) | yes |
| odd parametrize ids (`a\nb`, `x y,[z]`, `é`) | PASSED | PASSED in the child | yes |
| a failing subtest (pytest 9.1's built-in `subtests`) | FAILED | FAILED | yes |
| setup error in the child | ERROR | FAILED | outcome kept; category changed |
| teardown error in the child | PASSED + ERROR | FAILED | not hidden; category changed |
| setup error in the parent | ERROR | ERROR; the child never runs | yes |
| `xfail` that fails | XFAIL | **XPASS** | **no** |
| `xfail(strict=True)` that passes | FAILED [XPASS(strict)] | **XFAIL** | **no: an unexpected pass is hidden** |

Under `-n 2` the plugin gives the same totals as serial.

**S1 (should fix; it does not affect today's 12 nodes).**
- Cause: the hook maps every child exit 0 to "the body returned normally". The parent's own xfail marker then judges that return.
- Effect: a non-strict xfail that fails is reported as XPASS. A **strict xfail that unexpectedly passes is reported as XFAIL**, so a real regression signal is hidden.
- Fix: either refuse the combination (fail at collection when a `fresh_interpreter` item also carries `xfail`), or map the child's outcome explicitly. For the second option, parse `xfailed` / `xpassed` from the summary, or better, read a `--junitxml` or `-rA` line for the node, and call `pytest.xfail` or `pytest.fail` to match.
- Child errors are reported as FAILED. That is acceptable, but worth a line in the docstring.

## Are the parent's fixtures set up and wasted? Yes. Cost:

- R2 fixture log: the parent sets up and tears down the test's fixtures (`setup fresh=-`, 1 time), then the child does it again.
- For `test_mihr_english_translated`, the parent's `built` fixture is a full Sphinx build (`force_all=True`) for each of the 7 nodes, and all of it is thrown away. The record acknowledges this.
- Wall time for the two files:

| Run | Base / c6-e r1 | c6-e2 |
|---|---|---|
| `-n 4` | 5.6 s (r1 P1) | 10.9 s (R1); record 8.45 s |
| serial | 15.7 s (r1 P1s) | 25.5 s (R1b) |

- So about +5 to 10 s in total, out of a suite that takes minutes.
- I accept the record's reason for not skipping setup: doing so would mean reaching into pytest internals. A cheaper option within public API: pass the fixture work through `request.getfixturevalue` lazily. That needs test changes, so it is not required.

## Is there a recursion risk? None found.

- The child runs with `BF_TEST_FRESH_INTERPRETER=1`, so the marked test runs in-process there. R1 shows only `fresh=1` forks and no further level of spawning.
- **N1:** the variable is inherited by everything the test starts. If a developer exports `BF_TEST_FRESH_INTERPRETER=1` in their shell, isolation is silently off: my reference run *is* that case. It would be safer to also require that xdist is absent (for example, no `PYTEST_XDIST_WORKER`) before running in-process, or to use a per-run token instead of `'1'`.

## Are the timeout and the kill cleanup correct? No (B1).

**B1 (should fix): on timeout the hung forked child is left running.**
- What R3 did: limit 15 s, with the probe hanging the forked child.
  - The parent reports "did not finish in 15 s", which is correct.
  - Two seconds later, `ps` shows the forked child still alive: `14964 ppid=1 … Python -m pytest … test_a_kill_…[tree]`, reparented to launchd. My control killed it.
- Cause: `subprocess.run(timeout=…)` kills only the child pytest. Its fork, the process that actually hangs, is in the same process group but is not signalled.
- Failure scenario: a real fork deadlock leaves one orphan per timed-out node. Each orphan holds its staging directory, its open files and any lock it had. The orphans accumulate across suite runs, and nothing reports them.
- Fix: run the child with `start_new_session=True` through `Popen`. On timeout, `os.killpg(proc.pid, SIGKILL)`, then `proc.communicate()` to collect its output.
- Minor: on timeout, only stdout is shown and stderr is dropped.

## Do the architecture rules pass? Yes.

- It is test-only: `tests/fresh_interpreter.py` and `tests/conftest.py`, plus markers on 3 tests.
- It uses only public pytest hooks (`pytest_pyfunc_call`, `pytest_runtest_call` as a wrapper, `pytest_configure`), no private cross-module names, and no production import.
- R4: `tests/architecture` 60 passed. Collection: 1796, unchanged.

## Other notes (non-blocking)

- **N2:** the parent's command-line options are not passed to the child: `-W`, `--basetemp`, `-o`, `-c` and `--rootdir`. The child always runs with `-p no:cacheprovider` from `config.rootpath`. That is acceptable for these tests, but worth stating in the docstring.
- **N3:** the skip mapping depends on the summary text (`1 skipped` and no `passed`). Any change to pytest's summary format breaks it. It also never reports "skipped" for a child that skips during setup and errors in teardown. A structured report (junitxml) would make S1 and N3 robust together.
- **N4:** my r1 recommendation (b) was this approach. B2 is handled correctly: the warning is recorded rather than relying on `-W`.

---

## r3 re-verification (c6-e3)

- Patch: `S/cp8/deferred/c6-e3/patch.patch`. sha256 154ac489…f82c verified. Base cb9a9cbf2.
- I applied it in my own worktree, `S/cp8/review-lane/c6e3`, now removed. I only read the author's worktree.
- Controls ran 20:48–20:49 through `run-locked.sh build`, one invocation per script, none nested.
  - Outputs: `S/cp8/review-lane/c6e3-controls.out` and `c6e3-r3b.out`.
  - The mapping probe was adapted to the new child option, as `c6e2-extra/test_zz_fresh_mapping_r3.py`.

### Verdict: ACCEPT

B1, S1, N1 and N3 are resolved, and N2 is documented. One new non-blocking note, N5, covers how widely the xfail refusal applies.

**Hazard under `-n 4` (R1).** 56 passed, 1 skipped. All 14 forks logged `active_count=1 os_threads=1` across gw0–gw3.

**B1: resolved (R4).**
- Two nodes under `-n 2`, with a 15 s limit, and the probe hanging each forked child.
- Both nodes fail with "…its session was killed".
- Both recorded hung pids (39911, 39912) are **gone** 2 s later. In r2 the forked child survived as an orphan.
- Mechanism: `Popen(start_new_session=True)`, then `os.killpg(child.pid, SIGKILL)` and `communicate()`.
- Both stdout and stderr now appear in the failure message.

**Mapping (R2), compared with the in-process reference (`--fresh-interpreter-child`):**

| Case | Reference | Through the plugin |
|---|---|---|
| pass (the body really runs in the child) | PASSED | PASSED |
| odd ids (`a\nb`, `x y,[z]`, `é`) | PASSED | PASSED |
| failure | FAILED | FAILED, with output |
| failing subtest | FAILED | FAILED |
| `pytest.skip` | SKIPPED | SKIPPED, with the reason, read from the child's junitxml |
| setup error in the parent | ERROR | ERROR; the child is not run |
| setup error in the child | ERROR | FAILED |
| teardown error in the child | ERROR | FAILED |

The last two report a failure where pytest itself reports an error. That is now documented in the module docstring and is acceptable.

**S1 (xfail): resolved by refusal.** `fresh_interpreter` combined with `xfail` raises a `UsageError` (record N4).

**N1: resolved.** The child is selected only by `--fresh-interpreter-child`, an option registered by the plugin and passed on the command line. Nothing in the environment is inherited by later processes. The record's N5 shows an exported `BF_TEST_FRESH_INTERPRETER=1` no longer turns isolation off.

**N3: resolved.** The skip reason is read from the child's `--junitxml` report, and it counts only when there is exactly one test case and its only outcome is `skipped`.

**New risk 1: the junitxml location and cleanup. Safe.**
- The report goes into `tempfile.TemporaryDirectory(prefix='fresh-interpreter-')`, under the per-user `$TMPDIR`. It is removed when the `with` block exits, on the timeout path too: the `pytest.fail` happens inside the block, after `killpg` and `communicate()`.
- `$TMPDIR/fresh-interpreter-*` count: **0** before R1, after R1 (14 child runs), after R2, and after R4 (two timeouts).
- When the parent also uses `--junitxml`, the reports don't collide: the parent's report lists its own 10 test cases.
- If a project setting ever disabled the junitxml plugin, `ElementTree.parse` would raise and fail the test loudly, not silently.

**New risk 2: how widely does the `UsageError` apply? Session-wide, before deselection. This is N5 (non-blocking).**

A temporary file held one test marked both `fresh_interpreter` and `xfail`, plus an unrelated unmarked test:

| Run | Result |
|---|---|
| (a) a different file only | 18 passed (not affected) |
| (d) the unrelated test's node id only | 1 passed |
| (b) the directory with `-k test_unrelated` | **exit 4**, the refusal message, "no tests ran" |
| (c) that file with `-m "not fresh_interpreter"` | **exit 4** |
| (e) `--collect-only` of the directory | **exit 4** |
| (f) all of `tests/` with `-n 4 -k catalogue_capture` | **exit 3**, "no tests ran"; the refusal message does not appear in the summary lines I captured |

So any run that *collects* the offending file aborts entirely, even when the offender is deselected, and under xdist it surfaces as a less legible exit 3.

This is acceptable for a misuse guard: it is loud, and it fires only when someone writes the forbidden combination. But two refinements are worth considering:
- refuse only the items that are actually selected, by running the check with `@pytest.hookimpl(trylast=True)` after `-k`/`-m` deselection;
- or give each offending item its own collection error, so unrelated tests still run.

Today no test in the suite combines the two markers, so it has no effect now.
