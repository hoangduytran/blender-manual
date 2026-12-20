# CP8 C5 L4: the full catalogue copy (`<lang>.po.snapshot`) retired in every mode: pre-commit review

- **Base:** 3472d419e (the Conductor moved it from 943da929a; the difference is
  `tests/conductor/legacy_view_quarantine.py` only, committed by the Conductor as evidence tooling, auditor R57-1,
  which replaces the earlier request to record a keep/commit decision for that tool in L4's notes).
- **Design:** R-A with R-B included, approved by the Conductor. `architecture-review.md` §1–§6 were written before
  code; §7 records the approved design as implemented, including the one correction the test-first step forced
  (see "Design correction" below).
- **Worktree:** `wt/` detached at 3472d419e, uncommitted; `patch.patch` and `files.txt` are relative to 3472d419e.

## Files (`files.txt`, explicit paths)

Production:
- `tools/translations/smart_mo_compile.py`: `_touch_rsts_for_changed_shards` replaces the copy diff;
  `_emit_shards(serialized=)`; `retire_po_snapshot` computes the legacy path and runs at each compile; the copy
  writers, reader, `source_bytes` plumbing, `catalogue_in_git`, `snapshot_path`, `_msgid_to_translation` and two
  imports removed; module docstring updated.
- `tools/translations/incremental_compiler.py`: `DeferredCache` writes only the derived cache (`source` field
  removed); `prime` retires a legacy copy unconditionally.
- `tools/common/build_config.py`: `snapshot_path`, `TranslationField.SNAPSHOT_PATH`,
  `TranslationCacheSuffix.SNAPSHOT` and the projection entry removed.

Tests:
- `tests/translations/test_touch_recovery_native.py` (new, 6 tests): the gap case and its negative controls.
- `tests/translations/test_incremental_compiler_native.py`: `test_private_git_keeps_no_full_catalogue_copy`
  replaced by `test_no_full_catalogue_copy_is_kept_and_an_old_one_is_retired` (Git off and on, prime, persist,
  conventional compile); new `test_a_linked_legacy_copy_is_left_alone`; recovery test asserts no copy.
- `tests/translations/test_gettext_identity_native.py`: baselines read from the cache's `OLD_MAP` instead of the
  copy.
- `tests/build_config/test_build_config.py`: `snapshot_path` dropped from the path tables; new
  `test_a_snapshot_written_before_the_catalogue_copy_was_retired_is_still_read`.
- `tests/architecture/test_architecture.py`: `_write_po_snapshot` dropped from `DIRECTORY_SYNCS`.
- `tests/manual_read_audit/sitecustomize.py`, `tests/manual_phase_profile/sitecustomize.py`: the snapshot
  profiling labels replaced by `_touch_rsts_for_changed_shards` (`po_shard_touch_diff`).

Docs: `MIHR-REPOSITORY.md` (row in §1, §10 rewritten, guarantee table), `tests/smart_mo_compile_docstring_concise.md`,
`c5/inventory/filesystem-inventory.md` (row 31, FS-4), `c5/inventory/README.md` (FS-4).

No logging-lane file (`serve_docs`, `index_builder`, `index_loader`, `po_watcher`, `po_shortcuts`,
`common/utils.py`, `environment_authority`) is touched; `po_watcher._load_po_snapshot` is unrelated. No `.cursor`,
no owner file, no `build-managed/`. LEDGER is left to the Conductor.

## Design correction found by the test-first step

The test was written first and run on 3472d419e. It showed that a document which loses every translation keeps a
shard (`_add_empty_shards_for_untranslated` gives every source document one, empty when untranslated), so the
first R-A wording, "touch the deleted shard slugs", would have missed the gap case. The fallback is therefore
"every shard whose new bytes differ from the shard on disk, plus every shard to be deleted": the same
information the cached `DOC_HASHES` comparison uses, read from the previous compile's output.
`gap-test-on-base.txt`: 5 of the 6 new tests pass on the base (the copy design); the sixth pins the new
removed-document report, which matches the cached-hash path's wording.

## §2 addition inventory

| Kind | Item | Why | Why not existing |
|---|---|---|---|
| Function | `smart_mo_compile._touch_rsts_for_changed_shards(shards, cfg, *, existing_slugs)` | the touch fallback without cached hashes, from the shards on disk | `_touch_rsts_for_doc_hash_diff` needs the cache; the copy diff it replaces needed a 19.6 MB copy |
| Parameter | `_emit_shards(..., serialized=None)` | reuse the bytes the fallback serialized | otherwise each shard would be serialized twice in the fallback |
| Constant | `smart_mo_compile.LEGACY_PO_SNAPSHOT_SUFFIX` | `retire_po_snapshot` must find the legacy file now that the config has no path for it | `TranslationCacheSuffix.SNAPSHOT` was removed with the field |
| Persisted | none new. `translation.snapshot_path` disappears from the configuration snapshot | | |
| New module, class, switch, lock, rename, format, dependency | none | | |

## Architecture report (`python3 tests/architecture/test_architecture.py`)

| Tree | Modules | Runtime edges | Top-level edges | Runtime SCCs | Private cross-module uses |
|---|---|---|---|---|---|
| Base 3472d419e (`scc-before.txt`, clean worktree) | 130 | 436 | 334 | 2 (sizes 2 and 14) | 27 (22 names) |
| L4 (`scc-after.txt`, `full.txt`) | 130 | 436 | 334 | same 2 | 27 (22 names) |

The only difference in the report is the line of the `_main_shard` lock site (2001 → 1919, code above it
removed). `RENAMES` and `LOCKS` need no entry: the copy's rename went through `write_po_atomic`
(catalogued), `retire_po_snapshot` is an unlink plus `sync_directory`, and `DeferredCache.persist` keeps its
catalogued rename. `RETIRED_SYMBOLS` (corrected after the review, S2; code-retirement §4a): 7 entries
(`_write_po_snapshot`, `_publish_po_snapshot`, `_touch_rsts_for_snapshot_diff`, `_changed_msgids_vs_snapshot`,
`_msgid_to_translation`, `catalogue_in_git`, and `common.build_config::SNAPSHOT_PATH`, qualified because the name
is generic); floor 28 → 35. `snapshot_path` and `SNAPSHOT` are not retired: `MultiLanguageBuildConfig.snapshot_path`
and `LauncherCommand.SNAPSHOT` are live. `smart_mo_compile` keeps its `common.po_catalog` edge (the function-level `load_po` import).

## Tests and negative controls

- Focused (`focused.txt`): 154 passed, 21 subtests.
- Full tree before the review fixes: **1504 passed, 2 skipped; 1506 collected** (base 1498: +6 in the new file, +1
  build_config, +1 linked-copy; the Git test was replaced, not added). Same 2 skips as before.
- Mutants (`mutants.py`, disposable worktree `mut/`, removed afterwards; every file restored, `git status` in
  `mutants*.txt`): round 1 `mutants.txt` 10/12 killed; the two survivors were analysed:
  - M12 (the fallback serializing retained shards): retention needs cached hashes, whose absence is the only
    reason the fallback runs, so `retained` is always empty there. The parameter was dead and is removed.
  - M2 (deleted shards not counted): only a removed document's shard is deleted, and its RST no longer exists,
    so the touch is the same; only the report differs. A test now pins the report
    (`test_a_removed_document_is_reported_like_the_hash_comparison_does`).
  - Round 2 `mutants-r2.txt`: **11/11 killed** (M1 no touch, M2 deleted not counted, M3 new documents touched,
    M4 comparison inverted, M5 fallback not called, M6 retire no-op, M7 retire follows a link, M8 compile does
    not retire, M9 prime does not retire, M10 wrong bytes emitted, M11 persist installs nothing).
- Negative controls in the permanent tests: an unchanged catalogue under migration touches nothing; a changed
  translation touches only its document; a first run touches nothing; a link at the legacy name is neither
  followed nor removed.

## Validation (Reduced Manual, disposable clone `L3b/rm`, fresh roots; `qual.py`, `evidence/qual.json`)

Clone: `L3b/rm` (marked `.reduced-manual-owned`), synced first to the base worktree (3472d419e), then to
`wt/` (L4). Fresh roots `build/l4c` (conventional), `build/l4b` (LiveHTML Git off), `build/l4g` (Git on). Run 1
(`evidence-run1-invalid/`, `qual-run1-invalid.out`) used `launcher.py html --lang vi`, which a managed build refuses
without the English inventory; it was stopped (my processes only) and rerun with `build --langs en,vi` on fresh
roots. The catalogue was restored after each run (`fixture.py verify`: ok).

| Row | Tools | What | Result |
|---|---|---|---|
| G0 | base | Git-off conventional touching build, cold | exit 0, 15.6 s; legacy copy written, **19,621,185 B**; no touch ("no snapshot yet") |
| LB | base | Git-off LiveHTML, one save | ready 35.3 s; copy present (**19,621,618 B**, written at start); save served in 2.08 s. With compact recovery on, the save itself did not rewrite the copy (same mtime) |
| MB | base | what L4 removes, vi catalogue, 3 runs | normalized copy write **227–252 ms**; its parse **300–330 ms** (the fallback's second parse); for scale, the working PO parse 295–331 ms |
| G1 | L4 | vi cache moved to the trash, one save, touching build | exit 0, 12.0 s; **legacy copy retired**; touched exactly **[addons/node_wrangler]** ("touched 1 RST file(s) for 1 changed doc shard(s)"); tier 4 wrote 1, skipped 56; edit in the HTML |
| G2 | L4 | identity migration (cache version 4 → 3) and every single-line translation referencing `addons/rigify/basics` (91) cleared; multi-line entries were left, so its shard did not become empty | exit 0; "semantic identity migration"; touched **23 = the 23 expected** (every document referenced by a cleared entry); wrote 23 shards, skipped 34; cleared translations absent from the page |
| G3 | L4 | unchanged rebuild | tier 1; touched **none**; vi environment 0 changed |
| L / L2 | L4 | Git-off LiveHTML on `l4b` (LB's copy), one save | copy **retired at start**, none after the save or stop. L's served check was void (its marker ` L4-L` is inside LB's ` L4-LB`); **L2** repeated it with a planted copy and a unique marker: retired at start, save served in **2.08 s**, no copy |
| LG | L4 | Git-on LiveHTML, fresh root, one save | ready 35.3 s; save served 2.35 s; no copy at any point |
| R1 | L4 | recovery baseline made unreadable (original moved to the trash), LiveHTML restart, one save | "compiler recovery rejected: Compiler recovery baseline file changed"; save served 2.08 s; no copy |
| R2 | L4 | baseline unreadable again, conventional touching build with one save | replay rejected; no cache, so the fallback ran: touched exactly **[addons/node_wrangler]**; edit in the HTML; no copy |

Observation, not introduced by L4 (the receipt code is unchanged): when the compiler has no usable cache (G1,
G2, R2), its receipt names every document as affected (`COMPILER_RECEIPT affected_document_count: 56`) and the vi
Sphinx run re-reads all 56 documents. So on this Sphinx the receipt already covers what the copy-based touch
covered; the touch set matters for Sphinx versions that miss shard dependencies (the module's stated reason) and
for the English build, which reads the same RSTs (G3's English run re-read the 23 documents G2 touched, as any
touching build does). The touch set itself is exact in every row.

**What the rows prove (review N8):** they are managed builds, so with no usable cache the receipt plans every
document and the pages would be rebuilt even without a touch. G1, G2 and R2 therefore qualify the **touched set**.
The page outcome for an unmanaged build rests on the unit tests (the touch is asserted), Sphinx's mtime rule and
`i18n_shards`.

## §3a code-retirement assessment

```
Introduced:   _touch_rsts_for_changed_shards; _emit_shards(serialized=); LEGACY_PO_SNAPSHOT_SUFFIX;
              test_touch_recovery_native.py (6), two compiler tests, one build_config test.
Superseded:   the full catalogue copy <lang>.po.snapshot as the touch fallback's baseline (now the shards on
              disk); the private-Git-only skip of the copy (P49), now the rule in every mode.
Removed:      _write_po_snapshot, _publish_po_snapshot (3 call sites), _touch_rsts_for_snapshot_diff,
              _changed_msgids_vs_snapshot, _msgid_to_translation; the source_bytes plumbing of the compile;
              DeferredCache.source and its staged copy; ShardRunConfig.catalogue_in_git and .snapshot_path;
              build_config snapshot_path, TranslationField.SNAPSHOT_PATH, TranslationCacheSuffix.SNAPSHOT and
              the projection entry; the snapshot_contexts and write_po_atomic imports of the compiler; the
              snapshot profiling labels; _write_po_snapshot in DIRECTORY_SYNCS.
Remains, and why: retire_po_snapshot (unlink(missing_ok=True)), only to remove a copy an earlier build left (each compile under the
              language lock, and IncrementalCompiler.prime). Retire it once no build root written before L4 is
              in use (one build of each production root with L4 removes the copy). Configuration snapshots of
              earlier builds still carry translation.snapshot_path; they are read without a shim and need
              nothing.
Temporary or experimental code remaining: none.
Permanent behavioural coverage preserved: yes. The case the copy covered (no usable cache, a document losing
              its translations, the environment kept) is now a permanent test that passes on both designs.
Unnecessary complexity or duplication: none. The fallback reads the same quantity as the cached-hash path
              (shard bytes) and shares its touch and report helper; the bytes it serializes are the ones written.
```

## Sequencing and open items

- Commit after 3472d419e. Independent of L3/L3b and of the logging lane.
- L3c (`.serve_docs_reload.<port>`, `.searchindex.pkl.gz.*`, `_sync_shared_theme_static`) and L5 (REPEAT PKZ)
  remain.
- `retire_po_snapshot` retirement condition above; record it in §Q when the production roots have run once.

## Review fixes (`review-c5l4.md`: ACCEPT AFTER FIXES)

- **S1:** `_touch_rsts_for_changed_shards` counts any `OSError` other than `FileNotFoundError` as changed, as
  `_write_shard_if_changed` does; the compile no longer fails on an unreadable shard.
  - New test: `test_an_unreadable_shard_on_disk_counts_as_changed` (the shard is set to mode 0 and `z` is changed;
    touched is `['x','z']`, and the shard is rewritten).
  - Before the fix the test failed with `PermissionError` for all three causes.
  - Negative control: the changed-translation test touches `['z']` only.
  - Mutants M13 (the branch catches nothing) and M14 (an unreadable shard is not touched) are killed.
- **S2:** 7 `RETIRED_SYMBOLS` entries; floor 35.
  - Negative controls (`negative-controls-s2.txt`, in a disposable worktree that has since been removed): 7 of 7
    planted uses fail check h.
  - Control: `SNAPSHOT_PATH` in another module passes.
- **S3:** every test of `test_touch_recovery_native.py` runs for three causes: identity migration, deleted cache
  and corrupt cache. Each asserts first that the receipt records a previous compilation, and the gap test asserts
  that the environment is kept.
- **Notes:**
  - The fallback's docstring and the section comment (renamed "RST touching (touching mode only)") now say that a
    missing shard or shard tree is rebuilt by `i18n_shards`, not by the touch.
  - The "shard diff empty" print is marked as a diagnostic that no consumer may parse; it moves to the logger in
    logging L5 (auditor L4-1).
  - `retire_po_snapshot` uses `unlink(missing_ok=True)`.
  - `MIHR-REPOSITORY.md` plan item 4 is marked superseded by L4.
  - The commit message's Removed and Remains lines are completed.
  - The G2 wording is corrected, and the "what the rows prove" paragraph is added.
- **Mutants round 3** (`mutants-r3.txt`): 13 of 13 killed (M1–M11, M13, M14; M12 was retired in round 2).
- **Full tree after the fixes** (`full.txt`, patch sha256 37095d490334df04): **1519 passed, 2 skipped; 1521 collected**.
  That is 1506 before the fixes, plus 15: the touch file has 21 tests (7 tests × 3 causes) instead of 6. The same
  2 known skips. Architecture unchanged: 130 / 436 / 334, the same 2 SCCs, 27 private uses.
- **Focused** (`focused.txt`): 169 passed.
