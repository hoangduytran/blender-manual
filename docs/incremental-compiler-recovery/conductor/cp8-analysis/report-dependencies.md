# CP8 — Architectural ownership and dependencies (b78a2c8f8)

> **Superseded (CP8 M10, 2026-12-20).** This is the analysis at b78a2c8f8, kept as history. Current graph:
> `report-cycles-fe364f92b.md`. Current private cross-module exceptions: `../cp8-closure/C5J-PRIVATE-API-EXCEPTIONS.md`
> (the single list) and `PRIVATE_BASELINE` in `tests/architecture/test_architecture.py`.

Read-only analysis. Trees extracted with `git archive` into `scratchpad/cp8/dep/{main,base,pre,b78}`; resolver and analysis scripts are in `scratchpad/cp8/depscripts/` (`graph.py`, `analyze.py`, `private.py`). sha1_to_rev.py is excluded (generated data).

## 1. Counting method

The CP8 measurement script (`measure/code_metrics.py`) counts `(file, last name component)` pairs. That gives **123 (main) → 351 (6fa36471) → 445 (b78a2c8f8)**. It stays the official series. To find cycles I also resolve every import to a real module, including `from pkg import submodule`, the flat `build_files/extensions` names, sibling script imports and `TYPE_CHECKING` blocks. Resolved module pairs: **114 → 380 → 470**. Both series move the same way. The resolved figures are only used for the analysis below.

| rev | modules | module pairs | top-level | function-level only | import statements top / function |
|---|---|---|---|---|---|
| main ecb18838a | 88 | 114 | 111 | 3 | 115 / 4 |
| pre-cleanup 6fa36471 | 131 | 380 | 252 | 128 | 257 / 205 |
| b78a2c8f8 | 137 | 470 | 346 | 124 | 355 / 205 |

## 2. Why edges grew from 123 to 445

**Step 1 (351 → 445, +94).** The coding-standards commit added 90 resolved pairs and removed none. 75 of the 90 point at leaf key modules that import nothing internal: constants +28, resource_names +15, mihr_keys +11, compiler_keys +10, launcher_command +4, http_names +4, search_keys +3. These edges replace literals. They cannot form cycles, so they cost nothing architecturally and are not a target. They are metric inflation, not complexity.

**Feature growth (123 → 351).** Edges by source package (resolved, main / pre / b78):

| source package | modules m/p/b | edges m/p/b | into leaf key modules (b78) |
|---|---|---|---|
| translations | 4/35/37 | 1/151/181 | 37 |
| resources (new) | 0/15/16 | 0/60/101 | 31 |
| livehtml (new) | 0/11/12 | 0/52/61 | 10 |
| search | 9/9/10 | 26/38/41 | 11 |
| ext (build_files/extensions) | 19/15/15 | 27/31/31 | 6 |
| incremental_build (was `incremental`) | 11/3/3 | 22/12/16 | 4 |
| top-level scripts (launcher, serve_docs, shims) | 9/12/12 | 15/25/28 | 5 |

All b78 pairs: 183 inside one package, 108 into leaf key modules, 69 into other `common.*` modules (build_config, durability, build_commands, semantic_identity, po_catalog), and **110 across packages**. The cross-package group holds every architectural problem below. Edges by family:

- 16 switch-gated `translations.mihr_*` modules: 103 edges.
- 8 Stage 4A/4D/5 preview and legacy modules (legacy_*, direct_urls, the three `shared_*_preview` shims): 42 edges.

**Avoidable edges.** About 25–30 module pairs, roughly 6% of the total, are avoidable by ownership moves alone (section 6). More edges disappear only if the inventory and switch agents retire preview modules or MIHR switch paths; I do not count those here. The edge count is not the real problem. The real problems are:

1. a 37-module dependency cycle hidden by function-level imports;
2. 41 private names used across 26 module pairs (main had 1);
3. generic utilities owned by domain modules, which pulls unrelated modules into each other.

## 3. Circular dependencies

- **Top-level graph:** no cycles. Python import order is safe.
- **All imports, including function-level:** one strongly connected component of 37 modules: launcher, livehtml (watcher, serving, english_edits, reload_response, source_inventory, sphinx_documents), resources (managed_command, managed_sphinx_hook, prepared_tree, sphinx_static_assets), search (heading_cache, index_builder, index_searcher, resident_index), ext.i18n_shards, ext.search_index_builder, incremental_build (×3), and 18 translations modules. Every one of these depends transitively on every other. On main the largest cycle had 0 modules.

Direct two-module cycles (the arrow marked "fn" is the function-level side):

| cycle | what the back edge imports |
|---|---|
| livehtml/watcher ↔ resources/prepared_tree | prepared_tree.py:406 fn `session` (CLI `main()` only) |
| livehtml/watcher ↔ resources/sphinx_static_assets | sphinx_static_assets.py:456 fn `session` (CLI `main()` only) |
| livehtml/watcher ↔ resources/managed_command | managed_command.py:78 fn `lock, GEOMETRY, startup_geometry`; watcher.py:981 fn `select` |
| livehtml/watcher ↔ translations/prewarmed_sphinx | prewarmed_sphinx.py:547, 897, 931 fn `lock` |
| compiler_receipt ↔ pending_invalidations | compiler_receipt.py:22 top; pending_invalidations.py:198, 238, 272, 388, 411 fn `receipt_path, read_previous, durable_json, CACHE_DEFERRED` |
| compiler_receipt ↔ environment_authority | compiler_receipt.py:421 fn constants `RECEIPT_PIN, RECEIPT_COMPLETED` |
| compiler_receipt ↔ fragment_owners | compiler_receipt.py:571 fn constant `FILENAME`; fragment_owners.py:10 top `durable_json` |
| pending_invalidations ↔ environment_authority | pending.py:300 constants `PIN_*`, `RECEIPT_PIN`; pending.py:344, 389 pin functions; authority → pending `FIELD`, `render_lock` |
| mihr_authoritative ↔ mihr_reconciliation | reconciliation.py:213 fn `native_baseline`; authoritative.py:31 top private `_inputs, _source_names, _version` |
| mihr_multi_proof ↔ mihr_reconciliation | reconciliation.py:240 fn `acknowledge_multi_locked`; multi_proof.py:21 top, 8 private names |

**Six function-level imports exist only to hide a top-level cycle:** prepared_tree:406, sphinx_static_assets:456, compiler_receipt:571, mihr_reconciliation:213 and :240, pending_invalidations:198 onwards. Most of the other 118 function-level imports are deliberate lazy loading of Sphinx or Babel (for example serving.py:655, whose comment says so). Those are legitimate.

After simulating moves P1–P8 (section 6), the cycle shrinks from 37 to 21 modules plus a watcher ↔ managed_command pair. The remaining core is a real single responsibility:

- compiled-generation state: receipt, pending, authority;
- MIHR proofs, which call back into it;
- `ext.i18n_shards`, which adapts it for Sphinx.

## 4. Private cross-module APIs: 41 names, 64 sites, 26 module pairs (main: 1)

| owner | private names used elsewhere | users (file:line) |
|---|---|---|
| translations/smart_mo_compile.py | `_partial_cache_inputs, _msgstr_of, _existing_shard_slugs, _read_cache, _index_messages_by_id, _build_msgid_to_docs, _is_effective_translation, _msgid_of, _shard_target_path, _build_doc_shard, _serialize_catalog_to_bytes, _hash_sub_catalog, _write_shard_if_changed, _rst_path_for_slug, _atomic_write_bytes` (15) | incremental_compiler.py:82, 91, 94, 223, 232, 286–293, 323–332, 356, 379, 393 (via `compiler.`); search/index_builder.py:306 `_read_cache` |
| translations/mihr_reconciliation.py | `_version, _previous_version, _durable_version, _inputs, _outputs, _source_names, _MO_SUFFIX, _HTML_SUFFIX, _ENVIRONMENT, _PROOF_FILE` (10) | mihr_multi_proof.py:21; mihr_multi_render.py:41; mihr_fragment.py:23; mihr_authoritative.py:31; environment_authority.py:256, 369, 390; prewarmed_sphinx.py:549; incremental_build/document_removals.py:102, 213 |
| translations/mihr_authoritative.py | `_baseline_current, _index_terms, _replace_leaves` | mihr_multi_render.py:27 |
| translations/mihr_multi_proof.py | `_versions` | mihr_multi_render.py:37 |
| translations/mihr_paragraph_group.py | `_PARAGRAPH` | mihr_multi_occurrences.py:13 |
| translations/mihr_marker_render.py | `_render` | mihr_multi_occurrences.py:148 |
| translations/compiler_receipt.py | `_file_signature` | mihr_multi_proof.py:14; compiler_recovery.py:65, 93 |
| launcher.py | `_parse` | resources/sphinx_static_assets.py:87; resources/legacy_acceptance.py:177 |
| ext/i18n_shards.py | `_record_page_writes` | incremental_build/document_removals.py:144, 148 (two import paths, see L4) |
| incremental_build/document_removals.py | `_read_journal` | mihr_authoritative.py:86 |
| ext/repeatable_builder.py | `_build_context` | mihr_authoritative.py:353 |
| ext/reading_hint_metadata.py | `_has_marker` | mihr_authoritative.py:392 |
| search/index_builder.py | `_strip_tones` (inherited from main), `_PRECOMPOSED` | ext/search_index_builder.py:67; search/resident_index.py:17; search/index_searcher.py:247 |
| search/index_loader.py | `_n_workers` | resident_index.py:18 |
| search/section_map.py | `_scan_rst` | heading_cache.py:177 |

What this shows: `incremental_compiler` is effectively a second half of `smart_mo_compile`, and `mihr_reconciliation`'s underscore helpers are the de facto shared API of the whole MIHR family.

## 5. Layering

`common/` imports only `common/` (clean; main had `common → incremental/search`). Upward and sideways edges:

**L1. resources → livehtml / launcher** (lower layer importing the orchestrator):
- prepared_tree.py:406 and sphinx_static_assets.py:456 import `watcher.session`;
- managed_command.py:78 imports `watcher.lock, GEOMETRY, startup_geometry`;
- sphinx_static_assets.py:84 and legacy_acceptance.py:159 import `launcher` and call `_parse`;
- managed_command.py:52 → incremental_build.warm_start;
- managed_sphinx_hook.py:311 → incremental_build.tracked_documents.

**L2. translations → livehtml:**
- mihr_multi_render.py:23 (top) imports `serving_call`, and :75 duplicates `ServingOperation` as `_ServingCall`;
- mihr_multi_render.py:522 and mihr_multi_occurrences.py:401 import from livehtml.fragments;
- prewarmed_sphinx.py:547, 897, 931 import `watcher.lock`.

**L3. livehtml reaching into translations internals.** watcher imports 9 translations modules, including receipt internals:
- watcher.py:1101: `SEARCH_FINGERPRINT, input_signature, read_previous, receipt_path`;
- environment_authority :1451, :1470; fragment_owners :1419; incremental_compiler :1062; prewarmed_sphinx :1063; smart_mo_compile ×4.

serving.py:655–674 re-implements reading the receipt state (`render_settled`, `verified_search_seed`).

**L4. tools ↔ build_files/extensions, both directions:**
- translations → ext: mihr_authoritative.py:352, 353, 392 (two of them private); prewarmed_sphinx.py:112; sidebar_cache.py:139; environment_git.py:580, 618, 650 → repeatable_json; mihr_english.py:212, 238 → search_index_builder.
- incremental_build → ext: document_removals.py:144/148 tries `from i18n_shards import …` and falls back to `build_files.extensions.i18n_shards`. Under two import names the same file can load as **two module objects**, which is a correctness hazard. The reverse direction, ext.i18n_shards → 8 translations modules (lines 235–358, all function-level), is the Sphinx adapter and is expected.

**L5. search → translations.** index_builder.py:298–435 `build_compiled_index` (138 lines) checks compiler receipts, recovery, `render_lock` and `smart_mo_compile._read_cache`. It is translation-pipeline logic placed in `search/`.

**L6. Launcher import weight.** launcher.py:61 imports `render_acknowledgement.run_sphinx` at top level. As a result, every launcher invocation, including English-only and conventional builds, loads 13 modules (4,577 lines): mihr_reconciliation, pending_invalidations, compiler_receipt and private_git. On main it loaded 6.

**Modules imported for one constant** (30 single-constant edges; the architecturally relevant ones):
- livehtml/source_inventory.py:9 → compiler_receipt `SOURCE_SUFFIXES`;
- compiler_receipt.py:27 → private_git `COMPACT_JSON_SEPARATORS` (defined 4 times: private_git:30, http_names:73, watcher:122, heading_cache:26);
- resources/sphinx_static_assets.py:39 → translations.sphinx_ui `STATIC_WORKER_MARKER`;
- mihr_multi_render.py:522 → livehtml.fragments `MAX_PROOF_BYTES`;
- prewarmed_sphinx.py:549 → mihr_reconciliation `_PROOF_FILE`;
- compiler_receipt.py:421/571 and pending.py:300 → receipt key constants (cycle-forming);
- english_edits.py:66 and i18n_shards.py:237 → `MIHR_DURABLE_RENDER`, re-exported by render_acknowledgement.py:11 (owner mihr_reconciliation.py:29);
- conf.py:722, launcher.py:407, reload_response.py:14, serving.py:28 → prepared_tree `MARKER`.

**Re-exports** (a name imported through a module that does not define it):
- render_acknowledgement → `MIHR_DURABLE_RENDER` (3 users);
- direct_urls → `direct_url`, `page_context` (owner urls);
- legacy_preparation → `BRANCH` (owner images);
- watcher → `GEOMETRY` (owner sphinx_documents);
- repeatable_builder → `extract_repeatable_records` (owner repeatable_extract);
- mihr_authoritative → `NATIVE_INDEX` (owner mihr_keys).

**Fan-in hot spots:** constants 61, build_config 28, compiler_receipt 17, durability 17, pending_invalidations 15, resource_names 15, build_commands 14, images 14, prepared_tree 13. compiler_receipt's 17 importers are mostly using it as a utility drawer:
- `fsync_directory` (6 importers) is a pure alias of `common.durability.sync_directory` (compiler_receipt.py:352);
- `durable_json` (4);
- `input_signature` (5);
- `safe_slug` (4);
- `SOURCE_SUFFIXES` (2).

7 of the 17 importers use nothing receipt-specific.

**Fan-out hot spots:** watcher 29, prewarmed_sphinx 23, mihr_multi_render 16, index_builder 15, mihr_english 15, serving 13, managed_command 13, incremental_compiler 13, legacy_acceptance 12, sphinx_static_assets 12, smart_mo_compile 12.

## 6. Minimal ownership moves (no new modules, no wrappers)

Each move lists the pairs removed, the lines involved, the risk and the tests. "−N" means net handwritten lines deleted.

**P1 — HIGH/MEDIUM. Durable writes go to `common.durability`** (the owner's required single owner).
- Delete the `compiler_receipt.fsync_directory` alias (compiler_receipt.py:352–353). Its 6 callers use `sync_directory`.
- Move `durable_json` (compiler_receipt.py:139–154) into common.durability, together with `JSON_LINE_END` and `COMPACT_JSON_SEPARATORS` in common.constants (removes 3 duplicate definitions).
- Removes the pairs fragment_owners→compiler_receipt, document_removals→compiler_receipt (an upward edge), mihr_english→compiler_receipt and mihr_multi_render→compiler_receipt. Breaks one side of the receipt↔fragment_owners cycle.
- About 20 lines move; about −8.
- Risk: crash-injection tests patch `compiler._receipt.fsync_directory` (tests/translations/test_incremental_compiler_native.py:64, 78) and `receipts.durable_json` (:532; test_compiler_receipt.py:137). The diagnostic probes key on the path `compiler_receipt.py durable_json` (tests/manual_phase_profile/sitecustomize.py:45, tests/manual_read_audit/sitecustomize.py:38). These must move in the same commit, or the crash-point guarantees lose coverage silently.
- Tests: test_durability.py (its DIRECTORY_SYNCS list at line 138), test_compiler_receipt, test_pending_invalidations.

**P2 — HIGH. Receipt field names go to `translations.compiler_keys`** (already the "imports nothing" key module).
- Names: `environment_authority.RECEIPT_PIN, RECEIPT_COMPLETED, PIN_COMPLETE, PIN_PARTIAL`; `fragment_owners.FILENAME`; `pending_invalidations.FIELD, FRAGMENT_BASE`; `compiler_receipt.CACHE_DEFERRED`.
- Stored spellings stay identical.
- Removes compiler_receipt→environment_authority and compiler_receipt→fragment_owners, and serving's and pending's constant imports. Hides no more cycles.
- About 0 net lines; removes 4 function-level imports.

**P3 — HIGH. `watcher.lock` / `session` go to `resources/prepared_tree`** (the owner of the managed root, MARKER and LOCK_FILENAME).
- Then make the five hand-rolled managed-root lock sites use it: legacy_preparation.py:223, images.py:191, static_assets.py:165, prepared_tree.py:191 and :306.
- Removes prewarmed_sphinx→watcher, prepared_tree→watcher and sphinx_static_assets→watcher, and two cycles.
- About 20 lines move; about −12. Also removes 2 of the 3 `LOCK_FILE_MODE` definitions (watcher:69, heading_cache:20, resource_names:36).
- **Correctness gain:** images.py:191 and static_assets.py:165 open the lock with `Path.open('a')`, which follows symlinks. The other three sites use `O_NOFOLLOW`.
- Risk: tests import `lock` and `session` from livehtml.watcher (tests/livehtml/test_watcher.py:13, tests/search/test_serving_generation.py:34, 588). Update the imports; do not leave a re-export.

**P4 — MEDIUM. One owner for "is the compiled receipt current".**
- Move `render_settled` and `verified_search_seed` (serving.py:645–695, about 45 lines; only watcher calls them) into `translations/compiler_recovery`.
- Share one predicate with `index_builder.build_compiled_index.current_state/prepare` (index_builder.py:322–345).
- The two implementations **differ**: `verified_search_seed` does not check `SearchAckField.SOURCE_OWNERSHIP_VERSION`; index_builder.py:338 does. Decide which is right, using a discriminating test.
- Removes serving→compiler_recovery, serving→pending_invalidations and serving→smart_mo_compile. About −10.
- Tests: tests/livehtml/test_render_settled.py, test_language_renders.py, search tests.

**P5 — HIGH. Manifest I/O leaves the "legacy" module.**
- `load_manifest`, `save_manifest`, `sync_shared` and `image_links` (legacy_preparation.py:59–106, 173–193, about 55 lines) are production dependencies of prepared_tree:23, watcher:42, warm_start:11, sphinx_documents:5, managed_sphinx_hook:11 and sphinx_static_assets:29.
- Move them to prepared_tree. legacy_preparation then serves only the Stage 4A preview (`prepare`, `main`, the hard-coded `BRANCH = 'feature/new_make_for_foreign_languages'` at images.py:26). The inventory agent can then judge it in isolation.
- Also: the nested `is_generated_name` in prepared_tree duplicates `legacy_preparation._top_level`.

**P6 — MEDIUM. One file-version helper.**
- The stat signature `[dev, ino, size, mtime_ns, ctime_ns]` is written out 12 times: compiler_receipt:123, images:90, heading_cache:63, mihr_reconciliation:54, managed_sphinx_hook:159, environment_git:168, warm_start:47, source_inventory:21, catalogue_capture:119, sphinx_ui:46, prewarmed_sphinx:123, reload_response:80.
- Put `file_version`, `previous_version` and `durable_version` (the current mihr_reconciliation `_version/_previous_version/_durable_version`) in common.durability.
- Removes document_removals→mihr_reconciliation (private) and mihr_multi_proof's and compiler_recovery's `_file_signature` uses. About −25.
- **Risk:** some copies return lists and others tuples. Persisted JSON compares against lists, so each caller must keep its type. Pickled values are untouched.

**P7 — HIGH. `document_removals.unlink_artifact`** (15 lines, a durable no-follow unlink) goes to common.durability. Removes smart_mo_compile→incremental_build (smart_mo_compile.py:1201).

**P8 — MEDIUM. Edit-pin logic goes to its owner.**
- `pending_invalidations.edit_pin_base_locked` and `record_edit_pin_locked` (lines 336–400, about 65 lines; only mihr_english.py:98 and :129 use them) are pin rules. Move them into environment_authority, which already imports `render_lock`.
- Together with P2, this removes pending→environment_authority completely.
- Tests: tests/translations/test_mihr_edit_pins.py.

**P9 — HIGH. Make de facto APIs public instead of private.**
- Rename the 15 `smart_mo_compile` helpers used by incremental_compiler and the 10 `mihr_reconciliation` helpers (table in section 4) to public names in their owners. Use `launcher.parse` for `_parse`.
- Delete the duplicate `mihr_multi_render._ServingCall` (:75); use `serving.ServingOperation`.
- Delete the `MIHR_DURABLE_RENDER` re-export in render_acknowledgement; callers import from mihr_reconciliation.
- 0 net lines.
- Risk: tests that patch `_read_cache`, `_build_doc_shard` or `_write_shard_if_changed` (3 test files) need the rename too.

**P10 — MEDIUM. Fix the dual import path** in document_removals.py:142–148: import `_record_page_writes` under one module name only. Better, move the lifecycle page-write recorder's public entry into i18n_shards' own `setup` hooks. Risk: a Sphinx extension-loading order test is needed.

**P11 — LOW/INVESTIGATE. Lazy launcher import.** Import `run_sphinx` inside `build_language` (launcher.py:252), or move render_acknowledgement's top-level mihr_reconciliation/pending imports into the translated branch (render_acknowledgement.py:56 already does this for the rest). The English and conventional launcher then stops loading the MIHR stack. Measure start-up before claiming any gain.

**Not recommended:**
- Merging compiler_receipt, pending_invalidations and environment_authority (1,534 lines). After P1, P2 and P8 their remaining dependency runs one way.
- Moving `build_compiled_index` out of search/ (L5): it is an `-m`/CLI entry (index_builder.py:481). Only replace its private `_read_cache` import (P9).
- Removing the three `tools/shared_*_preview.py` shims: they keep extension identifiers stored in existing pickled Sphinx environments (conf.py:709, 714; mihr_authoritative.py:37–39).

## 7. Effect (simulated on the resolved graph)

| after | module pairs | largest cycle |
|---|---|---|
| b78 | 470 | 37 |
| P1 | 466 | 36 |
| P1+P2 | 464 | 36 |
| +P3 | 461 | 21 (+4) |
| +P4, P5′ (`_parse`) | 457 | 21 (+2) |
| +P6, P7 | 455 | 21 (+2) |

P8 and P10 remove further back edges inside the 21-module core. Private cross-module names: 41 → about 3 (the inherited `_strip_tones` plus the ext helpers in L4). Estimated net lines: about −90 deleted and about 250 moved, with no behaviour change except the two deliberate correctness points: O_NOFOLLOW for the lock (P3), and the search-acknowledgement predicate (P4).

## 8. Answer to the owner's question (dependency view)

- Of the 322 added edges (metric), 94 come from step 1. These are mostly leaf key-module edges: neutral.
- About 25–30 are avoidable by the ownership moves above.
- About 45 belong to preview/legacy modules and MIHR switch-gated families. Whether those stay is decided by the switch and inventory findings.
- The rest (about 150 to 200) is the necessary wiring of four new subsystems (resources, livehtml, the translations compiler and MIHR, incremental_build).

The avoidable complexity shows less in the edge count than in:
- the 37-module hidden cycle;
- the 41 private cross-module names;
- `compiler_receipt` and `livehtml.watcher` acting as utility owners for durability, locking and file versions.
