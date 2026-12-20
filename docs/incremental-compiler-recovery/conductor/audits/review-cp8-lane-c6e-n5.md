# Independent review: C6E-N5 (xfail refusal after deselection)

- Patch: `S/cp8/deferred/c6e-n5/patch.patch`. sha256 30a23db7…a517 verified. Base d97a5c820.
- Test-only. My worktree was `S/cp8/review-lane/b3-n5`, now removed.
- Controls ran 21:23 through a single `run-locked.sh build`; output in `b3-controls.out`, section 4. Record: `batch3.out`.

## Verdict: ACCEPT

**The change.** The check moves from `pytest_collection_modifyitems(config, items)` to `pytest_collection_finish(session)` over `session.items`. That runs after `-k`/`-m` deselection, so only selected offenders are refused. The docstring was updated to match.

**Evidence.** A temporary file held one test marked both `fresh_interpreter` and `xfail(strict)`, plus a plain test:

| Run | Exit | Result |
|---|---|---|
| serial, `-k plain` (record N1) | 0 | 1 passed, 1 deselected |
| serial, `-m "not fresh_interpreter"` (mine) | 0 | 1 passed, 1 deselected |
| `-n 2 -k plain` (mine) | 0 | 1 passed (under xdist too) |
| `--collect-only -k plain` (mine) | 0 | 1/2 collected |
| serial, selected (record N2) | 4 | the refusal message |
| `--collect-only`, selected (mine) | 4 | the refusal message |
| `-n 2`, selected (mine) | **3** | "no tests ran"; the refusal message does not appear among the lines I captured |
| record NC: the check moved back to `modifyitems` | 4 | `-k plain` is refused again |

The fresh-interpreter tests under `-n 4`: 56 passed, 1 skipped (record).

## Note (non-blocking)

**N1, carried over from r3:** under xdist, a *selected* offender still surfaces as exit 3 (an internal error in the worker), not as a legible exit 4. That is the remaining half of my r3 N5. It is acceptable, because it fires only on the forbidden combination. A `pytest_configure`-time check on the controller, or `pytest.exit(..., returncode=4)`, would make it legible.
