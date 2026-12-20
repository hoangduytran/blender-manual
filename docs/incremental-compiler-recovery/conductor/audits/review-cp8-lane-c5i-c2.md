# Independent review r2: CP8 C5i-c2 (public key spelling pinned)

- Patch: `S/cp8/deferred/c5i-c2/patch.patch`. sha256 d9b16219…661a verified. Base 0e105b8bc.
- Scope: test and docs only. It touches `test_watcher.py`, `test_catalogue_capture.py` and `ln1-analysis.md`.
- Lock: reading and analysis only, as the coordinator instructed. I ran nothing; runtime evidence is the record's `controls-r2.txt` (`run-locked.sh build`, 16:16).

## Verdict: ACCEPT

r1 B1 (no test pinned the public spelling) is resolved.

**The pin.** The new `test_the_counts_keep_their_public_spellings` (`test_catalogue_capture.py:25-29`) checks two things:
- `set(counts()) == {'reads', 'reused'}`: the exact key set, so no key is missing and none is added.
- `type(key) is str` for every key: the keys are plain strings.

The second check matters. A `StrEnum` member compares and hashes equal to its value, so the set check alone would also pass if `counts()` returned the members. The type check closes that gap, and the record's NC3 (`return dict(_COUNTS)`) shows it does: 1 failed.

The test runs in any order. `_COUNTS` holds both keys from import time (`catalogue_capture.py:122`), and the test reads only the keys, never the counts.

**Controls in the record (`controls-r2.txt`):**

| Control | Change | Result | Verdict |
|---|---|---|---|
| NC1 | `READS='read'` | the spelling test fails; 1 failed, 22 passed | killed (it survived in r1) |
| NC2 | `counts()` returns `{}` | 7 failed, including both watcher read-once tests | killed |
| NC3 | `counts()` returns the members | 1 failed | killed |

The file was restored, checked with cmp.

**Focused runs in the record:**
- `test_catalogue_capture`: 18 passed.
- `test_watcher`: 54 passed and 5 subtests passed. Both read-once tests show PASSED, not SKIPPED.
- Collection is 1797 (1796 + 1).

r1 Q1 is unchanged: splitting the combined assertion lost no coverage.

## Notes (non-blocking)

- **N1:** The docstring says `counts()` "is read by plain key outside the tests (probes, benchmarks)". My grep at the base found no such reader in `tools/`, `tests/` or `build_files/`, and C5i-c N2 says there is no production reader. Reword it as the contract for future plain-key callers rather than a description of existing ones.
- **N2:** `ln1-analysis.md` now cites the new line numbers (`:406`/`:409`/`:425`/`:428`) and the pinning test. This resolves r1 N2.

## Controls (run 20:31 through `run-locked.sh build`; output in `S/cp8/review-lane/c5ic2-controls.out`)

My worktree had 0e105b8bc + c5i-c2 r2, with c6-e also applied; the two patches touch no common file.

| # | Control | Result |
|---|---|---|
| focused | `test_catalogue_capture` | 18 passed |
| NC1 | `READS='read'` | 1 failed (the spelling test) |
| NC3 | `counts()` returns the members | 1 failed |
| NC4 (my addition) | an extra key `EXTRA='extra'` in the enum and `_COUNTS` | 1 failed. The set-equality check also pins "no extra key". |

Every file was restored with `git checkout`.

## Final verdict: ACCEPT
