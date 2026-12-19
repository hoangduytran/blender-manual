# CP8 C4p-2b evidence: publication consistency of the reading-hint resources

| Commit | What | Exact-commit suite |
|---|---|---|
| cee5462b0 | hints follow the REPEAT revision (env digest), native snapshot carries hints, single manual_config.json writer | cee5462b0-exact.txt: 1428 passed, 2 skipped |
| 580345c7f | review B1/B2 (managed paths publish; manual_config.json out of the warm-start fingerprint), F3-F5, N3 | 580345c7f-exact.txt: 1435 passed, 2 skipped |
| 5324400b4 | review V1 (never create directories: no unmarked root), V2, V3; auditor round 21 | 5324400b4-exact.txt: 1439 passed, 2 skipped |
| 3c97d505d | review Y3: structural test of run_live's post-startup publication | 3c97d505d-exact.txt: 1441 passed, 2 skipped |

Review: `../../../audits/review-cp8-c4p2b.md`. The first review accepted after fixes with B1 and B2 blocking. Fix verification found V1, a blocking regression. Fix verification 2 accepts 5324400b4.

## Persistence changes (declared for the independent review)
- New pickled Sphinx environment attribute `repeatable_reading_hints` = (schema, sha256 of the derived bytes). It is set in `on_env_updated`, beside the REPEAT revision and before the pickle, so pins and rollbacks restore it. Old pickles read it as absent and gain it once. env_version stays 5.
- The warm-start output fingerprint excludes the top-level `<lang>/manual_config.json` (`build_config.CONFIGURATION_OUTPUT_FILES`), so a presentation toggle keeps the receipt verified and renders nothing (owner 14:52). Existing receipts fail once after upgrading.

## Evidence
- Base regressions: base_regressions.txt, base2_regressions.txt, base3_regressions.txt. The new tests fail on their predecessor commits because of the defect they cover.
- Mutations, all killed except R8, S5 and Y3:
  - implementer: mutations.txt, mutations2.txt, mutations3.txt and scripts/;
  - reviewer: review/mutations*.txt and review/tools/.
  - R8 and S5 are notes. Y3 is now covered by 3c97d505d.
- Real managed builds (BF_MANAGED_BUILD=1) on disposable Reduced Manual copies:
  - managed/summary.txt: a pills toggle is verified with no sphinx-build, and the file is current;
  - v1/summary.txt: before V1, a snapshot on a fresh root leaves an unmarked root and the next build fails with rc=2; after the fix, no root is created and the build succeeds with rc=0;
  - v1/live.log: a real managed liveall cold start wrote manual_config.json for en and vi;
  - the reviewer's logs are in review/ (m*, f*, g*, h*, d*).
- Timing (measure/): `_export_reading_hints` on a warm build with no changes went from 22.5–26.2 ms (re-derived on every build) to 0.17–0.19 ms (hashes the file); the output bytes are identical. The whole-run walls in measure/walls.txt are rc=1 runs without a compile receipt and are not a build-time claim. The Full Manual saving is not measured.
- Line deltas (line_deltas.txt): net +231 production lines against dc62b87d9 (serving.py +81, repeatable_builder.py +74, build_config.py +29 by line_deltas.txt, about +41 by the auditor's round 22 count). To be offset in C4p-3, the retirement of server-side pilling.

## Why the run_live test is structural (auditor R22-1)
No existing harness drives `watcher.run_live`'s startup. It starts the HTTP server, the watchers and the control socket, so a behavioural unit test would need a new harness. The test in `tests/livehtml/test_watcher.py` checks that the client documents are published right after the startup geometry. It fails when the call is removed. It would not catch the call being moved into a dead branch.

The behavioural proof is the real cold liveall run (v1/live.log). The same run is repeated in C4p-4 qualification, as recorded in the §Q note of 20:40.

## Known separate defect (not fixed here)
A managed `search-index` on a fresh root writes `.build_config*.json` into an unmarked root, so the next build refuses that root. This is also present on dc62b87d9 (v1/si/). It is planned as C5k.
