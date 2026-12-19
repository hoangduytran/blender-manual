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

## 2. Where the added lines are (step-2 analysis, estimates ±30% per module)

Six read-only specialist analyses at b78a2c8f8 (`cp8-analysis/report-*.md`). Against the merge
base the branch adds about 24,100 physical handwritten lines and removes about 1,900:

| Share | Lines | Notes |
| --- | --- | --- |
| Necessary new functionality | ≈61% (≈14,700) | |
| Duplication | ≈3% (≈800) | durable writes ×11, file stamps ×14, locks ×7, JSON encoders, ~25 constants |
| Experimental, superseded or unreachable | ≈17% (≈4,000) | stage 2B–5A resource experiments, single-document MIHR lane, switch-gated variants; includes the English adapter (wanted, off by default, ≈1,000) |
| Overhead | ≈15% (≈3,700) | declaration blocks and key modules (the style step alone added ≈4,300 net lines), layering |
| Diagnostics, fixtures and shims counted as production | ≈4% (≈900) | `reduced_manual/fixture.py`, profiling and trace |

Structural indicators: one hidden import cycle of 37 modules through function-level imports
(none on main); 41 private names used across modules at 64 sites (1 on main); 205 function-level
imports (4 on main); 38 environment names added, of which 10 temporary development and 4 obsolete.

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
- **C3 One rendering selector:** the multi-document lane is the live selector (authoritative Git
  and synchronized Find require it). Remove the single-document lane (`FragmentRender`,
  single-proof `ReconciliationProof` format, `reconcile_fragment` and its index copy) and fold the
  MIHR mode flags into `BF_LIVEHTML_MIHR`, porting (not deleting) its ≈1,450 test lines. Then
  decide markers versus paragraph table (two implementations of one operation).
- **C4 One English source capture (§M, §N):** keep the watcher's single read; renderers take
  the previous version from the shared capture and MIHR Git, independent of their lifetime;
  `read_stable` and per-renderer captures removed; edit-pin logic and environment-Git upkeep moved
  to `environment_authority`.
- **C5 Oversized modules and switches:** split `run_live` (342 lines), `Coordinator.process`
  (270) and `LanguageRenders.build` (226) into methods; move image geometry and `lock`/`session`
  out of `watcher.py` (breaks the upward imports); merge the duplicated warm start in
  `prewarmed_sphinx`; one tier-4 commit sequence in `smart_mo_compile`; LiveHTML switches resolved
  once in the build configuration.
- **C6 Tests and diagnostics:** one `nearest_rank`; path setup only in `tests/conftest.py`;
  metrics split between the pytest suite and measurement scripts; evidence untouched.

Kept as they are: native Sphinx fallback, unmanaged builds (`shared_assets.py`), Git-disabled
operation, recovery paths, opt-in Git persistence, standard `fsync` default, `sha1_to_rev.py`,
`tests/po_db` and `tests/po_copies` (find-replace data), all historical evidence.

Open points: the unresolved-reference record is written but never read by recovery
(`compiler_receipt.load_unresolved`, investigate); main independently split the incremental
compiler into `tools/incremental/*` (integration-time issue, not CP8).

## 4. Increments

| Increment | Commit | Lines | Functions / classes | Imports | Env names | Removed | Tests |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Step 1 style | b78a2c8f | 28,357 → 31,602 | 1,591/129 → 1,760/257 | 351 → 445 | 61 → 61 | none (style only) | 954 passed, 2 skipped (clean worktree) |
