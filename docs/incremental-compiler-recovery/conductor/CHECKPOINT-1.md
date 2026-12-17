# Checkpoint 1 · Consolidate and qualify the authoritative MIHR foundation

Date: 16–17 December 2026. Branch `feature/new_make_for_foreign_languages`.

- Runtime commit: `f50ba2ae6`.
- Report and test-hygiene commit: the commit that adds this file.
- Pushed to `origin` for review.

## Integration status

| Item | State |
| --- | --- |
| Revision 2.0 local integration | `daae19dc9` (rollback reference `codex/mihr-r21-local-rollback`) |
| Qualified isolated candidate | `d43b97570` (24 commits, 101 files over `daae19dc9`) |
| Pre-integration head of the feature branch | `b4c5e16e6` |
| Integrated | Fast-forwarded into the feature branch with Conductor commits `c9384eb63`…`f50ba2ae6`, then pushed for review on the user's instruction |
| MIHR eligibility expansion | Committed as `967f4b19f` and `3a2d5acb3`, then reverted in `805f76095` under the user's "consolidate first" order. The design remains in history |
| Git persistence | Opt-in only. All Git flags default off (`build_config`). Nothing in this checkpoint enables it |

## Problem

`d43b97570` was qualified in isolation by the previous agent. It had not been integrated, and it had not been independently verified. Its claims were:

- 640 matched saves;
- 49 fault cases;
- 560 tests and 30 subtests;
- removing the sidebar warm-up eliminates multi-second worker queue outliers.

Its rehearsal of upgrading and rolling back an existing cache did not cover the final commit.

## Root cause of the queue outlier (re-derived)

The queue outlier was the furo sidebar warm-up running inside synchronized MIHR render workers.

- **The fix.** `b29cdff44` skips the warm-up when the serving socket or authoritative mode is active (`prewarmed_sphinx.py:498`).
- **Default builds are unchanged.** With both flags off, the code is identical to `daae19dc9`.
- **The measured candidate applies to the integrated commit.** `b29cdff44` and `f50ba2ae6` have the same rendering path. The only runtime differences are:
  - the profiling flag is now read centrally;
  - `GIT_NO_REPLACE_OBJECTS=1` is set for Git;
  - Find snippets use the original accented text.

## Performance (independent re-derivation of the 640 matched saves)

The numbers were recomputed from `matched-results.json` and each lane's `cases.jsonl`. The previous `verify-results.py` hard-coded `synchronization='PASS'` and `eligible_full_page_reloads=0`; this check computes both.

| Metric | Control (`614c0d38f`, warm-up on) | Candidate (`b29cdff44` ≡ `f50ba2ae6` render path) |
| --- | ---: | ---: |
| Saves | 320 | 320 |
| Maximum worker queue, Git | 3,591.1 ms | 0.685 ms |
| Maximum worker queue, native | 5,144.2 ms | 0.765 ms |
| Generation or status problems | 0 | 0 |
| Eligible full-page reloads | 0 | 0 |

Each cell has 10 saves. The P95 is nearest-rank, which equals the maximum at n = 10. Selected cells, in ms from save:

| Cell | HTML median | HTML P95 | Ack median | Ack P95 |
| --- | ---: | ---: | ---: | ---: |
| Git fr concentrated 50 | 483 → 460 | 4,059 → 527 | 722 → 715 | 4,319 → 758 |
| Native fr concentrated 50 | 480 → 479 | 5,608 → 530 | 810 → 776 | 5,898 → 813 |
| Native vi concentrated 50 | 405 → 396 | 3,187 → 614 | 734 → 726 | 3,472 → 932 |
| **Native fr distributed 10 (regression)** | 441 → 480 | **621 → 897** | 758 → 788 | **928 → 1,327** |
| Git fr concentrated 10 (regression) | 179 → 199 | 196 → 222 | 398 → 426 | 484 → 443 |

[All 32 cells](/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP1-GIT.cTZ0WM/evidence/matched-cells.md).

- **Targets.** The required target is save → correct HTTP below 1 s, median and P95, in every cell. All 32 candidate cells meet it; the largest HTML P95 is 896.8 ms.
- **The regression.** The native fr distributed-10 cell rose to 1,327 ms for the durable acknowledgement. That is a single save, and the cause is not yet identified.
- **HTML/Find skew.** The 10 ms observed skew tolerance is **not met**. Across n = 640:

  | Skew measure | Median | Nearest-rank P95 | Max | Saves above 10 ms |
  | --- | ---: | ---: | ---: | ---: |
  | Endpoint | 4.87 ms | 19.78 ms | 67.37 ms | 216 |
  | Header-bound | 12.44 ms | — | 161.71 ms | 483 |

  Every save served a matching generation. Ledger item B8 records what the tolerance should mean.

## Correctness

- **Regression suite.** At `f50ba2ae6`, with the bare `python3 -m pytest -q -n 6 tests` command:
  - first run: 601 passed, 1 skipped, 30 subtests;
  - second run: 600 passed, 1 failed, 1 skipped, 30 subtests.
  - **The failure.** It was `test_included_fragment_updates_only_owning_documents`, which asserted the order in which documents are read. Under parallel reads Sphinx may log `y` before `x`. The test has had this flaw since `b893ee935`, and only the test changed: it now compares the sorted list (6 of 6 isolated reruns passed). The result after the fix is in the regression log linked below.
- **Fault cases.** All 49 fault cases in `test_mihr_authoritative_faults.py` passed. That matches `0f3414491`.
- **Full Manual check with Git on.** This used the reduced matched harness on Vietnamese: 1 trial each of concentrated and distributed 1 and 5, plus a 12-document seed.
  - Every case passed.
  - Each eligible save published matching HTML, Find and Chrome DOM generations.
  - Five-message saves changed exactly one document (concentrated) or five documents (distributed). No page reloaded.
- **Code review of `daae19dc9..d43b97570`.** No blockers with the flags off. The default-off guarantees hold:
  - no Git subprocess;
  - no native-cache guard file is created;
  - the legacy sidebar path is unchanged;
  - the GC freeze happens only in forked render children.
  - The one exception is by design: a root whose receipt carries a pin recovers natively through `git`.

Single-trial Vietnamese measurements on `f50ba2ae6` with Git on (n = 1 per case), against the `b29cdff44` median (n = 5):

| Case | HTML ms | Find ms | DOM ms | Ack ms | `b29cdff44` ack median (max) |
| --- | ---: | ---: | ---: | ---: | ---: |
| concentrated-1 edit | 132 | 132 | 134 | 503 | 387 (404) |
| concentrated-1 restore | 113 | 112 | 109 | 425 | 380 (422) |
| distributed-1 edit | 122 | 122 | 118 | 457 | 385 (416) |
| distributed-1 restore | 109 | 108 | 104 | 415 | 396 (409) |
| concentrated-5 edit | 132 | 134 | 128 | 443 | 415 (518) |
| concentrated-5 restore | 104 | 104 | 100 | 399 | 402 (405) |
| distributed-5 edit | 297 | 305 | 292 | 583 | 496 (511) |
| distributed-5 restore | 289 | 294 | 285 | 572 | 511 (541) |
| seed-12 native fallback, edit | 29,798 | 29,951 | — | 25,438 | 24,064 (n = 1) |

- **Acknowledgement times.** Four of the eight acknowledgements are above the earlier maximum. With n = 1, this neither confirms nor excludes a regression. Unlike the earlier runs, the private Git repository was new.
- **Next step for this.** A matched re-run at n ≥ 5 is scheduled under priority 2, persistence and sustained operation.
- **What stays under target.** HTTP stays below 1 s for every eligible case. The 12-document seed is the native fallback and takes about 28–30 s on both commits.

## Recovery and rollback

**Upgrade and rollback rehearsal** (`tests/conductor/upgrade_rollback_rehearsal.sh daae19dc9 f50ba2ae6`):

- **Setup.** The rehearsal used an APFS clone of the qualified en+vi Full Manual root (3.6 GB) in a disposable detached worktree. The source fixture was not modified.
- **Normalisation.** The first build ran at the old revision because the clone path changed. It read all 2,451 documents per language, as expected, and took 597 s.

| Transition | Sphinx (en and vi) | Wall | Pages | Doctrees | MO | Environments | Links | Rewritten |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| old warm | build skipped (verified) | 0.44 s | 4,908 kept | 4,902 kept | 2,452 kept | 2 kept | 3,300 kept | nothing |
| **upgrade old → new** | 0 added, 0 changed, 0 removed; no targets out of date | 10.63 s | 4,902 kept, 6 regenerated | 4,902 kept | 2,452 kept | 2 kept | 3,300 kept | see note 1 |
| new warm | build skipped | 0.42 s | all kept | all kept | all kept | all kept | all kept | nothing |
| **rollback new → old** | 0 added, 0 changed, 0 removed; no targets out of date | 10.07 s | 4,902 kept, 6 regenerated | 4,902 kept | 2,452 kept | 2 kept | 3,300 kept | the same set |
| old warm | build skipped | 0.42 s | all kept | all kept | all kept | all kept | all kept | nothing |

1. Each revision change rewrote:
   - per language: `genindex`, `search`, `404`, `objects.inv`, `searchindex.js`, `.buildinfo`, `.htaccess` and `.actual-static.json`;
   - the English Find index (one-time heading-cache rescan);
   - the build-config snapshot and the warm-start fingerprint.

The PO checksum was unchanged. With the flags off, no Git repository, no `.mihr-environment-git` guard and no private repository were created.

**Git-disabled native recovery on `f50ba2ae6`.** After the Git-on saves above, the harness:

1. stopped LiveHTML;
2. removed the three Git variables;
3. ran a one-shot native build.

**Result: PASS in 15.24 s.** In detail:

- The receipt pin was cleared and the guard removed.
- `environment.pickle` was materialized.
- Rendered state equals compiled state, with nothing pending, so the acknowledged translations were kept.
- The page bytes and the page and doctree identities did not change.
- Sphinx reported "no targets are out of date".

The previous agent's runs at `b29cdff44` took 15.43 s (vi) and 15.01 s (fr).

The fixture's warm root, its PO files (both OK) and its RST hashes were restored identically.

## Rollback procedure (for approval; not executed on the integrated checkout)

1. Stop LiveHTML for the managed root.
2. If Git persistence was ever enabled on the root:
   1. run one one-shot build with `BF_LIVEHTML_ENVIRONMENT_GIT*` unset;
   2. confirm that the compiler receipt has no `environment_git` key and that `.doctrees/<lang>/.mihr-environment-git` is gone.
3. `git switch --detach daae19dc9` (or `git reset --keep daae19dc9` on a local branch) in the checkout that serves the root.
4. Run `BF_MANAGED_BUILD=1 python3 tools/launcher.py build --build-root <root> --langs <langs> --local`.
   - Expected: 0 out-of-date documents; only the generated pages, `searchindex.js` and the English Find index are rewritten.
5. Forward again: switch to `f50ba2ae6` or later and repeat step 4. The expected result is the same.

## Safety

These were preserved, verified by checksum, status or listing:

- the integrated checkout's dirty `manual/getting_started/configuration/defaults.rst` (sha1 `bf8051f3…`) and the untracked `build-managed/`;
- production services, which were not touched;
- draft PRs #1–#3;
- the rollback branches;
- the rehearsal source fixture;
- the benchmark fixture `BLENDER-LIVEHTML-20261215-131046/manual-checkout`, whose root identity, PO and RST were all restored;
- the previous agent's evidence, which was only read.

The harness was cloned into a new folder, so no new files were written into the earlier evidence.

Disposable resources still present, because deletion needs explicit approval in this session:

- the rehearsal checkout `BLENDER-CONDUCTOR-REHEARSAL.99bNqt/checkout`, with its cloned `build-managed` (marked `.conductor-rehearsal-owned`; registered as a Git worktree);
- the harness's retained root `BLENDER-CONDUCTOR-CP1-GIT.cTZ0WM/bench/full-manual.kjds0I/chrome-retained-root` (4.1 GB, APFS clone).

## Outstanding

- **P4** Git retention: there is no limit on pins, packs or damaged copies.
- **P9** Retire the native-plus-Git mirror mode.
- **P10** Fail loudly when the authoritative bootstrap fails.
- **P11** Build-config schema and cross-version pickle loading.
- **B8** The meaning of the 10 ms skew tolerance.
- **CP3 findings:**
  - the watcher's moved-tree check never fires;
  - a missing include keeps its old owners;
  - the bounds truncate the occurrence table instead of refusing the document.
- **Ack variance.** The single save at 1,327 ms (native fr distributed 10) and the higher single-trial acknowledgements on `f50ba2ae6` need a matched n ≥ 5 re-run.
- **Unverified:** physical power loss and APFS journal replay; the optional cold-build matrix (`BLENDER_MANUAL_BUILD_TESTS=1`); sustained operation (soak).

## Next checkpoint

The next checkpoint is priority 2: durable persistence, retention and sustained operation. It covers:

- a Git retention policy that honours receipt pins;
- the mirror-mode decision;
- loud bootstrap failure;
- a matched acknowledgement re-run;
- a soak test with storage-growth accounting.

## Evidence

- [Rehearsal evidence](/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-REHEARSAL.99bNqt): `compare-*.json`, `*.log`, `sphinx-summary.txt`.
- [Git-on / Git-off Full Manual run](/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP1-GIT.cTZ0WM/bench/full-manual.kjds0I): `timed-vi/cases.jsonl`, `timed-vi/native-rollback.log`.
- [Matched re-derivation](/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP1-GIT.cTZ0WM/evidence/matched-reverify.json) and [cell table](/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP1-GIT.cTZ0WM/evidence/matched-cells.md).
- [Regression log](/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP1-GIT.cTZ0WM/evidence/regression-cp1.log).
- [Ledger](LEDGER.md) · [Resume record](RESUME.md).
- Tools: `tests/conductor/verify_matched_evidence.py`, `cache_inventory.py`, `upgrade_rollback_rehearsal.sh`.
