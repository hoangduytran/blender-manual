# Independent review: M4-b (CP8 C5c second half + C5g2)

**Reviewer:** an independent, read-only subagent. **Date:** 2026-12-20.

**Verdict: ACCEPT.** Nothing blocks. Five non-blocking items go to the ledger (§9).

## 0. What was reviewed
- **Patch reviewed:** `m4/b/patch.patch`, sha256 `3c00f3d3cf00555bac094825d615f903ac9ffca7a11bd7d9c9d1a54843eb74b1`.
  It is rebased onto origin 53baa7465. Its code is 6d259a8c9, the same base as `m4b-chk`.
- **Interdiff against the first patch (3e3bdd99…):**
  - I removed the `index`/`@@` lines from the `m4b-chk` staged diff and from the new patch, then compared the two.
    They are identical.
  - `git apply --check -R --cached` of the new patch on `m4b-chk` also succeeds.
  - So the code is identical, and every result below applies to 3c00f3d3.
- **Worktrees I used:** all are mine, under `S/cp8/review-m4b/`, and all were removed at the end.
  - `base` and `mutb`: detached at 246b59f82.
  - `new` and `mut`: 246b59f82 with the patch applied.
  - `stackbase`: 6d259a8c9.
- **Lock:** I checked it before every CPU-heavy run. No owner file was present.

## 1. Modes (check 1)
- **The five switches are gone from the code.**
  - The 5 switch names, `ENV_MIHR_*`, `fast=`, `background_search`, `poll_maintenance`, `SearchMaintenance`,
    `SidebarCache`/`sidebar_cache`, `guarded_publish`, `MAINTENANCE_POLL_SECONDS`, `_environment_snapshot` and
    `_atomic_target_page` are absent from `tools/`, `build_files/`, the Makefile and `conf.py`.
  - The only hits are `compiler_receipt.INCREMENTAL_RECOVERY`, which is a receipt field name, not the switch.
  - In `tests/`, the names remain only as retired-name literals (check g, `test_live_validation.RETIRED`) and in
    README/comments that say they were retired.
- **MIHR stays opt-in.**
  - `ManagedBuildOptions` has only `managed` and `mihr`.
  - `english_edits.enabled` is `mihr and switched_on`.
  - `incremental_compiler._recovery_enabled` reads only `BF_LIVEHTML_MIHR`.
  - Q5 exported every retired name without MIHR and got the native lane: 0 MIHR lines, 0 partition saves.
- **Native search is kept.** `search.index_searcher.run_parallel_search` is unchanged and is still called from
  `serve_docs.py:1127`. The foreground `publish_search` → `index_builder --compiled` runs in every mode, so
  static, unmanaged and non-MIHR live still have it. Q1 shows `/api/search` with 8 hits on the probe.
- **Serving is unchanged in substance.** `serve_docs` with a serving socket uses `ServingState(..., dom=True)`.
  Without a socket, nothing changes.

## 2. Deletions and count (check 2, and R94-1 case by case)
**Collection, measured myself:**

| Tree | Collected |
|---|---|
| base 246b59f82 | 1818 |
| base + patch | 1793 |
| stack 6d259a8c9 | 1821 |
| `m4b-chk` = 53baa7465-equivalent | 1796 |

The per-file differences are identical on both bases: architecture +1, live_validation 19→10, maintenance −4,
watcher 53→54, mihr_partition 6→7, prewarmed 10→6, sidebar −11. Net −25.

Each removed item checked against the base files:
- **`test_sidebar_cache_native` (11 items).** It tests only `SidebarCache`, the navigation cache of the warm-native
  writer (FAST lane). Retired, with no survivor.
- **`test_maintenance_logging` (4 items).** It tests only `SearchMaintenance`, the background Find. What survives
  is covered in the foreground batch:
  - a superseded publication is kept and its PO is marked pending, by the new `test_a_superseded_search_publication…`;
  - success leaves nothing pending, by its second batch;
  - failure logging, by `test_a_failed_batch_logs_its_traceback`.
  - My mutants R3 and R4 (below) confirm the hold and recompile behaviour is still pinned.
- **`test_prewarmed_sphinx` (3 tests, 4 items).** They test `_atomic_target_page`, `_environment_snapshot` and the
  forked serializer, all part of the warm-native writer. Retired.
- **`test_live_validation` (9 net rows).** The 9 dropped rows are exactly the SYNC/DOM/RECOVERY chain refusals.
  - The authoritative-Git refusal survives here and in `tests/build_config/test_managed_build_options.py`.
  - The shard-link tests (3) are unchanged.
- **`test_watcher` (3 removed, 4 added).**
  - The coalescing test (background Find) is retired.
  - Two tests are renamed transfers.
  - Two tests are new: several languages failing, and a superseded publication.
- **`test_search_invalidation_native` and `test_index_stage_lifecycle`.** These are transfers. The recovery
  guarantee ("a PO change during preparation keeps the accepted index and its acknowledgement") is now pinned on
  the locked path. It now also asserts the acknowledgement, which is stronger than before.

The R94-1 mapping in `commit-message.txt` matches what I found item by item. **R94-1 is satisfied.**

## 3. Rebase onto F1, `close()` and the shutdown port (check 3)
- **`stop_at_safe_point` is kept** at every F1 site of `run_live` (watcher.py 1466–1600).
- **The `test_shutdown_signals` port keeps every F1 assertion**, with two changes:
  - The idle test drops only `'coordinator closed'` from the expected events.
  - The MIHR phases run under MIHR with a fake ready server, and the other phases run without MIHR.
  - No `returncode`, `clean` or `status` assertion changed.
- **Retiring `close()` loses no stop or drain guarantee.** On base, `Coordinator.close()` returned at once when
  `self.maintenance is None`, and that is always true without `BACKGROUND_SEARCH` (watcher.py:440–449 on base).
  So `close()` only ever drained the background Find. That is gone, and search now completes inside the batch.
- **Focused results on the code under review:**
  - `test_shutdown_signals` and `test_managed_command`: 50 passed.
  - Focused set (architecture, build_config, livehtml, search, mihr_partition, prewarmed, incremental_compiler,
    search_invalidation, mihr_multidoc): 621 passed, 1 skipped.

## 4. N1 (check 4)
- **The cause is right.** It is the single original exception, or an `ExceptionGroup` of all of them. The contract
  line `' | '.join(map(str, …))` is unchanged.
- **The author's 13 controls** B1–B11 are recorded as KILLED. I did not reuse their script as proof.
- **My own mutants**, applied to base + patch:

| Mutant | Change | Result |
|---|---|---|
| R1 | drop `from cause` | KILLED |
| R2 | replace the group with the first failure | KILLED |
| R3 | delete the failed language from `pending_search` | KILLED |
| R4 | do not mark a superseded PO pending | KILLED |
| R6 | `break` after the first failure | KILLED |
| R5 | `build_compiled_index` without `render_lock` | SURVIVED → NB-1 |
| R7 | non-MIHR failure treated as superseded | SURVIVED → NB-2 |

- **R1 and R2 reproduce B10 and B11 independently.**
- **R5 and R7 are pre-existing gaps.** The equivalent mutants R5b and R7b survive on base 246b59f82 too. Neither was
  introduced or uncovered by this patch.

## 5. Locks, concurrency and durability (check 5)
- **One code path is left.** `build_compiled_index` always takes `with render_lock(cfg): current_state();
  prepare; publish_index`. This is base's default (non-concurrent) branch, verbatim.
  - The unlocked preparation and `guarded_publish` are gone, and so is the second critical section.
  - No new lock and no ordering change. The `LOCKS` ceiling stays 7.
- **`write_index`** still does stage, `fsync`, `before_publish` check, `os.replace`, then `sync_directory`, before
  `acknowledge`. B7 and my test run confirm it.
- **Fewer threads.** The background maintenance thread, its polling and its barrier are gone. The idle loop no
  longer depends on a background publication.
- **The warm-native fork now returns `_FAILED`, so a separate native process renders.** That route already ran
  for every serving or authoritative session on base. The forked serializer, which used `os.fork` plus a pipe and
  needed a single thread, is gone.
- **`RENAMES` shrinks by 3**, and the ceiling goes 21→18. `RETIRED_SYMBOLS` grows by 16 and its floor goes 85→101.
  I counted 3+6+1+3+2+1 = 16 entries.

## 6. Q1–Q5 evidence (check 6)
- **The runs used the disposable clone `S/cp8/m4/qb/rm`.** `tools/` and `build_files/` equal `wtb4` (`m4b.out`).
- **The clone's PO sha256 values match `po.sha256` now:** vi `9e4533ba…`, fr `188190c5…`.
- **Q1 failed first, then passed.**
  - The first Q1 had rc=1 because the check script read SSE as JSON, which the record states.
  - The rerun (`m4b-q1.out`) passed with rc=0: 48406 records, 8 hits, found_page true.
- **Q2 native:** 0 MIHR lines and 1 ERROR (N5).
- **Q3 MIHR and Q4 MIHR-authoritative:** 19 `MIHR partition`, 0 ERROR. Q4 had 5 pin recoveries.
- **Q5 retired names:** native lane, 0 MIHR, 1 ERROR (the same N5).
- **The evidence supports each claim.**

## 7. N5 triage (check 7)
- **What happens.** The soak's group SIGINT kills the native index-builder child; on base it printed
  `KeyboardInterrupt` and exited positive.
  - `publish_search` raises `Search index failed: vi`.
  - `Coordinator.process` catches it, counts a failed batch, logs ERROR with the traceback, keeps the work pending,
    abandons snapshots, and **returns True** (pinned by `BatchFailureLoggingTests._process`, `assertTrue`).
- **How the session ends.**
  - The loop sets `interrupted_batch`, and the next `stop_at_safe_point` raises KeyboardInterrupt, so
    `clean_exit = False` and no shutdown baseline is taken.
  - `run_live` returns 0. Experiment: F1's harness test
    `test_a_stuck_child_of_a_stopped_session_is_stopped_and_reported_failed` drives this exact path (a stopped child
    → batch failed → `returncode == 0`, `clean False`, no acknowledgement). It passes on the code under review.
- **Nothing is acknowledged or published.**
  - The watcher's NATIVE_COMMIT and seed checks run only after `index_status == 0`.
  - In the child, the receipt is acknowledged only after the rename, under the render lock. An interrupted write
    leaves the accepted index and its acknowledgement. The PO is unchanged.
- **Base logs the same line** (`qb/base-q2-native/watcher-3.log:191`). The only difference with M4-b is that the
  traceback now carries the original as its cause.
- **Limit of the evidence:** `soak.py:stop()` does not record the watcher's exit status. Neither Q2 log can show the
  code directly. Both end with "session cleanup finished" and no unhandled traceback after it.
- **Question 1 (L11 or a new gap):** it is inside F1's L11 class, case (c): "a group child that catches SIGINT and
  exits positive", reported as a failure, never acknowledged, the work stays pending. It is also F1 §7 ("counts a
  failed batch and keeps it pending"). It is not a new gap.
- **Question 2 (defect or log classification):**
  - It is a log classification issue: exit 0, nothing acknowledged or published, durable state intact.
  - By the coordinator's criterion it is **non-blocking**. It goes to the ledger under L11, with the deferred line:
    "log a stop-killed search child as a stop, at WARNING".

## 8. Not re-run
- Pyright (114→107 claimed).
- The full suite (focused only, as briefed).
- No Reduced Manual run of my own: the author's Q-evidence was inspected instead.

## 9. Findings (all non-blocking; ledger)
- **NB-1. No test pins the render lock around the index build.** Mutant R5/R5b, `index_builder.py`
  `build_compiled_index`, the `with render_lock(cfg):` block.
  - It is now the only path, yet removing the lock is not detected, on base either.
  - Scenario: a PO compile acknowledges between `current_state()` and `acknowledge(state)`. The receipt's search
    acknowledgement then names a fingerprint the index was not built from. `check_input` narrows this, but does
    not cover the receipt write.
  - Suggest a test that asserts the lock is held at `acknowledge`.
- **NB-2. Nothing pins that a non-MIHR failed index child is a failure rather than "superseded".** Mutant R7/R7b,
  `watcher.py` `publish_search`, `is_superseded = self.mihr and …`. Pre-existing.
- **NB-3. No test reaches the new fallback of the prewarmed fork.** `prewarmed_sphinx._child`: "No MIHR durable
  render was requested … return _FAILED".
  - Changing it to `return 0` survives the prewarmed, mihr_multidoc, mihr_partition and livehtml tests. The base
    equivalent (the serving or authoritative `_FAILED`) also survives.
  - Scenario: a regression returning 0 would report a render that no process performed.
- **NB-4. N5:** L11(c), with the deferred line above.
- **NB-5. `tests/conductor/soak.py` `Soak.stop()` discards the watcher's exit status.** Recording it would turn
  N5-type claims into direct evidence.
