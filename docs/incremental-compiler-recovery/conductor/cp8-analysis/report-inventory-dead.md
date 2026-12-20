# CP8 — Production-code inventory and dead/unreachable code (READ-ONLY, b78a2c8f8)

> **Superseded in part (CP8 M10, 2026-12-20).** This is the analysis at b78a2c8f8, kept as history. The state after C1 to
> M4 is in `../CODE-CONSOLIDATION-REPORT.md` §5, and the switches are in `report-switches.md` §5.

## Method

- **Line counts** are physical lines, as in `metrics-b78a2c8f8.json`. Handwritten production = `build_files/**`, `tools/**`, `manual/conf.py`, `.py`, excluding `tools/git/sha1_to_rev.py`. Totals: merge base a6c2c2b34 17,912 (58 files), origin/main 19,709 (88), 6fa364710 35,819 (131), b78a2c8f8 40,101 (137).
- Those physical totals differ from the accepted 28,357 baseline, which uses another counting method. The per-module **proportions** below carry over to that metric.
- Added lines versus the merge base: **+24,113 / −1,924**, from `git diff --numstat -M a6c2c2b34 HEAD`.
- The style step 6fa364710→b78a2c8f8 added **+4,282 net**. It is mostly StrEnum and constant blocks.
- **Reachability** comes from an AST import graph that includes lazy imports (`scratchpad/cp8/inv/graph.py`, `reach.py`). Roots:
  - `launcher.py`, `serve_docs.py`, `conf.py` and the `ManualExtension` modules;
  - `smart_mo_compile.py` and `index_builder.py` (run as scripts);
  - the `-m resources.sphinx_static_assets` worker;
  - the conf.py tag-gated extensions.
- **Symbol-level dead code** comes from a fixed-point reference count (`inv/fix.py`) and vulture 2.16. Each candidate was checked by hand against tests, docs scripts, Makefile, `setup()` and string references.
- **Splits are estimates**, ±30% per module. They are built from these inputs:
  - the measured style-step growth for each module (counted as overhead O);
  - the measured unreachable and switch-gated code (counted as experimental/superseded E);
  - known duplicates: `cross-group-items.md`, `report-oversized.md` and programme §M/§N (counted as D).

## Divergence from origin/main (read-only fact; matters for "vs main" numbers)

Main has gained 81 commits since the merge base. Several of them independently restructure code that the branch also rewrote:

- **Shared assets:** main splits `build_files/extensions/shared_assets.py` into a 7-file package (`shared_assets/*`, 1,031 lines). The branch keeps the base single file (834 lines, unchanged).
- **Incremental compilation:** main moves `smart_mo_compile` into `tools/incremental/*` (12 files, 2,604 lines). Main also adds `common/{feature_settings,page_mapping,po_changes,resource_integrity,search_hook,shared_resources,incremental_hook,env_values}`, `search/{endpoint,feature,index_refresh,ui}`, `repeatable_links.py` and `resource_integrity.py`.
- **Rename:** main renames `tools/search/po_parser.py` to `common/po_reader.py`.

The diff "vs origin/main" therefore shows these files as D or A even though the branch never touched them. Use the merge base for "what the branch added". Main's `tools/incremental/` is a second implementation of the branch's `smart_mo_compile`, `incremental_compiler` and `pending_invalidations` responsibility. That matters at integration time; it is out of scope now.

## 1. Inventory of production modules (versus merge base)

Status: A = added, M = modified. Classes: **P** essential production; **S** shared infrastructure; **C** compatibility; **X** experimental (opt-in, not production default); **Sup** superseded; **Dg** diagnostic or benchmark; **T** test infrastructure; **U** unused/unreachable.

Columns: Added = lines added vs the merge base. N = necessary, D = duplication, E = experimental or superseded, O = overhead (declarations, layering, wrappers), X = diagnostic, test or compatibility.

### build_files/extensions and manual/conf.py

| Module | St | Class | Entry point / callers | Added | N/D/E/O/X |
|---|---|---|---|---|---|
| _doctree_extract | M | S | kbd_fix, repeatable_*, search_index_builder, mihr_authoritative | 3 (−36) | 3/0/0/0/0 |
| i18n_shards | M | P | Sphinx ext (conf `extensions`) | 289 | 200/0/60/29/0 |
| native_index_entries | A | P | `setup_extension` from search_index_builder:290; tests via `-D extensions=` | 188 | 170/0/0/18/0 |
| reading_hint_metadata | A | P | repeatable_builder, prewarmed_sphinx, sidebar_cache | 203 | 140/10/0/53/0 |
| repeatable_builder | M | P | Sphinx ext | 263 (−461) | 230/0/0/33/0 |
| repeatable_extract | M | P | repeatable_builder/json | 80 | 70/0/0/10/0 |
| repeatable_json | A | P | environment_git; reviewer script | 185 | 150/0/0/35/0 |
| repeatable_record / search_index_builder | M | P | Sphinx ext | 41 | 41/0/0/0/0 |
| repeatable_html.py, serve_repeatable.py | D | Sup (removed) | — | −172 | — |
| manual/conf.py | M | P | Sphinx | 81 | 55/0/15/11/0 |

### tools/common

| Module | St | Class | Entry point / callers | Added | N/D/E/O/X |
|---|---|---|---|---|---|
| build_commands | M | S | launcher, watcher, managed_command | 127 | 80/0/0/47/0 |
| build_config | M | S | everywhere (28 importers) | 565 | 280/40/25/220/0 |
| constants | M | S | 61 importers | 179 | 60/40/25/54/0 |
| durability | A | S (single owner) | 17 importers | 143 | 120/0/0/0/23 (trace) |
| launcher_command | A | S | launcher, managed_command | 46 | 30/10/0/6/0 |
| po_catalog, semantic_identity, utils | A/A/M | S (owner-mandated) | compiler, search, po_shortcuts | 193 | 186/0/0/7/0 |

### tools/incremental_build

| Module | St | Class | Entry point / callers | Added | N/D/E/O/X |
|---|---|---|---|---|---|
| document_removals | A | P | Sphinx listener via mihr_authoritative `_MANAGED_LISTENERS` and smart_mo_compile | 229 | 190/0/0/39/0 |
| tracked_documents | A | P | managed_sphinx_hook | 155 | 140/0/0/15/0 |
| warm_start | A | P | watcher, managed_command | 190 | 160/15/0/15/0 |

### tools/launcher.py

| Module | St | Class | Entry point / callers | Added | N/D/E/O/X |
|---|---|---|---|---|---|
| launcher.py | M | P | Makefile `LAUNCHER` | 182 | 140/0/12/30/0 |

### tools/livehtml

| Module | St | Class | Entry point / callers | Added | N/D/E/O/X |
|---|---|---|---|---|---|
| watcher | A | P | launcher:384 `run_live` | 1,710 | 1110/180/130/290/0 |
| serving | A | P | serve_docs, watcher | 695 | 500/45/20/130/0 |
| browser_http, reload_response, maintenance, source_inventory | A | P | serve_docs, watcher | 428 | 316/10/0/102/0 |
| fragments | A | P | serving, mihr_multi_* | 150 | 105/10/0/35/0 |
| http_names | A | S (names) | serving, serve_docs | 73 | 30/0/0/43/0 |
| source_snapshots | A | P (opt-in Git) | watcher:1552 | 213 | 140/60/0/13/0 |
| sphinx_documents | A | P | `shared_stage6_document_preview` shim | 148 | 87/0/0/61/0 |
| english_edits | A | X (BF_LIVEHTML_MIHR_ENGLISH, off) | watcher:1385 | 154 | 0/0/140/14/0 |
| serving_trace | A | Dg (BF_LIVEHTML_SERVING_TRACE) | serving, serve_docs | 162 | 0/0/0/0/162 |

### tools/reduced_manual

| Module | St | Class | Entry point / callers | Added | N/D/E/O/X |
|---|---|---|---|---|---|
| reduced_manual/fixture | A | **T** (in tools/) | tests, conductor scripts; own `__main__` | 599 | 0/0/0/0/599 |

### tools/resources: managed production path

| Module | St | Class | Entry point / callers | Added | N/D/E/O/X |
|---|---|---|---|---|---|
| prepared_tree | A | P | conf.py setup, launcher, watcher, managed_* | 410 | 320/10/0/80/0 |
| sphinx_static_assets | A | P | managed_command, watcher; `-m` worker | 461 | 355/8/15/83/0 |
| managed_command | A | P | launcher `run_managed` | 116 | 100/0/0/16/0 |
| managed_sphinx_hook | A | P | `shared_stage5d_guard_preview` shim, prewarmed_sphinx | 424 | 360/0/0/64/0 |
| urls | A | P | managed_sphinx_hook | 72 | 72/0/0/0/0 |
| images | A | P + **X** | helpers used by prepared_tree/watcher; `prepare`/`main` are preview-only | 262 | 140/0/105/17/0 |
| static_assets | A | P + **X** | `package_roots`, `collect`, `reconcile` used; `prepare`/`main` preview-only | 235 | 110/0/115/10/0 |
| generated_assets | A | **X** + S | only `language_codes`, `validate_language`, `is_marked_dir`, `GENERATED` are used by production | 212 | 25/0/187/0/0 |
| legacy_preparation | A | **X** + S | `load_manifest`/`save_manifest`/`sync_shared`/`image_links` used by 8 modules; the rest is the Stage-3 preview | 279 | 75/0/200/4/0 |
| resource_names | A | S | resources/* | 91 | 35/0/15/41/0 |

### tools/resources: experiments and shims

| Module | St | Class | Entry point / callers | Added | N/D/E/O/X |
|---|---|---|---|---|---|
| legacy_command | A | **X** | `make resources-preview` (launcher:441) | 17 | 0/0/17/0/0 |
| legacy_acceptance, legacy_sphinx_hook, direct_urls, sphinx_guard, sphinx_static_guard | A | **U/X** (Stage 2B–5A experiments) | only each other + 4 tests | 758 | 0/0/758/0/0 |
| shared_manual_guard_preview | A | **U** | conf.py:708, tag `shared_stage5`, set only by legacy_acceptance:35 | 3 | 0/0/0/0/3 |
| shared_stage5d_guard_preview, shared_stage6_document_preview | A | **C** | conf.py:714 (tag `shared_stage5d`, the managed render tag) | 6 | 0/0/0/0/6 |

### tools/search

| Module | St | Class | Entry point / callers | Added | N/D/E/O/X |
|---|---|---|---|---|---|
| index_builder | M | P | script + search_index_builder | 257 | 200/0/0/57/0 |
| heading_cache | A | P | index_builder:301 | 177 | 140/0/12/25/0 |
| resident_index | A | P | serving | 437 | 380/6/0/51/0 |
| search_keys | A | S | serving, index_builder | 32 | 10/0/0/22/0 |
| loader, searcher, po_parser, po_watcher, section_map, searchable_record | M | P | serve_docs | 161 | 140/0/0/21/0 |

### tools/serve_docs.py

| Module | St | Class | Entry point / callers | Added | N/D/E/O/X |
|---|---|---|---|---|---|
| serve_docs.py | M | P | launcher subprocess (`SERVE_DOCS_SCRIPT`) | 655 (−190) | 450/20/0/145/40 |

### tools/translations: compiler, receipts and Git persistence

| Module | St | Class | Entry point / callers | Added | N/D/E/O/X |
|---|---|---|---|---|---|
| smart_mo_compile | M | P | script; 8 importers | 500 (−301) | 330/60/25/85/0 |
| compiler_receipt | A | P | 15 importers | 707 | 450/60/20/177/0 |
| compiler_recovery | A | P (BF_LIVEHTML_INCREMENTAL_RECOVERY) | index_builder, serving, incremental_compiler | 330 | 250/0/0/80/0 |
| compiler_keys | A | S (vocabulary) | 9 importers | 155 | 55/0/0/100/0 |
| incremental_compiler | A | P | watcher | 421 | 340/0/20/61/0 |
| pending_invalidations | A | P | 18 importers | 427 | 330/10/0/87/0 |
| catalogue_capture, fragment_owners, po_delta, render_acknowledgement | A | P | compiler and Sphinx hooks | 639 | 580/0/0/59/0 |
| environment_authority | A | P | conf.py `guard_sphinx`, watcher | 400 | 320/30/10/40/0 |
| environment_git | A | P (opt-in Git) | watcher, environment_authority | 890 | 620/0/110/160/0 |
| mihr_repository, private_git, git_commands | A | S (owner-mandated single repo/Git) | source_snapshots, environment_git | 778 | 683/0/0/95/0 |
| prewarmed_sphinx | A | P | watcher (fork workers, `__main__`) | 1,064 | 680/130/120/134/0 |
| sidebar_cache, sphinx_ui | A | P | prewarmed_sphinx; conf.py | 455 | 340/10/0/105/0 |

### tools/translations: MIHR rendering

| Module | St | Class | Entry point / callers | Added | N/D/E/O/X |
|---|---|---|---|---|---|
| mihr_multi_render, mihr_multi_proof, mihr_paragraph_group, mihr_parse | A | P/X (MIHR stack, opt-in) | i18n_shards, prewarmed_sphinx | 1,508 | 1125/40/110/233/0 |
| mihr_multi_occurrences | A | P + X | multi_proof/render | 405 | 240/10/150/5/0 |
| mihr_authoritative | A | P + Sup | prewarmed_sphinx, mihr_* | 502 | 290/0/105/107/0 |
| mihr_reconciliation | A | P + Sup | i18n_shards, watcher, render_acknowledgement | 287 | 165/0/100/22/0 |
| mihr_fragment | A | **Sup** (single-page rung) | i18n_shards:273,358 | 303 | 40/0/230/33/0 |
| mihr_keys | A | S (vocabulary) | 10 importers | 228 | 100/0/0/128/0 |
| mihr_markers, mihr_marker_render | A | **X** (BF_LIVEHTML_MIHR_MARKERS, "investigation prototype") | mihr_multi_occurrences, prewarmed_sphinx | 405 | 0/0/405/0/0 |
| mihr_english, mihr_rst_edit, mihr_rst_index | A | **X** (English adapter, off by default) | prewarmed_sphinx; reviewer scripts | 797 | 0/0/752/45/0 |
| mihr_profile | A | Dg (BF_LIVEHTML_MIHR_PROFILE; no test sets it) | mihr_multi_render, prewarmed, render_ack | 69 | 0/0/0/0/69 |

### tools/translations: upstream utilities

| Module | St | Class | Entry point / callers | Added | N/D/E/O/X |
|---|---|---|---|---|---|
| po_shortcuts, file_translation_progress | M | P (upstream utilities) | CLI; report_translation_progress | 101 (−174) | 94/0/0/7/0 |
| shared_assets.py, update_po, report_translation_progress, check_source, utils_* | unchanged | P upstream | Makefile | 0 | — |

### Totals and answer to the owner's question

| | Lines | Share |
|---|---|---|
| Necessary new functionality | ≈14,700 | 61% |
| Duplication | ≈800 | 3% |
| Experimental, superseded or unreachable | ≈4,000 | 17% |
| Overhead (declaration blocks, name modules, layering) | ≈3,700 | 15% |
| Diagnostic, test infrastructure and shims (misclassified as production) | ≈900 | 4% |
| **Total added** | **24,113** | |

The E bucket breaks down as follows:
- **(a) Removable experiments, ≈1,460 lines:** the resources Stage 2B–5A chain and `resources-preview`.
- **(b) Marker path, ≈555 lines:** a competing occurrence implementation (markers against the paragraph table). Choose one.
- **(c) Superseded single-page fragment rung, ≈300 lines.**
- **(d) The owner-requested English adapter, ≈950 lines:** keep it, but it is unqualified and off by default.
- **(e) Transitional and switch-only paths, ≈550 lines:** the environment-Git per-language migration, partition, and similar.

Applied to the owner's 13,569 net figure: roughly **8,300 necessary, 450 duplication, 2,250 experimental/superseded, 2,100 overhead and 500 misclassified**. Of the E share, about 1,000 lines (the English adapter) is wanted functionality.

**tools/shared_*_preview.py.** These are three 3-line shims whose only job is a stable Sphinx extension name. Sphinx stores `config.extensions` in the pickled environment, and a changed list invalidates every existing managed environment.
- `shared_stage5d_guard_preview` → `resources.managed_sphinx_hook.setup`.
- `shared_stage6_document_preview` → `livehtml.sphinx_documents.setup`.
- Both are appended by conf.py:714 under tag `shared_stage5d`, which every managed one-shot and live render uses (`MANAGED_RENDER_TAGS`, `prewarmed_sphinx._RENDER_TAGS`, `watcher.RENDER_TAGS`). They are live compatibility shims.
- `shared_manual_guard_preview` → `resources.legacy_sphinx_hook.setup`, under tag `shared_stage5`, which only `legacy_acceptance` sets. It is dead with the Stage 5A experiment.

**Non-production Python on the branch** (not counted above):
- 13 reviewer-pack scripts, 1,252 lines (Dg). They import `environment_git`, `mihr_english`, `mihr_rst_*`, `mihr_parse`, `po_delta`, `repeatable_json` and `repeatable_extract`, so removing those APIs breaks the scripts.
- 125 test files.

## 2. Dead and unreachable code — findings

**F1 — Stage 2B–5A resource experiments are unreachable from every production entry point. HIGH, ≈790 lines.**
- **Modules:** `resources/legacy_acceptance.py` (223), `direct_urls.py` (148), `sphinx_guard.py` (118), `sphinx_static_guard.py` (198), `legacy_sphinx_hook.py` (71), `tools/shared_manual_guard_preview.py` (3).
- **Other code that goes:**
  - conf.py:702 (the `shared_stage5` half; keep `shared_stage5_native`, which `sphinx_static_assets.NATIVE_TAG` uses), conf.py:708-709 and conf.py:715-716 (the Stage 6 error is still valid; keep it);
  - `mihr_authoritative._PreviewExtension.MANUAL_GUARD` and `'resources.legacy_sphinx_hook'` in `_MANAGED_LISTENERS` (:56);
  - `resource_names.DIRECT_*_FILENAME` and `FIXTURE_LANGUAGES`;
  - `generated_assets.fixture_conf_text`/`fixture_sphinx_argv` (shared with F2).
- **Evidence:** the import graph shows the importers are only each other plus `tests/resources/test_{legacy_acceptance,direct_urls,sphinx_guard,sphinx_static_guard}.py`. Every module has a `main()` gated on `current_branch()==BRANCH` (`images.py:26` hard-codes `feature/new_make_for_foreign_languages`), so each would fail after integration.
- **Proposal:** delete the modules and the four tests. No production logic is affected.
- **Risk:** the Stage 5A audit harness is lost. Its evidence stays in docs.

**F2 — `make resources-preview` (Stage 3/4A "legacy isolated preview") is superseded by the managed `resources` command. MEDIUM (user-visible make target; owner confirmation), ≈560 lines.**
- **Path:** Makefile:221-223 → launcher.py:441-447 → `legacy_command.run_preview` (branch-gated, :12) → `legacy_preparation.prepare` / `publish_generated` / `generated_valid` / `fixture_key` / `guard`.
- **Code that goes:**
  - in generated_assets, the fixture Sphinx: `run_sphinx`, `generate_language`, `prepare`, `guard`, `cleanup`, `required_generated`;
  - `images.prepare` (:159, 87 lines) and `static_assets.prepare` (:141, 78 lines);
  - the branch-gated `main()` CLIs of `images`, `static_assets`, `generated_assets`, `legacy_preparation` and `prepared_tree` (≈70 lines);
  - `LauncherCommand.RESOURCES_PREVIEW`.
- **Proposal:** move the four used helpers (`load_manifest`, `save_manifest`, `sync_shared`, `image_links`) from `legacy_preparation` into their owner `prepared_tree`, and `language_codes`/`validate_language`/`is_marked_dir`/`GENERATED` into `prepared_tree` or `resource_names`. Then delete the preview path and the now-empty modules. Eight importers need their import lines changed (watcher:42, sphinx_documents:5, warm_start:11, managed_sphinx_hook:11, managed_command:79, sphinx_static_assets:29, prepared_tree:23).
- **Risk:** none for managed or unmanaged builds. `tests/resources/test_legacy_command.py`, `test_legacy_preparation*` and `test_durability.py:115-131` (path allowlist) must follow.

**F3 — `mihr_markers.Binding`, `StaleBinding`, `_digest` and `splice` are test-only. HIGH, 69 lines.**
- **Location:** `mihr_markers.py:209-280`.
- **Evidence:** production splices through `mihr_multi_occurrences._splice` (:264) and `bind_published`. Vulture and grep find only `tests/translations/test_mihr_markers.py`.
- **Proposal:** remove these symbols and their tests.

**F4 — branch-made-dead symbols (each was used at the merge base). HIGH, 33 lines.**
- `repeatable_extract.split_hint_group` (:272): repeatable_builder called it at a6c2c2b34.
- `smart_mo_compile._touch_rsts_for_msgids` (:735, 25 lines): called at the base. `_msgid_to_locations` and `_touch_rst_paths` still have other callers (:791, :1002, :1517).
- `constants.RST_ANCHOR_NONWORD_RE` and `HYPHEN` (:291-292): section_map used them at the base.
- Tests: none reference them.

**F5 — switch never set anywhere: `BF_STAGE7_SECTION_DIRTY`. HIGH, ≈12 lines.**
- **Code:** `build_config.BuildSwitchEnv.STAGE7_SECTION_DIRTY` (:153), `dirty_search_sources` (:637-645), `heading_cache.py:175-176`.
- **Evidence:** the only caller, index_builder:354, passes `dirty` explicitly. No production code, test or script sets the variable, so the fallback always returns None.
- **Proposal:** drop the environment fallback and treat `dirty=None` as a full scan, which is what happens today.

**F6 — test-only production APIs. MEDIUM/INVESTIGATE, ≈60 lines.**
- **`compiler_receipt.load_unresolved` (:302, about 20 lines with a "receipts written before the separate record" compatibility branch).** The docstring at :260 says recovery reads the record, but no production code does: the unresolved-reference record is write-only, and is written durably on change. Decide whether recovery must verify it (a correctness gap) or whether the reader goes.
- **`environment_git.repeat_records` (:635, 26 lines).** REPEAT JSON is committed to environment Git but has no production reader. Keep it until the Find-JSON step decides.
- **`LiveSnapshots.drain` (`source_snapshots:203`) and `MihrRepository.blob` (`mihr_repository:436`).** These are test helpers. Low value.

**F7 — unused or duplicated declarations from the style step. HIGH, ≈25 lines.**
- **Unused:** `resource_names.ReportKey` (:80, 12 lines), `compiler_keys.MO_SHARDS` (:85), `document_removals` `OWNERS` (:27), `catalogue_capture` `DEVICE`/`INODE` (:57-58).
- **Defined but bypassed:** `compiler_receipt.UnresolvedIo` (:85-89) is defined, but :298-299 still write the literal keys `serialized_bytes=`/`read_bytes=`/`written_bytes=`. Use the enum or drop it.

**F8 — the single-page fragment rung is superseded by multi-document MIHR. INVESTIGATE, ≈300 lines.**
- **Code:**
  - `mihr_fragment.FragmentRender` (:102, 202 lines);
  - `mihr_authoritative.reconcile_fragment` (:418, 85 lines);
  - `prewarmed_sphinx.py:505-515`;
  - `i18n_shards.py:272-276`.
- **Evidence:** these run only when `BF_LIVEHTML_MIHR_FRAGMENT=1` without the full multi-document set (`mihr_reconciliation.multidoc_enabled`, :41). `ReconciliationProof` also serves MIHR-on, non-multidoc renders (watcher:1216-1222), so it stays unless that mode is also retired.
- **Keep:** `CaptureFragmentSource` and `FragmentUpdate`, which the multi-document path uses (`mihr_multi_occurrences:11,405`).
- **Decision needed:** the owner must say which MIHR switch combinations are supported. Coordinate with the switches report.

**F9 — two occurrence implementations: the markers path and the paragraph table. INVESTIGATE, ≈555 lines.**
- **Code:** `mihr_markers` + `mihr_marker_render` + `mihr_multi_occurrences.marker_occurrences`/`_marker_fragments` (131 lines).
- **Evidence:** this path duplicates `native_occurrences`/`_splice`. `constants.mihr_document_limit` (:178) shows the markers path is the scalable one (64 documents against 12), and §B asks to "reuse the hex marker mechanism".
- **Proposal:** decide on one path, then remove the other.

**F10 — upstream-dead symbols, unchanged since the base. LOW, not the branch's doing.**
- `repeatable_extract.terminal_hint_is_exact` (:429), `constants.PILL_CSS_CLASS` alias (:418), `MultiLanguageBuildConfig.shared_assets_dir` (:995), `po_watcher.POWatcher` (:443; check its users), and `NormalizationForm.NFKC/NFKD`.
- Leave these unless a touched line needs them.

**F11 — misclassified as production. Measurement only; no code change required.**
- `tools/reduced_manual/fixture.py` (599) is test infrastructure.
- `serving_trace` (162), `mihr_profile` (69) and the durability trace (≈23) are opt-in diagnostics.
- `BF_LIVEHTML_ENVIRONMENT_GIT_COMPACT=0` is documented as "comparison runs only" (constants:146, watcher:1624). It is a benchmark switch in production.
- Report these separately from handwritten production. Moving `reduced_manual` under `tests/` is MEDIUM: `tests/translations/test_durability.py:126-130` and `tests/conductor/override_lifecycle.py:246` name its path.

**Debug code.** No `breakpoint`, `pdb` or `DEBUG` blocks were added. The status prints `STAGE5D:`/`STAGE6` (managed_sphinx_hook ×4, watcher ×22, english_edits ×3, tracked_documents ×2) are log output that tests may match. The fix is renaming them, not deleting them.

**Unused parameters.** No unused parameters were found. Vulture's other hits are Sphinx/HTTP override methods, ctypes attributes and NamedTuple fields, all false positives.

## Estimated removable lines

| Finding | Lines | Confidence |
|---|---|---|
| F1 | ≈790 | HIGH |
| F2 | ≈560 | MEDIUM |
| F3 | 69 | HIGH |
| F4 | 33 | HIGH |
| F5 | ≈12 | HIGH |
| F6 | ≈60 | MEDIUM/INVESTIGATE |
| F7 | ≈25 | HIGH |
| F8 | ≈300 | INVESTIGATE |
| F9 | ≈555 | INVESTIGATE |

- **HIGH plus MEDIUM, without behaviour risk: ≈1,550 lines.**
- **Pending owner decisions (F8, F9): ≈850 lines more.**
- Every removal keeps the following intact:
  - native Sphinx fallback, unmanaged builds (`shared_assets.py` untouched) and Git-disabled operation;
  - all recovery paths: `ReconciliationProof`, `acknowledge_reconciled` and pending invalidations;
  - production defaults.
