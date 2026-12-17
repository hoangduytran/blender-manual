# Conductor resume record

Read this first when continuing the multilingual Manual development. Then read [LEDGER.md](LEDGER.md) and the master design package.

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
| 5 | Selection, Page, All operations | O1, O6 | |
| 6 | Eliminate managed stemmer search | E4, E6 | |
| 7 | REPEAT QA and ZIP export | Q3 | |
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
