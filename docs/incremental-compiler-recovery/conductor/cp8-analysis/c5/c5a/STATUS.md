# CP8 C5a status: implementation complete, uncommitted

The worktree is /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/tests/project_files/worktrees/c5a. It is detached at a986a089f; nothing is staged or committed.

Evidence is in /private/tmp/claude-501/s/796286061145/scratchpad/cp8/c5a/:
- `c5a.patch`, plus `new/` (the untracked files);
- `full.txt`;
- `protection_off.txt`;
- `cross_version.txt`;
- `arch_before_a986.txt` and `arch_after.txt`;
- `measure/`.

## Files (complete list; auditor C5a-4)

**Production, changed:**
- tools/livehtml/watcher.py
- tools/livehtml/sphinx_documents.py
- tools/livehtml/reload_response.py (adds `touch_reload_markers` only)
- tools/resources/prepared_tree.py
- tools/resources/managed_command.py
- tools/resources/resource_names.py (adds `LOCALE_IMAGE_DIRECTORIES`)
- tools/launcher.py
- tools/incremental_build/warm_start.py

**Production, new:**
- tools/resources/image_geometry.py

**Tests, changed:**
- tests/livehtml/test_watcher.py
- tests/resources/test_managed_command.py
- tests/resources/test_prepared_tree.py
- tests/architecture/test_architecture.py (C5a baseline entries and CEILINGS only)
- tests/manual_read_audit/sitecustomize.py (the geometry-read probe path)

**Tests, new:**
- tests/resources/test_image_geometry.py
- tests/resources/data/image_geometry_01123540e.json

**Not changed any more:** after auditor round 7, tools/resources/images.py, managed_sphinx_hook.py and sphinx_static_assets.py are back to HEAD.

## What moved where

**Into resources.image_geometry**, from livehtml.watcher (geometry algorithm and persistence):
- image_size
- decode_geometry
- read_geometry (was _read_geometry)
- geometry_snapshot
- image_state
- startup_geometry
- save_geometry_changes(root, image_roots, locale, paths, images)
- image_delta(image_roots, locale, paths, previous, *, published_images)
- affected_documents
- touches_any (was Routing._touches_any)
- the private helpers

**Into resources.image_geometry**, from livehtml.sphinx_documents (format names):
- GEOMETRY, REFS, IMAGE_SUFFIXES, OWNER_SEPARATOR, GeometryField, GeometryKind
- the raster positions

**Merged duplicates:**
- watcher._render_size and sphinx_documents._cached_raster_size share `raster_size`.
- warm_start.IMAGE_GEOMETRY_FILENAME is replaced by GEOMETRY.
- managed_command._SHARED_GEOMETRY_PREFIX is replaced by OWNER_SEPARATOR.

**prepared_tree:**
- is_english_preparation replaces watcher._is_valid_resource_report and the inline check in managed_command.
- reload_languages takes over the watcher's reload-language computation.
- STATIC_PUBLICATION replaces watcher.EXISTING_STATIC_PUBLICATION.
- STABLE_LAYOUT replaces watcher.STABLE.

**resource_names:** LOCALE_IMAGE_DIRECTORIES replaces the watcher copy and the inline tuple in prepared_tree.override_inventory.

**reload_response:** touch_reload_markers takes over the watcher's marker loop.

**launcher.main:** watcher.select_live is inlined (3 statements). This removes the watcher → managed_command edge.

**Watcher constants removed:**
- STABLE, IMAGES, SHARED_IMAGES, LOCALE_IMAGE_DIRECTORIES
- MISSING_IMAGE, SVG_*, EXIF_ORIENTATION_TAG, GEOMETRY_KIND/SIZE
- RESOURCE_PRODUCER, EXISTING_STATIC_PUBLICATION
- the imports of copy, ET and isfinite

## Auditor round 7

- **C5a-1.** All of image_geometry.py has type hints, `:param:`/`:returns:` docstrings and normal spacing (one statement per line). The same applies to the new prepared_tree and reload_response functions.
- **C5a-2.** image_geometry does not import common.build_config. It uses prepared_tree.override_inventory, the existing owner of the locale-override inventory, which already depends on project_layout. images.py is unchanged.
- **C5a-3.** Geometry is now its own module, `resources/image_geometry.py`, and images.py is untouched (123 lines).
  - *Justification:* owner 15:04 allows a new module for a distinct responsibility, and guidelines §11 say to add a module rather than grow one. Geometry is one concept: dimension metadata, its persisted record and format, and the document impact. It has a distinct persisted state (owner principle 2).
  - It also cannot live in images.py without a cycle. images.py sits below prepared_tree, and geometry needs prepared_tree's manifest I/O and override inventory.
  - So the earlier deviation (moving load_manifest, save_manifest and override_inventory into images) is withdrawn.
  - This deviates from the plan's text, which names "resources.images" as the target.
- **C5a-4.** The file list above is complete.

## Validation
- Full suite (full.txt): 1353 passed, 2 skipped, 28 subtests passed, 0 failed (266 s, -n 4). Focused: resources + test_watcher + project_layout + architecture 133 passed.

**Architecture**, before (a986a089f) → after:
- 129 → 130 modules (+ image_geometry); 432 → 436 runtime edges.
- SCCs: [2, 14, 4] both before and after. The 4-SCC remains until C5b (C10).
- Private uses: 30 (25 names) both before and after.
- Baseline entries removed:
  - ALLOWED_FEEDBACK_EDGES[managed_command → watcher] (C9)
  - ALLOWED_FORWARDING[managed_command, watcher, GEOMETRY]
  - LAYER_BASELINE[managed_command → watcher]
  - CYCLE_EDGES managed_command → watcher and watcher → managed_command
- CEILINGS: 7/32/4/5 → 6/30/3/4.

**Protection-off**, 10 of 10 fail as required:
- warm signature check
- persisted format
- single-language shared-key filter
- None as a change (image_delta)
- None as a change (affected_documents)
- the watcher's geometry commit, via the livehtml.watcher.save_geometry_changes patch target
- the report Sphinx count
- reload locale paths
- reload-marker link refusal
- a planted `from livehtml import watcher` in resources

**Cross-version:** 01123540e and C5a write byte-identical manifests (1,036 bytes), and C5a keeps an old record unchanged.

**Six-category measure**, before a986a089f → after (temp-index tree, nothing staged in the real index):
- Production: physical +175, executable +24, declaration +5, headers +11, documentation +125 (docstrings +121).
- Per file: watcher −248 physical (1,919 → 1,671; −154 executable), image_geometry +384 (+156 executable), prepared_tree +54 (+20 executable).
- Executable rises by 24 net because compressed `a; b` lines were expanded to one statement per line (C5a-1) and the moved code gained type hints. No logic was added.

## Remaining for the conductor

- An independent review (persisted manifest, cycle-edge removal).
- Documentation reconciliation, out of scope here:
  - the LEDGER R2 row names watcher functions;
  - the architecture test's `_COMPOSITION` text was updated;
  - guidelines §11 line counts are stale;
  - CODE-CONSOLIDATION-REPORT.
- The plan's "resources.images" target should be corrected to resources.image_geometry.

## Pyright round (coordinator, after round 7)

**Fixed:**
- image_geometry.py:148–149: `_geometry_paths` now annotates its result as `dict[ImageKey, Path]` up front.
- The local dicts in `image_delta` and `affected_documents` are annotated the same way.
- prepared_tree.reload_languages: the `() if ...` conditional, whose `parts[0]` pyright could not narrow, is now an early `continue`.

**Unused `removed` retired** (code-retirement):
- `affected_documents` never read its `removed` parameter. Removal is read from `MISSING_IMAGE` in *changes*.
- So that parameter, the `removed` set that `image_delta` returned, and the `removed` computation in `startup_geometry` are deleted.
- `image_delta` now returns only the changes. The two watcher call sites and the tests are updated.
- Behaviour is unchanged: the protection-off checks for None as a change (image_delta and affected_documents) still fail when disabled, and removal coverage stays in `test_removed_image_affects_no_document`.

**Pyright on the 9 changed production files** (same configuration both sides; see `pyright_compare.txt`):
- Errors: 46 at a986a089f → 45 with C5a. No new error.
- One error is gone: a watcher `"parts" is not a known attribute of "None"`, whose code moved into `reload_languages`.
- image_geometry.py: 0 errors. tests/resources/test_image_geometry.py: 0 errors.

**After this round:**
- Focused suites (resources, livehtml, build_config, architecture): 322 passed, 1 skipped.
- Protection-off: 10 of 10 fail as required.
- Cross-version manifest: still byte-identical.
- Measure, production: physical +171, executable +20, declaration +5, headers +10, documentation +126.
  - watcher.py: −250 physical, −156 executable.
  - image_geometry.py: +380 physical, +152 executable.
- The full suite (`full.txt`, 1353 passed) predates this typing-only round and was not rerun.

## Review-fix round (review-c5a.md F1/F3/F4/F5/F7 + auditor R12) — uncommitted on top of 82e6f52ca

Patch: c5a-fix.patch (incremental on 82e6f52ca, 8 files). Not staged, not committed.

- F3 / R12-1: `image_geometry.publish_geometry(root, old, new, *, keep_shared=False)` is the only writer of
  GEOMETRY (only `save_manifest(root / GEOMETRY, ...)` call). Used by image_state, save_geometry_changes,
  watcher.run_live and managed_command.run_managed. The shared-key rule moved from managed_command into it.
  Guard: tests/resources/test_image_geometry.py::SingleWriterTests (AST scan of tools/ and build_files/,
  plus planted-violation negative control). Planted second writer in watcher -> FAILS.
- R12-2: the JSON normalisation (`json.loads(json.dumps(new))`) exists once, inside publish_geometry, documented
  (lets an unchanged record compare equal so it is not rewritten). Test test_an_unchanged_record_is_not_rewritten;
  removing the normalisation -> FAILS.
- F5: touches_any moved to common.utils (existing small shared-helper owner; no common.paths exists).
- F4: :param:/:returns: on touches_any, decode_geometry, image_state, read_geometry, raster_size, publish_geometry;
  module docstring names the test file and the single writer; Record/Size aliases; raster_size takes object.
- F7: gzip/ElementTree imported lazily in image_size (SVG branch only), commented. importtime.txt:
  sphinx_documents cumulative us, a986a089f 23453/19387/19665 and 19347/19622/20367;
  after-eager (82e6f52ca) 28687/23011/23198; after-lazy 21170/21510/21269 and 22967/21940/21855.
  image_geometry self ~1.8 ms (dominated by its own module body), common.utils 0.5 ms.
- F1: 8 mutations each KILLED (f1_mutations.txt): M14, M13, M11, M10, M2, M4, M5 (2 tests), M6.
- Evidence: protection_off.txt 10/10; r12_mutations.txt 3/3 KILLED; cross_version.txt identical 1036 B;
  cross_version_commit.txt identical (all and single-language); equiv/equivalence.txt 55 compared, 0 differ;
  equiv/manifest_bytes.txt cold write identical 1333 B, warm old run keeps bytes and mtime;
  architecture.txt 130 modules, 438 edges, SCCs [2,14,4] unchanged, private uses 30 unchanged;
  pyright_compare.txt 46 -> 45, no new; full2.txt 1366 passed, 2 skipped.

## Review V1 (fa0d9c025): inverted single-writer guard — uncommitted, c5a-v1.patch

- tests/resources/test_image_geometry.py only. Guard now lists every reference to the record:
  GEOMETRY_SITES = image_geometry <module>/read_geometry/publish_geometry, warm_start <module>/outputs,
  sphinx_documents.dimensions, watcher.run_live (v1_sites.txt = exactly these).
- Resolves `as` aliases, module aliases (`import resources.image_geometry as ig`, `from resources import
  image_geometry`), file-name string literals, module-level names derived from GEOMETRY (ROOT_RECORDS) and
  their imports in other modules, defaults of helpers. Read-only open() is no longer flagged (reads are
  allow-listed by site, not by call).
- Planted controls (unit): direct writer, alias + shutil.copyfile, variable-bound + os.remove, loop over derived
  names, module attribute, literal, default-argument helper, cross-module derived import; decoys not flagged.
- Real-tree planted writers (v1_mutations.txt): 4/4 KILLED.
- Unseen (documented in geometry_sites): concatenated names without the stem, getattr/importlib/globals(),
  class/instance attributes or locals that carry the name out of the reported site, code outside tools/ and build_files/.
