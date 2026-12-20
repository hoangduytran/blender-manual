# Parallel maintenance lane (owner 13:11 and 13:12): records that need no code

- `collision-table.md`: which files each deferred item touches, and when each item can start without crossing mandatory work (auditor accepted, LN-1 to LN-3).
- `c5i-abef-ln1-analysis.md`: C5i-a, C5i-b, C5i-e and C5i-f are kept with no code. Each one cites its guideline:
  - LogMethod dispatch;
  - the closed `git count-objects` vocabulary;
  - persisted spellings;
  - `_scan_rst`, where publishing the name would only be a rename, which Option 1 rules out.
- `c5f-prime-gap-design.md`: the PRIME_GAP measurement design, with its decision rule fixed in advance. It must be re-read against the watcher after M4, before any run.

## Lane increments committed (owner 13:12 terms; each one independently reviewed)
| Item | Commit | Exact-commit run | Review |
|---|---|---|---|
| C5i-d: `po_delta` reads through Babel's public `Catalog.get`; adds the stale A→B→A test | ca29bb1d13572a4e0d35f7ea08ed881dfa493c3a | 1712 = 1710 + 2, 0 uncommitted | round 1: accepted with fixes (B1); round 2: ACCEPT (`audits/review-cp8-lane-c5i-d2.md`) |
| C6-a: drop the redundant tools path inserts in 11 test modules; node ids identical | 291c361817a8fb05fe8b67111e4de385e7171c72 | 1712 = 1710 + 2 | ACCEPT (r1, r2) |
| C6-g: permanent `pyrightconfig.json`; reportMissingImports goes 348 → 1; baseline is 1,258 errors in 282 files (the raw JSON is gzipped) | f48393fb6dd7028c35034f03032264abd60cf262 | 1712 = 1710 + 2 | ACCEPT (r2) |
| C6-c: `tests/conductor/README.md`, an index of 36 harnesses | aa30ccb498e3aacc93cc3fec489002a7d48b168c | documentation only | ACCEPT (r2) |

Open follow-ups, queued for the lane:
- C5i-d S1: a stale test for two disjoint records, which pins the baseline clause; mutant M1b survives today.
- C6-c N5: change the wording to "retire only together with its importing test".
