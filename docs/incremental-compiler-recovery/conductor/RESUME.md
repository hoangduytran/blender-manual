# Conductor resume record

Read this first when continuing the multilingual Manual development. Then read [LEDGER.md](LEDGER.md) and the master design package.

## Active work and continuation procedure (keep current; updated 2026-12-18 18:00 UTC)

**Rule: an interrupted agent must be able to continue from this section alone.**
Standing instructions: `tests/project_files/CONDUCTOR-RESUME-PROGRAM.md` (program, Hoang's words) and
`tests/project_files/CONDUCTOR-AUTONOMOUS-EXECUTION-POLICY.md` (execute all checkpoints sequentially,
report without stopping); progress table `tests/project_files/CONDUCTOR-PROGRAM.md`.
All absolute paths: Hoang's `~` is `/Volumes/1TB_BK/mini_sequoia`; evidence lives under
`/Volumes/1TB_BK/hoangduytran/Downloads/`.

| Item | Value |
| --- | --- |
| Publication rule | Every qualified increment is committed, pushed and verified on origin before it is reported, with full SHA + GitHub URL (permanent rule in CONDUCTOR-AUTONOMOUS-EXECUTION-POLICY.md, 2026-12-17) |
| Architectural principle | MIHR is a rendering optimization, not a language processor (permanent, all languages; CONDUCTOR-AUTONOMOUS-EXECUTION-POLICY.md) |
| Branch / last verified commit | `feature/new_make_for_foreign_languages`; origin verified (git fetch, 2026-12-18 11:59 UTC) to contain P46 `11d69a198` and the owner's `14c6cff4a`; P47 (audit corrections) pushed next (see LEDGER) |
| Active stage | Checkpoint 3 (eligibility). Steps 1–2 structural and step 6 admonitions (`4b5eed461`) qualified; architectural correction P28 in force. 2026-12-17: structure-by-structure work stopped at Hoang's request; generic marker-based rendering investigated and verified at Full Manual scale (LEDGER P30, `MARKER-INVESTIGATION.md`), not yet live. Permanent rule added: marker identity (policy). |
| Running (detached) | none |
| Reduced Manual (owned fixture) | `/Volumes/NVME_9904TB/MYPART/hoangduytran/Dev/programming/blender-manual-test` (marker `.reduced-manual-owned`; now includes `--add-document` `modeling/curves/selecting`, `modeling/curves_new/selecting`; catalogue checksums `BLENDER-REDUCED-MANUAL-EVIDENCE/test-po.sha256`) |
| CP3A baseline | `/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/cp3/eligibility-baseline.json` (Reduced Manual) and `eligibility-full-manual.json` (Full Manual doctrees): eligible now vi 841 / 48,372 translated (1.74 %), fr 331 / 44,005 (0.75 %); first blocking reason definition_list, stale_location, inline_markup, heading, admonition |
| Review policy (Hoang, 2026-12-18 11:30 UTC, permanent) | The independent standards audit (project file `audits/standards-audit-2026-12-18.md`) is the baseline: show each finding resolved (finding → correction → test → commit, `reviewer-pack/FINDINGS-RESOLUTION.md`), never another self-graded report. Every major checkpoint gets an independent source, standards and evidence review; keep self-assessment apart from independent review. A rule is never 'passed' because its violations are recorded as debt. One owner of mihr.git maintenance; preserve original exceptions; public documented shared helpers; legacy migration transitional (MIHR-REPOSITORY.md §9.1). Reduced Manual only; no unrelated repository-wide refactoring; final standards audit still mandatory |
| Next actions | 2026-12-18 19:30 UTC: owner 16:06 items 1–4 done (P51–P55); partial and completed pins (P57); review of 015cc5d1f and owner 17:19 resolved (P58); review of 6fb3e49aa resolved (P59: discriminating recovery test, restart gate shown with MIHR off, n = 10 table; completed commit after publication tried and reverted). Done since: native continuation investigation (§2.5, owner decision needed for a smaller representation); shared PO capture (P60). Next, in order: (b) the resident catalogue for server-owned edits (16:31 notes); (c) point 7: English RST; (d) item 5: one-second target; then defaults, CP6–CP9 and the final checkpoint (owner 17:56, design doc section E: consolidation audit, DEVELOPMENT-STANDARDS-AUDIT.md, PRODUCTION-CODE-INVENTORY.md). Partition switch stays off by default. |
| Open items carried | 367 ms vi Git commit (P16); vi 404 for ≈180 ms while an override is removed under LiveHTML (P21); stale French locations (P18); queue outliers 2.0/4.7 ms; B8; B10 |
| Outstanding user decisions | P4, P9, Q3, B8 fix, P14 (see LEDGER); decisions 1–4 of the P41 review answered 2026-12-18 09:26 |

### Earlier Checkpoint 2 record (12:4x UTC; historical)


| Item | Value |
| --- | --- |
| Branch / last local commit | `feature/new_make_for_foreign_languages` / see `git log -1`; origin is at `c8346ed84` until the CP2 push |
| Active stage | Checkpoint 2 (priority 2). Done: B8 (`~/Downloads/BLENDER-CONDUCTOR-CP2-B8/evidence/B8-SUMMARY.md`); soak attempt 6 (`~/Downloads/BLENDER-CONDUCTOR-SOAK.dp2XGt/`); retention interrupts with the temporary-pack fix; B10 native fr n = 30 per cell (`~/Downloads/BLENDER-CONDUCTOR-CP2-B10/cells.md`); suite 623 passed at `8c348734a`. **Running since 12:44 UTC: one-hour soak** `KEEP_CHECKOUT=1 tests/conductor/soak.sh 8c348734a <owned clone> <CP2-TRACE bench> ~/Downloads --rounds 1200 --idle 300` (detached, pid 87203; evidence `~/Downloads/BLENDER-CONDUCTOR-SOAK.22sILT/`, driver log `~/Downloads/BLENDER-CONDUCTOR-SOAK-long-driver.log`, which ends with `evidence: … (exit N)`). If interrupted: stop any `launcher.py liveall` whose cwd is that checkout, check its PO files against `fixture-po.sha256`, rerun with `SOAK_EVIDENCE=<that dir>`. Then: fill the long-soak section of CHECKPOINT-2.md, rev 2.4 ZIP, push. |
| Benchmark fixture (owned clone, the only one benchmarks may displace) | `~/Downloads/BLENDER-CONDUCTOR-FIXTURE/manual-checkout` (marker `.conductor-fixture-owned`; transaction state beside it in `manual-checkout.conductor-bench/`) |
| Shared fixture (never mutate) | `~/Downloads/BLENDER-LIVEHTML-20261215-131046/manual-checkout` — restored 2026-12-17 after the interrupted traced lane (`~/Downloads/BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/restore/`) |
| Harness used by `bench_txn.py` | `~/Downloads/BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/bench` (trace ids, 1 observer per endpoint by default; never set `MANUAL_BENCH_OBSERVERS` above 1 for controlled latency) |
| Verify worktree | `/Volumes/1TB_BK/mini_sequoia/.codex/worktrees/conductor-verify/blender-manual` (detached; `matrix.sh` requires HEAD = the measured commit) |

Continuation:

1. `python3 tests/conductor/bench_txn.py status ~/Downloads/BLENDER-CONDUCTOR-FIXTURE/manual-checkout` — shows every run, its lanes and whether its runner is alive.
2. If a run is unfinished and its runner is dead: `bench_txn.py recover <clone>` (idempotent, moves nothing it cannot verify), then `bench_txn.py resume <clone> <run_id> --detach` to finish only the lanes not done.
3. If the runner is alive, wait; do not start another benchmark (it will be refused).
4. Completed lanes' results are under `<clone>.conductor-bench/runs/<run_id>/bench/full-manual.*/timed-<lang>/cases.jsonl`.

Unattended operation (established 2026-12-17): the desktop app stops an agent session after about 60 minutes without a conversation turn ("idle sweep"), and its teardown kills every process in the session's process group. Long jobs therefore run detached (`bench_txn.py run|resume --detach`, own session and process group) with their state in the manifest. Never run the regression suite or another benchmark while a controlled latency lane runs; intentional contention is a separately labelled test.

## Where things are (updated 2026-12-16)

| Item | Location / value |
| --- | --- |
| Design package rev 2.1 (gitignored) | `$BLENDER_DOC_EN/tests/project_files/new_make_for_all_languages_revision_2.1/` and `.zip` |
| Integrated checkout `$BLENDER_DOC_EN` | `/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual` (also via `/Volumes/1TB_BK/mini_sequoia/Dev/...` symlink). **Work here, on `feature/new_make_for_foreign_languages`; do not create own branches** (user, 2026-12-16). User-owned dirt: `manual/getting_started/configuration/defaults.rst`, `build-managed/` — never touch |
| Push target | `origin feature/new_make_for_foreign_languages` (user: "push to github so reviewer can review it") |
| Disposable verification worktree | `/Volumes/1TB_BK/mini_sequoia/.codex/worktrees/conductor-verify/blender-manual` (detached) |
| Rehearsal fixture (clone only, never modify) | `/Volumes/1TB_BK/mini_sequoia/.codex/worktrees/mihr-r19-qualification/blender-manual` (`build-managed` en+vi, 3.6 GB) |
| Latest prior evidence | `~/Downloads/BLENDER-MIHR-QUAL.91KDOr/` |
| Rollback references | `codex/mihr-r21-local-rollback` (`daae19dc9`), `codex/mihr-r20-local-rollback`, `codex/mihr-r19-local-rollback`, `codex/mihr-stable-rollback`; `b4c5e16e6` is the rev 2.1 consolidation |

## Shell hazard

The interactive zsh profile on this Mac aliases `sleep` to `sudo pmset sleepnow`. Agents must call `/bin/sleep`, never bare `sleep`.

## Test commands

```bash
cd "$BLENDER_DOC_EN"   # or the verify worktree
python3 -m pytest -q -n 6 -p no:cacheprovider tests   # tests/conftest.py sets the import path
# Conductor tools (each has a conservative cleanup()):
python3 tests/conductor/verify_matched_evidence.py <evidence-root>
python3 tests/conductor/cache_inventory.py --compare A.json B.json
tests/conductor/upgrade_rollback_rehearsal.sh OLD NEW FIXTURE_CHECKOUT EVIDENCE_PARENT
# Optional cold matrix (≈5 min, disposable checkout):
BLENDER_MANUAL_BUILD_TESTS=1 python3 -m pytest -q -s tests/build_config/test_incremental_matrix.py
```

## Pending user decisions

1. Git persistence activation (remains opt-in), and its retention window for `refs/mihr/pin-*`, packs and damaged copies.
2. Physical power-loss testing (needs hardware procedure) or accept as documented limitation.
3. Retire the native-plus-Git mirror mode or keep it benchmark-only (P9).
4. Meaning of the 10 ms HTML/Find tolerance (B8): generation agreement is met; observed endpoint skew is not.
5. Location of the external REPEAT ZIP exporter (Q3).

## User priority order (2026-12-16) — consolidate first, expand second, optimise third

| # | Stage | Ledger items | State |
| --- | --- | --- | --- |
| 1 | Consolidate and qualify the authoritative MIHR foundation (Checkpoint 1) | P8–P12, B8, L2–L6 | done 2026-12-17 ([report](CHECKPOINT-1.md)) |
| 2 | Durable persistence, retention, sustained operation: retention policy, mirror decision, loud bootstrap failure, matched ack re-run n≥5, soak | P4–P6, P9–P11, K | |
| 3 | Expand message-level and subtree eligibility (reverted commits `967f4b19f`, `3a2d5acb3` hold the punctuation design) | M2–M9 | deferred by user |
| 4 | Adaptive selector | M6 | |
| 5 | ~~Selection, Page, All operations~~ | O1, O6 | Withdrawn by the owner on 2026-12-18 at 18:59 utc. Generic single-message, multi-message, multi-document and large-change workloads stay |
| 6 | Eliminate managed stemmer search; our Find index as JSON in MIHR Git, per language and document; Find covers untranslated English in translated pages; the Sphinx incremental index-entry defect corrected separately (owner 2026-12-19 01:01, LEDGER P87) | E4, E6 | |
| 7 | REPEAT QA and ZIP export; REPEAT records as deterministic JSON in MIHR Git, PKZ retired after migration (owner 2026-12-19 00:51, LEDGER P84) | Q3 | after English RST |
| 8 | Final production acceptance | all | |

Checkpoint 1 restrictions: no eligibility expansion, no search redesign, no new persistence mechanism, no production changes, Git stays opt-in.

## Log

- 2026-12-16 CP0: independent suite rerun 560/1 skip/30 subtests; four read-only investigations (MIHR scope, Find/stemmer, lifecycle/recovery coverage, REPEAT exporter) folded into the ledger.
- 2026-12-16 CP1+CP2: tests/conftest.py; NFC query + original-span tone folding in index_searcher; suite 566 passed, 1 skipped, 30 subtests.
- 2026-12-16 CP3: coverage tests (tracked documents, renames, include ownership, bounds, damaged environment, idle I/O). Found: watcher moved-tree check never fires with an inventory (`watcher.py:525-530`); missing include keeps old owners (`fragment_owners.py:49-57`); bounds truncate the occurrence table instead of refusing the document.
- 2026-12-16 Eligibility expansion committed then reverted (`805f76095`) on the user's consolidate-first order.
- 2026-12-16 Checkpoint 1: fast-forwarded and pushed `f50ba2ae6`; suite 601/1 skip/30 subtests; 49/49 fault cases; 640 saves re-derived independently (0 generation problems, 0 eligible reloads, queue outlier gone; 10 ms skew not met). Diff review of `daae19dc9..d43b97570`: no blockers with flags off; should-fix items P9–P11 and P4.
- 2026-12-17 Checkpoint 1 complete: upgrade/rollback rehearsal (0 out-of-date both ways), Git-on Full Manual vi saves + Git-disabled native recovery PASS at `f50ba2ae6`, flaky read-order test fixed. Disposable leftovers awaiting deletion approval: `~/Downloads/BLENDER-CONDUCTOR-REHEARSAL.99bNqt/checkout` (git worktree) and `~/Downloads/BLENDER-CONDUCTOR-CP1-GIT.cTZ0WM/bench/full-manual.kjds0I/chrome-retained-root`.
- 2026-12-17 Cleanup (user-approved): moved to the Trash via Finder `~/Downloads/BLENDER-CONDUCTOR-REHEARSAL.99bNqt/checkout` (detached worktree at `daae19dc9`, no tracked changes; only cloned `build-managed`, cloned `locale`, marker; worktree registration pruned) and `~/Downloads/BLENDER-CONDUCTOR-CP1-GIT.cTZ0WM/bench/full-manual.kjds0I/chrome-retained-root` (post-run lane root). Logical size 3.9 GB + 4.1 GB; both were APFS clones, so physical space is released only for their unshared blocks, and only after the Trash is emptied (disk free 173 GiB before and after). All logs, inventories, cases and reports kept.
- 2026-12-17 Checkpoint 1 accepted by the user as the consolidated foundation (`c8346ed84`), not as performance acceptance: B8 and B10 stay open.
- 2026-12-17 01:21–02:23 Traced HTML–Find lane with 4 observers per endpoint: invalid (observer load raised ack median from ≈0.45 s to 14.4 s). Killed at 02:23 by the app's idle sweep (session idle 61 min), which left the shared fixture displaced. 09:2x restored with owner approval and verified (inventory identical, 0 changed entries); cause in `~/Downloads/BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/restore/why-stopped.txt`. Fix: `bench_txn.py` (owned clone, manifest, recover, detach, resume), tested by SIGTERM/SIGKILL/crash on a small fixture.
- 2026-12-17 Contaminated observations kept: native vi trials 4–5 of `CP2-ACKP…/bench/full-manual.ycPckm` overlapped Conductor's own regression run (`evidence/native-vi-contamination.txt`); they stay in `cases.jsonl` and are excluded from controlled comparisons.
- 2026-12-17 10:16 Correction: the slow traced lanes (overnight 4-observer, and the 09:55 1-observer lane) were caused by the trace writer thread starting on import, which made the prewarmed worker refuse (`threading.active_count() != 1`) and every save fall back to a native snapshot; not by observer load. Fixed in `1909c8e8d`. The 09:55 lane was stopped (SIGTERM to its process group) and recovered with `bench_txn.py recover` on the owned clone: root, PO, RST verified, and `tools`, `build_files`, `manual/conf.py` identical to the shared fixture. First real-fixture interruption/recovery of the new runner.
