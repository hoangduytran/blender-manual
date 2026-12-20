# CP8 code consolidation report (living document)

Owner instruction: project chat 2026-12-19 05:01 UTC and addenda 05:03–05:07 (programme §Q).
Branch `feature/new_make_for_foreign_languages`; main and the merge base are read-only references.

## 1. Comparison points and method

Script: `reviewer-pack/scripts/code-metrics.py` (blobs read from Git; no checkout). Production =
`build_files/**`, `tools/**`, `manual/conf.py`. Handwritten production excludes the inherited
generated table `tools/git/sha1_to_rev.py` (9,284 of 9,287 lines are data rows; kept, out of scope).
Code lines = non-blank, non-comment lines. Environment names = distinct
`(BF|BLENDER|MIHR|MANUAL|SPHINX|LIVEHTML|FIND|REPEAT|GIT)_…` literals in modules that use the
environment (revised method, applied identically at every point; the first method missed names
held in enums). Raw output: `cp8-analysis/*.json`.

| Point | Handwritten files | Code lines | Functions | Classes | Internal imports | Environment names | Test files | Test code lines |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Merge base a6c2c2b34 | 58 | 13,273 | 658 | 52 | 55 | 21 | 13 | 2,644 |
| main ecb18838a | 88 | 14,788 | 833 | 73 | 123 | 21 | 45 | 6,566 |
| 6fa364710 (before style) | 131 | 28,357 | 1,591 | 129 | 351 | 61 | 130 | 22,583 |
| b78a2c8f8 (step 1) | 137 | 31,602 | 1,760 | 257 | 445 | 61 | 130 | 22,594 |

Test lines mix the pytest suite (91 modules, about 18,700 lines) with 39 uncollected measurement,
benchmark and fault-injection scripts (about 8,500 lines); later reports split them.

## 1b. Measurement basis (owner 06:02: kept separate)

Two kinds of count, never mixed. Same file set throughout (handwritten production: `build_files/**`,
`tools/**`, `manual/conf.py`, without `tools/git/sha1_to_rev.py`).

**(a) Net code lines** (non-blank, non-comment; `code-metrics.py`):

| From → to | Before | After | Net change |
| --- | --- | --- | --- |
| Merge base → b78a2c8f | 13,273 | 31,602 | +18,329 |
| main → b78a2c8f | 14,788 | 31,602 | +16,814 |
| main → 6fa36471 | 14,788 | 28,357 | +13,569 |
| 6fa36471 → b78a2c8f (step 1) | 28,357 | 31,602 | +3,245 |

**(b) Physical lines** (`git diff --numstat`, every line including blanks, comments and docstrings):

| Diff | Added | Removed | Net physical |
| --- | --- | --- | --- |
| Merge base → b78a2c8f | 24,951 | 1,976 | +22,975 |
| main → b78a2c8f | 28,790 | 7,952 | +20,838 |
| 6fa36471 → b78a2c8f (step 1) | 7,818 | 3,536 | +4,282 |

The main → branch diff is not "what the branch added": main itself changed 6,429/4,292 physical
lines since the merge base (it split `shared_assets` and moved the incremental compiler to
`tools/incremental/`), which appear in that diff as branch deletions. "What the branch added" is
therefore measured against the merge base. The inventory analysis (§2) uses physical added lines
against the merge base (24,113 in its file set, which also left out conf.py and two moved files;
the full figure is 24,951). So §2's "≈4,300 style lines" is the physical +4,282, and the net code
growth of step 1 is +3,245. Physical lines exceed code lines by about a quarter here because the
branch documents heavily (docstrings and comments).

## 2. Where the added lines are (step-2 analysis, estimates ±30% per module)

Six read-only specialist analyses at b78a2c8f8 (`cp8-analysis/report-*.md`). Against the merge
base the branch adds about 24,100 physical handwritten lines and removes about 1,900:

Estimates (±30% per module), as a share of the **physical lines added against the merge base**,
not of net code growth. Corrected by owner decision 06:02: the English RST adapter (≈1,000 lines,
English incremental rendering) is required functionality, moved out of the experimental share.

| Category | Share of physical added | Lines (physical, ≈) | Notes |
| --- | --- | --- | --- |
| Necessary functionality | ≈65% | ≈15,700 | of which "necessary but needlessly complicated" is sized during C5 |
| Experimental, superseded or unreachable | ≈13% | ≈3,000 | stage 2B–5A resource experiments, `resources-preview` chain, single-document MIHR lane, switch-gated variants |
| Overhead | ≈15% | ≈3,700 | declaration blocks and key modules (step 1 alone: +4,282 physical, +3,245 code), layering |
| Diagnostics, fixtures and dev utilities counted as production | ≈4% | ≈900 | `reduced_manual/fixture.py`, profiling and trace |
| Duplication | ≈3% | ≈800 | durable writes ×11, file stamps ×14, locks ×7, JSON encoders, ~25 constants |

Overlapping findings across the six reports are counted once here (the switch, inventory and
tests reports all name the `resources-preview` chain; the duplicates and inventory reports both
name the single-document lane). These are planning estimates, not removal quotas; achieved
results are reported per increment in §4 in both count kinds.

Structural indicators: one hidden import cycle of 37 modules through function-level imports
(none on main); 41 private names used across modules at 64 sites (1 on main); 205 function-level
imports (4 on main); 38 environment names added, of which 10 temporary development and 4 obsolete.

*Superseded (M10):* these were the indicators at b78a2c8f8. At `fe364f92b` there is no runtime import cycle, and
23 of the 38 added environment names remain. §5 has the current figures.

## 3. Consolidation plan (increments; each tested, committed and measured separately)

- **C1 Dead and obsolete code (HIGH):** stage 2B–5A resource experiments and the
  `resources-preview` chain with its hard-coded branch-name guard (would fail after integration),
  test-only symbols, symbols the branch left dead, unused declarations from the style step,
  obsolete switches `BF_STAGE7_SECTION_DIRTY`, `BF_LIVEHTML_ENVIRONMENT_GIT_COMPACT`, the
  `BF_SHARED_STAGE5D/6` aliases. ≈1,450 lines.
- **C2 Shared infrastructure, one owner each:** durable atomic writes and JSON in
  `common.durability` (crash-injection patches moved in the same commit); one file-version stamp;
  one canonical JSON encoder; one managed-root lock (fixes two sites that follow symbolic links);
  `git_commands` folded into `private_git`; remaining PO reads through `common.po_catalog`;
  receipt field names in `compiler_keys`; de facto public APIs made public; duplicated constants.
- **C3 One rendering mechanism (owner 06:02: approved, after qualification):** the multi-document lane is the live selector (authoritative Git
  and synchronized Find require it). Remove the single-document lane (`FragmentRender`,
  single-proof `ReconciliationProof` format, `reconcile_fragment` and its index copy) and fold the
  MIHR mode flags into `BF_LIVEHTML_MIHR`, porting (not deleting) its ≈1,450 test lines. Then
  decide markers versus paragraph table (two implementations of one operation). **Decided in
  C3f (owner 01:23):** the paragraph table and `BF_LIVEHTML_MIHR_MARKERS` are retired; markers are
  the only locator and native Sphinx the only fallback.
- **C4 One English source capture (§M, §N):** keep the watcher's single read; renderers take
  the previous version from the shared capture and MIHR Git, independent of their lifetime;
  `read_stable` and per-renderer captures removed; edit-pin logic and environment-Git upkeep moved
  to `environment_authority`.
- **C5 Oversized modules and switches:** split `run_live` (342 lines), `Coordinator.process`
  (270) and `LanguageRenders.build` (226) into methods; move image geometry and `lock`/`session`
  out of `watcher.py` (breaks the upward imports); merge the duplicated warm start in
  `prewarmed_sphinx`; one tier-4 commit sequence in `smart_mo_compile`; LiveHTML switches resolved
  once in the build configuration.
  *Status (M10):* C5a, C5b, C5d, C5e, C5h, C5k and C5c+C5g2 are done (LEDGER P127–P173). C5f, C5g, C5i and
  C5j are deferred (`DEFERRED-MAINTENANCE.md`). The LiveHTML mode is resolved once, in `ManagedBuildOptions`.
- **C6 Tests and diagnostics:** one `nearest_rank`; path setup only in `tests/conftest.py`;
  metrics split between the pytest suite and measurement scripts; evidence untouched.
  *Status (M10):* C6-a, C6-c and C6-g were done in the parallel lane (P164). The rest of C6 is deferred.

Kept as they are: native Sphinx fallback, unmanaged builds (`shared_assets.py`), Git-disabled
operation, recovery paths, opt-in Git persistence, standard `fsync` default, `sha1_to_rev.py`,
`tests/po_db` and `tests/po_copies` (find-replace data), all historical evidence.

Open points: the unresolved-reference record is written but never read by recovery
(`compiler_receipt.load_unresolved`, investigate); main independently split the incremental
compiler into `tools/incremental/*` (integration-time issue, not CP8).

*Superseded in part (M10):* "markers and parallel languages become the MIHR default" in the next paragraph went
differently. C3f retired the paragraph table and its switch, so markers are not a default but the only locator.
Parallel languages are still opt-in (`BF_LIVEHTML_PARALLEL_LANGUAGES`, `report-switches.md` §5.2).

Owner decisions 06:02 (programme §Q): markers and parallel languages become the MIHR default in a
separate commit after combined qualification; environment-Git migration code retired only if old
private repositories, pins and history are preserved and a rebuilt baseline is verified (cloned
Reduced Manual repositories); all hard-coded branch-name guards removed in C1; no deletion of
private Git history, no Git persistence by default, no merge into main.

## 4. Increments

| Increment | Commit | Lines | Functions / classes | Imports | Env names | Removed | Tests |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Step 1 style | b78a2c8f | 28,357 → 31,602 | 1,591/129 → 1,760/257 | 351 → 445 | 61 → 61 | none (style only) | 954 passed, 2 skipped (clean worktree) |
| C1 dead experiments and obsolete switches | 87d80f89 | 31,602 → 30,257 (−1,345 code; physical +116/−1,673); files 137 → 129 | 1,760/257 → 1,675/249 | 445 → 392 | 61 → 59 | 8 modules (stage 2B–5A experiments, `resources-preview` chain), all branch-name guards, 2 never-set switches, test-only bindings, 4 dead symbols, unused declarations, 2 duplicate tag/switch definitions | 915 passed, 2 skipped (clean worktree; 39 tests of removed code removed with it, none of kept code changed); test code 22,594 → 22,081 |
| C2 shared infrastructure | ab537aa5 | 30,257 → 30,223 (−34 code; physical +496/−535); files 129 → 129 | 1,675/249 → 1,669/249 | 392 → 412 (new edges all point at the leaf owners `constants` and `durability`) | 59 → 59 | 11 durable-write copies, 3 JSON encoders/separator copies (8), 9 file-stamp copies, the watcher's lock/session, ~10 duplicated constants; no new module | 933 passed, 2 skipped (clean worktree, twice); +18 tests |
| C2b–C2d enums, review follow-ups, architecture checks, intermittent fixes | dd4185bf, 810c897f | 30,223 → 30,486 (+263 code: docstrings count as code lines, plus replace_file's options); files 129 → 129 | 1,669/249 → 1,670/244 | 412 → 415 | 59 → 59 | 5 duplicate enums, 2 own durable writers, FileVersion copy; two intermittent defects fixed | dd4185bf 933 passed; 810c897f 966 passed, 2 skipped (exact commit), serial order that used to fail every time now passes; +33 tests incl. tests/architecture |

### C1 notes

- Kept against the analysis: `BF_SHARED_STAGE5D`/`BF_SHARED_STAGE6` (set by `tests/manual_shared_acceptance.py`, documented in `INCREMENTAL_MANUAL.md`; folded into C5 switch work); *(superseded: both retired in M4-a `ef521cb22`, P169)* `mihr_markers.splice` (used by `tests/conductor/marker_probe.py`); `catalogue_capture.IdentityField.DEVICE/INODE` (the 5-field layout is checked by `incremental_compiler`); `compiler_receipt.UnresolvedIo` (used; the writer now uses its keys); `prepared_tree.main()` (documented standalone CLI); `generated_assets.language_codes` (used by `tests/manual_warm_benchmark.py` in a subprocess).
- Four manifest helpers moved unchanged (same AST) from `legacy_preparation` into `prepared_tree`; seven importers updated.
- One-time effect: `sphinx_static_assets` hashes its own source and `sphinx_ui.py`, so existing managed roots regenerate their generated static assets once (cache rebuild, no behaviour change). Old preview roots built with `-t shared_stage5` cannot be re-verified (disposable).
- Removed files are kept outside the repository for the conductor's review; Git history holds them.

### C1 removed tests (owner 06:24: record kept)

39 tests were removed in 87d80f89. Each row gives the retired implementation the test exercised,
and whether any surviving behaviour lost coverage (independent review
`audits/review-cp8-style-and-c1-b78a2c8f-87d80f89.md` §2, confirmed by search).

| Removed test(s) | Retired implementation | Surviving behaviour that lost coverage |
| --- | --- | --- |
| `test_direct_urls.py`: root_and_nested, local_and_external_unchanged, query_fragment_and_encoding, unmarked_rejected, static_helpers_close_over_original_pathto | `resources/direct_urls.py` | none (`page_context` lives in `resources.urls`, still tested by `test_prepared_tree`) |
| `test_generated_assets.py`: english_first_and_separate_files, reject_wrong_language_and_preserve_previous, guard_and_english_failure | preview `generated_assets.prepare`/`guard` | none (`REQUIRED` tested in `test_sphinx_static_assets`) |
| `test_images.py`: cold_warm_override_and_removal, unmarked_directory_guard | preview `images.prepare` | none |
| `test_images.py`: collision_and_production_guard | preview `images.prepare` | **yes**: `images.inventory` refusal of case-folded name collisions and source symlinks |
| `test_images.py`: aliased_repository_path | preview `images.prepare` | **yes**: preparation through a symlinked repository path, override, removal back to a link |
| `test_static_assets.py`: cold_warm_override_removal | preview `static_assets.prepare` | **yes**: `static_assets.collect` excluding `translations.js` and templates, and its case-collision refusal |
| `test_static_assets.py`: guard | preview `static_assets.prepare` guard | none |
| `test_legacy_acceptance.py`: order_and_failure, root_guard, native_assets_and_direct_urls, override_refused, guard_scope, receipt_requires_both_guards | `resources/legacy_acceptance.py` | none |
| `test_legacy_command.py`: adapter_only_uses_preview_root, wrong_branch_never_prepares, failure_propagates | `resources/legacy_command.py` | none |
| `test_legacy_preparation.py`: english_first_cold_warm, overrides_and_changes_without_fixture, english_failure_and_cleanup, generated_repair_and_guard | `resources/legacy_preparation.py` preview flow | none (the four moved helpers run under `prepared_tree.prepare`, tested in `test_prepared_tree`) |
| `test_sphinx_guard.py`: prepared_image_no_write, missing_and_escape, static_link_refused, unmarked_refused | `resources/sphinx_guard.py` | none |
| `test_sphinx_static_guard.py`: english_producer_and_foreign_consumer, missing_and_generated_link_refused, unmarked_refused, different_common_file_stays_local | `resources/sphinx_static_guard.py` | none |
| `test_mihr_markers.py`: binding_replaces_exactly_the_identified_elements, stale_generation_or_page_is_rejected, unknown_or_leaking_replacement_is_rejected, restart_reloads_the_binding_and_recovery_rebinds_after_a_mismatch | `mihr_markers.Binding`/`StaleBinding` (test-only) | none (production splice is `mihr_multi_occurrences`, tested there) |

Three surviving behaviours lost their only tests. No recovery guarantee was among them.
Replacement unit tests on the surviving functions, with negative controls, are part of C2.

### C2 notes (details and every disabling edit: `cp8-analysis/c2-notes.md`)

Owners after C2:

| Responsibility | Owner | Copies removed |
| --- | --- | --- |
| Atomic replacement, durable bytes and JSON | `common.durability.replace_file`, `durable_json` | `compiler_receipt.durable_json/_durable_bytes/fsync_directory`, `smart_mo_compile._atomic_write_bytes`, inline bodies in `images.atomic_json`, `heading_cache`, `build_config.to_json`, `repeatable_builder._write_text_atomic`, `sphinx_ui`, `environment_git.write_native_environment` |
| Canonical JSON | `common.utils.canonical_json`; `COMPACT_JSON_SEPARATORS` in `common.constants` | `private_git.canonical_json`, `compiler_receipt._compact_json`, 7 separator copies. Three encoders with different persisted options are kept apart deliberately (format preservation) |
| File version stamp | `common.durability.file_stamp`, `file_version`, `previous_version`, `durable_version` | `compiler_receipt._file_signature`, `catalogue_capture._identity`, `source_inventory._version`, `managed_sphinx_hook._stat_signature`, four `mihr_reconciliation` helpers (private, used by 9 modules) |
| Managed-root lock and session | `resources.prepared_tree` (O_NOFOLLOW) | watcher `lock`, `marked_root`, `session`, `_locked_session`, `RENDER_LOCK` |
| Duplicated constants | `common.constants` (plain constants) | `MS_PER_SECOND` ×8, lock mode and suffix, doctree/MO/HTML/JSON suffixes, buildinfo and pickle names |
| PO reads | `common.po_catalog` | direct `sphinx_intl` imports in `po_parser`, `sphinx_ui`, `smart_mo_compile` |

Kept separate on purpose: `private_git.file_identity` (folder identity, other purpose); the
render lock and the language lock (merging would change the soak lock-wait metric); the heading
cache lock (search would otherwise import resources); `git_commands` and `private_git` (merging
saves only a header). Merging the English and multi-render publish paths (D2) moves to C4, since it
would change exception types.

Correctness fixes: the `smart_mo_compile` language lock opened its file with `open(..., "w")`,
which followed a symbolic link and truncated the link's target; it and `render_lock` now use
O_NOFOLLOW (tests fail without it). Two fixed-name temporary files are now unique.

Durability and recovery evidence: crash-injection tests and both diagnostic probes patch the new
owner. Negative controls fail as expected (directory sync disabled; import-time bindings in
`smart_mo_compile`, `compiler_receipt` and `pending_invalidations`). Shared resource copies need no
directory sync: every reuse re-verifies the copy's own signature, and `SharedCopyRecoveryTests`
shows a lost rename and a lost first entry are copied again with correct bytes (fails when reuse
trusts the source signature only). Not physical power-loss proof.

C1 review follow-ups: replacement tests for `images.inventory` (case-folded duplicate, symlinked
source), `static_assets.collect` (excluded `translations.js` and templates, `a.js` versus `A.js` in
different roots) and preparation through a symlinked repository path, each failing with its
protection disabled (the alias protection is two `resolve()` calls; disabling one alone still
passes, noted). `ReceiptField.MO_SHARDS` and `LifecycleAppAttr.OWNERS` restored (stored JSON and
attribute names unchanged). Actual-static guard order restored (test). Pickles: a recursive
`type(key) is str` check over the tier cache, deferred projection and recovery baseline; two
layers protect it, and disabling both fails. Pickles written by the previous code (94efaefa) contain
no non-plain values and are read by the current reader.

Dependency graph (same resolver as `report-dependencies.md`):

| Measure | Before C2 | After C2 |
| --- | --- | --- |
| Top-level import cycles | 0 | 0 |
| Function-level cycle groups | one of 37 modules | 21 and 4 modules |
| Two-module cycles | 10 | 6 |
| Private cross-module name uses | 63 | 42 (15 are `incremental_compiler` → `smart_mo_compile`, C3/C4) |

Intermittent failures (owner 06:33: not dismissed): one in step 1 (not identified) and one in C2's
first working-tree run, `test_repeatable_generated_titles::test_a_todo_title_is_the_same_english_occurrence_in_every_language`
(no detail captured; passed in all later runs, including two clean-worktree suites). Under
investigation in C6 with failure capture.

### C2b–C2d notes

- Permanent architecture regression checks: `tests/architecture/test_architecture.py` (guidelines §17).
  Baselines at 810c897f: 2 cycle groups (21 and 4 modules) with 70 internal edges frozen, 12 feedback
  edges assigned to C3 and C5, 5 layering exceptions, 37 private cross-module names, each an entry with
  owner, retirement and reason; none may grow. Independent reviewers planted violations twice; all are
  caught (the first review found two gaps, both closed).
  *Superseded (M10):* at `fe364f92b`, `CYCLE_EDGES`, `ALLOWED_FEEDBACK_EDGES` and `LAYER_BASELINE` are all
  empty (C5d P165, C5e-2 P160). The private names are the accepted exceptions in `PRIVATE_BASELINE`, which are listed
  once in `cp8-closure/C5J-PRIVATE-API-EXCEPTIONS.md`. See §5.
- Intermittent failures: (1) Sphinx's process-wide translators let an earlier in-process French build
  change a later Vietnamese label; fixed in the test build helper and by an autouse reset; (2) the REPEAT
  catalogue's `POT-Creation-Date` was the minute of writing; it is now the REPEAT revision time, so a
  regenerated catalogue is byte-identical. The step 1 failure was never captured; (1) is its likely cause.
- dd4185bf was published early by the owner's CLAUDE.md push; its exact-commit qualification passed (P114).

## 5. State after C5 and M4 (code `fe364f92b`; CP8 M10, 2026-12-20)

Added by the M10 docs reconciliation. The sections above stay as they were written. Where one of them states
something now outdated, it carries a short *Superseded (M10)* note pointing here.

Method as in §1 (`reviewer-pack/scripts/code-metrics.py`, raw `cp8-analysis/fe364f92b.json`). Handwritten
production excludes `tools/git/sha1_to_rev.py` (9,286 code lines).

| Point | Handwritten files | Code lines | Functions / classes | Internal imports | Env names | Tests (exact-commit suite) |
| --- | --- | --- | --- | --- | --- | --- |
| b78a2c8f8 (step 1) | 137 | 31,602 | 1,760 / 257 | 445 | 61 | 954 passed, 2 skipped |
| 810c897f (C2d, last row of §4) | 129 | 30,486 | 1,670 / 244 | 415 | 59 | 966 passed, 2 skipped |
| **fe364f92b (M4 done)** | **130** | **32,569** | **1,645 / 237** | **425** | **46** | **1,794 passed, 2 skipped (P173)** |

Code lines grew by 2,083 between 810c897f and fe364f92b. C3 to M4 removed whole mechanisms: the single-document
lane, the paragraph table, the warm-native writer and background Find (M4-b alone: tools +89/−880), and pin
deletion. The work also added required functionality and its owners: per-document fallback recovery, the C4 shared
English capture and the C4p browser configuration, F1 shutdown, `common.scratch`, `common.process_logging` and
`common.serving_control`, and the D-2 Find deadline. The increments are recorded one by one in the LEDGER
(P116–P173), each with its own retirement assessment. Functions, classes and environment names went down. The test
suite grew from 966 to 1,796 collected tests.

**Structure** (current graph: `cp8-analysis/report-cycles-fe364f92b.md`):

| Measure | b78a2c8f8 (§2) | 810c897f (§C2b–C2d) | fe364f92b |
| --- | --- | --- | --- |
| Runtime import cycle groups | one of 37 modules | 21 and 4 modules | **none** |
| Feedback edges / edges frozen in cycles | — | 12 / 70 | **0 / 0** |
| Layering exceptions | — | 5 | **0** |
| Private cross-module names | 41 names at 64 sites | 37 | 21 names at 25 sites (see below) |
| Function-level imports | 205 (§2 count) | 258 records at ab537aa5 (graph walker) | 192 records (graph walker); none holds a cycle |

**Private API exceptions.** The 15 C5j entries (`incremental_compiler` → `smart_mo_compile` and the search reader of
the tier cache) are listed once, in `cp8-closure/C5J-PRIVATE-API-EXCEPTIONS.md`. The other 6 are entries of
`PRIVATE_BASELINE` in `tests/architecture/test_architecture.py`, each with owner and reason.

**Modes and switches.** Three modes are supported: static/offline, LiveHTML without MIHR, and LiveHTML with MIHR,
which is opt-in through `BF_LIVEHTML_MIHR=1`. `ManagedBuildOptions` resolves the mode once. The per-document
fallback is always on wherever a serving endpoint exists, and only the MIHR lane opens one. Native
`run_parallel_search` serves Find in static, unmanaged and non-MIHR LiveHTML. Retired switches: STAGE7_SECTION_DIRTY,
ENVIRONMENT_GIT_COMPACT (C1); the four MIHR lane switches (C3e); MARKERS (C3f); SHARED_STAGE5D/6 and PARTITION
(M4-a); SYNC_FIND, DOM, INCREMENTAL_RECOVERY, FAST and BACKGROUND_SEARCH (M4-b). Current inventory:
`cp8-analysis/report-switches.md` §5. User-visible branch switches went from 26 to 12.

**Plan status.** C1, C2, C3 (including C3f) and C4 (including C4p) are done. Of C5: C5a, C5b, C5d, C5e, C5h,
C5k, C5c and C5g2, plus the L1–L5, logging and lifecycle lanes, are done. C5f, C5g, C5i (C5i-d and C5i-h were done in the
parallel lane, P164 and P171) and C5j (API tidying; C5j-b recorded the exceptions, P172) are deferred under the owner's 13:07 scope freeze, together with the rest of C6 (`DEFERRED-MAINTENANCE.md`). The
open point on `compiler_receipt.load_unresolved` in §3 is not reassessed here.
