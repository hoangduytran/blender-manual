# M4-b (CP8 C5c part 2 + C5g2): pre-commit review

- **Base:** origin 53baa7465 (code 6d259a8c9: M4-a ef521cb22 + F1 + C5i-h + C5j-b). **Worktree:**
  `$S/cp8/m4/wtb5` (detached at 53baa7465 + M4-b). `b/patch.patch` is `git diff HEAD` of `wtb5`
  (`git apply -3` of the 246b59f82 patch applied without conflict). Files: `b/files.txt` (39; 4 deleted).
  Earlier rebase from dc05e2a07 + M4-a onto F1: one conflict (`watcher.py`, F1's `stop_at_safe_point()`
  beside the retired `poll_maintenance()`: kept the safe point); F1's `test_shutdown_signals` ported
  (synchronized phases under MIHR; no coordinator close).
- **Architecture record:** `$S/cp8/m4/architecture-review.md` (§3–§8 planned this increment; rulings D1–D4).

## 1. Diff inventory (pre-commit-review §2)

| Kind | Item | Why necessary / why no existing one serves |
|---|---|---|
| Module | none new; two deleted (`livehtml/maintenance.py`, `translations/sidebar_cache.py`) | C5g2 |
| Function / class | none new; `Coordinator.process` keeps the original search exceptions as the cause (N1) | owner's rule: original exceptions preserved |
| Switch | none new; 5 retired (`BF_LIVEHTML_MIHR_SYNC_FIND`, `_DOM`, `BF_LIVEHTML_INCREMENTAL_RECOVERY`, `BF_LIVEHTML_FAST`, `BF_LIVEHTML_BACKGROUND_SEARCH`) | owner Q1 |
| Import | none new; removed edges `watcher → livehtml.maintenance`, `prewarmed_sphinx → sidebar_cache` | |
| Persisted field | none; old receipts with `incremental_recovery` stay readable | |
| Recovery mechanism | none new; compact recovery records now follow MIHR alone | fold |
| Tests | 3 new tests (live DOM patches offered; superseded publication; every original exception of several failed languages), 1 assertion (serving listener answers the live DOM script), 1 permanent recovery test transferred to the locked path | §6 |

## 2. Nothing superseded left behind (§3, §3a)

- Grepped `tools/`, `build_files/`, `tests/`, `Makefile` and the live docs for every retired switch, constant,
  class, function and parameter (`fast=`, `background_search`, `poll_maintenance`, `guarded_publish`, `publish=`,
  `SidebarCache`, `_environment_snapshot`, `_atomic_target_page`, `_TARGET_PAGE_PROOF`, `MAINTENANCE_POLL_SECONDS`,
  `ENV_MIHR_SYNC_FIND`, `ENV_MIHR_DOM`, `ENV_INCREMENTAL_RECOVERY`, `LIVEHTML_FAST`, `LIVEHTML_BACKGROUND_SEARCH`,
  `--fast-livehtml`). Remaining hits: `test_architecture` and `test_live_validation` (they pin the retired names),
  historical records under `docs/incremental-compiler-recovery/conductor/` and `REVISION_1.9.md`,
  `native-acceptance.md` (history, not edited).
- Docs updated: `browser-dom.md`, `environment-git-authoritative.md`, `tests/README-warm-benchmark.md`,
  `report-switches.md` (retired line and note).

### 3a assessment

```
Introduced:                     2 tests, 1 test assertion; no production concept
Superseded:                     5 switches; LanguageRenders(fast=); english_edits.enabled(fast=); the chain's 3 refusals
Removed:                        sidebar_cache.py, livehtml/maintenance.py, the warm-native writer (_environment_snapshot,
                                _atomic_target_page, the single-document branch), the background Find (Coordinator
                                maintenance, guarded_publish, publish=), 2 BuildSwitchEnv members, 2 option fields,
                                3 constants
Remains, and why:               child reads of BF_LIVEHTML_MIHR (D2, F9); ServingState(dom) for tests (D3); Routing
                                layout (D4); write_index's own rename (owned stage folder)
Temporary or experimental code: none
Permanent coverage preserved:   yes (transfers listed in the commit message)
Unnecessary complexity:         none added; tools +89 / -880
```

## 3. Validation

| Check | Result |
|---|---|
| pyflakes on changed production files | clean |
| pyright on the 9 changed tools modules | base 246b59f82: 114 errors; after: 107; no new error (`pyright-base4.txt` / `pyright-wtb4.txt`; 7 fewer: retired code) |
| Architecture | `tests/architecture` passes (68 with test_live_validation) |
| Focused | `b/focused.txt` on `wtb5` (53baa7465 + patch): 742 passed, 1 skipped; `tests/architecture` 60 passed |
| Negative controls | `b/controls.txt` (`controls_b.py`, disposable worktree `$S/cp8/m4/mutb4` at fe6558890 + patch (tools/tests code identical to 246b59f82), restored to the patch afterwards, diff sha = patch sha): 13/13 killed |
| Full suite | on 246b59f82 + patch (`b/full.txt`, `wtb4`): 1791 passed, 2 skipped, exit 0. On 53baa7465 + patch: collected **1796** = 1821 − 38 + 13 (net 1821 − 28 + 3); itemised in the commit message's Removed field (R94-1). The exact-commit suite is the Conductor's |
| Reduced Manual Q1–Q5 | **pass.** `qb/m4b.zsh` under `run-locked.sh build` on the disposable clone `$S/cp8/m4/qb/rm` (APFS clone of `$S/cp8/logimpl/q/rm`, `fixture.py verify` clean, synced from `wtb4`, `tools/` and `build_files/` equal; PO checksums unchanged after every row; evidence `qb/runs/`). Q1 static/offline: unmanaged `build` + `search-index` (en, vi) into `build/static-m4` (no MIHR or managed line), `serve_docs` `/api/search` (regex=0) returns 8 hits incl. the probe's page (first check script read SSE as JSON; fixed, Q1 rerun). Q2 `soak --native`: 6 rounds, 0 MIHR/Prewarmed/socket lines, restart pages identical, rollback verified. Q3 MIHR non-authoritative + refused page: 5/5 partitioned saves, 19 `MIHR partition` / 19 refused-page native, 38 `build_dom_patches` spans, 0 ERROR. Q4 MIHR authoritative + refused page: same, 5 pin recoveries, 0 ERROR. Q5 the eight retired names exported on the native lane: same as Q2 (0 MIHR, 0 socket). |

## 4. Findings for the deferred ledger (non-blocking; scope freeze)

- **N1 (fixed here; Conductor: mandatory, the owner's rule on original exceptions):** the foreground search
  publication joined the languages' failures into one `RuntimeError` with no cause. It now raises the joined
  message (the contract line is unchanged) `from` the original exception, or from an `ExceptionGroup` of all of
  them when several languages fail, so the logged traceback carries every original. Tests:
  `test_a_failed_search_publication_logs_the_original_exception` (`__cause__ is` the original) and
  `test_failed_publications_of_several_languages_keep_every_original_exception`; controls B10 and B11 kill them.
- **N2 (ledger: retirement candidate after M4):** after the fold the incremental compiler is primed only under MIHR, and under MIHR every job is compact; the
  non-compact deferred projection path (`DeferredCache` with a payload, `job.payload`) is reached only by tests
  without MIHR. Candidate for a later retirement review.
- **N3:** `write_index` could now use `common.durability.replace_file` (no other caller passes a hook); it keeps
  its own rename for its owned stage folder.
- **N4:** `ServingState(dom=False)` default stays for tests (D3).

- **N5 (pre-existing, F1 lane; reported, not M4-b):** in the native lane, the soak's SIGINT stop while the last
  session's native search-index child runs kills that child (same process group); `publish_search` turns its status
  into `Search index failed: vi`, so the batch is logged as a failed batch (ERROR with traceback) rather than as a stop
  outcome. The same run on the base 246b59f82 (`qbase/runs/q2-native`, clone `$S/cp8/m4/qbase/rm`) logs the same line;
  with M4-b the traceback now also carries the original as its cause. The batch is retained; PO unchanged.

## 5. Report (§7)

```
Production lines added / removed:  tools/*.py +89 / -880
New modules / classes / functions: none
New internal dependencies:         none; 2 removed
Cycle change:                      none
New configuration switches:        none; 5 retired
Test coverage change:              -2 modules, -5 tests (retired code), +2 tests, transfers as listed
Independent review:                required (configuration across processes, retirement)
```
