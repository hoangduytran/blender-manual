# M4-a (CP8 C5c part 1): pre-commit review

- **Base:** origin dc05e2a07 (rebased from 675557e4e after C5d; one conflict: `RETIRED_SYMBOLS_FLOOR` 80 + 5 = 85). **Worktree:** `$S/cp8/m4/wt2` (detached; `wt` holds the pre-rebase tree). Patch `a/patch.patch` = `git diff`
  (new test file added with `add -N`). Files: `a/files.txt` (16).
- **Architecture record:** `$S/cp8/m4/architecture-review.md` (go given with rulings D1–D4).

## 1. Diff inventory (pre-commit-review §2)

| Kind | Item | Why necessary / why no existing one serves |
|---|---|---|
| Module | `tests/build_config/test_managed_build_options.py` (test) | plan §C5c: the configuration test of the resolver and of `validate`; no test of `ManagedBuildOptions` existed |
| Function | `ManagedBuildOptions.validate` | the existing owner of the mode receives the three configuration refusals from `run_live` (guidelines §16: resolve configuration centrally). Messages unchanged |
| Field | `ManagedBuildOptions.mihr` | replaces `run_live`'s private `options.managed and env == '1'`; the resolver now names the mode |
| Constant | `build_config.DESTRUCTIVE_SERVER_OPTIONS` | moved from `watcher` (same value); `watcher::DESTRUCTIVE_SERVER_OPTIONS` retired in check h |
| Switch | none new; 3 retired | |
| Import | `build_config` imports `ENV_LIVEHTML_MIHR` from `common.constants` (same layer) | no new edge |
| Persisted field | none | |
| Recovery mechanism | none | |

## 2. Nothing superseded left behind (§3, §3a)

- Searched the whole repository (code, tests, harnesses, Makefile, docs) for `SHARED_STAGE5D`, `SHARED_STAGE6`,
  `MIHR_PARTITION`, `one_shot`, `options.live`, `DESTRUCTIVE_SERVER_OPTIONS` (module aliases included: the
  readers use `ManagedBuildOptions` by name; `index_builder` imports it inside the function).
- Left on purpose: `docs/.../reviewer-pack/scripts/*` (historical evidence, export PARTITION harmlessly),
  `CODE-CONSOLIDATION-REPORT.md`, `LEDGER.md` and audits (history); the SYNC_FIND/DOM/RECOVERY chain and
  FAST/BACKGROUND_SEARCH (M4-b, ruling D1).
- `manual_shared_acceptance.py` now sets `BF_MANAGED_BUILD=1` (review F-2; ledger note): it was **not run**; it
  targets the current default managed root (`build-resource-preview-independent`, marker `.resource-only-v1`,
  `tools/resources/prepared_tree.py:40-41`); with `BF_MANAGED_BUILD=1` it now measures the **managed** lane (tracked
  document inventory, environment Git allowed, the default root kept), where `BF_SHARED_STAGE6=1` measured
  `live=True, managed=False`; its LEDGER R2 evidence predates M4-a. Its unused `contextmanager` import predates this
  change.
- **Default change (review F-1):** retiring `BF_LIVEHTML_MIHR_PARTITION` turns the per-document fallback **on by
  default**. It was opt-in (the soak lane never set it; `PER-DOCUMENT-FALLBACK.md` §3 step 4 kept "default on after
  qualification"); now every managed MIHR session with a serving process partitions a mixed generation (eligible
  pages by MIHR, refused pages by native Sphinx) instead of rendering it wholly natively. Owner decision 3; the
  mechanism is qualified for correctness in LEDGER P49, P52 and P55, and re-qualified here under the default flags
  (§3, `partition_interrupt.py` row).

### 3a assessment

```
Introduced:                     ManagedBuildOptions.mihr / .validate (moved rules); test_managed_build_options.py
Superseded:                     live/one_shot fields, STAGE5D/6 aliases, PARTITION term, run_live's checks
Removed:                        BuildSwitchEnv.SHARED_STAGE5D/6, ENV_MIHR_PARTITION, watcher.DESTRUCTIVE_SERVER_OPTIONS
Remains, and why:               SYNC_FIND/DOM/RECOVERY, FAST, BACKGROUND_SEARCH until M4-b (D1); child MIHR reads (D2);
                                ServingState(dom) (D3); Routing layout (D4)
Temporary or experimental code: none
Permanent coverage preserved:   yes (partition control transferred to the structural precondition)
Unnecessary complexity:         none
```

## 3. Validation

| Check | Result |
|---|---|
| py_compile, pyflakes on changed `.py` | clean, except pre-existing: `test_mihr_partition` fixture-import pattern, `manual_shared_acceptance` unused import |
| pylint -E | two pre-existing findings only (`watcher` `prior_resource_versions`, `test_mihr_partition:144`), identical at base |
| pyright on the 5 changed tools modules | 51 errors at base dc05e2a07, 51 after, same list (`pyright-base2.txt` / `pyright-wt2.txt`) |
| Architecture checks | `tests/architecture`: 57 passed |
| Focused (before the rebase, on 675557e4e; after it the subset build_config, livehtml, architecture, resources/test_managed_command, test_mihr_partition gave 262 passed) | `a/focused.txt`: build_config, livehtml, search, resources, architecture, logging, test_mihr_partition, test_mihr_multidoc_native, test_search_invalidation_native, test_incremental_compiler_native: **698 passed, 1 skipped** (the opt-in Sphinx matrix) |
| Negative controls | `a/controls.txt` (`controls_a.py`, disposable worktree `$S/cp8/m4/mut2` on dc05e2a07, restored to the patch afterwards): 8/8 killed (three validate rules, run_live not validating, MIHR without managed, partition without a serving process, a retired switch read, a retired symbol defined) |
| F-1 qualification (default-on partition) | `partition_interrupt.py` on the disposable Reduced Manual clone `$S/cp8/m4/q/rm` (APFS clone of the finished L2 lane's `$S/cp8/logimpl/q/rm`, `fixture.py verify` clean before, synced from `wt2`, `tools/` and `build_files/` equal), driver `$S/cp8/m4/q/f1-partition.zsh` under `run-locked.sh build`, harness flags only (authoritative Git, no `BF_LIVEHTML_MIHR_PARTITION` anywhere: 0 in the environment), `--page files/blend/open_save,interface/selecting,interface/undo_redo --refuse-page interface/undo_redo`: **ok, rc 0; 9/9 kill points reached; 8/9 rounds partitioned** (the `mihr_preparation` kill precedes the decision; 62 `MIHR partition` lines in the watcher logs), every point consistent for vi and fr at first answer and when idle (every edited page new, Find exactly the edited pages, nothing for the previous token), restart to first answer 7.0-10.4 s, restore after recovery native and acknowledged; PO checksums unchanged before and after the harness's restore. Evidence: `q/runs/interrupt-default/` (`partition-interrupt.json`, `command.txt`, `harness.out`, `po-*.log`). |
| Full suite | `a/full.txt` (`run-suite.sh` on `wt2`): **1768 passed, 2 skipped**, exit 0 (base dc05e2a07 collects 1750; +19 resolver tests, +1 architecture test = 1770) |

The transferred partition control first survived the "partition without a serving process" mutant (both
declines exit 1 with nothing published); it now also asserts that no partition was decided, which the mutant
prints. Recorded as found and fixed before delivery.

## 4. Report (§7)

```
Production lines added / removed:  tools/*.py +44 / -35
New modules / classes / functions: none in production; ManagedBuildOptions.validate (moved rules)
New internal dependencies:         none
Cycle change:                      none
New configuration switches:        none; retired BF_SHARED_STAGE5D, BF_SHARED_STAGE6, BF_LIVEHTML_MIHR_PARTITION
Test coverage change:              +1 module (19 tests), +1 architecture test, 1 transferred
Independent review:                required (configuration across processes); Conductor to assign
```
