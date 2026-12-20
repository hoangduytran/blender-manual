# CP8 — Oversized modules and unnecessary complexity (READ-ONLY analysis at b78a2c8f8)

> **Superseded in part (CP8 M10, 2026-12-20).** This is the analysis at b78a2c8f8, kept as history. The state after C1 to
> M4 is in `../CODE-CONSOLIDATION-REPORT.md` §5. The remaining module splits (C5f, C5g) are deferred
> (`../DEFERRED-MAINTENANCE.md`).

Scope: ten modules, 11,613 physical lines in total. Function lengths and nesting depths were measured with an AST walk (`/private/tmp/claude-501/s/796286061145/scratchpad/cp8/fnlist.py`). Line counts are physical lines, as in `metrics-b78a2c8f8.json`.

| Module | b78a2c8f8 | 6fa364710 | merge base a6c2c2b34 | origin/main | Verdict |
|---|---|---|---|---|---|
| tools/translations/smart_mo_compile.py | 2303 | 2276 | 2104 | — | Keep as one module. Merge the duplicated tier-4 tail. |
| tools/livehtml/watcher.py | 1710 | 1469 | — | — | **Decompose**: geometry and lock helpers go to `resources/`, environment-Git upkeep goes to `environment_authority`, and `run_live`, `process` and `build` are split into methods. |
| tools/serve_docs.py | 1672 | 1548 | 1207 | 893 | **Keep as it is.** Most long functions are inherited, and main has since restructured search (`common/search_hook.py`). |
| tools/common/build_config.py | 1457 | 1244 | 1047 | 962 | Keep. Absorb the LiveHTML mode resolution and remove one stray helper. |
| tools/translations/prewarmed_sphinx.py | 1064 | 940 | — | — | Keep the file. Remove the duplicated Sphinx bootstrap and split `_work` and `_child`. |
| tools/translations/environment_git.py | 890 | 771 | — | — | Keep. Remove the transitional per-language migration. |
| tools/translations/mihr_multi_render.py | 800 | 686 | — | — | Keep. Fix the duplicate enum and the private imports. |
| tools/translations/compiler_receipt.py | 707 | 564 | — | — | Keep. Remove the duplicate atomic writers. |
| tools/translations/mihr_repository.py | 583 | 508 | — | — | **Keep as it is.** |
| tools/translations/pending_invalidations.py | 427 | 345 | — | — | Keep. Reuse `safe_slug`. |

Some growth from 6fa364710 to b78a2c8f8 comes from the style step (StrEnum and constant blocks): watcher +241, build_config +213, compiler_receipt +143. This is declaration overhead, not logic. Several of those enums duplicate existing owners; they are listed in `cross-group-items.md` and are not repeated here.

---

## 1. tools/livehtml/watcher.py (1710 lines)

**Responsibilities**
| Lines | Responsibility | Correct owner |
|---|---|---|
| 51–171 | Constants, enums, local switch names | Partly duplicates (see W7) |
| 174–220 | Generic file `lock`, `marked_root`, `session` | `resources/prepared_tree.py`, which owns `managed_root` and `MARKER` |
| 224–321 | `Routing` of watched paths | watcher (correct) |
| 324–508 | Image geometry (`image_size`, `geometry_*`, `image_state`, `startup_geometry`, `save_geometry_changes`, `image_delta`, `affected_documents`) | `resources/images.py`, which owns `inventory`/`signature` |
| 511–600 | `EventStream` (watchfiles thread) | watcher |
| 612–958 | `Coordinator`: batch state machine | watcher |
| 987–1367 | `LanguageRenders`: per-language render, prime, Find publication | watcher |
| 1369–1710 | `run_live`: mode validation, session setup, environment-Git upkeep closures, startup, serve loop, shutdown | split, see W3–W5 |

**Long functions:** `Coordinator.process` 270 lines (nest 5), `LanguageRenders.build` 226 (nest 6), `run_live` 342 (nest 7).

**Findings**

- **W1 — circular dependency: geometry and lock live in the watcher. HIGH, about 230 lines move, 0 net.**
  - `resources/managed_command.py:78` imports `GEOMETRY, lock, startup_geometry` from the watcher.
  - `resources/prepared_tree.py:406` and `resources/sphinx_static_assets.py:456` import `session` from it.
  - `translations/prewarmed_sphinx.py:547,897,931` import `lock` from it.
  - The watcher in turn imports `resources.prepared_tree` and `resources.images` at the top.
  - The result is a resources ↔ livehtml cycle, hidden by lazy imports. The renderer worker also imports a 1,700-line module for a 6-line lock.
  - Proposal: move lines 324–508 into `resources/images.py`, and `lock`, `marked_root`, `_locked_session` and `session` (189–220) into `resources/prepared_tree.py`. No new module.
  - Risk: import paths only. Diagnostic harnesses that monkeypatch `livehtml.watcher.lock` need updating.
  - Tests: `tests/livehtml/test_watcher.py` (geometry), `tests/incremental/test_compiler_receipt.py`, `tests/translations/test_incremental_compiler_native.py`.
- **W2 — environment-Git upkeep is written as `run_live` closures. HIGH, about 95 lines move from 1414–1505.**
  - `retain_environment_git`, `compact_environment_git_in_background`, `compact_environment_git` and `bootstrap_environment_git` re-derive `ShardRunConfig`, read the pin and choose between `store_for_pin` and `for_language`.
  - This is the same decision as `environment_authority.read_pin`/`store_for_pin`, which already owns `record_completed`, `protected_revisions` and `report_bootstrap_failure`. The "store for this language" choice is written twice (1459 and 1480).
  - Proposal: make these module functions of `translations/environment_authority.py`, with `(config, code, *, startup)` arguments. The watcher keeps only the background-thread start.
  - Benefit: they become unit-testable. Today no test exercises `bootstrap_environment_git` directly.
  - Risk: the bootstrap failure reporting and startup retention order are part of recovery. Keep the order exactly.
- **W3 — leftover aliases from extracting `LanguageRenders`. HIGH, about 6 lines.**
  - Lines 1531–1534 rebind `invalidate_warm, prime, build, publish_search, compiled_includes, asset_checksums, needs_prime, baseline_due` from `renders`.
  - `refresh_checksums` (1507–1520) writes into `renders.asset_checksums` from outside. It belongs as a `LanguageRenders` method.
- **W4 — LiveHTML mode resolution is scattered. MEDIUM, about 25 lines here and about 15 elsewhere.**
  - `run_live` 1376–1395 reads six switches and checks six compatibility rules.
  - The same switches are read again in other places: `english_edits.enabled` (`livehtml/english_edits.py:50`), `mihr_reconciliation.multidoc_enabled` (4 flags, :41), `incremental_compiler._recovery_enabled` (:251, plus :335), and `compiler_receipt.Receipt.__init__` (`ENV_LIVEHTML_MIHR`, `ENV_MIHR_MULTIDOC`).
  - Owner: `common.build_config.ManagedBuildOptions` (612–634), which already resolves `managed`, `fast` and `background_search`. Extend it once with `mihr`, `multidoc`, `synchronized`, `dom`, `english`, `recovery` and the validation.
  - Risk: children read the environment, so the flags must stay environment-derived. Only the interpretation is centralised.
  - Coordinate with cp8-switches.
- **W5 — `Coordinator.process` (270 lines) mixes four responsibilities.**
  - Event classification: 690–733.
  - Resource publication: 745–816. This is a self-contained ~70-line block that should be a method `_publish_resources(b, modifications, retrying)`.
  - Language plan and run: 817–902.
  - Search and serving commit: 903–946.
  - Extracting methods (not modules) removes the nest-5 depth. **MEDIUM**, about 0 net lines.
  - Dead in production: the `reload` callback (`self.reload`, 620/747/791). Only `tests/livehtml/test_watcher.py:45` passes it, and `run_live:1625` never does. Its branch and the `self.reload is None` guard can go once that fixture uses the marker path: about 6 lines. MEDIUM, because the main test fixture must change.
  - The `ENV_PARALLEL_LANGUAGES` path (886–902, CP-4 opt-in) has its own run/finish/failure ordering. It is a second execution path for catalogue-only batches; cp8-switches should decide whether it is kept. It is about 18 lines plus the `run`/`finish` closures, which the sequential path also needs.
- **W6 — `LanguageRenders.build` (226 lines, nest 6) mixes decisions.**
  - It covers: duplicate PO suppression; catalogue compile decision (warm `IncrementalCompiler` or `smart_mo` child); environment flag assembly; four render strategies (prewarmed, English edit of English, English edit of a translation, native with two retries); baseline bookkeeping; Find decision.
  - The four strategies are the "one adaptive rendering selector" the owner asks for, but here they are inline `if` chains over `status is None`. Extract `_compile_catalogue` (1132–1170), `_render_env` (1121–1191) and `_render` (strategy selection, 1193–1290) as methods.
  - The three native retries (1263–1282) are nearly identical `render(... self.run_child ...)` calls that differ only in popped keys and `require_complete`. Write them as one loop over retry reasons.
  - **MEDIUM**, about −20 lines. Tests: `tests/livehtml/test_language_renders.py`, which exists exactly for this unit.
- **W7 — duplicated local declarations.** `ENV_BACKGROUND_SEARCH` (125) duplicates `BuildSwitchEnv.LIVEHTML_BACKGROUND_SEARCH`. `ENV_FLAG_OFF`, `MS_PER_SECOND` and `COMPACT_JSON_SEPARATORS` are local copies. `RENDER_TAGS` (134) equals `prewarmed_sphinx._RENDER_TAGS` (47). `LiveCommand` and `ResourceReport` are already listed in cross-group-items. HIGH, about 8 lines.

**Decomposition:** W1 and W2 move code to existing owners. W5 and W6 are method extractions inside the watcher. Do not create a new `livehtml` module for any of them. After W1 and W2 the watcher is about 1,380 lines with one responsibility: watching, batching and rendering languages.

---

## 2. tools/translations/smart_mo_compile.py (2303 lines)

**Responsibilities:**
- Module docstring: 3–238, a 235-line design essay.
- `ShardRunConfig`: 308–433. This is a per-language view with 20 pass-through properties.
- PO→location resolution: 460–641.
- Snapshot/RST touch: 661–813. Active only when `no_touch_rst` is off, which is the conventional sphinx-autobuild path. **Keep.**
- Atomic write and cache I/O: 820–942.
- Shard construction and emission: 965–1304.
- Partial-index maintenance: 1337–1638.
- CLI: 1645–1711.
- Tier engine: 1714–2297.

**Long functions:** `_shard_tier4_partial_run` 125, `_shard_locked_body_impl` 93, `_shard_tier4_run` 81, `_resolve_location` 76. All but `_shard_locked_body_impl` were already this long at the merge base.

- **S1 — duplicated tier-4 commit tail. HIGH, about −35 lines.**
  - 1919–1960 (partial) and 2023–2043 (full) run the same sequence: `_delete_stale_global_mo`, `_publish_po_snapshot`, `po_path.stat()`, `_build_shard_cache_payload(...)`, `_write_cache`, then a log.
  - `_log_shard_tier4` and `_log_shard_tier4_partial` (1809–1833) differ only in the word "partial" and two counters.
  - Proposal: one `_commit_tier4(config_record, catalog, source_bytes, hashes, indexes, counts)` and one log function.
  - Risk: ordering is a recovery invariant (snapshot before cache). Keep it.
  - Tests: `tests/translations/test_compiler_receipt_native.py`, `test_gettext_identity_native.py`. `tests/manual_read_audit/sitecustomize.py` patches `_shard_tier4*`, so update the names there.
- **S2 — tier-hit predicates repeat three checks.** `_shard_tier1_hit`, `_shard_tier2_hit` and `_shard_tier3_hit` (1720–1768) all repeat `cache is None` and `shard_lc_dir.is_dir()`, and two of them repeat the `published_includes` check. A single `_cache_usable(cfg, cache)` would remove about 12 lines. HIGH, small.
- **S3 — private API used across modules (with cp8-dependencies).**
  - `incremental_compiler.py` calls 15 private functions of this module (`_build_doc_shard`, `_msgstr_of`, `_write_shard_if_changed`, `_atomic_write_bytes`, …).
  - `search/index_builder.py:306` imports `_read_cache`.
  - The warm compiler is a legitimate second entry into the same shard primitives, not a duplicate algorithm: it patches only the changed documents and verifies the existing bytes first.
  - Proposal: make those primitives public (rename, no move). **HIGH**, 0 lines.
- **S4 — `ShardRunConfig` imports pull in the whole compiler.** About 10 modules import `smart_mo_compile` (2,300 lines plus babel) only for `ShardRunConfig.from_build_config`: watcher, serving, warm_start, prewarmed_sphinx, render_acknowledgement, i18n_shards, index_builder. Its 20 pass-through properties (330–433) are pure indirection over `LanguageBuildConfig`. Moving it into `common.build_config` would invert layering (`published_includes` needs `translations.fragment_owners`). **LOW/INVESTIGATE.** Leave it unless a later step touches all 64 call sites anyway.
- **S5 — stale documentation.** `index_builder.py:122`, `index_loader.py:8` and `update_po.py:35,47` refer to the removed `ConfigRecord` and `ConfPattern`. HIGH, doc-only.
- **Keep** `_purge_stale_environment_pickle` and `_purge_legacy_sidecars`. A build root last built by main's native-gettext build still needs them.
- **Keep** the RST-touch machinery. It serves conventional unmanaged builds.

**Verdict:** keep as one module. Splitting the tier engine from the shard primitives would only create the cross-module surface S3 already shows.

---

## 3. tools/serve_docs.py (1672 lines) — keep as it is

**Responsibilities:**
- Language names and JS snippets: 85–634. The lang switcher (117 lines) and search overlay (335 lines) are inline JS, both present at the merge base.
- `DocsHandler` routing and serving: 730–1190.
- `ThreadedHTTPServer`: 1200–1258.
- Port and process control: 1295–1386.
- `main`: 1399–1668, 270 lines. It was 243 at the merge base and 171 on main.

What the branch added is cohesive: managed page and generation serving, live DOM endpoints, reload listener, and the serving socket (`main` 1645–1668).

origin/main has since moved the search overlay out to `tools/common/search_hook.py` (66 lines). Restructuring this file now would be redone at integration. **Recommendation: no consolidation in CP8.**

Optional nits, HIGH, about 8 lines:
- `_search_index_filename`, `_html_builder_name` and `_default_language` (1590–1592) are aliases left over from the removed conf.py scrape.
- `getattr(self, "stage6_external_watch", False)` (788, 963) reads a class attribute that `main` always sets.

---

## 4. tools/common/build_config.py (1457 lines)

**Responsibilities:**
- Field-name StrEnums: 134–300 (style step, about 170 lines).
- Environment parsing helpers: 320–426.
- Project layout and language detection: 448–604.
- Option groups: 612–714.
- `LanguageBuildConfig`: 722–788.
- `MultiLanguageBuildConfig`: 801–1314. This covers construction, six projections, six one-line fingerprints, the Sphinx values, the snapshot/JSON and `describe`.
- Diffs: 1329–1425.
- Process helpers: 1432–1457.

`from_inputs` is 97 lines, but it is linear (nest 1) and readable. **Keep the module whole**: it is the configuration owner.

- **B1** — `mihr_profiling_enabled` (320–322) has one caller, `translations/mihr_profile.py:11,16`. Move it there. HIGH, about 4 lines; it removes a switch reader from the configuration owner.
- **B2** — absorb the LiveHTML mode resolution into `ManagedBuildOptions` (see W4).
- **B3** — `from_environment` 961–962 still uses the plain keys `"check_repeatable"` and `"pilling_repeatable"`, which is inconsistent with `ConfigInput`. HIGH; already in cross-group-items.
- The six `*_fingerprint` one-liners (1119–1135) could be one `fingerprint(name)`. This is not worth it: they are a readable public API. Leave them.

---

## 5. tools/translations/prewarmed_sphinx.py (1064 lines)

**Responsibilities:**
- Worker protocol helpers: 77–186.
- `PrewarmedRenderer` (parent side): 189–291.
- `_environment_snapshot` (108 lines: fork-serialised environment pickle): 295–402.
- `_atomic_target_page`: 405–439.
- `_child` (96 lines, nest 5): translated render fork.
- `_work` (148 lines, nest 7): warm translated worker.
- English edit renderer: 690–1055. Stage cleanup, `EnglishRenderer`, captures, `_start_english`, `_publish_english_in_fork`, `_work_english`.

- **P1 — duplicated Sphinx bootstrap. HIGH, about −30 lines.**
  - `class PreinitializedSphinx` is defined twice, identically: inside `_work` (569–581) and inside `_start_english` (897–912).
  - The construction-plus-currency check (`fresh_env_used`, `CONFIG_OK`, single thread, `warm_resources` under the lock) is repeated at 583–594 and 913–921.
  - `_work`'s inline input stamping (563–567 and 638–640) is `_EnglishInputs.of/current` (865–884) under another name.
  - Proposal: one `_start_warm(config, root, record, inputs, code, cfg, seed)` used by both workers, with `_EnglishInputs` renamed `_WarmInputs`.
  - Risk: the English check order (`inputs.current()` before the environment status) differs slightly; keep both checks.
  - Tests: `tests/translations/test_prewarmed_*`, plus the English-edit native tests.
- **P2 — `_child` contains four publication strategies.**
  - The strategies: multi-document reconciliation (`mihr_multi_render.reconcile_generation`), authoritative single fragment (`mihr_authoritative.reconcile_fragment`), early fragment (`fragment.publish`), and the legacy single-page native write with `SidebarCache`.
  - Each is gated by switches (`ENV_MIHR_AUTHORITATIVE`, the multidoc app attribute, `ENV_SERVING_SOCKET`, `environment_git_authoritative`).
  - This is the in-fork half of the "one adaptive rendering selector". Which strategies survive is for cp8-switches and cp8-duplicates. Structurally, split `_child` into `_publish_multi` and `_publish_single` (method extraction): **MEDIUM**.
  - Dead branch: `try: from translations.sidebar_cache import SidebarCache / except ModuleNotFoundError` (601–606) guards a module that ships in the same package. Remove the guard: HIGH, 4 lines.
- **P3 — `_work` refresh logic.** The post-render environment refresh (657–685, nest 7) has two branches: pin evidence or reloading the pickle. Extract it as `_refresh_environment(app, evidence, environment)`. MEDIUM, 0 net lines.
- **P4 — the English renderer stays in this file.** It shares the worker protocol (`_send`, `_receive`, `_wait_with_owner`, `_signature`, `_conf_overrides`) and the `__main__` worker entry, so moving it would create cross-module private use. The per-language English source copy (`_english_captures`) is programme section M/N and is out of scope here.
- Private cross-module import: `translations.mihr_reconciliation._PROOF_FILE` (550). Make it public.

---

## 6. tools/translations/environment_git.py (890 lines)

**Responsibilities:**
- Metrics and keys: 75–118.
- Blob and record helpers: 121–184.
- `EnvironmentGit` (688 lines): lock and repair (210–272); **legacy per-language migration** (274–337); ref sync and set-aside (339–373); manifest and blob reads (375–449); commit (451–512); bootstrap (514–551); REPEAT files (553–660); update and authoritative commit, verify, recover (662–781); retention and compaction, which delegate to `MihrRepository` (783–874).

Maintenance is already delegated to the single repository owner. That is good; there is no duplicate repack logic.

- **E1 — transitional migration. MEDIUM, about −75 lines.**
  - `_migrate_legacy`, `_migrated_names`, `_retire_legacy`, `LEGACY_HEAD`, `LEGACY_PIN` and `self.legacy` cover the earlier one-repository-per-language layout. The docstring says to remove them "once no supported installation has a per-language store and the owner approves" (MIHR-REPOSITORY.md §9.1).
  - The feature has never shipped outside this branch, so the only such stores are the owner's own build directories.
  - Needs owner approval and one check that no `<build>/<lang>.git` remains in use.
  - Keep `_refs`: `_set_aside_history` uses it.
  - Tests that would be removed or changed: `tests/translations/test_environment_git_retention.py`, `tests/conductor/repository_sessions.py`, `tests/conductor/git_growth.py`.
- **E2 — module docstring is wrong.** "Opt-in mirror … allows measuring the substitute persistence path" (1, 205–206) is stale now that `environment_git_authoritative` drives recovery. Doc-only, HIGH.
- `write_native_environment` (171–184) is another hand-rolled atomic write; see X1.

---

## 7. tools/translations/mihr_multi_render.py (800 lines) — keep, small fixes

**Responsibilities:**
- Partition switch and record: 97–126.
- Change validation: 132–157.
- `NativeIndexUpdate`: 160–235.
- Staging and publication primitives: 238–296.
- Document classification: 300–399.
- Preparation: 402–457.
- Refusals: 460–501.
- Serving publication: 504–532.
- `reconcile_generation` (62 lines): 535–596.
- Generation, environment and file publication: 599–755.
- Timing: 782–800.

No function exceeds 62 lines. The structure is coherent.

- **M1** — `_ServingCall` (75–79) duplicates `livehtml.serving.ServingOperation`. HIGH, 5 lines.
- **M2** — private imports from three sibling modules: `mihr_authoritative._baseline_current`, `_index_terms` and `_replace_leaves`; `mihr_multi_proof._versions`; `mihr_reconciliation._MO_SUFFIX`, `_previous_version` and `_version`. Make them public in their owners. HIGH, 0 lines.
- **M3** — `ENV_MIHR_PARTITION` (`partition_possible`, 97) is an experimental path; for cp8-switches.
- Layering: translations → `livehtml.serving.serving_call`. This is acceptable because serving is the publication owner.

---

## 8. tools/translations/compiler_receipt.py (707 lines)

**Responsibilities:**
- Enums and keys: 58–110.
- Signatures and slugs: 113–136.
- Atomic JSON: 139–154.
- Unresolved-reference classification and records: 160–335, about 175 lines, coherent, tested by `tests/translations/test_unresolved_record.py`.
- Atomic bytes: 338–353.
- Previous-receipt reading and delta: 361–405.
- `Receipt`: 408–663. `__init__` is 75 lines and `finish` is 71.
- Context-variable façade: 667–707.

- **X1 — atomic-write duplication. HIGH, about −40 lines in scope.**
  - `durable_json` (139–154) and `_durable_bytes` (338–349) are the same mkstemp → fsync → replace → directory-fsync body, written twice in one file.
  - `fsync_directory` (352) is a pure alias of `common.durability.sync_directory`, used by `mihr_multi_render`, `mihr_english` and `incremental_build/document_removals`.
  - The same pattern recurs in `smart_mo_compile._atomic_write_bytes` (820–845), `environment_git.write_native_environment` (171–184), `prewarmed_sphinx` (387, 417–431), `mihr_multi_render._write_stage/_publish` (243–256) and `build_config.to_json` (1253). Outside this scope there are about 8 more copies.
  - Proposal: add one `atomic_write(path, data, *, durable, sync_parent)` to `common.durability`, the owner named by the brief, and route the plain copies through it. Keep the special cases (staging, `chmod`, the version check) at their call sites.
  - `durable_json` = `_compact_json` + `atomic_write`.
  - Risk: durability semantics (the fsync order). Equivalence tests: `tests/incremental/test_compiler_receipt.py` and `test_pending_invalidations.py`. `tests/manual_phase_profile` and `manual_read_audit/sitecustomize.py` patch `durable_json`, so keep the name.
- **X2 — ambient receipt façade. LOW/INVESTIGATE.**
  - `transaction` stores the receipt in a ContextVar. `smart_mo_compile` reaches it through `active()`, `prepare()`, `before_mutation()`, `record_mutation()`, `force_reconcile()` and `cache_ready()`, about 25 call sites. Every function then needs `if receipt is not None`.
  - Both entry points (`_shard_locked_body:2090` and `incremental_compiler:340`) always open a transaction, so the `None` branches are reachable only from direct unit calls. An explicit parameter would be clearer, but it means threading one argument through about 20 shard functions.
  - Recommend leaving it as is. The `None` branches are cheap, and the change would be churn without a correctness gain.
- **X3 — circular dependency with `pending_invalidations`.** compiler_receipt imports it at the top, and pending_invalidations imports compiler_receipt lazily ("avoids a cycle", 197). The two share one durable record. Accept the cycle: merging them would create a 1,130-line module. Make the duplicated slug validation single instead (see §10).

---

## 9. tools/translations/mihr_repository.py (583 lines) — keep as it is

**Responsibilities:**
- Keys and metrics: 96–144.
- Lock and maintenance lock: 184–222.
- Initialise and salvage: 224–275.
- Refs, stage, commit, publish, pending, diff, blob: 278–439.
- Pack maintenance (temporary files, compaction, small-pack merge, pack index, unreachable collection): 448–583.

All methods are 28 lines or fewer. It is the single private-repository owner required by the brief, and `environment_git` and `source_snapshots` delegate to it. No findings beyond the shared `MS_PER_SECOND` copy (92).

---

## 10. tools/translations/pending_invalidations.py (427 lines) — keep

**Responsibilities:**
- State validation: 38–115.
- Loading, including the schema-1 import: 118–142.
- Prepare and complete: 145–184.
- Render lock and ticket: 188–252.
- Acknowledgement: 255–308.
- Edit pins and reopening: 311–422.

- **I1** — `_slug` (42–48) duplicates `compiler_receipt.safe_slug` (130–136) plus an ORPHAN check, including its own copies of the unsafe segment and character constants. Use `safe_slug(v) and v != ORPHAN`. HIGH, about −8 lines.
- **I2** — `render_lock` uses `getattr(cfg, 'lock_path', cfg.cache_dir/…)` (219). Every caller passes a `ShardRunConfig`, which always has `lock_path`, so the fallback is dead. HIGH, 1 line.
- **I3** — `smart_mo_compile._main_shard` (2065) takes the same per-language lock with its own `open(...,'w')` and `flock`, but without the symlink refusal or the wait logging. Use `pending.render_lock`. MEDIUM, about −3 lines; it also adds the symlink check to the compiler.
- The schema-1 migration in `load` (130–141) is transitional. It is LOW: build-root receipts make it harmless.

---

## Estimated effect (lines that go, or merge into an existing owner)

| ID | Rating | Lines removed | Lines moved to existing owner |
|---|---|---|---|
| W1 | HIGH | 0 | ~230 → resources/images.py, prepared_tree.py |
| W2 | HIGH | ~10 | ~95 → environment_authority |
| W3, W7 | HIGH | ~14 | — |
| W4/B2 | MEDIUM | ~25 | ~15 → ManagedBuildOptions |
| W5 (reload callback) | MEDIUM | ~6 | — |
| W6 | MEDIUM | ~20 | — |
| S1, S2 | HIGH | ~47 | — |
| P1, P2 guard | HIGH | ~34 | — |
| E1 | MEDIUM (owner approval) | ~75 | — |
| X1 (in scope) | HIGH | ~40 | → common.durability |
| M1, I1, I2, B1, nits | HIGH | ~30 | — |
| **Total** | | **≈300 removed** | **≈340 relocated** |

**Conclusion.** In these ten modules, avoidable duplication is roughly 3% of their size. The larger problem is misplacement: watcher.py hosts resource geometry, locks and environment-Git upkeep, and that creates a hidden resources ↔ livehtml cycle. Long functions are the other problem: `run_live`, `process`, `build`, `_work` and `_child`.

The tier engine, serving, repository, receipt and multi-render code is mostly necessary functionality. serve_docs.py and mihr_repository.py should stay as they are.

The real reduction lever is not in these files. It is the choice between the parallel strategy paths behind switches: the four `_child` publication strategies, the parallel-language batch, the MIHR partition, and the fragment versus authoritative paths. That choice belongs to cp8-switches and cp8-duplicates.
