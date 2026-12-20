# CP8 — Configuration and feature-switch inventory (b78a2c8f8, read only)

> **Superseded in part (CP8 M10, 2026-12-20).** Sections 1 to 4 are the analysis at b78a2c8f8 and are kept as
> history. The current inventory, after M4 (code `fe364f92b`), is section 5. This file is also the switch inventory
> that check g reads (`SWITCH_INVENTORY` in `tests/architecture/test_architecture.py`): a name on a
> "Retired switches" line must not be read by production again.

Method: every name in `env_shaped_names` of `metrics-b78a2c8f8.json` (61) was traced to its constant, then every use of that constant (script `/private/tmp/claude-501/s/796286061145/scratchpad/cp8/sw_grep.py`, raw output `/private/tmp/claude-501/s/796286061145/scratchpad/cp8/sw_usage.txt`). Setters were searched in Makefile, make.bat, nmake_locale.sh, tools/, tests/ (incl. tests/conductor/*.py|*.sh) and docs/incremental-compiler-recovery/conductor/reviewer-pack/scripts. Main (ecb18838a) comparison by `git grep`.

## 1. Summary

| Group | Count | Names |
|---|---|---|
| Upstream (already on main; not branch growth) | 21 | BF_LANG, BF_LANGS, BF_BUILD_CONFIG, BF_CHECK_REPEATABLE, BF_LIVE, BF_JOBS, BF_VERBOSE, BF_PORT, BF_HOST, BF_AUTOBUILD_PORT, BF_DELAY, BF_OPEN_BROWSER, BF_FORCE_REBUILD, BF_NO_TOUCH_RST, BF_SHARED_{ASSETS,SUBDIRS,LINK_MODE,COPY_NEW,ROOT,OVERRIDE_ROOT}, BLENDER_BIN (+ non-BF upstream BUILDDIR, NO_INTERSPHINX, IS_PILLING_REPEATABLE) |
| Git's own | 2 | GIT_ALLOW_PROTOCOL, GIT_INDEX_FILE |
| Branch-added | 38 | below |

Branch-added 38, classified:

| Class | # | Names |
|---|---|---|
| Required user configuration | 7 | BF_MANAGED_BUILD, BF_LIVEHTML_MIHR, BF_LIVEHTML_ENVIRONMENT_GIT, BF_LIVEHTML_ENVIRONMENT_GIT_AUTHORITATIVE, BF_PATH_FOR_PRIVATE_GIT_LIVEHTML, BF_DURABILITY, BF_TEST_MODE |
| Required compatibility control (owner: keep the sequential switch) | 1 | BF_LIVEHTML_PARALLEL_LANGUAGES (BF_LIVEHTML_MIHR_MARKERS was listed here; **retired in CP8 C3f, owner 01:23**: no disable switch, `BF_LIVEHTML_MIHR` is the only MIHR control) |
| Required diagnostic control | 3 | BF_DURABILITY_TRACE, BF_LIVEHTML_SERVING_TRACE, BF_LIVEHTML_MIHR_PROFILE |
| Internal parent→child protocol (not a user switch; required) | 13 | BF_SESSION_LOCK_FD (M11-F2: a managed one-shot server's inherited session lock), BLENDER_MANUAL_SERVING_SOCKET, BF_SPHINX_SOURCE_EVENTS, BF_SPHINX_TRACKED_DOCUMENTS, BF_RECONCILE_SHARD_SOURCES, BF_TARGETED_RENDER_RESOURCES, BF_TRACKED_ASSET_CHECKSUMS, BF_RENDER_PROOF_DIR, BF_PRIORITIZE_TRANSLATED_PAGE, BF_PREWARMED_SPHINX_RENDER, BF_MIHR_DURABLE_RENDER, BF_MIHR_GIT_NATIVE_SEED, BF_LIVEHTML_BACKGROUND_SEARCH |
| Temporary development switch | 10 | BF_LIVEHTML_MIHR_{FRAGMENT,AUTHORITATIVE,GROUPED,MULTIDOC,SYNC_FIND,DOM}, BF_LIVEHTML_INCREMENTAL_RECOVERY, BF_LIVEHTML_FAST, BF_LIVEHTML_MIHR_PARTITION, BF_LIVEHTML_MIHR_ENGLISH |
| Obsolete experimental switch | 4 | BF_STAGE7_SECTION_DIRTY, BF_SHARED_STAGE5D, BF_SHARED_STAGE6, BF_LIVEHTML_ENVIRONMENT_GIT_COMPACT |

**Test-only environment variables (not product switches; not counted above or in M4).** Only tests read them;
nothing under `tools/`, `build_files/`, the Makefile or `conf.py` does (grep, CP8 RC-6, auditor round 87 RC6-2):

| Name | Read by | Purpose |
|---|---|---|
| `BLENDER_MANUAL_BUILD_TESTS` | `tests/build_config/test_incremental_matrix.py` | opts in to the real-build integration matrix |
| `BLENDER_MANUAL_MATRIX_ROOT` | the same test (CP8 RC-6) | project root the matrix runs `make` in (default: the checkout); a disposable Reduced Manual clone |
| `BLENDER_MANUAL_MATRIX_PROBE` | the same test (CP8 RC-6) | RST edited in run 3, relative to that root and resolving inside it; needs `BLENDER_MANUAL_MATRIX_ROOT` (default: the Full Manual probe) |

Plus non-environment switches the branch added: launcher commands `resources`, `resources-preview` (Makefile targets of the same names); Sphinx tags `shared_stage5`, `shared_stage5_native`, `shared_stage5d`, `shared_stage6` (manual/conf.py:702-726); conf value `managed_ui_fingerprint` (conf.py `setup`); internal CLI options `serve_docs.py --serving-socket/--serving-owner/--stage6-external-watch`, `index_builder --compiled/--reconcile-headings`; and an implicit switch: the Git branch name `BRANCH = 'feature/new_make_for_foreign_languages'` (tools/resources/images.py:26) checked by 9 CLIs.

**Main finding:** the user-visible MIHR configuration is a staircase of 9 environment flags that the qualified lane always sets together (tests/conductor/soak.py:45-48, repository_sessions.py:49-52). The watcher only accepts a linear chain of them (tools/livehtml/watcher.py:1382-1397), so 2^9 nominal combinations reduce to ~6 legal ones, of which only the top one is production. Collapsing them into `BF_LIVEHTML_MIHR` removes 7 names and the single-document MIHR path (~370 lines). With the 4 obsolete switches, partition and the stage aliases: 61 → 49 environment names, user-visible branch switches 26 → 13.

## 2. Inventory (branch-added switches)

Read/set sites are `file:line` at b78a2c8f8. "Setters" = who sets it outside the code that reads it.

### Required user configuration

| Switch | Read (def) | Default | Gates | Setters | Note |
|---|---|---|---|---|---|
| BF_MANAGED_BUILD | build_config.py:148, 626 (ManagedBuildOptions) | off | managed one-shot/live producer (launcher.py:386-394, watcher.py:1380-1383, index_builder.py:317) | run-*.sh, soak.sh, soak.py:98, oracle_check.py:62, override_lifecycle.py:89 | Keep. Conventional unmanaged build when off. |
| BF_LIVEHTML_MIHR | constants.py:145; watcher.py:1382; compiler_receipt.py:457 | off | MIHR live rendering | run-*.sh, soak/oracle/repository_sessions | Keep; should become the single MIHR switch (F5). |
| BF_LIVEHTML_ENVIRONMENT_GIT | build_config.py:154, 955 | off | private environment Git (runtime_projection 1094-1098) | soak.py GIT_FLAGS, tests | **Must stay opt-in** (owner). Correct today. |
| …_ENVIRONMENT_GIT_AUTHORITATIVE | build_config.py:155, 956; implies ENVIRONMENT_GIT (864) | off | Git-authoritative environments; requires multidoc (watcher.py:1386) | soak.py GIT_AUTHORITATIVE_FLAG | Opt-in; keep. Its "requires multidoc" check became "requires BF_LIVEHTML_MIHR" in C3e (F5). |
| BF_PATH_FOR_PRIVATE_GIT_LIVEHTML | build_config.py:156, 958 | `../livehtml_git_repo` (797) | location of mihr.git | tests (6 refs) | Keep. |
| BF_DURABILITY | durability.py:41, 68 | `standard` (fsync); `strict` = F_FULLFSYNC | every `sync_fd` | reviewer-pack durability-runs*.sh | Matches owner decision; unknown value raises (no silent default). Keep. |
| BF_TEST_MODE | constants.py:113; build_config.py:513 | project config.py | Reduced Manual layout | test_project_layout.py:67 | Keep. |

### Required compatibility controls

| Switch | Read | Default today | Owner decision | Gap |
|---|---|---|---|---|
| BF_LIVEHTML_MIHR_MARKERS | **Retired in CP8 C3f (owner 01:23)**: no production read remains (was constants.py:180 `mihr_document_limit`, mihr_multi_occurrences.py:28, mihr_multi_render.py:375, prewarmed_sphinx.py:612, mihr_multi_proof.py:178) | none: ignored if set | Retired, not defaulted: the owner superseded "keep the disable switch" (09:26) and "separate default commit" (06:02); markers are MIHR's only locator, native Sphinx its only fallback | Qualified on the Reduced Manual (LEDGER P31/P32/P39; C3f phase 2). Listed on the "Retired switches" line below. |
| BF_LIVEHTML_PARALLEL_LANGUAGES | watcher.py:886 | **off** | ON after qualification; keep sequential switch | Same (P38). Also `ThreadPoolExecutor(len(plans))` (watcher.py:891) is bounded only by language count, not "resource-aware" as decision 2 requires. |

### Diagnostic controls (keep; candidates for the test/diagnostic split)

| Switch | Read | Setters | Note |
|---|---|---|---|
| BF_DURABILITY_TRACE | durability.py:45, 76 | durability-runs2-4.sh | `sync_fd` calls `policy()` twice when tracing (durability.py:79, 82) and reads the environment on every sync; cheap, leave. |
| BF_LIVEHTML_SERVING_TRACE | serving_trace.py:33, 107 (module, 162 lines) | only tests/livehtml/test_serving_trace.py | No script sets it; CP2 investigation tool. Keep as diagnostic or move with the diagnostics agent's decision. |
| BF_LIVEHTML_MIHR_PROFILE | constants.py:153; build_config.py:320 → mihr_profile.py:16 | soak.py:47 | Keep. `mihr_profiling_enabled` lives in build_config but says it does not affect build identity; it belongs in mihr_profile.py (3 lines move, drops one cross-module import). |

### Internal protocol (required, not user switches)

BF_SESSION_LOCK_FD (CP8 M11-F2, constants.py) is set by run_managed for the one-shot `serve` server only and read by serve_docs `inherited_session_lock`, which passes the named descriptor on to the PO watcher's rebuild children when it is this root's open lock file. The other 12 are set by the parent (watcher / prewarmed_sphinx / render_acknowledgement / build_commands) for a child Sphinx or index process and popped again: e.g. watcher.py:1092-1124, 1187-1201, 1222, 1276-1289; prewarmed_sphinx.py:205-237, 453-459, 946-947; render_acknowledgement.py:75-92; build_commands.py:129-134. Readers: i18n_shards.py:127-302, managed_sphinx_hook.py:313-345, tracked_documents.py:94-118, smart_mo_compile.py:2128-2177, document_removals.py:98, index_builder.py:472-477, environment_authority.py:378. No user should set them; none documented as user input. BF_LIVEHTML_BACKGROUND_SEARCH is defined twice (build_config.py:152 and watcher.py:125, F8). GIT_ALLOW_PROTOCOL: git_commands.py:40 denies all protocols in the base environment and mihr_repository.py:64 re-allows `file` for two commands (mihr_repository.py:268, environment_git.py:307) — a deliberate narrowing, not duplication.

### Temporary development switches (the MIHR staircase)

Introduced one per increment on 12-15/16 (FRAGMENT a94f824ae → AUTHORITATIVE 9d4a23949 → GROUPED 1b946c2cf → MULTIDOC a8b5fe42c → SYNC_FIND cd46bfb0e → INCREMENTAL_RECOVERY dfe0f26dc → DOM dfc780046). Dependency rules enforced in watcher.py:1384-1397 and mihr_reconciliation.py:41-44:

```
multidoc  = MIHR and FRAGMENT and AUTHORITATIVE and GROUPED and MULTIDOC
SYNC_FIND requires multidoc; DOM and INCREMENTAL_RECOVERY require SYNC_FIND
ENVIRONMENT_GIT_AUTHORITATIVE requires multidoc; PARTITION requires a serving socket (= SYNC_FIND)
```

| Switch | Read sites | Lower-stage path it keeps alive |
|---|---|---|
| FRAGMENT (removed C3e) | i18n_shards.py:272; mihr_reconciliation.py:44; english_edits.py:73 (popped) | single-document `FragmentRender` (mihr_fragment.py:102-303) |
| AUTHORITATIVE (removed C3e) | mihr_fragment.py:118; mihr_reconciliation.py:44, 211; prewarmed_sphinx.py:508 | non-authoritative single fragment |
| GROUPED (removed C3e) | mihr_fragment.py:119; mihr_reconciliation.py:44 | one-change limit (mihr_fragment.py:126) |
| MULTIDOC (folded into BF_LIVEHTML_MIHR, C3e) | compiler_receipt.py:458; incremental_compiler.py:285; mihr_reconciliation.py:44 | single-document scope (incremental_compiler.py:316-317; compiler_receipt.py:463, 490, 502) and `ReconciliationProof` (mihr_reconciliation.py:138-222, 245-256, 277-287) |
| SYNC_FIND | watcher.py:954 (only to print a traceback), 1388; incremental_compiler.py:253, 335 | unsynchronized serving (background search, watcher.py:1628) |
| DOM | watcher.py:1389; serve_docs.py:1449; mihr_multi_render.py:556 | Find without browser DOM patches |
| INCREMENTAL_RECOVERY | watcher.py:1394; incremental_compiler.py:252 | compiler without recovery records |
| FAST | build_config.py:151, 632; implied by MIHR (watcher.py:1383) | managed live *without* warm renderers (`self.fast` False branches, watcher.py:1052-1357). Used alone only by tests/manual_warm_benchmark.py:287 as a comparison lane |
| PARTITION | mihr_multi_render.py:109 | whole-generation native when one page is refused (mihr_multi_render.py:386, 396, 444, 574) — the behaviour decision 3 forbids |
| ENGLISH | english_edits.py:52 | English RST adapter, explicitly "off until qualified" (constants.py:161-163; programme B) — keep until qualified, then same treatment as markers |

## 3. Findings (obsolete / consolidation)

### F1 — BF_STAGE7_SECTION_DIRTY: no setter, superseded — HIGH, ~14 lines
- build_config.py:153 (enum), 637-646 `dirty_search_sources`; heading_cache.py:16, 175-176.
- Nothing sets it (no Makefile, script, test or code). Since 7B-06 (1a1df423b) the dirty list is supplied by index_builder.py:352-354 from BF_SPHINX_SOURCE_EVENTS; the environment fallback is reached only when `source_events is None` and then always returns None.
- Proposal: delete the member, the function and the fallback (`dirty=None` already means full scan). Risk: none; heading cache still incremental via source events. Tests: none pin it; tests/search heading-cache tests cover `dirty`.

### F2 — BF_SHARED_STAGE5D / BF_SHARED_STAGE6: legacy aliases of BF_MANAGED_BUILD — HIGH, ~12 code lines + docs
- build_config.py:149-150, 627, 631: `live = managed or STAGE6`, `one_shot = live or STAGE5D`. BF_MANAGED_BUILD (9707e185c, 12-15) superseded both; INCREMENTAL_MANUAL.md:69-70 calls them "old flags".
- They add two extra reachable modes: managed root without MIHR/fast/document tracking/environment Git (watcher.py:1380-1383, 1630) and a one-shot that resolves a different default root (launcher.py:387-391).
- Setters: tools/INCREMENTAL_MANUAL.md:57-61, 122-123; Makefile:225-226 comment; tests/manual_shared_acceptance.py:32. No conductor or reviewer-pack script.
- Proposal: `ManagedBuildOptions` keeps `managed`, `fast`, `background_search`; `live`/`one_shot` callers (launcher.py:387, 393-394; index_builder.py:317) use `managed`. Update the manual and Makefile comment. Risk: a user still exporting BF_SHARED_STAGE6 gets the conventional build; on a managed root the launcher refuses with "requires BF_MANAGED_BUILD=1" (launcher.py:406-411), which is safe. Tests: test_managed_command.py, tests/build_config (no member-level pin found).

### F3 — BF_LIVEHTML_ENVIRONMENT_GIT_COMPACT: comparison-only, no setter — HIGH, ~5 lines
- constants.py:146-148; watcher.py:30, 1623-1624. Comment: "'0' disables it (comparison runs only)". No script or test sets it.
- Proposal: compaction always runs when environment Git is on. Risk: loses a comparison lane nobody runs; compaction/retention behaviour unchanged. Tests: none pin it.

### F4 — `resources-preview` command, `shared_stage5` tag and the branch-name guard — MEDIUM, ~330 lines (coordinate with cp8-inventory-dead)
- launcher.py:441-448; launcher_command.py:26; Makefile:26, 221-223 → resources/legacy_command.py (17), which refuses to run unless the current Git branch is `feature/new_make_for_foreign_languages` (images.py:26).
- Tag `shared_stage5` (conf.py:702, 708-709 → tools/shared_manual_guard_preview.py → resources/legacy_sphinx_hook.py, 71) is set only by resources/legacy_acceptance.py:35, 188 (223 lines, a Stage-4/5 acceptance CLI). `shared_stage5_native` is production (sphinx_static_assets.py:50, 333 via `prepare_actual`) and stays.
- The same branch guard is in the `main()` of images.py:252, static_assets.py:224, generated_assets.py:201, direct_urls.py:144, sphinx_guard.py:112, sphinx_static_guard.py:192, legacy_preparation.py:268, legacy_acceptance.py:162. After the authorised merge, every one of these CLIs refuses to run. That is a correctness defect independent of removal.
- Proposal: drop `resources-preview` (target, enum member, launcher branch, legacy_command.py), the `shared_stage5` tag branch in conf.py, shared_manual_guard_preview.py, legacy_sphinx_hook.py and legacy_acceptance.py; delete or neutralise the branch guard in the CLIs that stay. Keep `legacy_preparation`'s manifest functions (production importers: prepared_tree.py:23, watcher.py:42, warm_start.py:11, managed_sphinx_hook.py:11, sphinx_documents.py:5, sphinx_static_assets.py:29, managed_command.py:79).
- Risk: environments pickled with the `shared_manual_guard_preview` extension (preview roots only; the module says it exists for that) would fail to load; mihr_authoritative.py:37, 56 lists both names and must be edited with it. Tests to retire: test_legacy_command.py (34), test_legacy_acceptance.py (77); test_managed_command.py imports `BRANCH`.

### F5 — Collapse the MIHR staircase into BF_LIVEHTML_MIHR — MEDIUM, ~370 production lines, 7 names

**Status (CP8 C3, 2026-12-19): 4 of 7 names done; 3 left for C5.**
- C3c/C3d retired the single-document lane (`mihr_fragment.py`, `ReconciliationProof`, the single branch of `acknowledge_reconciled`).
- C3e removed the four lane switches `BF_LIVEHTML_MIHR_FRAGMENT`, `_AUTHORITATIVE`, `_GROUPED` and `_MULTIDOC` (their constants and `multidoc_enabled`). Production no longer reads them; this report keeps their names as history.
  - `compiler_receipt` (pending MO stamps) and `incremental_compiler` (each change row's `documents`, the 1..`mihr_document_limit()` scope) read `BF_LIVEHTML_MIHR`.
  - The watcher chain is now: authoritative environment Git requires `BF_LIVEHTML_MIHR`; SYNC_FIND requires `BF_LIVEHTML_MIHR`; DOM and INCREMENTAL_RECOVERY require SYNC_FIND.
- The architecture switch check (`tests/architecture/test_architecture.py`, check g) reads the next line: a name on it fails if production reads it again.

Retired switches (production must not read them): BF_LIVEHTML_MIHR_{FRAGMENT,AUTHORITATIVE,GROUPED,MULTIDOC}

Retired switches (production must not read them): BF_LIVEHTML_MIHR_MARKERS

Retired switches (production must not read them): BF_SHARED_STAGE{5D,6}, BF_LIVEHTML_MIHR_PARTITION

Retired switches (production must not read them): BF_LIVEHTML_MIHR_{SYNC_FIND,DOM}, BF_LIVEHTML_{FAST,BACKGROUND_SEARCH,INCREMENTAL_RECOVERY}

- CP8 C5c, M4-b (owner Q1; Conductor ruling D1): synchronized Find, live DOM updates, incremental compiler recovery and the warm renderers are part of `BF_LIVEHTML_MIHR`; `BF_LIVEHTML_MIHR_SYNC_FIND`, `BF_LIVEHTML_MIHR_DOM`, `BF_LIVEHTML_INCREMENTAL_RECOVERY`, `BF_LIVEHTML_FAST` and `BF_LIVEHTML_BACKGROUND_SEARCH` are retired and ignored if set. Three modes remain: static/offline, LiveHTML without MIHR (native renders, native search, unsynchronized serving) and LiveHTML with MIHR. C5g2 retired the warm-native single-document writer (`sidebar_cache`, `_environment_snapshot`, `_atomic_target_page`) and the background Find (`livehtml.maintenance`, the unlocked `guarded_publish`); search publishes in the foreground batch under the render lock. Rows above that name these switches are history.

- CP8 C5c, M4-a (owner Q1 15:04; Conductor ruling D1): `ManagedBuildOptions` in `common.build_config` is the one resolver of the managed mode (`managed`, `mihr`) and its `validate(config)` holds the configuration refusals `run_live` made (destructive server options, environment Git without a managed build, authoritative environment Git without MIHR). F2: the aliases `BF_SHARED_STAGE5D`/`BF_SHARED_STAGE6` are retired; `BF_MANAGED_BUILD` alone selects the managed one-shot and live producer, and the aliases are ignored if set. F6: `BF_LIVEHTML_MIHR_PARTITION` is retired; the per-document fallback is mandatory (decision 3) wherever it is structurally possible (a serving process, not the singleton early page). Rows above that name these switches are history.

- CP8 C3f (owner 01:23) retired the paragraph table and its switch `BF_LIVEHTML_MIHR_MARKERS`: markers are MIHR's only element locator, `BF_LIVEHTML_MIHR` its only control, and `MAX_MIHR_DOCUMENTS` (64) its one document limit (`MAX_MIHR_DOCUMENTS_MARKERS` and `mihr_document_limit()` went). Rows and findings below that name the switch are history. Migration: the variable is ignored; to turn in-place updates off, unset `BF_LIVEHTML_MIHR`. Saves of 13 to 64 pages, which went straight to a parallel native render under the old default limit of 12, now take the MIHR lane, which renders with one job (`SINGLE_JOB`): live, 47 pages took about 1.75 s; if MIHR refuses such a save, its native fallback is serial, about 11.5 s against about 7.3 s in parallel for 47 pages (P39). **Known limitation** (owner 04:01, option c): the serial fallback keeps its durable proof; no parallel proof mechanism is added in CP8.

- Left for C5 (Conductor decision Q1): SYNC_FIND, DOM and INCREMENTAL_RECOVERY, which are serving and recovery features, not lane selectors; and FAST (below).
- Production meaning: BF_LIVEHTML_MIHR=1 ⇒ fragment + authoritative + grouped + multidoc + synchronized Find + DOM + incremental recovery + warm renderers (what soak.py, repository_sessions.py and run-smoke qualify).
- Removable once only the top stage exists:
  - mihr_fragment.py `FragmentRender` 102-303 (~200; keep `CaptureFragmentSource`, `FragmentUpdate`, which mihr_multi_occurrences.py:11 uses);
  - mihr_reconciliation.py `ReconciliationProof` 138-222, the single-proof branch of `acknowledge_reconciled` 245-256 and `_check_single_proof_current` 277-287 (~110), `multidoc_enabled` 41-44;
  - i18n_shards.py:268-276, 282-286 (single-document proof and page-first branch, ~12);
  - non-multidoc branches in incremental_compiler.py:285, 316-317, 335-336, compiler_receipt.py:457-458, 463, 490, 502-503 (~15);
  - watcher.py:1384-1397 validation chain (~12), watcher.py:954 traceback gate (use `verbose`);
  - 7 constants and imports (~20).
- Equivalence: with multidoc on, i18n_shards.py:262-266 already uses `MultiDocumentProof` for a one-page ticket too, and watcher.py:1197-1198 sends one page down the same route, so the single-document path is unreachable in the qualified lane.
- Tests that pin the lower stages and must be migrated to the multi-document lane rather than deleted (they hold recovery and fault guarantees): test_mihr_fragment_native.py (274), test_mihr_grouped_native.py (174), test_mihr_reconciliation_native.py (280), test_mihr_authoritative_native.py (372), test_mihr_authoritative_faults.py (354; check which faults are single-proof only), the `multidoc=0` scopes in test_incremental_compiler_native.py:243, 431 and test_mihr_bounds.py. tests/conductor/partition_interrupt.py:71-72 deliberately runs an *unsynchronized* lane (negative control for partition): keep that control as "BF_LIVEHTML_MIHR on, no serving socket" or drop it with PARTITION (F6).
- Risk: medium. The single-document proof is an independent recovery implementation; removing it relies on multi-document proof coverage of every fault the single tests inject. Native fallback is unaffected (BF_LIVEHTML_MIHR unset, or any MIHR refusal, still renders natively). Do it after F6 so the qualifying test set is fixed once.
- FAST: fold into `managed` only after measuring managed-without-warm-renderers is never preferable (memory of prewarmed renderers). INVESTIGATE; ~25 lines of `self.fast` branches in watcher.py.

### F6 — BF_LIVEHTML_MIHR_PARTITION: owner decision 3 makes it mandatory — MEDIUM, ~15 lines
- mihr_multi_render.py:95-109 (switch term), 386, 396, 444, 574 (`if not partition` early refusals). Qualified for correctness (LEDGER P49, P55); every reviewer-pack lane since sets it.
- Proposal: `partition_possible` keeps its structural conditions (serving endpoint, not the singleton early page) and drops the environment term. Risk: whole-native fallback remains whenever partition is structurally impossible. Tests: test_mihr_partition.py:53 toggles it — keep the "no endpoint" negative control; run-partition2/3.sh `lane=off` becomes the structural negative control.

### F7 — Flip markers and parallel defaults (owner decisions 1 and 2) — MEDIUM, ~6 lines changed, 0 removed
- **Status (CP8 C3f):** markers done differently (owner 01:23): the paragraph table and its switch were retired, not defaulted. Parallel languages remain.
- Today both are opt-in (`== "1"`). Change to on-unless-`0` at the 5 marker reads and watcher.py:886; the non-marker path and the sequential loop remain as the disable switches. Precondition: the qualification the owner requires is recorded (LEDGER P31/P32/P38/P39 say "VERIFIED on the Reduced Manual; off by default"). Ask the conductor whether that suffices, then flip. Test: test_mihr_markers_native.py sets both values; add an unset-environment case.

### F8 — Duplicate switch and tag constants — HIGH, ~10 lines
- 'BF_LIVEHTML_BACKGROUND_SEARCH': build_config.py:152 and watcher.py:125 → watcher uses `BuildSwitchEnv.LIVEHTML_BACKGROUND_SEARCH`.
- Render tags ('shared_stage5d', 'shared_stage6') three times: watcher.py:134 `RENDER_TAGS`, prewarmed_sphinx.py:47 `_RENDER_TAGS`, managed_command.py:22 `MANAGED_RENDER_TAGS`; 'shared_stage5_native' at sphinx_static_assets.py:50 and legacy_acceptance.py:34; `translations/sphinx_ui.py:24-25` already has a StrEnum of the same names. Use the sphinx_ui enum everywhere (owner: no new module).
- LOW/INVESTIGATE: the `shared_stage6` tag only guards conf.py:715 and is always passed together with `shared_stage5d`; dropping it would change Sphinx tags, which can invalidate existing warm environments once. Leave unless a full re-warm is acceptable.

### F9 — Switches read in ~20 places outside the one resolver — MEDIUM (correctness), no line target
- constants.py:120-127 says the resolver is the only reader of build environment variables, yet the MIHR switches are read with `os.environ.get(...) == "1"` in 11 modules, inside child processes, and are absent from the build-config snapshot and fingerprints. A warm renderer or environment pin cannot show which mode produced it, and a parent and child can disagree if the environment differs.
- Proposal, after F5/F6: resolve BF_LIVEHTML_MIHR, markers and parallel once in the existing `ManagedBuildOptions` (build_config.py:612-634) and have children call that one function. No new module. Do not add them to Sphinx identity: they must not invalidate environments.

### Not branch problems (upstream, recorded only)
**IS_PILLING_REPEATABLE (reconciled after CP8 C4p, 2026-12-19).** At b78a2c8f8 it was an upstream Sphinx-side
setting read by `reading_hint_metadata` (server-side pill markup, doctree marking, navigation cache, translator
subclass). C4p-1 to C4p-3 made it browser presentation only:
- one owner, `build_config` (`ENV_PILLING_REPEATABLE`, field `pilling_repeatable`, default off), serialised only by
  the client projection (`client_document`) into `GET /api/get_config` (LiveHTML) and `manual_config.json`
  (static and offline builds);
- `reading_hints.js` fetches `reading_hints.json` only when the setting is true;
- the server-side mechanism is retired (4f1512040): toggling the setting re-reads, re-renders and recompiles
  nothing (C4p-4: a toggle and a LiveHTML restart publish the new value with 0 pages, `repeatable.po` or
  `reading_hints.json` rewritten).
It is not a new switch and adds no switch to the counts below.

BF_VERBOSE has two defaults: False in `TranslationOptions` (build_config.py:690) and True for the invocation (954). Main has the same (ecb18838a build_config.py:243, 485). No change proposed.

CP8 C5 logging L2 (owner 2026-12-20 03:06): the compiler reading also sets the log level of
`common.process_logging`. The level is DEBUG when the reading is on and INFO otherwise. No new switch was added.

| BF_VERBOSE | Compiler reading (`TranslationOptions.verbose`) | Sphinx reading (`MultiLanguageBuildConfig.verbose`) |
|---|---|---|
| unset or blank | off: no `smart_mo_compile --verbose`, log level INFO | on: `sphinx-build -v` |
| `1` (any non-false word) | on: `--verbose`, log level DEBUG | on: `-v` |
| `0`/`false`/`no`/`off` | off: log level INFO | off: no `-v` |

`tests/build_config/test_build_config.py` (`test_bf_verbose_*`) and `tests/test_logging_setup.py` pin these
readings.

## 4. Totals if F1-F8 are done

| | Now | After |
|---|---|---|
| Environment-shaped names (metrics method) | 61 | 49 (−STAGE7, −STAGE5D, −STAGE6, −GIT_COMPACT, −7 staircase, −PARTITION; FAST pending) |
| User-visible branch switches | 26 | 13 (7 config + 2 compatibility + 3 diagnostic + ENGLISH until qualified) |
| Legal MIHR flag combinations validated in watcher | ~6 chains | 1 (on/off) |
| Handwritten production lines removed (estimate) | — | F1 14 + F2 12 + F3 5 + F4 ~330 + F5 ~370 + F6 15 + F8 10 ≈ 750 (F4 overlaps the dead-code report) |
| Tests to migrate/retire | — | ~1,450 lines of single-document MIHR tests to migrate (F5); 111 lines of legacy tests retired (F4) |

Order: F1, F3, F8 (trivial, HIGH) → F2 → F6 → F7 (needs the conductor's call on qualification) → F5 (with migrated tests and a soak run) → F9. F4 with the dead-code agent.

## 5. Post-M4 inventory (code `fe364f92b`, CP8 M10, 2026-12-20)

Added by the M10 docs reconciliation. Sections 1 to 4 above stay as written. Where they call a switch "keep",
"temporary" or "left for C5", this section gives the state now.

**Retired in C1 but never listed (M4B-DOC).** C1 (`87d80f89d`) removed `BF_STAGE7_SECTION_DIRTY` (F1) and
`BF_LIVEHTML_ENVIRONMENT_GIT_COMPACT` (F3). Neither has a setter, and no production code reads either one
(`git grep` at `fe364f92b`). They were not on a "Retired switches" line, so check g still treated them as
documented switches. The next line retires them:

Retired switches (production must not read them): BF_STAGE7_SECTION_DIRTY, BF_LIVEHTML_ENVIRONMENT_GIT_COMPACT

### 5.1 Supported modes

| Mode | Selected by | Rendering | Find | Serving |
|---|---|---|---|---|
| Static / offline | no live command; managed one-shot with `BF_MANAGED_BUILD=1`, or the unmanaged build | native Sphinx | native search in `serve_docs` (`search.index_searcher.run_parallel_search` over the published index) | static files |
| LiveHTML without MIHR | `BF_MANAGED_BUILD=1`, live command, `BF_LIVEHTML_MIHR` unset | native Sphinx | native search index, published in the foreground batch under the render lock and queried by `run_parallel_search` | unsynchronized (no serving socket) |
| LiveHTML with MIHR (opt-in) | `BF_MANAGED_BUILD=1` and `BF_LIVEHTML_MIHR=1` | MIHR with warm renderers; native Sphinx as fallback | synchronized Find, live DOM updates | synchronized |

`common.build_config.ManagedBuildOptions{managed, mihr}` resolves the mode once (M4-a), and its `validate`
holds the configuration refusals. Code that runs in the child processes still reads `BF_LIVEHTML_MIHR` directly,
in `compiler_receipt`, `incremental_compiler` and `prewarmed_sphinx` (deferred item M4-F9). Incremental compiler
recovery is part of MIHR. Only the MIHR lane opens a serving socket (`livehtml.watcher.run_live`), so
synchronized serving, and with it the per-document fallback, exists only in that lane.

The per-document native fallback (owner decision 3) is always on wherever a serving endpoint exists
(`mihr_multi_render.partition_possible`). Its switch `BF_LIVEHTML_MIHR_PARTITION` is retired (M4-a, P169).
Where partition is structurally impossible, which is the singleton early page or no serving process, the
whole generation goes native.

### 5.2 Switch inventory now

| Group | # | Names |
|---|---|---|
| Upstream (on main) | 20 + 1 | BF_LANG, BF_LANGS, BF_BUILD_CONFIG, BF_CHECK_REPEATABLE, BF_LIVE, BF_JOBS, BF_VERBOSE, BF_PORT, BF_HOST, BF_AUTOBUILD_PORT, BF_DELAY, BF_OPEN_BROWSER, BF_FORCE_REBUILD, BF_NO_TOUCH_RST, BF_SHARED_{ASSETS,SUBDIRS,LINK_MODE,COPY_NEW,ROOT,OVERRIDE_ROOT}; BLENDER_BIN |
| Required user configuration | 7 | BF_MANAGED_BUILD, BF_LIVEHTML_MIHR, BF_LIVEHTML_ENVIRONMENT_GIT, BF_LIVEHTML_ENVIRONMENT_GIT_AUTHORITATIVE, BF_PATH_FOR_PRIVATE_GIT_LIVEHTML, BF_DURABILITY, BF_TEST_MODE |
| Compatibility control (off by default) | 1 | BF_LIVEHTML_PARALLEL_LANGUAGES |
| Opt-in until qualified | 1 | BF_LIVEHTML_MIHR_ENGLISH (English RST adapter) |
| Diagnostic | 3 | BF_DURABILITY_TRACE, BF_LIVEHTML_SERVING_TRACE, BF_LIVEHTML_MIHR_PROFILE |
| Internal parent-to-child protocol (not user input) | 12 | BF_SESSION_LOCK_FD (M11-F2), BLENDER_MANUAL_SERVING_SOCKET, BF_SPHINX_SOURCE_EVENTS, BF_SPHINX_TRACKED_DOCUMENTS, BF_RECONCILE_SHARD_SOURCES, BF_TARGETED_RENDER_RESOURCES, BF_TRACKED_ASSET_CHECKSUMS, BF_RENDER_PROOF_DIR, BF_PRIORITIZE_TRANSLATED_PAGE, BF_PREWARMED_SPHINX_RENDER, BF_MIHR_DURABLE_RENDER, BF_MIHR_GIT_NATIVE_SEED |

Of the 38 switches the branch added, 23 remain; M11-F2 later added one internal protocol variable (BF_SESSION_LOCK_FD), so 24 are in use. User-visible branch switches went from 26 to 12, one below the
plan of 13 in section 4, because `BF_LIVEHTML_MIHR_MARKERS` was retired, not kept as a compatibility control.

Retired, with the increment that retired each:

| Switch | Increment | Reference |
|---|---|---|
| BF_STAGE7_SECTION_DIRTY, BF_LIVEHTML_ENVIRONMENT_GIT_COMPACT | C1 `87d80f89d`; listed as retired by M10 | F1, F3 |
| BF_LIVEHTML_MIHR_{FRAGMENT,AUTHORITATIVE,GROUPED,MULTIDOC} | C3e | F5 |
| BF_LIVEHTML_MIHR_MARKERS | C3f `7e5fcab7f` (P136) | F7 |
| BF_SHARED_STAGE{5D,6}, BF_LIVEHTML_MIHR_PARTITION | M4-a `ef521cb22` (P169) | F2, F6 |
| BF_LIVEHTML_MIHR_{SYNC_FIND,DOM}, BF_LIVEHTML_{FAST,BACKGROUND_SEARCH,INCREMENTAL_RECOVERY} | M4-b `fe364f92b` (P173) | F5, F8 |

The F8 tag duplication (`shared_stage5d`/`shared_stage6`) is resolved: the render tags are defined once in
`translations.sphinx_ui` (C1). The two historical extension names `shared_stage5d_guard_preview` and
`shared_stage6_document_preview` still exist as shims for pickled environments (`manual/conf.py:715`,
`mihr_authoritative.py:33-34`). F9 is partly done: `ManagedBuildOptions` resolves the mode, and the rest is M4-F9.
