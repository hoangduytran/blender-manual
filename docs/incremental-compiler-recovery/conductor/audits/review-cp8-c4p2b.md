# Independent review: CP8 C4p-2b (cee5462b0 on dc62b87d9)

Reviewer lane: independent-review (persistence, concurrency, recovery), with auditor R19-1 added by the coordinator.
Date: 2026-12-19. Nothing was committed. The main checkout was not modified. No production cache was touched.

## Scope

- Commit cee5462b0 "CP8 C4p-2b", 11 files:
  - repeatable_builder.py
  - conf.py
  - build_config.py
  - constants.py
  - durability.py
  - reload_response.py
  - serving.py
  - serve_docs.py
  - three test files
- Requirements read:
  - CONDUCTOR-RESUME-PROGRAM.md §Q, owner addenda 14:52, 14:59/15:00, 15:52, 16:19 and 18:04.
  - review-cp8-c4p1 S1 and S4.
  - The implementer's design.md and STATUS.md. These were read as claims, not as evidence.

## Method

All of this work was done in detached worktrees and copies under `/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p2b-review/`. The worktrees were removed afterwards with `git worktree remove`.

- **Code read.**
  - The diff.
  - In repeatable_builder: `on_env_updated`, `on_build_finished` and `_export_reading_hints`.
  - In serving.py: `native_begin`, `native_commit`, `_page`, `generation_resource` and `_snapshot_resource`.
  - In serve_docs: `_url_to_fs` and `_serve_generation_resource`.
  - In environment_git: `recover` and `materialize`.
  - The `incremental_build.warm_start` functions `inputs`, `outputs`, `matches` and `store`.
  - `resources.managed_command.run_managed`.
  - `livehtml.watcher.run_live`, around the startup receipt at lines 1490-1535.
  - `launcher.main` and `launcher.announce`.
  - The prepared_tree and sphinx_static_assets removal paths.
- **Full suite on cee5462b0** (`pytest -n auto tests`): 1478 passed, 2 skipped, 0 failed (`full_new.txt`). That run also collected my two probe tests, below.
- **Regression tests against dc62b87d9.** I copied the three new test files into a dc62b87d9 worktree: 24 failed, 65 passed (`base_regressions.txt`). I then classified each failure by its cause:
  - **Behavioural failures** (the defect itself):
    - `unchanged_build…does_not_derive_again[fix]`, at :500: `['vi'] == []`.
    - `valid_file_of_other_records…[fix]`, at :523.
    - `native_publication_switches…[fix]`, at :836: the new hints are served with the old HTML.
    - `hints_absent…`, at :863.
    - `hints_removed…`, at :874.
    - The two S1 `catalogue-kept` variants, at :410: on base the catalogue was the gate.
    - The client-config ownership test, at :172.
    - `publishing…[html]`.
  - **Failures caused only by new internal names** (AttributeError or ImportError): the negative-control variants, the schema test and `test_a_linked_or_changing_resource…`.
  - **Tests that pass on base, as they should:** the S1 `fix` variants (the C4p-1c fix is in base) and `rolled_back…[fix]` (base re-derived on every QA-off build).
- **My own probes**, in `test_review_probe_c4p2b.py`:
  - A stop before the hints write, with a new digest pickled and no rollback: the next unchanged build corrects the file. PASS.
  - An encoder change without a schema bump: the old file is kept. Prints `KEPT_OLD`. See F3.
- **My own mutations** (`tools/mutate.py`; results in `mutations.txt`): 15 mutations, 13 killed and 2 survived (R8 and S5, both notes).
- **Real managed builds (R19-1)** on a disposable copy of the Reduced Manual (`rm/`):
  - The copy has sources only, with no build tree. It has tools/, build_files/ and conf.py from cee5462b0.
  - Every build used `BF_MANAGED_BUILD=1 launcher.py build --langs "en vi" --local`.
  - Logs are in `m1.log`–`m6.log`, and the watcher probe is in `probe_watcher.py`.

## Findings

### B1 · blocking · managed_command.run_managed / launcher.main: a managed one-shot build skips manual_config.json after a setting change (S4 not resolved)

- **Problem.**
  - In `run_managed`, when `warm.matches(...)` is true the function prints "Managed build verified; build stages skipped" and returns 0. It returns before `launcher.announce(...)`, so `write_snapshots` and `write_client_document` never run.
  - The warm-start inputs do not cover the client projection. R18-1 reverted that change on purpose.
  - The result: a pilling toggle with otherwise unchanged inputs leaves the managed output's `manual_config.json` stale indefinitely.
  - Managed `snapshot` writes nothing either: `announce(write=command != SNAPSHOT)`.
- **The commit's claim is false for these paths.** The commit and the `write_snapshots` docstring say "every launcher invocation calls it … managed or not".
- **Evidence (real managed build):**
  - m1: a cold build with `IS_PILLING_REPEATABLE=1` writes `build/tests/{en,vi}/manual_config.json` with `pilling_repeatable:true`. The file is present and current after the build.
  - m2 (pills=1) and m3 (pills=0) both print "Managed build verified; build stages skipped". After m3 the files still say `pilling_repeatable:true`, with the same inode and mtime as after m1.
  - m4: managed `snapshot` with pills=0 prints the diff `pilling_repeatable: True -> False`, yet the file still says `true`.
- **Requirement.** Owner 15:52 for C4p-2b: managed static output must carry the client document. Owner 14:52: "configuration change without a rebuild".

### B2 · blocking · build_config.write_snapshots × warm_start.outputs × watcher.run_live: a setting toggle causes a full Sphinx run at the next managed start or build

- **Problem.**
  - `warm_start.outputs` fingerprints every file under each language's `output_dir` (`_tree`). `write_snapshots` now writes into that tree.
  - `run_live` computes `verified` first (watcher.py ~1503) and calls `launcher.announce(config, write=True)` after it.
  - In the verified branch the receipt is not stored again (`warm.store` is called only in the non-verified branch, :1533).
  - So the first live start after a toggle rewrites `manual_config.json` and invalidates the receipt. The next managed start or build is not verified and runs `sphinx-build`, MO compilation and the search index for every language.
- **Requirement.** Owner 14:52: "A presentation-setting change triggers no Sphinx rendering, MO compilation…".
- **Evidence.**
  - `probe_watcher.py` runs the same calls as run_live, in the same order, on the managed copy and prints:
    - pills=1 matches: True
    - pills=0: inputs equal True, matches before announce True
    - after announce: matches False
  - The next real managed build (m5, pills=0) is not verified and runs `sphinx-build` for en and vi plus the search index (m5.log:75, :83, :88-89). Only the build after it (m6) is verified again.
- **Fix direction (for the implementer; not prescriptive).**
  - Treat `manual_config.json` as the configuration owner's file: leave it out of the `warm_start.outputs` fingerprint.
  - Publish it on every managed path, the verified early return and `snapshot` included, without adding the client projection to the warm-start inputs. That is the R18-1 alternative, and it would itself cause renders.
  - Add an end-to-end test through `run_managed` and run_live's startup, not only through `write_snapshots()`.

### R19-1 answers

- **Can a later managed publication drop, replace or stale the file?**
  - **Drop:** no.
    - `prepared_tree.sync_shared`, `image_links` and `sphinx_static_assets` remove files only under the shared `_static`/`_images` trees and their manifests.
    - MIHR (`mihr_multi_render` :247) and native renders replace pages only.
    - No managed path swaps the language directory or removes unknown files at the language root.
    - An output clean (removing the build root) is repaired by the next non-verified run, because `announce` runs before the build stages there.
  - **Go stale:** yes. See B1: the verified early return and managed `snapshot`.
  - **Interfere:** yes. See B2: the file invalidates the managed warm-start receipt.
- **Output guard and single-publication owner.**
  - The conf.py guard (`setup`, MARKER check) applies to Sphinx only. `write_snapshots` writes into the managed root outside `prepared_tree.lock(root/LOCK_FILENAME)` and outside the managed publication.
  - The write itself is atomic: `durable_json` → `replace_if_changed` → `replace_file`, a temporary file plus `os.replace`.
  - It does not fit the owner model, though. The managed tree's other files are published by the managed build (resources by prepared_tree, pages by Sphinx/MIHR) and fingerprinted by warm_start, while this file has a side channel that warm_start does not know about. B2 is the concrete consequence.
  - Two launcher processes on one root with different settings race, and the last writer wins. That is note-level, but it adds to the same point.
- **Existing test coverage.** None covers "manual_config.json present and current after a managed build or a managed toggle".
  - `test_publishing_the_configuration_writes_manual_config_json_without_sphinx` calls `config.write_snapshots()` directly, so it cannot see B1 or B2.
  - A test through `run_managed` (verified and non-verified) and through run_live's startup is **missing**.

### F3 · should-fix · repeatable_builder._export_reading_hints: an encoder or classifier change without a schema bump keeps the old file; the docstring claims otherwise

- **Problem.**
  - The docstring says that after an encoder change without a `READING_HINTS_SCHEMA_VERSION` bump, "the file then still receives the correct bytes … It never trusts a wrong file". That is false when the file still holds the old encoder's output, which is the normal case: its digest equals the recorded digest, so the file is trusted until the records change.
  - Python owns hint classification (owner 15:42/15:51), so a classifier or offset fix that does not bump the schema leaves every unchanged environment serving old ranges.
  - On dc62b87d9, QA-off builds re-derived on every build and self-healed. This is a regression in that mode.
- **Evidence.** The probe `test_probe_encoder_change_without_schema_bump` patches the encoder output, rebuilds with no record change and prints `KEPT_OLD`.
- **Suggested fix.**
  - Correct the docstring.
  - Add a golden-bytes test of `encode_reading_hints` for a fixed record set, tied to `READING_HINTS_SCHEMA_VERSION`, so that any byte change fails until the schema is bumped.
  - The alternative is to include an encoder identity in the recorded tuple, but that is a new mechanism; prefer the test.

### F4 · should-fix · repeatable_json.is_reading_hints_document: dead in production; retirement candidate confirmed

- Its only remaining callers are tests: test_reading_hints_export.py:95-103 tests the function itself, and :294 uses it as an assertion helper.
- Retire it under code-retirement: transfer the :294 check to a direct schema and language assertion, and remove :95-103 with the function.
- Recording it as debt does not make it pass (the independent-review rules).

### F5 · should-fix · test-claim accuracy

- **`test_a_recorded_digest_of_another_schema_is_derived_again`.** It only checks that `_recorded_hints_digest` returns None. It runs no build, so nothing shows that another schema leads to a derivation and a new record.
  - My mutation R7 (no schema check) was killed by another test, so the behaviour is covered, but the name overclaims.
  - Build and count derivations, or rename the test.
- **The STATUS/commit statement that the managed path writes `manual_config.json` "with no Sphinx run" on "every launcher invocation".** It is contradicted by B1 and B2 and must be corrected with the fix.
- **design.md §C** still describes the `ManagedRenderAttr` hook and the warm_start fingerprint that R18-1 reverted. Mark it superseded so the design record matches the code.

### N1 · note · persisted attribute `repeatable_reading_hints`: compatibility and env_version

Keeping env_version at 5 is correct. A bump would discard every cached environment, which is a full re-read, for a field that the code can derive.

- **Forward (old pickle → new code).** The attribute reads as absent and is recorded once. Then `[root_doc]` is returned so that Sphinx pickles the environment, and the revision is kept.
  - Verified by mutations R3 and R5 (killed) and `test_an_environment_without_the_recorded_digest_gets_it_once_and_keeps_it`.
- **Backward (new pickle → old code).** Old code ignores the attribute and keeps it in the pickle unchanged.
  - If old code then changes the records, the recorded digest names older records. Back on new code, the file does not match, so the correct bytes are derived on every build until the records change (performance only).
  - The one exception is a file that old code itself left trusted and stale (its known N6 limitation) and that happens to equal those older records' bytes. That is an edge case of switching code versions.
- **Pins and rollback.** `EnvironmentGit.recover` loads `baseline.pickle`, so the digest travels with the records it describes. MIHR commits cannot change REPEAT records, so a reused baseline cannot pair new records with an old digest.
  - Verified by `rolled_back…[fix]` and the S1 variants.

### N2 · note · crash windows

- **Window A: a kill after `on_env_updated` and before the pickle.** The old environment and old digest remain, and the file is unchanged, so the pair is consistent.
- **Window B: a kill after the pickle and before the build-finished write.** The digest is new and the file is old. The next build has no change and no derivation, sees `_file_digest != recorded` and derives from the stored records.
  - My probe `test_probe_kill_before_the_hints_write_no_rollback` passes.
- **Window C: a kill after the write.** Consistent.
- **A failed build** removes the hints, and the next build re-derives them.
- **Can the served file disagree with the stored digest forever?** Only through F3 (encoder drift), N1's code-switching edge, or a failed `replace_if_changed` that recurs on every build.
- **The C4p-1c fix still holds.** The catalogue is removed before the export: mutation R6 (removal moved after the export) is killed by the S1 `catalogue-kept`/`fix` assertions. The digest now carries the correctness, and the "catalogue-kept" variant proves it.
- **The S1 negative control is still meaningful.**
  - It used to disable catalogue removal. It now trusts any existing file (`_trust_the_file`), which disables the protection this commit introduces.
  - That is the right negative control for the new design.

### N3 · note · native snapshot and serving

What holds:
- **The generation switch is correct.** The copy is taken inside `native_begin` before `state.fallback` becomes visible. Readers select under `ServingState.lock` and open under the lock, so `native_commit`'s `cleanup()` cannot remove the copy between selection and read; an open descriptor survives the rmtree.
- **The ETag is stable.** The snapshot copy is served with the live file's pre-copy `file_stamp`, and `clonefile`/`copy2` do not change the source's ctime. An unchanged file therefore has the same tag before, during and after the window (`test_unchanged_hints_keep_their_etag…`).
- **Older/newer pairing.** An older generation is never served with newer hints within one serving process.
  - A second `native_begin` while a fallback exists returns early, keeping the original pair.
  - A failed render keeps the fallback until a later `native_commit`.
- **Restart** serves the disk files. Startup recovery re-renders before HTTP is bound (watcher comment ~1536), so a killed render's mixed state is repaired before it is served, as it is for HTML.

What survived my mutations:
- S5: the resources are snapshotted after the fallback becomes visible. This leaves a short window in which the resource answers 404, and no test can observe it single-threaded. The current order is right; consider a comment-backed assertion.
- R8: the digest of a missing file becomes `sha256(b"")`. This is equivalent unless the derived bytes are empty.

Minor points:
- A symlinked live `reading_hints.json` makes `native_begin` raise ValueError. Every native publication of that language then fails through `serving_call`. Meanwhile the steady-state `generation_resource` opens the live file without refusing the link. The two policies differ; align them (refuse in both, or serve 404).
- A non-normalised URL such as `/vi/x/../reading_hints.json` is not recognised as a generation resource and is served from disk. Browsers normalise dot segments, so this is negligible.
- Unmanaged LiveHTML without MIHR has no ServingState: the hints are served from disk and pages are rewritten progressively. This was declared out of scope. The browser's expected-text validation keeps a mismatched pair from pilling wrongly.

### N4 · note · one writer

- `write_snapshots` and conf.py's `_write_client_configuration` both call `MultiLanguageBuildConfig.write_client_document`. They are the same function with no divergence.
- The conf.py child resolves `_build_config` from the same snapshot (`BF_BUILD_CONFIG`).
- The AST ownership test plus its negative control pass, and mutations C1 and C2 are killed.
- Side effects:
  - Unmanaged `stop` and `snapshot` now rewrite `manual_config.json` for every configured language, creating output directories for languages that were never built. Example: the implementer's toggle run created `build/fr/` holding only this file. `_has_built_output` and serve_docs do not discover languages by directory, so nothing breaks.
  - `launcher stop` from a shell with different `IS_PILLING_REPEATABLE` publishes that value. This is arguably intended ("configuration change without a rebuild"), but it should be stated.
  - `sphinx_static_assets.run_native` also writes a client document into its scratch root (harmless).

### N5 · note · owner rules

- client_projection remains the single boundary.
- `reading_hints.json` carries no configuration: `test_a_pilling_setting_is_no_input_of_the_export` and `…_derivation` both pass.
- There is no new store or revision system: an environment attribute sits beside the existing REPEAT revision, and the existing NativeSnapshot, `replace_if_changed`, `durable_json` and `file_stamp` are reused.
- `send_revalidated` is an extraction, not a second ETag path.
- `FileStamp` is a type alias only.

### N6 · note · measurement

- The implementer measured the derivation at 26.2/22.5/25.0 ms before and 0.17–0.19 ms after (Reduced Manual, n=3).
- Warm wall times are unchanged within noise (5.87–5.99 s before, 5.98–6.15 s after).
- The "≈0.3 s on Full" saving is extrapolated, not measured, because Full runs need owner approval. Record it as an estimate.

## Earlier findings

- **review-cp8-c4p1 S1** (crash + rollback leaves stale hints): resolved in 055f5e8cb and still holds in cee5462b0, now through the digest (N2, R6 killed).
- **review-cp8-c4p1 S4** (manual_config.json for managed one-shot builds): **open**. It is resolved for the non-verified path only; see B1 and B2.
- **review-cp8-c4p1 N6** (a hand-edited valid file is not detected): resolved by `valid_file_of_other_records…`, which fails on base behaviourally.
- **review-cp8-c4p1 N10** (QA-off derivation on every build): resolved by `unchanged_build…[fix]`, which fails on base behaviourally.

## Verdict

**Accept after fixes.**

- **B1 and B2 block.** Fix the managed `manual_config.json` publication so that:
  - it is written on the verified, snapshot and live paths;
  - it does not invalidate the warm-start receipt;
  - the fix is proved by an end-to-end managed test with a negative control.
- **F3–F5 should be fixed** in the same round.
- The persistence (reading-hint digest) and native-snapshot parts are sound as implemented.

## Artefacts

All files are in `/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p2b-review/`:

- `full_new.txt`
- `base_regressions.txt`
- `base_reasons.txt`
- `mutations.txt`
- `tools/mutate.py`
- `test_review_probe_c4p2b.py`
- `probe_watcher.py`
- `m1.log`–`m6.log`
- `rm/`, the disposable copy of the Reduced Manual, still holding its `build/tests`

---

# Fix verification: 580345c7f (C4p-2b-2) on cee5462b0

## Method

All work was done in detached worktrees `fix`, `mut2` and `prev` (cee5462b0), which have since been removed with `git worktree remove`, and in two disposable Reduced Manual copies:

- **`rm2`:** sources plus the 580345c7f tools/, build_files/ and conf.py.
- **`rm3`:** the same sources plus the cee5462b0 tools/, build_files/ and conf.py, used for comparison.

Each managed run was `BF_MANAGED_BUILD=1 launcher.py <cmd> --langs "en vi" --local`. All artefacts are under `/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p2b-review/`.

## Results

| Item | Status | Evidence |
|---|---|---|
| Full suite on 580345c7f | 1485 passed, 2 skipped, 0 failed | `full_fix.txt` |
| New tests on cee5462b0 | 5 failed, 106 passed, all on behaviour | `prev_regressions.txt`. Verified-build toggle: :124. Managed snapshot: :137. Live startup ("start 1 would render"): :162. Linked resource 200 vs 404: :935 |
| **B1** (verified build and managed snapshot publish) | **Resolved** | f2–f6: the pills setting went 1→0 under "Managed build verified" with 0 sphinx-build lines; the files say `false`, with a new inode. Unchanged settings keep the inode. A managed `snapshot` with pills=1 publishes `true`, and the next build still verifies |
| **B2** (receipt invalidated by publication) | **Resolved** | `probe_watcher.py` with the run_live order: `matches after announce: True`. The next real build (f7) verifies with 0 sphinx-build lines (it rendered in m5 before the fix) |
| Exclusion scope | Safe as written | `probe_scope.py`. Rewriting the top-level `vi/manual_config.json` leaves the fingerprint unchanged. These changes all alter it: a nested `vi/_static/manual_config.json`, `manual_config.json.bak`, and a touched `index.html` |
| F3 | Resolved | Docstring corrected. `test_the_encoding_of_this_schema_is_frozen` holds golden bytes per schema, and the implementer's M16 kills a byte change |
| F4 | Resolved; retirement complete | No reference to `is_reading_hints_document` remains in tools/, build_files/, tests/ or docs. The `:294` check became an exact-bytes assertion, and the function's own test went with it. The unused `os` and `Path` imports were removed |
| F5 | Resolved | The other-schema test now pickles, rebuilds, counts one derivation, checks that the digest is re-recorded and the file replaced, and then counts zero. Docstrings and commit wording corrected |
| N3 | Resolved | One policy: a linked file is absent (404) in steady state and in the snapshot, and no longer blocks `native_begin`/`native_commit` (`test_a_linked_resource_is_absent_inside_and_outside_the_native_window`) |

## My mutations on 580345c7f

The script is `tools/mutate2.py`; results are in `mutations2.txt`.

- **Killed (19):**
  - R1–R7, S2–S4, C2.
  - C1, rerun by hand on the moved loop: 1 failed.
  - X1: `run_managed` does not publish.
  - X2: the exclusion removed.
  - X4: the exclusion widened to the whole output directory.
  - X5: the steady state serves a link.
  - X6: every builder publishes.
- **Survived (3):**
  - R8 and S5: unchanged notes from the first review.
  - **X3:** the exclusion widened to any file named `manual_config.json` at any depth. See V2.
- **Skipped:** S1. Its target code was removed by the N3 policy change, and X5 covers the new policy.

## New findings

### V1 · blocking · managed_command.run_managed: a managed one-shot command on a fresh root now leaves an unmarked root that blocks every later managed build

- **Problem.**
  - `config.publish_client_documents()` now runs at the start of `run_managed` for every command, before any `marked_root`/`session`.
  - Only the preparing commands enter `session()`, which creates the root and its MARKER (`launcher.main`).
  - On a root that does not exist yet, a managed `snapshot` therefore creates `build/tests/{en,vi}/manual_config.json` with no `.resource-only-v1` marker.
  - Every later managed `build`, `html`, `ensure`, `serve` or `resources` run then fails `prepared_tree.managed_root`: "Refusing unmarked managed build root". The user has to delete the directory by hand.
- **Evidence.**
  - `f0.log`: `snapshot` exited 0 and created the root without a marker.
  - `f1.log`: `build` exited 2 with "managed build: Refusing unmarked managed build root: …/rm2/build/tests".
  - On cee5462b0 (`rm3`, `g0.log`), the same `snapshot` left no `build/tests`, because managed `snapshot` wrote nothing then. This is a regression introduced by the fix.
- **Pre-existing, same class.** Managed `search-index` already created an unmarked root through `write_snapshots` on cee5462b0 (`g1.log`). It should be fixed the same way.
- **Coverage gap.** `test_client_configuration_publication.py` always starts from a marked, built root (`_completed_build` touches MARKER), so no test covers this.
- **Fix direction.** Publish only into an existing marked root, or create the root through `marked_root` first. For `snapshot` on a fresh root, skipping publication is acceptable: there is no output to carry it. Add a fresh-root test with a negative control.

### V2 · should-fix · warm_start.outputs: the exclusion's top-level-only scope is untested

- The code excludes exactly `str(output_dir / name)`, which is correct and verified by `probe_scope.py`.
- Mutation X3 (exclude the name at any depth) survives all tests. A nested build output with that name would then be hidden from the receipt.
- Add an assertion that a nested `manual_config.json` change alters the fingerprint.

### V3 · note · managed live `stop` and `restart-server` publish nothing

This does not matter:

- **Managed `stop`** (`LIVE` → `run_live` → `request_stop`) changes no configuration. The next managed run publishes: the live start through `announce`, a one-shot command through `run_managed`.
- **`restart-server`** returns before any publication, managed or not, as it did before. It restarts `serve_docs` with `MultiLanguageBuildConfig.from_environment`, so `/api/get_config` reflects the new environment, and LiveHTML pages read that, not the file. Only a reader opening the managed output statically between the restart and the next launcher run sees the older `manual_config.json`, and no rendering is involved.
- Unmanaged `stop` still publishes, as before. The difference is harmless but should be written down in the `publish_client_documents` docstring.

### V4 · note · exclusion persistence

- `UNBUILT_OUTPUT_FILES` is defined from `build_config.CONFIGURATION_OUTPUT_FILES`, so the owner of the file names the exemption; warm_start does not own a second list.
- Changing the fingerprinted set invalidates existing receipts once (one non-verified build after upgrading, for roots whose output holds the file). That is acceptable and needs no migration.
- The exclusion cannot hide a real build change:
  - Managed Sphinx never writes this file (conf.py writes it only on the unmanaged path).
  - Every managed path now rewrites it before the receipt check.
  - Damage or deletion is repaired by `durable_json` on the next run.

## Earlier findings: status

| Finding | Status |
|---|---|
| B1 | resolved in 580345c7f |
| B2 | resolved in 580345c7f |
| F3 | resolved in 580345c7f |
| F4 | resolved in 580345c7f |
| F5 | resolved in 580345c7f |
| N3 (linked-file policy) | resolved in 580345c7f |
| N1, N2, N4–N6 | notes, unchanged |
| R8, S5 | surviving mutants, notes |
| c4p1 S4 | resolved, except a fresh root (V1) |

## Verdict (fix verification)

**Accept after fixes.** V1 blocks: the fix introduced a reachable state that disables managed builds until the user intervenes by hand. Fix V1 and V2 with tests, including negative controls. All other review findings are verified as resolved.

---

# Fix verification 2: 5324400b4 (C4p-2b-3) on 580345c7f

## Method

- **Worktrees.** `r3` and `mut3`, both detached at 5324400b4. Both have been removed with `git worktree remove`.
- **Disposable Reduced Manual copies**, each built from `git archive <commit>`:
  - `rm5`: 5324400b4.
  - `rm4`: dc62b87d9.
- **Script and outputs.** The script is `tools/v1run.sh`, its output is `v1run.txt`, and the logs are `h0`–`h4.log` and `d0`–`d1.log`.
- All paths are under `/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p2b-review/`.

## Results

| Item | Status | Evidence |
|---|---|---|
| Full suite on 5324400b4 | 1489 passed, 2 skipped, 0 failed | `full_r3.txt` |
| **V1**: f0 and f1 rerun on a fresh root | **Resolved** | f0, managed `snapshot`: rc=0 and the root is absent. f1, managed `build`: rc=0, the root is marked, and `vi/manual_config.json` says `true`. Toggling pills to 0: rc=0, verified, 0 sphinx-build lines, file says `false`; the next build is verified with 0 sphinx-build lines. A managed `snapshot` with pills=1 publishes `true` into existing outputs |
| V1: `publish_client_documents` writes only into `output_dir.is_dir()` | Correct | It never creates a directory or a root. Unmanaged `stop` and `snapshot` no longer create output directories for languages that were never built, which closes N4's side effect |
| Cold-build publication in `run_managed` (after the build stages, before `cmd_search_index` and `warm.store`) | Correct and tested | Mutation Y2 (removed) and Y4 (only when geometry was published) are killed. A failed build raises `SystemExit` before publishing, so failed outputs get no configuration |
| Cold-build publication in `run_live` (after `publish_geometry`, before `warm.store`, before HTTP binds) | Correct; **no test** | Mutation Y3 (removed) survives the resources, build_config, incremental and livehtml tests. See the run_live note below |
| V2 | Resolved | X3 is killed by `test_only_the_top_level_client_document_is_left_out_of_the_receipt` |
| V3 | Resolved | One docstring sentence in `publish_client_documents` |
| R21-1: alias removed; warm_start reads `build_config.CONFIGURATION_OUTPUT_FILES` | Correct | One owner of the name; X2 is still killed |
| Managed `search-index` lockout | **Confirmed separate and pre-existing** | On dc62b87d9 (`rm4`), a managed `search-index` on a fresh root exits rc=0 and leaves `build/tests` holding only `.build_config.57149bc66397.json` and `.build_config.json`, with no marker and no `manual_config.json`. The next `build` exits rc=2 with "Refusing unmarked managed build root". The cause is `write_snapshots` → `to_json` in the configuration snapshot, not the client document. Track it as its own defect |

**The run_live publication has no test (Y3 survives).** I accept this for this commit, for three reasons:

- **The call is structurally simple.** It is a one-line, unconditional call with no failure handling, placed next to the also-untested `publish_geometry`.
- **No harness exists.** No existing test drives run_live's startup body: tests/resources/test_image_geometry.py and test_environment_git_startup.py only list or extract parts of it, so a unit test would need a new harness.
- **The run is real and so is its evidence.** The implementer's cold managed `liveall` (`c4p2b/v1/live/`) contains that line at watcher.py:1529. It wrote `en` and `vi` `manual_config.json` at 20:22:19, after `vi/index.html` (20:22:18) and the marker (20:22:05).

**The impact if the call regresses is limited.** A cold live root has no `manual_config.json` until the next launcher run. LiveHTML pages read `/api/get_config`, so only static viewing of that root is affected, and no rendering is involved.

**Recommendation (note).** Add a cheap structural guard, for example an AST check that run_live calls `publish_client_documents` after `publish_geometry`. Alternatively, add the cold live start to the C4p qualification checklist. That would make Y3 a killed mutant.

## My mutations on 5324400b4

The script is `tools/mutate3.py`, the results are in `mutations3.txt`, and the tests run were resources, build_config, incremental and livehtml.

| Mutation | Result |
|---|---|
| Y1: publication creates directories again | Killed |
| Y2: no publication after the managed build stages | Killed |
| Y3: no publication after the live cold startup | **Survived** (see the run_live note) |
| Y4: post-build publication only when geometry was published | Killed |
| Y5: the pre-check publication removed | Killed |
| X2: `manual_config.json` back in the output fingerprint | Killed |
| X3: the exclusion matches the name at any depth | Killed |
| X6: publication for every builder | Killed |

## Status

| Finding | Status |
|---|---|
| V1 | resolved in 5324400b4 |
| V2 | resolved in 5324400b4 |
| V3 | resolved in 5324400b4 |
| N4 side effect (output directories created for languages never built) | resolved in 5324400b4 |
| B1, B2, F3–F5, N3 | resolved in 580345c7f, still holding in 5324400b4 (X2, X3, X6 and the suite) |
| R8, S5 | surviving mutants, notes, unchanged |
| Y3 | survivor accepted for this commit; structural test recommended |
| Managed `search-index` fresh-root lockout | **open, separate**; predates C4p-2b (dc62b87d9) |
| c4p1 S4 | resolved |

## Verdict (fix verification 2)

**Accept.** Nothing is blocking. Two items remain recorded:

- The run_live publication has no test (Y3). This is a note.
- The managed `search-index` lockout predates C4p-2b and is not part of it. It should be its own work item.
