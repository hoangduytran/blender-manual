# Checkpoint 1 closure · Authoritative MIHR foundation consolidation

Closed 17 December 2026 on `feature/new_make_for_foreign_languages`. Checkpoint 1 was accepted by the owner at `c8346ed84`. This record maps every objective and acceptance condition of the original instruction to its implementation, tests and evidence. Where evidence already existed it is referenced, not re-run. The detailed report is [CHECKPOINT-1.md](CHECKPOINT-1.md) and the living status is [LEDGER.md](LEDGER.md).

Evidence roots (all local, absolute):

- `E1` = `/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP1-GIT.cTZ0WM` (re-derivation, regression logs, Git-on run, Git-off recovery).
- `E2` = `/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-REHEARSAL.99bNqt` (upgrade and rollback rehearsal; the disposable checkout inside it was moved to the Trash with approval, the evidence files remain).
- `E3` = `/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-MIHR-QUAL.91KDOr` (the previous agent's qualification, read only).
- `E4` = `/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP2-ACKP.xjugmm` (Checkpoint 2 matched re-run at `48c561979`, used here only where it confirms a Checkpoint 1 condition).

## Objectives

| # | Objective | Status | Implementation reference | Test | Evidence |
| --- | --- | --- | --- | --- | --- |
| 1 | Compare revision 2.0 `daae19dc9` with `d43b97570` | **Done** | 24 commits, 101 files; reviewed by Conductor and an independent diff review (no blockers with flags off) | — | [CHECKPOINT-1.md § Correctness](CHECKPOINT-1.md); ledger header |
| 2 | Identify completed, partial, uncommitted and unintegrated work, conflicting or duplicated state ownership, obsolete paths | **Done** (inventory below) | See [Reconciliation](#reconciliation-of-unfinished-or-conflicting-development) | — | `git worktree list`, per-worktree status and ancestry (17 Dec) |
| 3 | Independently verify 640 matched saves, 49 fault cases, 560 tests, 30 subtests | **Done** | `tests/conductor/verify_matched_evidence.py` recomputes synchronization and eligible reloads instead of trusting the earlier hard-coded values | 49/49 `test_mihr_authoritative_faults.py`; suite 560 passed, 1 skipped, 30 subtests at `d43b97570` | `E1/evidence/matched-reverify.json`, `matched-cells.md`, `regression-d43b97570-pythonpath.log` |
| 4 | Removing sidebar warming keeps native rendering, synchronized MIHR, Git and pickle persistence | **Done** | `tools/translations/prewarmed_sphinx.py:498` (warming skipped only when `environment_git_authoritative` or the serving socket is set); the legacy writer keeps `SidebarCache` | `tests/translations/test_sidebar_cache_native.py` (2), native suite | Rehearsal native builds (`E2/sphinx-summary.txt`); 320 candidate saves, both backends (`E1/evidence/matched-cells.md`) |
| 5 | Integrate without invalidating caches unnecessarily | **Done** | Fast-forward `b4c5e16e6` → `d43b97570`, then `c9384eb63`…`f50ba2ae6`; no schema bump (ledger P11) | — | `E2/compare-2-old-warm--3-new-upgrade.json`: 0 documents out of date |
| 6 | Isolated upgrade and rollback rehearsal on an existing Full Manual cache | **Done** | `tests/conductor/upgrade_rollback_rehearsal.sh` (with `cleanup()`) | — | `E2/compare-*.json`, `E2/*.log`, `E2/po-before.sha256` = `po-after.sha256` |
| 7 | Is the Find retry candidate incorporated? | **Yes, verified** | `84bc86178` "Retry interrupted Find searches on the applied generation"; `tools/serve_docs.py` `retryDelays = [250, 600]` | `tests/search/test_live_dom_find_browser.py::test_find_retries_a_transport_failure_without_a_new_generation` | See [Find retry](#status-of-the-unfinished-find-retry-candidate) |
| 8 | Git stays opt-in; native recovery works with Git disabled | **Done** | `tools/common/build_config.py:615-616` (both flags default off) | `test_git_persistence_is_off_unless_explicitly_requested` (added at closure), `test_sigkill_keeps_acknowledged_pin_until_native_recovery`, `test_torn_pinned_storage_refuses_a_stale_pickle_and_reanchors` | Git-disabled Full Manual recovery PASS 15.24 s (`E1/bench/full-manual.kjds0I/timed-vi/native-rollback.log`) |
| 9 | Build the requirement ledger | **Done** | [LEDGER.md](LEDGER.md), sections A–L with the agreed status codes | — | Updated at every checkpoint |
| 10 | Update the design documents | **Done** | Design package rev 2.4: master design gains a "Status after Checkpoint 1" section; the stale "verify the retry candidate" gate is corrected; README, EVIDENCE, ACCEPTANCE and the conductor documents are included | — | `tests/project_files/new_make_for_all_languages_revision_2.4/` and its ZIP |

## Acceptance conditions

| Condition | Status | Evidence |
| --- | --- | --- |
| No regression in HTML, Find or DOM generation consistency | **Met** | 640 matched saves: 0 generation or status problems; re-derived, not copied (`E1/evidence/matched-reverify.json`). Publication-consistency check over 640 + 320 saves: 0 inconsistencies (`E1/evidence/skew-attribution-640.json`). The separate 10 ms readiness target stays **open** (finding 1 below) |
| No unnecessary eligible reloads | **Met** | 0 eligible full-page reloads in 640 saves (computed in `matched-reverify.json`); 0 in the Git-on vi run at `f50ba2ae6` (`E1/bench/full-manual.kjds0I/timed-vi/cases.jsonl`) |
| No reappearance of the queue outlier | **Met** | Candidate maximum worker queue 0.685 ms (Git) and 0.765 ms (native) against 3,591 / 5,144 ms in the control. At `48c561979` (profiled, n = 82 per language and backend) the median stays 0.54–0.55 ms; the maximum is 1.79 ms (Git) and 26.6 ms in one native save that followed a 2.3 s CPU-contended environment refresh (`E4/evidence/worker-queue-48c.txt`). No multi-second queue returned. This is tracked under Checkpoint 2 |
| No unnecessary cache invalidation | **Met** | Upgrade and rollback: 4,902 pages kept (only `genindex`, `search`, `404`, `objects.inv`, `searchindex.js`, `.buildinfo`, `.htaccess`, `.actual-static.json` regenerated per language), 4,902 doctrees, 2,452 MO shards, 2 environments and 3,300 resource links kept (`E2/compare-*.json`) |
| Forward integration and reverse rollback in an isolated checkout | **Met** | Upgrade 10.63 s and rollback 10.07 s, both "no targets are out of date" (`E2/3-new-upgrade.log`, `E2/5-old-rollback.log`) |
| Native fallback still works | **Met** | 12-document seed falls back natively (≈28–30 s, same on both commits); Git-disabled native recovery PASS (objective 8) |
| No loss of pending obligations | **Met** | Every unfinished item is carried as a ledger row with an owner checkpoint (P4, P9, P10, P11, B8, B10, F-LC-1…3, F-REC-1…3, F-IDLE, F-COLD, F-SOAK, Q3, E4, M3–M9); pending-receipt recovery tests below |
| All limitations documented | **Met** | [CHECKPOINT-1.md § Outstanding](CHECKPOINT-1.md) and the ledger; physical power loss and APFS journal replay remain unverified (P6) |

## Explicit confirmations

### Reconciliation of unfinished or conflicting development

Inventory of all registered worktrees and branches on 17 December 2026:

| Location | Head | In the feature branch | Uncommitted | Conclusion |
| --- | --- | --- | --- | --- |
| `mihr-find-retry` | `daae19dc9` | yes | 2 files | Byte-identical to `84bc86178` (`git hash-object` equal for `tools/serve_docs.py` and `tests/search/test_live_dom_find_browser.py`), which is in the feature branch. Nothing unique remains |
| `mihr-r19-qualification`, `mihr-stable-integration.eqOnKU` | `b4c5e16e6`, `1b946c2cf` | yes | `defaults.rst`, `build-managed/` | The owner's own unrelated edit and build root, also present in the integrated checkout. Left untouched |
| `mihr-cold-qualification`, `mihr-r19-rollback` | `dc4e6f5b5`, `1b946c2cf` | yes | 1 untracked build root each | Evidence roots; preserved |
| All other `codex/mihr-*` worktrees and `conductor-verify` | various | yes | none | Fully integrated |
| `codex/mihr-stable-rollback` | `31d9c1bb1` | no (1 commit) | — | Rollback reference only ("Revert the opt-in MIHR stable foundation integration"); intentionally not merged |
| `origin/feature/repeat-pills-inventory` | `5a14730e1` | no | — | Separate REPEAT-pills feature (work area G); not part of this foundation; preserved |
| Draft PRs #1–#3 | — | — | — | Preserved, not modified |

Conflicting or duplicated ownership found and recorded:

- Configuration: MIHR flags are read directly from the environment (`common/constants.py`) while Git flags go through `build_config` (ledger C1).
- Persistence: the native-plus-Git mirror mode is reachable but never read back (ledger P9, decision pending).
- Resources: locale overrides are routed under both `images` and `_images`, but enumerated only under `_images` (ledger R6).
- The reverted eligibility expansion (`967f4b19f`, `3a2d5acb3` → `805f76095`) stays in history and is deferred to priority 3.

### Independent verification of previous qualification evidence

The 640 saves were recomputed from `E3/matched-results.json` and each lane's `cases.jsonl` by `verify_matched_evidence.py`. The earlier `verify-results.py` hard-coded `synchronization='PASS'` and `eligible_full_page_reloads=0`; the new check computes both, and both hold. The suite was re-run in a clean worktree (560 passed, 1 skipped, 30 subtests), and the 49 fault cases were re-run (49 passed).

### Preservation of conventional native rendering after the sidebar warming correction

The correction (`b29cdff44`) only skips warming when `environment_git_authoritative` or the serving socket is active (`prewarmed_sphinx.py:393` and `:498`). With both off the code path is identical to `daae19dc9`. Native builds in the rehearsal produced unchanged pages and reported no out-of-date documents. `test_sidebar_cache_native.py` covers the native navigation reuse and fallback.

### Status of the unfinished Find retry candidate

It is incorporated. The uncommitted change found in the `mihr-find-retry` worktree is byte-identical to commit `84bc86178`, which is an ancestor of the feature branch. The browser test `test_find_retries_a_transport_failure_without_a_new_generation` passed in every suite run since (latest: 614 passed, 1 skipped at `16f54ae3b`). The master design's gate "verify the dropped-stream retry candidate" is corrected in rev 2.4.

### Git persistence opt-in behaviour and pending-receipt recovery

- Off by default: `build_config.py:615-616`; unit test added at closure for both one-shot and live configurations, with variables absent or set to 0.
- Pending-receipt recovery: `test_render_acknowledgement_native.py` (`test_failed_and_interrupted_render_recover_unchanged_po`, `test_partial_html_write_leaves_only_failed_document_pending`, `test_restart_recovers_missing_html_and_same_stat_po`, `test_missing_shard_recovery_and_warm_html`), `test_environment_git.py::test_process_exit_recovers_exact_committed_revision`, and the 49 fault cases including `test_sigkill_keeps_acknowledged_pin_until_native_recovery`.
- Full Manual: the Git-disabled one-shot build materialized the pinned environment, cleared pin and guard, kept the acknowledged translations and reported nothing out of date (15.24 s).

### Preservation of MO shards, resource links and other valid cached state

The rehearsal kept 2,452 MO shards, 3,300 resource links, 4,902 doctrees, both environments and all but the eight generated files per language listed above, in both directions. The PO checksums before and after are equal. With flags off no Git repository, guard file or private repository was created.

### Completion of the master design and associated documentation

The master design `new_make_for_all_languages.md` in package rev 2.4 now opens with "Status after Checkpoint 1", which records integration, the retry, sidebar scope, Git opt-in, retention and both open findings. The package also carries this closure record, CHECKPOINT-1, LEDGER and RESUME. Ledger D1 is updated accordingly.

## Findings kept open (targets not relaxed)

1. **HTML–Find readiness gap** (ledger B8): externally observed P95 19.78 ms against the 10 ms target. No publication defect was found; the measurement now gains server-side monotonic timestamps (Checkpoint 2).
2. **French distributed-10 durable acknowledgement** (ledger B10): the original 1,327 ms P95 is retained. Matched re-runs at `48c561979` measured 684 ms (Git) and 707 ms (native); a larger cohort is pending.
