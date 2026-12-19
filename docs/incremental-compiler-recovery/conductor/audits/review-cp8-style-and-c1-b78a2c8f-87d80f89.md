# Independent review: b78a2c8f8 (CP8 step 1, style) and 87d80f89d (CP8 C1, removals)

Reviewer: independent thread, read-only. Date: 2026-12-19.

**How I checked.** I worked from `git show` and `git grep` on the device, plus AST scripts (system python 3.10) run on a `git archive` export of 87d80f89d. The export was in `$HOME/rv` and has been removed. Pytest cannot run here, so the suite results are the agent's, not mine.

**What I checked.**
- Whether the removed code was reachable through hooks, dynamic imports, subprocess entry points or config.
- Whether the 39 deleted tests covered only deleted code.
- The magic-literal, enum-grouping and named-boolean rules.
- Abstraction added for its own sake.

## Verdict

- **C1 removal is clean.** Nothing removed is reachable through a Sphinx hook, dynamic import, subprocess entry point, Makefile, conf.py tag, shell script or tool config. The four helpers moved into `prepared_tree` are AST-identical to the originals.
- **Three deleted tests took live coverage with them.** They tested production code that survives, and no other test covers that code (§2). I also found a stale durability justification (§1.3).
- **The style commit has no correctness regressions in the spots I sampled.** It adds a lot of structure, though. There are 122 new enum/NamedTuple classes, 162 new helper functions and 260 added `.value` calls. Some of it duplicates itself (§4). C5 can remove that without undoing the rules.

## 1. 87d80f89d: was anything removed still reachable?

### 1.1 Removed modules and symbols: no live references

I grepped 87d80f89d for every removed module and symbol. That covered code, tests, Makefile, `manual/conf.py`, `*.sh`, `*.json`, `*.toml`, `.cursor`, and the reviewer-pack scripts under `docs/`. The symbols included:
- `legacy_acceptance`, `direct_urls`, `sphinx_guard`, `sphinx_static_guard`, `legacy_sphinx_hook`, `shared_manual_guard_preview`, `legacy_preparation`, `legacy_command`;
- `resources-preview`, `run_preview`, `MANUAL_GUARD`, tag `shared_stage5`;
- `BF_STAGE7_SECTION_DIRTY`, `BF_LIVEHTML_ENVIRONMENT_GIT_COMPACT`;
- `split_hint_group`, `dirty_search_sources`, `_touch_rsts_for_msgids`, `Binding`, `StaleBinding`, `ReportKey`, `current_branch`, `BRANCH`, and the preview `prepare`/`main` of `images`, `static_assets` and `generated_assets`.

The only hits left are the CP8 analysis reports and LEDGER, which are history.

The paths that matter at runtime:
- **Sphinx hooks.** `conf.py:702-712` now appends only `shared_stage5d_guard_preview` and `shared_stage6_document_preview` (tags `shared_stage5d`, `shared_stage6`), and `shared_stage5_native` stays for the native generated-asset worker. `mihr_authoritative._PreviewExtension` dropped `MANUAL_GUARD`, and `_MANAGED_LISTENERS` dropped `resources.legacy_sphinx_hook`. These now match `conf.py`.
- **Old preview environments.** An environment pickled with `shared_manual_guard_preview` (preview roots only) will now hit Sphinx's "extensions changed" path and rebuild. That is acceptable, and CP8 analysis F4 already records it.
- **Subprocess entry points.** `launcher.py:438-447`, `LauncherCommand.RESOURCES_PREVIEW` and the Makefile target were removed together. No `python -m resources.<removed>` remains anywhere.
- **Render tags.** One `sphinx_ui.RENDER_TAGS` now replaces three copies (watcher, managed_command, prewarmed_sphinx). The values are the same as before.
- **Moved helpers.** `load_manifest`, `save_manifest`, `sync_shared` and `image_links` in `prepared_tree.py` have the same AST as the `legacy_preparation` originals.
- **Removed switches.** `BF_STAGE7_SECTION_DIRTY` had no setter. With `BF_LIVEHTML_ENVIRONMENT_GIT_COMPACT` gone, compaction now always runs when environment Git is on (`watcher.py:1622`). Nothing in the repository sets it, so this only affects someone who set it by hand. One line in the upgrade notes would cover it.

### 1.2 Partial leftovers (small)

| Where | What |
| --- | --- |
| `tools/translations/compiler_keys.py` (ReceiptField) | `MO_SHARDS` was removed as "unused", but the receipt still writes the field as a bare keyword: `compiler_receipt.py:636 mo_shards=...`. The tests read `'mo_shards'` too. The member was unused because the writer bypassed it, so it should have been used rather than deleted. Every sibling receipt field goes through `ReceiptField`. |
| `tools/incremental_build/document_removals.py` (`LifecycleAppAttr.OWNERS` removed) | `app._managed_document_owners` is still a bare literal at lines 126 and 199, next to `LifecycleAppAttr.REMOVALS`/`ADDITIONS`, which use the enum. It should either use the enum or be listed under the "attribute names keep plain strings" policy. Right now the policy is applied inconsistently. |
| `tools/resources/prepared_tree.py:31` | The production managed root is still called `build-resource-preview-independent`. "Preview" is now misleading, though renaming it would move existing roots, so leave it as documented debt. |

### 1.3 Stale durability justification (medium)

`tests/translations/test_durability.py:115` justifies `images.atomic_copy` with "prepare() syncs the shared folder once after all copies". The `atomic_copy` docstring (`images.py:65-71`) says the same and points at `:func:prepare`. That `prepare` was the preview one, and C1 removed it; it was the code that called `sync_directory(shared)` (old `images.py:222`). The production path, `prepared_tree.sync_shared` → `atomic_copy`, never syncs the directories the copies are renamed into. `prepared_tree.py` has no `sync_directory` call at all, and `atomic_json` syncs only the manifest's own directory.

In practice the risk is low. `sync_shared` re-checks `[sig, signature(target)]` before reusing a copy, so a lost rename is copied again. Still, the durability catalogue now justifies production code with a function that no longer exists, and that catalogue is the guard from the durability review series. Do one of these:
- add `sync_directory` for each touched directory at the end of `sync_shared`; or
- reword both the catalogue entry and the docstring to "reuse is re-verified by signature, so an unsynced rename is copied again".

## 2. The 39 deleted tests

Count confirmed: 39 `def test_*` removed:
- 35 in nine whole files under `tests/resources/`;
- 4 in `test_mihr_markers.py`, for `Binding`.

`test_mihr_markers` had nothing left to exercise once `Binding` and `StaleBinding` were removed. `MarkerLeak` stays live through `assert_unmarked` (`mihr_markers.py:157`), which `extract` calls.

Six files only tested removed modules: `test_direct_urls`, `test_sphinx_guard`, `test_sphinx_static_guard`, `test_legacy_acceptance`, `test_legacy_preparation` and `test_legacy_command`. Removing them is fine.

**Three deleted files also tested production helpers that survive.** They called the preview `prepare()`, but the assertions exercised shared library code that production still runs through `prepared_tree.prepare`:

| Deleted test | Surviving production behaviour it covered | Still covered elsewhere? |
| --- | --- | --- |
| `test_images.test_collision_and_production_guard` | `images.inventory` raises on case-folded name collisions (`images.py:51-54`, "Ambiguous asset name") and on source symlinks (`:47-48`); used by `prepared_tree.py:343` | **No.** No test at 87d80f89d triggers "Ambiguous asset name" or "Source symlink". |
| `test_images.test_aliased_repository_path` | Preparation through a symlinked repository path, and override, then removal, back to a link | No equivalent found in `test_prepared_tree.py` or `test_watcher.py`. |
| `test_static_assets.test_cold_warm_override_removal` | `static_assets.collect` excludes generated and template files (`translations.js`, `*.jinja`) from the shared tree (`is_generated_or_template`, `:44-46`), plus the case-collision check in `collect` (`:37-38`) | Probably only indirectly (`test_sphinx_static_assets` checks that vi has its own `translations.js`). There is no direct test of the exclusion or the collision. |

`test_generated_assets` tested the preview-only `prepare`/`REQUIRED`; `REQUIRED` now lives in `sphinx_static_assets` and is still used by `test_sphinx_static_assets.py:30`. Nothing was lost there.

**Fix:** add three small unit tests on the surviving functions, not the deleted preview:
1. `images.inventory(root, flatten=True)` with `a.png` and `nested/A.png` raises `ValueError`, and a symlink source raises.
2. `static_assets.collect([pkg])` leaves out `translations.js` and `x.js.jinja`, and raises on a case collision.
3. `prepared_tree.prepare` through an aliased repository path, with override, then removal, back to a link.

## 3. Coding-standard checks on the two commits

### 3.1 Magic literals still present (after b78a2c8f8)

| Where | Literal | Should be |
| --- | --- | --- |
| `compiler_receipt.py:636` | `mo_shards=` keyword | `ReceiptField.MO_SHARDS` (see §1.2) |
| `document_removals.py:126, 199` | `'_managed_document_owners'` attribute | `LifecycleAppAttr.OWNERS`, or the stated plain-string policy |
| `mihr_markers.py:45` | `TOKEN = re.compile(r'ZXMIHR_[0-9A-F]{8}_QXZ…')` | Build it from `TOKEN_PREFIX`/`TOKEN_SUFFIX` (lines 43-44) and a named `TOKEN_HEX_DIGITS = 8`, which `make_token` (`:70`, `[:8]`) also uses. As written, the prefix, suffix and length live in three places. |
| `repeatable_builder.py:167` vs `mihr_authoritative.py:131` | The same config value is read two ways: `getattr(app.config, RepeatableConf.IS_CHECK.value)` and `app.config.is_check_repeatable` | Use one form. Plain attribute access is clearer, and the enum is still used to register the value. 36 `getattr(x, Enum.MEMBER.value)` calls were added across the branch. |

### 3.2 Enum grouping: the same concept defined twice

The commit grouped constants into enums as asked, but several groups are now duplicated, so one concept has two enums. These are the real duplicates (same meaning, not just the same word):

| Concept | Enums | Fix |
| --- | --- | --- |
| Resource preparation report | `ResourceReport` (`watcher.py:148`, 12 members) and `PreparationReport` (`prepared_tree.py:70`): `producer`, `languages`, `publication`, `per_language`, `shared`, `reload_languages`, `generated_static`, … | One enum in `resource_names`. The watcher reads the report that `prepared_tree` writes. |
| Serving RPC operations | `_ServingCall` (`mihr_multi_render.py:75`: `commit`, `native_begin`) and `ServingOperation` (`serving.py:62`) | Use `ServingOperation`. |
| Live commands | `LiveCommand` (`watcher.py:53`: `livehtml`, `liveall`) and `LauncherCommand` (`launcher_command.py:18-19`) | Use `LauncherCommand`. |
| Toctree keys | `_ToctreeKey` defined twice (`repeatable_extract.py:57`, `sidebar_cache.py:46`) | One shared definition. |
| CLI flags | `SavedOption` (`serve_docs.py:1271`), `AutobuildOption` and `ToolOption` (`build_commands.py:66, 96`). `'--port'` appears three times, twice in the same module. | One `CliOption` enum. |
| Physical-path skip count | `GeneratedStaticReport.PHYSICAL_PATHS_SKIPPED` (`prepared_tree.py:62`) and `WorkerReceipt.PHYSICAL_PATHS_SKIPPED` (`sphinx_static_assets.py:72`) | The worker receipt flows into the report, so use one name. |
| Config inputs vs projection fields | `ConfigInput` vs `InvocationField`/`RuntimeField` (`build_config.py:162-259`: `languages`, `build_root`, `builder`, `domain`, `live`, `jobs`, `server`, …) | The projections copy inputs by name, so one enum plus per-projection member sets would do. |

### 3.3 Named booleans

The named-boolean rewrites I sampled keep short-circuit behaviour: a guard clause returns before the later boolean is computed (`native_index_entries.restore`, `heading_cache.cached_sections`, `environment_authority.completed_pin`, `i18n_shards._source_event_outdated`, `prewarmed_sphinx._work`, where `_signature` returns `None` for a missing file).

One minor change in behaviour: in `sphinx_static_assets.py` (the actual-static worker entry), `is_expected_input` now always runs `physical_file.resolve()` and `language_codes([code])`. The old `or` chain only reached them after the scratch checks passed. So a wrong scratch combined with an invalid code now raises `ValueError` from `language_codes` instead of `RuntimeError('Unexpected actual-static scratch scope')`. It is harmless, but should be put back in order (`if not is_owned_scratch: raise …` first), as was already done for `_supported` and `_chain_matches`.

## 4. Abstraction added for its own sake (for C5)

Measured on 87d80f89d with AST counts:

1. **122 new enum/NamedTuple classes, 162 new helper functions, and 260 added `.value` calls (5 removed).**
   - 29 helpers are single-use, one-statement predicates. Examples: `_is_offset` and `_is_index` (`fragments.py:35-40`), `_has_plural_id` (`po_parser.py:36`), `_writes_files` (`repeatable_builder.py:161`), `_read_after` (`mihr_authoritative.py:398`), `_advances_generation` (`serving.py:213`).
   - The .cursor rule allows "boolean variables and helper functions", but a single-use one-line predicate is better as a named local boolean at the call site.
   - Many enums are single-file, with each member used once: 25 classes have `member_refs ≤ members` and one file. Examples: `PkillSignal` (`launcher.py:80`), `LogMethod` (`utils.py:18`), `ReceiptPhase` (`render_acknowledgement.py:33`), `_SavedNode` (`sidebar_cache.py:49`), `FrozenKey` (`native_index_entries.py:57`), `PostBuildField`, `_ObjectCount`, `CaptureCount`.
   - These meet the letter of the rule, but a two-member enum used once in one function costs more to read than a module constant. For C5, keep enums where a value crosses a module or storage boundary, and fold the rest into module constants.
2. **Dataclass plus field-name enum for the same record.** `NativeBaseline` (`mihr_keys.py:175`) is a frozen dataclass, and it also has `BaselineKey` (`:155`). `BaselineKey` is used only inside `to_dict`/`from_dict`. `dataclasses.asdict` and `cls(**{f.name: data[f.name] for f in fields(cls)})` would do the same and remove one class. `NativeArtifacts` (`:166`) partly duplicates `NativeBaseline` too: `index` and `qa`.
3. **Unused enum members.**
   - `EnglishStage` (`mihr_keys.py:84`): 5 of 6 members are never named. It is used through iteration (`frozenset(EnglishStage)`, `prewarmed_sphinx.py:699`) and through a one-letter alias, `S = EnglishStage` (`mihr_english.py:59`).
   - The alias hides the enum's name at every use (`S.TREE`, `S.PAGE`, …) and should go.
   - `_PreviewExtension.DOCUMENT` and all four `_SphinxExtension` members (`mihr_authoritative.py:34-48`) are only used through `frozenset(...)`. Plain `frozenset` constants would be simpler.
4. **`.value` everywhere for pickled payloads.** Writers use `.value` keys (`smart_mo_compile.py:1747-1778`, `incremental_compiler.py:157`), while readers index with the members (`:862-890`). This works because `CacheKey` is a `(str, Enum)` (`compiler_keys.py:26`), but correctness now depends on every writer remembering `.value`. A forgotten one puts an enum object into a pickle, which ties the pickle to the class path. No test guards this. Add one test that loads each pickled payload (tier cache, recovery cache) and asserts `type(key) is str` for every key. That is cheaper than reviewing 260 call sites.
5. **Thin naming helpers in `resource_names.py:40-53`.** `resource_key(kind, name)` returns `kind + '/' + name`, and `split_languages` is one `replace().split()`. They are fine if they have several callers; check in C5 that each has more than one.

## 5. Recommended actions

1. Add the three coverage-restoring unit tests (§2).
2. Fix the durability justification for `atomic_copy`: either sync, or reword to "re-verified by signature" (§1.3).
3. Use `ReceiptField.MO_SHARDS` at `compiler_receipt.py:636`. Apply the attribute-name policy consistently in `document_removals` (§1.2).
4. Restore the guard order in the actual-static worker check (§3.3).
5. For C5, in order of payoff:
   - merge the duplicate enums in §3.2;
   - drop `BaselineKey` in favour of the dataclass;
   - remove the `S` alias;
   - add the plain-key pickle test;
   - fold single-file, single-use enums and one-line single-use predicates back into module constants and local booleans.
