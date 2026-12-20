# CP8: duplicate implementations and shared infrastructure (b78a2c8f8, read only)

> **Superseded in part (CP8 M10, 2026-12-20).** This is the analysis at b78a2c8f8, kept as history. The state after C1 to
> M4 is in `../CODE-CONSOLIDATION-REPORT.md` §5.

Scope: production code (build_files/**, tools/**, manual/conf.py) as the brief defines it. Line figures are current handwritten lines that would be removed or merged. Function sizes were measured with `ast` (end_lineno − lineno + 1). "Net" means after the lines the owner gains.

## Summary

| # | Operation | Copies | Proposed owner | Est. lines | Rating |
|---|---|---|---|---|---|
| D1 | Atomic or durable file replacement | 11 hand-rolled | `common.durability` | ~110 removed, ~25 added (net ~85) | MEDIUM |
| D2 | Stage, then version-checked publish | 6 | `mihr_multi_render._write_stage/_publish` | ~15 (another ~60 go with D5) | HIGH after D5 |
| D3 | 5-field stat identity (dev, ino, size, mtime, ctime) | 14 | `catalogue_capture` (identity, signature) | ~35 | MEDIUM |
| D4 | Canonical compact JSON and `COMPACT_JSON_SEPARATORS` | 6 encoders, 4 constants | `private_git.canonical_json` | ~12 | HIGH |
| D5 | Single-document MIHR lane, superseded by the multi-document lane | 3 alternative publishers and 2 proof formats | `mihr_multi_render` / `mihr_multi_proof` | **~600** (plus ~1,700 test lines retired or ported) | MEDIUM (owner decision) |
| D6 | Element location inside the multi-document lane (lone-paragraph render vs marker render) | 2 | marker render (Sphinx-authoritative) | ~90, plus 1 switch | LOW/INVESTIGATE |
| D7 | English RST capture | 3 paths | one shared capture (§M/§N) | ~45 now, then architecture | read_stable: HIGH; rest: INVESTIGATE |
| D8 | Advisory locks | 9 open+flock copies, 2 of them weaker | managed-root lock in `resources.prepared_tree`; `pending_invalidations.render_lock` | ~30 | HIGH |
| D9 | Durable JSON receipt writer kept in `compiler_receipt` | 1 owner in the wrong place, 2 bodies | `common.durability` (via D1) | included in D1 | MEDIUM |
| D10 | Git command execution | 1 runner across 2 modules | merge `git_commands` into `private_git` | ~10 | LOW |
| D11 | PO I/O | conforms; 4 direct `sphinx_intl` imports | `common.po_catalog` | ~5 (another ~50 when catalogue Find retires) | HIGH |
| D12 | Repository maintenance | 1 owner, 2 policies, 2 triggers | `MihrRepository`, one entry point | ~20 | MEDIUM |
| D13 | Duplicated constants and validators | ~25 definitions | `common.constants` / owning module | ~40 | HIGH |

Total ≈ 1,000 lines. About 600 of them depend on one owner decision (D5); the remaining ~400 are low-risk merges. Semantic identity (`common.semantic_identity`) and the Git runner (`git_commands.run_git`) already have one implementation each; no change is proposed for either.

---

## MIHR rendering paths: which supersedes which

Path selection happens in `build_files/extensions/i18n_shards.py:_start_render` (lines 231–282) and `tools/translations/prewarmed_sphinx.py:_child` (442–537). Every MIHR switch is opt-in and is set only by tests and benchmarks (`tests/conductor/soak.py:45`, `repository_sessions.py:49`, `manual_livehtml_lifecycle.py`). Production defaults run native Sphinx only.

| Lane | Enabled by | Modules | Status |
|---|---|---|---|
| A. Multi-document (1..N pages, partition, serving, authoritative Git, synchronized Find) | `multidoc_enabled()`: FRAGMENT + AUTHORITATIVE + GROUPED + MULTIDOC, all on (`mihr_reconciliation.py:41`) | `mihr_multi_render`, `mihr_multi_proof`, `mihr_multi_occurrences`, plus helpers in `mihr_authoritative`, `mihr_reconciliation`, `mihr_paragraph_group` | **The live lane.** `watcher.py:1387,1391,1394` make authoritative environment Git and synchronized Find require it. |
| B. Single-document "authoritative" (no native build) | FRAGMENT + AUTHORITATIVE, without MULTIDOC | `mihr_authoritative.reconcile_fragment` (`:418`), `_index_data` (`:263`), `_write_owned` (`:303`), `_proof_still_current`, `_read_after` | Superseded by A. `prewarmed_sphinx.py:497` returns `_FAILED` (native) whenever authoritative Git or a serving socket is in use, so B is never reached in the configuration being qualified. |
| C. Single-document early fragment, then native page | FRAGMENT, without MULTIDOC | `mihr_fragment.FragmentRender` (`:102`, 202 lines), `mihr_paragraph_group.paragraph_nodes`/`native_paragraphs`/`assemble_page`/`capture_source` | Superseded by A, for the same reason. |
| D. Single-document durable native proof | `MIHR_DURABLE_RENDER` without MULTIDOC | `mihr_reconciliation.ReconciliationProof` (`:138`, 83 lines), `_inputs`/`_document`/`_source_names`, the single branch of `acknowledge_reconciled` (`:244–257`), `_check_authoritative_artifacts`, `_check_single_proof_current` | Superseded by `MultiDocumentProof` (a single-page ticket goes through A as well). |
| E. Warm native fork (no MIHR, `BF_LIVEHTML_FAST`) | fast mode | `prewarmed_sphinx._environment_snapshot`, `_atomic_target_page`, `sidebar_cache.SidebarCache` | **Keep.** This is a non-MIHR capability, not a duplicate. |
| F. English edit | `BF_LIVEHTML_MIHR_ENGLISH` | `mihr_english`, `mihr_rst_edit`, `mihr_rst_index` | A separate input (RST). Not superseded, but it duplicates part of A's publication sequence (D2, D7). |
| Element locator in A | `BF_LIVEHTML_MIHR_MARKERS` | `mihr_marker_render`, `mihr_markers` vs `render_paragraph` / `native_occurrences` | Two implementations of one operation (D6). |

Modules that stay as shared libraries: `mihr_parse`, `mihr_keys`, `mihr_profile`, `mihr_paragraph_group` (eligibility predicates), `mihr_fragment.CaptureFragmentSource` (the multi lane captures through it, `mihr_fragment.py:85`) and `FragmentUpdate` (used by `mihr_multi_occurrences`).

Private cross-module APIs that this structure creates:
- `mihr_multi_render.py:27–31` imports `_baseline_current`, `_index_terms`, `_replace_leaves` from `mihr_authoritative`, and `_MO_SUFFIX`, `_previous_version`, `_version` from `mihr_reconciliation`.
- `mihr_reconciliation._version` is imported by 9 modules.

Circular imports:
- `mihr_authoritative.py:31` → `mihr_reconciliation`, and `mihr_reconciliation.py:213` → `mihr_authoritative`.
- `mihr_reconciliation.py:240` → `mihr_multi_proof`, and `mihr_multi_proof` → `mihr_reconciliation`.

---

## D5. Retire the single-document MIHR lane (B, C, D)

**Remove:**

| Location | Lines |
|---|---|
| `mihr_fragment.FragmentRender` and helpers `_is_paragraph_html`, `_is_changed_message`, `_sole_paragraph`, `_row_binds`, `_proof_unchanged` | 230 |
| `mihr_authoritative.reconcile_fragment`, `_index_data` (a second implementation of `mihr_multi_render.NativeIndexUpdate`, `:160`, which the English lane already reuses), `_posting_holds`, `_write_owned`, `_read_after`, `_proof_still_current` | ~160 |
| `mihr_reconciliation.ReconciliationProof`, `_document`, `_inputs`, `_source_names`, `_check_*`, and the single-proof branch of `acknowledge_reconciled` | ~140 |
| `mihr_paragraph_group.paragraph_nodes`, `native_paragraphs`, `assemble_page`, `capture_source` | ~80 |
| Branches in `i18n_shards._start_render` (FRAGMENT/ReconciliationProof, ~12) and `prewarmed_sphinx._child:497–523` (~22) | ~34 |

**Total:** ≈ 600 lines. This also removes one proof format (`ProofFormat` single), the `RenderAppAttr.MIHR_FRAGMENT` attribute, and three switches that become implied by MIHR (FRAGMENT, AUTHORITATIVE, GROUPED). Coordinate with the switches agent: `multidoc_enabled()` collapses to `BF_LIVEHTML_MIHR`.

**Callers:** `i18n_shards.py:264–276`, `prewarmed_sphinx.py:503–521`, `render_acknowledgement.py:115` (dispatch), `watcher.py:36`.

**Evidence that A covers these cases:**
- A accepts single-page tickets (`MultiDocumentProof` is created for every ticket when `multidoc_enabled()`).
- A runs with the pickled environment: the soak's `--pickled` lane (`soak.py:527`).
- Lanes B and C are unreachable once authoritative Git or a serving socket is in use (`prewarmed_sphinx.py:497`).

**Risk:** this is the only MIHR route when MIHR is on and MULTIDOC is off, so MIHR-with-MULTIDOC-off stops existing as a configuration. Native fallback, Git-off operation and unmanaged builds are unaffected, because lane A already runs with Git off.

**Required before removal:**
1. The owner confirms lane A is "the one adaptive selector".
2. A qualifying test: a 1-page, 1-message ticket under lane A with Git off reaches the same published HTML, doctree and receipt as `test_mihr_fragment_native` / `test_mihr_authoritative_native` expect.

**Tests to retire or port:** `test_mihr_fragment_native` (274), `test_mihr_authoritative_native` (372), `test_mihr_authoritative_faults` (354, port its fault points to the multi lane), `test_mihr_reconciliation_native` (280), `test_mihr_bounds` (242), `test_mihr_grouped_native` (174). Reviewer scripts `eligibility_inventory.py` and `oracle_check.py` import `capture_source` and `_document`.

**After D5:** `mihr_authoritative` holds only the lane-A helpers (`native_baseline`, `_baseline_current`, `_index_terms`, `_replace_leaves`, `pickle_doctree`, `verified_repeat`, `repeat_unchanged`, `gains_reading_hint`, `has_repeat_extension`, `_supported`). Make these public names. This also breaks the cycle with `mihr_reconciliation`, which no longer needs `mihr_authoritative`. Do not add a new module.

## D6. Element location inside lane A (LOW/INVESTIGATE)

`mihr_multi_occurrences.prepare_document:381–386` (lone-node `render_paragraph`, `<p>` only) and `native_occurrences`/`_native_positions` (69 lines, baseline binding) duplicate `_marker_fragments`/`marker_occurrences`, which use Sphinx's own whole-document render.

The switch is `ENV_MIHR_MARKERS`. It also chooses the page limit, 12 or 64 (`constants.py:173–180`), and the eligibility predicate, `is_plain_paragraph` or `is_marked_paragraph` (`mihr_multi_occurrences.py:31`).

The ledger (P31–P34, P39) shows the marker path verified on the Reduced Manual, with equal acknowledgement latency and roughly 3× the coverage, but still off by default.

If the owner promotes markers as the Sphinx-authoritative locator, about 90 lines, one switch and `mihr_document_limit()` go. `render_paragraph` then has no production caller once D5 is done (`mihr_marker_render.py:3` already says it "replaces" it).

**Risk:** the marker render costs a whole-document render per page. Needs a Full Manual qualification, which is outside this read-only task.

## D7. English RST capture (§M/§N)

For one English save with en, vi and fr:
1. `SourceInventory.classify` (`livehtml/source_inventory.py:95–105`) reads and SHA-256-hashes the file under a stable identity.
2. `LiveSnapshots.begin` (`source_snapshots.py:121–139`) runs `MihrRepository.stage(code, sources)` once **per language**: `git add --all` over the same English tree into a per-language index (`mihr_repository.py:343`), so Git stats and hashes the same files N times.
3. Each language's English renderer re-reads the file (`prewarmed_sphinx.py:1036`). At startup each renderer reads every English source (`_english_captures`, `:827`, 26 lines, plus `_capture_is_current`, 7), keeping N in-memory copies tied to the renderer's lifetime.

**Immediate (HIGH):** `source_snapshots.read_stable` (11 lines) is a pass-through to `catalogue_capture.read`. Callers: `source_snapshots.py:137` and `tests/translations/test_catalogue_capture.py`. Call `catalogue_capture.read` directly.

**Architecture (step 4, INVESTIGATE):**
- The watcher already reads each changed source once (step 1). It should keep that capture (`catalogue_capture.Capture`, not a new store) and send its bytes and signature in the renderer request (`english_edits.publish`).
- The "old" source comes from the last published MIHR Git revision, so it survives a renderer restart (the cause in §M).
- Renderers keep only `doc → source revision`.
- `LiveSnapshots` stages the English tree once per batch and builds each language commit from that tree plus its catalogue blob.

This removes about 45 lines in `prewarmed_sphinx` plus the per-language `git add`. It adds a little in `english_edits`.

**Risk:** `_capture_is_current` encodes Sphinx's read-time rule (clock floor, racy capture). The replacement must prove the Git revision equals what the environment read, by recorded source versions rather than timestamps alone, as §L requires. Tests: `test_mihr_english*`, `test_catalogue_capture`, `test_mihr_repository`, `repository_sessions.py`.

## D1 / D9. Atomic and durable replacement → `common.durability`

`common.durability` owns `sync_fd` and `sync_directory` but has no replace function, so every caller writes its own temp + fsync + `os.replace`:

| Copy | Lines | Durable? |
|---|---|---|
| `compiler_receipt.durable_json` `:139` and `_durable_bytes` `:338` (identical bodies) | 24 | yes |
| `compiler_receipt.fsync_directory` `:353` (alias of `sync_directory`, imported by 13 modules) | 3 | — |
| `smart_mo_compile._atomic_write_bytes` `:820` | 26 | optional |
| `resources/images.atomic_json` `:116` | 11 | yes |
| `search/heading_cache.py:142–148` (inline) | 7 | no |
| `common/build_config.to_json` `:1245` (fixed `.tmp` name: two writers collide) | 6 | no |
| `repeatable_builder._write_text_atomic` `:483` (fixed tmp name) | 10 | no |
| `translations/sphinx_ui.py:75–87` (inline) | 13 | yes |
| `environment_git.write_native_environment` `:171` | 14 | yes |

**Proposal:** add one `replace_file(path, data, *, durable=True, mode=None)` to `common.durability`, about 25 lines. It is not a new module, and each caller keeps its own policy through `durable=`.

`durable_json` stays as a two-line JSON encoder in `compiler_receipt`, or moves next to `canonical_json`. Its other users (`document_removals`, `fragment_owners`, `environment_authority`, `pending_invalidations`, `search/index_builder`) stop needing `compiler_receipt`, or `mihr_english`, `mihr_authoritative`, `mihr_multi_render` for `fsync_directory`. That removes heavy import edges noted in the step-1 review.

**Out of scope for D1** (they publish through a hook or need version checks): `index_builder.write_index` (gzip + publish hook), `po_catalog.write_po_atomic` (`dump_po`), and `images.copy` (`copy2`).

**Risk:**
- Byte content must stay identical, including the trailing newline and the `ensure_ascii` choice.
- The fixed temp names in `build_config` and `repeatable_builder` would become `mkstemp` names; check that `.gitignore` and cleanup globs don't rely on the old suffix.

**Tests:** `test_durability.py` (with `BF_DURABILITY_TRACE` counts: sync counts per save must not rise), the REPEAT process-kill tests (13), the compiler receipt kill tests.

## D2. Stage, then version-checked publish

Three near-identical pairs:
- `mihr_english._stage`/`_replace` (`:152–164`, 13 lines)
- `mihr_multi_render._write_stage`/`_publish` (`:243–256`, 14 lines)
- `incremental_compiler._staged_file` (`:103`)

`mihr_english` already imports `NativeIndexUpdate` from `mihr_multi_render`, so it should use the same pair (about 13 lines; the profile span is optional). With D5, `mihr_fragment.publish_page` and `mihr_authoritative._write_owned` also go.

**Risk:** `_publish` also checks the device (`st_dev`), which the English copy does not. Adopting it tightens the English path. Tests: `test_mihr_english`, `test_mihr_edit_pins`.

## D3. File identity stamp

The same `[st_dev, st_ino, st_size, st_mtime_ns, st_ctime_ns]` is built in 14 places:

`catalogue_capture.py:118`, `mihr_reconciliation.py:51`, `compiler_receipt.py:122`, `prewarmed_sphinx.py:116`, `sphinx_ui.py:44`, `source_inventory.py:20`, `environment_git.py:168`, `images.py:88`, `managed_sphinx_hook.py:158`, `heading_cache.py:61`, `warm_start.py:45`, `reload_response.py:80`, and `i18n_shards.py:160` (a 4-field variant). `mihr_keys.FileVersion` names the fields.

**Proposal:** `catalogue_capture` (the stable-read owner) exposes `identity(info)` and keeps `signature(path)`. `mihr_reconciliation._version` becomes public (`version(path)`), built on it, so the 9 private imports become public ones. About 35 lines.

**Risk:**
- Stored stamps are JSON lists and in-memory ones are tuples, and `list != tuple`. Each storage boundary must keep its container type (`list(identity(...))`).
- Missing-file and symlink handling differ per caller (`_previous_version` returns None; `prewarmed._signature` refuses links). Keep those wrappers and replace only the tuple construction.

**Tests:** `test_catalogue_capture`, `test_watcher`, `test_damaged_environment_native`, receipt tests.

## D4. Canonical JSON

`private_git.canonical_json` (`:44`) is byte-identical to `compiler_receipt._compact_json(..., sort_keys=True)` (`:113`, used at `:141` and `:279`). `COMPACT_JSON_SEPARATORS` is defined 4 times (`private_git.py:30`, `heading_cache.py:26`, `watcher.py:122`, `http_names.py:73`), and `(',', ':')` is written literally in `semantic_identity.py:16`, `compiler_receipt.py:679`, `mihr_markers.py:99` and `build_config.py:387`.

**Proposal:** one encoder, `private_git.canonical_json`, plus one separators constant in `common.constants`.

**Do not merge these** (their bytes are persisted with different options, and merging would change stored hashes):
- `build_config._fingerprint` (`ensure_ascii=False`)
- `repeatable_json._dumps` (`ensure_ascii=False`, a stored format)
- `compiler_receipt.search_fingerprint` (unsorted, field order)

About 12 lines; HIGH.

## D8. Locks

**Managed build-root `.lock`.** The same `os.open(O_CREAT|O_RDWR|O_NOFOLLOW, LOCK_FILE_MODE)` + `flock(LOCK_EX)` sequence appears at `legacy_preparation.py:223`, `prepared_tree.py:191` and `:306`, `heading_cache.py:73`, and `watcher.lock` (`:202`).

`images.py:191` and `static_assets.py:165` take the same lock with `Path.open('a')`, which **follows a symbolic link**. That is a correctness gap the other copies close.

`watcher.lock` is imported upward by `resources/managed_command.py:78` and by `prewarmed_sphinx.py:547,897,931`, which pulls a 1,710-line module into translations.

**Proposal:** move `lock` to `resources.prepared_tree` (which owns `managed_root`), and have all seven sites use it. About 25 lines.

**Language lock.** `smart_mo_compile.py:2065` flocks `cfg.lock_path` itself: no link check, no wait log. `pending_invalidations.render_lock` (`:210`) locks the same file. Use `render_lock` in `smart_mo_compile`; it must not nest, which is already documented. HIGH.

**Keep as they are:** `private_git.owned_lock` (private-mode repository files) and the `serving.NativeSnapshot` owner flocks (a liveness marker, a different purpose).

**Tests:** `test_managed_command`, resources tests, `test_pending_invalidations`.

## D10. Git command execution

There is a single runner already: `git_commands.run_git`. `mihr_repository._git` (`:176`) and `environment_git._git` (`:235`) are one-line config adapters.

`git_commands` (63 lines) and `private_git` (132 lines) split one responsibility over two modules. Merge `git_commands` into `private_git` (about 10 lines of headers and imports; LOW).

Leave these alone:
- `resources/images.py:36` and `reduced_manual/fixture.py:366` query the user's checkout, a different responsibility; the sanitized environment would be wrong there.
- `update_po.run_git` and `make_update.run_git` are upstream.

## D11. PO I/O

There is one parser and writer. Four modules import `sphinx_intl.catalog.load_po` directly instead of through `common.po_catalog`: `search/po_parser.py:16`, `file_translation_progress.py:9`, `smart_mo_compile.py:443`, `sphinx_ui.py`. It is the same function, so redirecting the imports is behaviour-neutral (about 5 lines).

`search/po_parser.py` (50 lines) and `po_watcher._load_po_snapshot` serve catalogue-based Find, which §O 12 retires after qualification. Remove them then.

`po_delta` (Babel, allowed) and `repeatable_extract` (builds a `Catalog`; no file I/O) conform.

## D12. Repository maintenance

The owner is `MihrRepository`, but there are two policies with two triggers:
- `compact` (loose objects, `:496`) is called from `LiveSnapshots._compact` after every persisted snapshot (`source_snapshots.py:188,194`).
- `merge_small_packs` is called through `EnvironmentGit.compact` (`environment_git.py:855`) from the watcher after each batch, gated by `BF_LIVEHTML_ENVIRONMENT_GIT_COMPACT`.

**Proposal:** one `MihrRepository` session-maintenance call (loose repack, then small-pack merge) from one trigger (the watcher's `after_batch`). About 20 lines and possibly one switch.

**Risk:** the lock-contention fix in `compact` (shared-lock pre-check) must be kept. Tests: `test_mihr_repository`, `repository_sessions.py`.

## D13. Duplicated constants and validators (with cross-group-items.md)

| Item | Copies | Fix |
|---|---|---|
| `MS_PER_SECOND` | 8 (`common/utils`, `serving`, `watcher`, `source_snapshots`, `mihr_repository`, `mihr_keys`, `private_git`, `pending_invalidations`) | one in `common.constants` |
| `LOCK_FILE_MODE` | 3 | one constant |
| `DOCTREE_SUFFIX` / `_DOCTREE_SUFFIX` | 5 | one constant |
| `_MO_SUFFIX` | 2 | one constant |
| `_HTML_SUFFIX` | 2 | one constant |
| `_TRANSLATED` | 3 | one constant |
| `_LOCK_SUFFIX` | 2 | one constant |
| `_JSON_SUFFIX` | 2 | one constant |
| `BUILDINFO_FILENAME` | 2 | one constant |
| `ENVIRONMENT_PICKLE` / `_ENVIRONMENT` | 3 | one constant |
| `JSON_INDENT` | 2 | one constant |

Validators:
- Slug safety is implemented 3 times: `compiler_receipt.safe_slug` (`:129`), `pending_invalidations.py:38–50` (same two constant sets), and `document_removals.safe_parts`. `pending_invalidations` should call `safe_slug`.
- Language-code patterns are implemented 5 times with different rules: `images.LANG`, `generated_assets.LANG`, `mihr_repository.LANGUAGE` (lowercase only), `sphinx_ui.LANGUAGE_CODE`, `pending_invalidations._LANGUAGE_PATTERN`. Agree on one rule: INVESTIGATE, since the lowercase-only rule in the repository is deliberate for ref names.

Ownership oddities:
- Production manifest I/O (`load_manifest`/`save_manifest`) lives in `resources/legacy_preparation.py` and is imported by `watcher`, `warm_start`, `sphinx_documents`, `prepared_tree`, `managed_sphinx_hook` and `sphinx_static_assets`. Production code depends on a module named "legacy". Move the two functions next to `atomic_json`; the inventory agent should classify the rest of `legacy_*`.
- `guard()` exists twice (`legacy_preparation.py:50`, `generated_assets.py:104`) and `marked_root()` twice (`legacy_acceptance.py:40`, `watcher.py:194`). Most of these are preview or acceptance modules; leave them to the inventory agent.

About 40 lines in total; HIGH.

## Change discovery

The layers have distinct roles and mostly reuse each other already:
- `warm_start.inputs` feeds `SourceInventory` its start signatures (`watcher.py:1555,1622`).
- `tracked_documents._source_delta` and `i18n_shards._source_event_outdated` are the Sphinx-side mapping.

One duplicate remains: `search/heading_cache` stats the whole RST tree with its own signatures (`:61`) on each startup scan. It could take the `warm_start` signatures as `SourceInventory` does. LOW, about 10 lines, plus one fewer full-tree stat pass at startup.

## Suggested order

1. HIGH merges, behaviour-neutral: D4, D8, D11 imports, D13, `read_stable`.
2. D1 together with D9 and D2 (durability), checked by the trace counts.
3. D3 (identity stamps).
4. Owner decision on D5, then D6.
5. D7 and D12 as part of step 4 (architecture).
