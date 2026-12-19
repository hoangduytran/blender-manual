# Independent review: CP8 C3 qualification F2 (925f89b09, 7eaaec245)

Scope:   925f89b09 (`tools/incremental_build/warm_start.py: preserved`, `tools/livehtml/watcher.py: run_live`,
         `tests/incremental/test_warm_start.py`), 7eaaec245 (`tests/conductor/soak.py: restart_pin_verdict, Soak.run`,
         `tests/conductor/test_soak_restart_pins.py`). Parent bf7d7cdc8.
Method:  Read the diffs, `warm_start.inputs/outputs/matches/store`, `run_live` startup (lines ~1640-1760),
         `environment_authority.bootstrap/record_completed/retain/prepare_native`, `EnvironmentGit.bootstrap`
         (repair, `_set_aside_history`), `Receipt.__init__` (pin carry-over), `LiveSnapshots`, `SearchMaintenance`,
         `EventStream`, the C3 `tally.py`. Ran (PY=pyenv_3140, -B, no cache):
         `pytest tests/architecture tests/incremental/test_warm_start.py tests/conductor/test_soak_restart_pins.py`
         → 41 passed. Mutations in a `git archive 7eaaec245` copy under `f2-review/tree`: M1 drop the pre-block
         `matches` (certified=True), M2 drop the post-block `inputs` check, M3 store in `finally` → each fails exactly
         one test (6 tests: 5 pass, 1 fail). Timed `outputs()`/`inputs()`/`matches()` on `f2/rm-fix` and the output
         tree walk on the repo's Full Manual `build/` (en, vi).

## Answers

1. Certification soundness. No path found where the re-stored receipt certifies outputs that do not
   correspond to the inputs, given the stated precondition.
   - Save before `warm.store` (else-branch): pre-existing `is_source_stable` check. Save after the store but
     before/inside the block: `inputs()` after the block differs from `source` (stamps carry mtime/ctime/inode, so
     a revert does not reproduce them) → no re-store; the old receipt no longer matches the outputs → fail closed.
     Save after the inputs check: no thread writes outputs yet (coordinator not built), so `store` records
     `{source, outputs(source)}`, which is truthful; the next build sees new inputs.
   - Settle loop: any render changes `.translation_cache`/output stamps → pre-block `matches` false → nothing stored.
   - Pending documents: pending state lives in the covered compile receipts; `store` still refuses on a pending ticket;
     `record_completed` refuses while pending.
   - Authoritative: a failing bootstrap raises `EnvironmentGitStartupError` out of the block → nothing stored
     (M3 confirms). Non-authoritative: failures are logged, `record_completed` is not called, writes go only to the
     private store (`../livehtml_git_repo`, outside `outputs()`) → identical receipt re-stored (harmless rewrite).
   - Git off: block not entered; the bug does not arise.
   - Repair: `store.bootstrap(repair=True)` / `_set_aside_history` touch only the private Git store; native pickle is
     read, stamp-checked, not written. Guarded branch only verifies. Nothing covered is altered except the
     completed-pin write, which is derived from the certified pickle.
2. Precondition. Holds in-process: `EventStream` thread only records events; `LiveSnapshots.begin` joins its capture
   pool before the block and `published` (mihr-* queues, private repo) is queued after it; compaction thread starts
   only via `after_batch`; `SearchMaintenance`, prime, background search and the server are all created after the
   block; startup `build` joins its language pool. Cross-process: relies on `SESSION_LOCK` (same assumption the
   pre-existing `store` call makes).
3. Cost: see F4.
4. Harness: see F1, F2.
5. PEP 257 docstrings present and accurate; `preserved` sits in the receipt's owner module; no new imports beyond
   `contextlib`, no private names; architecture suite passes. Test gap: F3.

## Findings

| id | severity | file:function | problem | evidence |
|---|---|---|---|---|
| F1 | should-fix | `tests/conductor/soak.py: Soak.run` (pins_kept) + consumer `cp8-analysis/c3/qualification/tally.py` | `pins_kept` now holds the string `'n/a'`, which is truthy: the tally's `all(restart['pins_kept'].values())` counts an all-`n/a` run as a pass, i.e. the vacuous pass the commit says it removes is still reported as `pins_kept=true` downstream. | `python -c "all({'vi':'n/a','fr':'n/a'}.values())"` → True. Fix: make the tally (and any future one) treat `n/a` explicitly, or emit `pins_kept` only for applicable languages plus a separate `pins_applicable` flag that the tally requires. |
| F2 | should-fix | `tests/conductor/soak.py: restart_pin_verdict` | `re-anchored` accepts any `environment_git_completed` revision with nothing pending. `Receipt.__init__` carries the completed pin forward unchanged across edits, so a stale completed pin from the first startup (e.g. record_completed skipped, non-authoritative run, or a failed restart bootstrap that was only logged) is classified `re-anchored`, masking a lost pin. | `restart_pin_verdict('p_edit', {invalidation_state:{pending:{}}, environment_git_completed:{revision:'c0_stale'}})` → `'re-anchored'`. Fix: capture the completed revision before the restart and require it to change (or require the restart log's `completed pin` line for that language); add a test for the stale case. In `out-fix` the revisions are new, so the recorded result stands. |
| F3 | should-fix | `tools/livehtml/watcher.py: run_live` | The wiring (`with warm.preserved(...)` around the bootstrap loop) has no automated test; only the Reduced Manual soak detects its removal. No test under `tests/` references `preserved` outside `test_warm_start.py`, and `run_live` is not unit-tested at that point (the author's scratch test used a `bootstrap_startup_environments` helper that was not committed). | `grep -rn preserved tests` → only `test_warm_start.py`. Extract the startup bootstrap loop into a small function (as the scratch test intended) and test it with a stubbed `environment_authority.bootstrap`. |
| F4 | note | `warm_start.preserved` | Startup-only cost under environment Git: one `outputs()` walk before, one `inputs()` walk and `store`'s `outputs()` walk after. Reduced Manual (rm-fix, en/vi/fr): outputs 24.5 ms, inputs 6.6 ms, matches 23.8 ms (median of 5). Full Manual output tree en+vi (30,683 rows): 328 ms median, 763 ms max per walk → roughly 0.7-1.5 s added per Full Manual startup with three languages. Not significant against a full startup, but measurable against a verified (skip) startup. Optional: the caller already knows `verified` == `matches` at that point unless the settle loop ran; not worth breaking encapsulation unless startup latency is a target. |
| F5 | note | `warm_start.preserved` docstring | "only writer of the build outputs" is satisfied in-process (answer 2) and across processes by `SESSION_LOCK`; worth naming the lock in the docstring so the precondition is checkable. |
| F6 | note | `tests/conductor/soak.py` constants | `RECEIPT_PIN`, `RECEIPT_COMPLETED`, `INVALIDATION_STATE` duplicate `environment_authority`/`pending_invalidations` spellings. Acceptable for a black-box harness that does not import `tools/`, but a rename in tools will not fail the harness tests. |
| F7 | note | `warm_start.preserved` | An unexpected exception from `matches()` would now abort startup before the bootstrap; `outputs()`/`load_manifest` catch OSError/ValueError, so no realistic case found. |

Earlier findings: CP8 C3 F2 (rollback_verified false since 015cc5d1f) — resolved in 925f89b09 (out-fix: managed_build_verified True). pins_kept expectation — corrected in 7eaaec245, subject to F1/F2.

Verdict: accept after fixes (F1-F3 should-fix; no blocking findings).
