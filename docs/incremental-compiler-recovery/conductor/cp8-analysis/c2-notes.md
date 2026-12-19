# CP8 C2 notes (baseline full suite before changes: 915 passed, 2 skipped)

## Sub-step 1 — durable writes (D1, D9, P1)
Owner: tools/common/durability.py — new `replace_file(path, data|writer, *, durable=True, sync_parent=True, mode=None, prefix=None)`
and `durable_json(path, value)` (moved from compiler_receipt). New constants: common.constants COMPACT_JSON_SEPARATORS, JSON_LINE_END;
common.utils.canonical_json (encoder used by durable_json; D4 finishes consolidation). durability.OPEN_FILE_MODE (0o666, umask decides).
Removed copies: compiler_receipt.durable_json, compiler_receipt._durable_bytes, compiler_receipt.fsync_directory (alias),
smart_mo_compile._atomic_write_bytes, images.atomic_json body, heading_cache.cached_sections inline, build_config.to_json (fixed .tmp),
repeatable_builder._write_text_atomic (fixed .tmp), sphinx_ui inline, environment_git.write_native_environment body;
common.constants.TEMP_SUFFIX (no users left). compiler_recovery.baseline lost its injected `write` parameter (calls the owner).
Callers changed: document_removals, compiler_recovery, environment_authority, fragment_owners, pending_invalidations, incremental_compiler,
index_builder, compiler_receipt (durability.durable_json via module attribute so the owner is patchable); mihr_english, mihr_authoritative,
mihr_reconciliation, mihr_multi_render, mihr_multi_proof, smart_mo_compile (fsync_directory -> sync_directory).
Semantics kept: same bytes; file+dir sync where before; non-durable stay non-durable; mkstemp 0600 where before; build_config/repeatable keep
umask-default mode (OPEN_FILE_MODE, O_EXCL unique name); heading_cache and environment_git keep their hidden prefixes; environment_git keeps
its no-follow directory sync (sync_parent=False + fsync_path); temp removed on failure, original exception propagates.
Fixed: two fixed-name temps (build_config, repeatable_builder) now unique.
Skipped D2 (mihr_english _stage/_replace vs mihr_multi_render _write_stage/_publish): English allows a missing destination, raises ValueError
(catalogue_capture.signature) where multi raises RuntimeError, has no device check; merging changes exception types and tightens the
English path — left for C4 (English capture consolidation).
Tests moved to the owner: test_incremental_compiler_native (durability.sync_directory, durability.durable_json), test_mihr_multidoc_native
(durability.durable_json), test_mihr_authoritative_faults (durability.sync_directory, mihr_multi_render.sync_directory),
test_compiler_receipt_native (durability.replace_file), test_compiler_receipt, test_pending_invalidations, test_search_invalidation_native;
probes tests/manual_phase_profile/sitecustomize.py and tests/manual_read_audit/sitecustomize.py key durable_json at /tools/common/durability.py.
test_durability audit: replace_file(durable=False|sync_parent=False) counts as an unsynced rename (classification entries kept);
new unit tests: sync counts per option, modes (0600 / umask), writer, failure cleanup + exception type, canonical bytes, link refusal.
Negative controls (each restored, verified by grep):
 1. replace_file directory sync disabled -> test_receipt_rename_and_sync_are_the_generation_boundary[after-directory-sync] FAILED.
 2. smart_mo_compile bound replace_file at import (patch no longer reaches) -> test_actual_process_death_after_first_shard_write and
    test_input_changes_during_mo_write_cannot_ack_newer_po FAILED.
 3. compiler_receipt bound durable_json by name -> test_compaction_keeps_previous_baseline_until_receipt_commit FAILED.
 4. pending_invalidations bound durable_json by name -> test_interruption_after_receipt_commit_keeps_new_environment_authoritative FAILED.
Targeted tests: 510 passed, 2 skipped. pyflakes clean on changed production files (test files: pre-existing warnings only, counts unchanged).

## Sub-step 2 — canonical JSON (D4)
Owner: common.utils.canonical_json (encoder) and common.constants.COMPACT_JSON_SEPARATORS / JSON_LINE_END.
Removed: private_git.canonical_json + COMPACT_JSON_SEPARATORS; compiler_receipt._compact_json + JSON_LINE_END; COMPACT_JSON_SEPARATORS in
heading_cache, watcher, http_names (re-exported to serving and browser_http); serving_trace.TRACE_JSON_SEPARATORS;
repeatable_json._COMPACT_SEPARATORS; literal (',', ':') in semantic_identity, compiler_receipt.search_fingerprint, mihr_markers, build_config.
Not merged (different persisted options, per report): build_config._fingerprint (ensure_ascii=False), repeatable_json dumps
(ensure_ascii=False), compiler_receipt.search_fingerprint (unsorted) — they only share the separators constant now.
Callers changed: environment_git, compiler_recovery (import from common.utils, no re-export from private_git), private_git, compiler_receipt,
serving, browser_http. Bytes unchanged (same options). Tests: 432 passed, 1 skipped (repeatable, search, livehtml, incremental, build_config,
markers, environment_git, compiler) + environment_git*/mihr_repository/catalogue_capture all passed.

## Sub-step 3 — file identity (D3, P6)
Owner: common.durability.file_stamp(info) -> 5-tuple (dev, ino, size, mtime_ns, ctime_ns); file_version / previous_version /
durable_version (moved from mihr_reconciliation._version/_previous_version/_durable_version/_signature, now public, same messages and
exception types, lists as before).
Removed copies/wrappers: compiler_receipt._file_signature, catalogue_capture._identity, source_inventory._version,
managed_sphinx_hook._stat_signature, mihr_reconciliation._signature/_version/_previous_version/_durable_version; tuple construction
replaced in images.signature (list), heading_cache.identity (list), warm_start._stat (tuple), reload_response (tuple), sphinx_ui
._source_version (tuple), prewarmed_sphinx._signature (tuple), environment_git._stamp (list), compiler_recovery, mihr_multi_proof (list).
Container types unchanged at every site (stored lists stay lists via list(...); in-memory tuples stay tuples). Not merged: the 4-field
compiler_receipt variant (:219) and i18n_shards' differently ordered 4-tuple (different identities), warm_start's directory stamp.
Importers moved off mihr_reconciliation privates: document_removals, mihr_fragment, mihr_authoritative, environment_authority,
mihr_multi_render, mihr_multi_proof, test_damaged_environment_native; test_watcher uses file_stamp.
Tests: tests/translations + incremental + resources 599 passed, 1 skipped; livehtml + search 139 passed.

## Sub-step 4 — managed-root lock (D8, P3)
Owner: resources.prepared_tree.lock (O_NOFOLLOW, LOCK_FILE_MODE 0o600, shared/nonblocking) plus marked_root, session, SESSION_LOCK
(moved from livehtml.watcher; watcher._locked_session removed, watcher.run_live takes marked_root + lock(SESSION_LOCK) itself).
The images.py/static_assets.py Path.open('a') sites named in the report no longer exist after C1 (removed with the preview chain).
Removed copies: prepared_tree._refresh_shared and prepare hand-rolled open+flock (now lock(root/LOCK_FILENAME)), watcher.lock, watcher.marked_root,
watcher.session, watcher._locked_session, watcher.RENDER_LOCK ('.lock', same file as resource_names.LOCK_FILENAME), watcher.LOCK_FILE_MODE.
Upward imports removed: resources.managed_command -> livehtml.watcher (lock), resources.sphinx_static_assets -> watcher (session),
prepared_tree.main -> watcher (session), prewarmed_sphinx x3 -> watcher (lock), launcher now imports session from prepared_tree.
Lock order and modes unchanged (same files, same exclusive/shared/non-blocking choices).
Language locks: symbolic-link following fixed in smart_mo_compile._main_shard (open(lock_path,'w') followed a link and TRUNCATED its target;
now os.open O_CREAT|O_WRONLY|O_TRUNC|O_NOFOLLOW, mode 0o666 as open()) and pending_invalidations.render_lock (path.open('a+b') after an
is_symlink check; now O_NOFOLLOW, same 0o666). NOT merged into one function: render_lock validates the language and logs "Render lock <lang>
waited" which soak.py sums as render_lock_wait_ms — routing the compiler through it would change that metric and its validation.
search/heading_cache keeps its own section-cache lock (a different file; importing prepared_tree into search would add a heavy edge).
Tests: tests/resources/test_prepared_tree.py ManagedRootLockTests (link refused, target untouched; private mode; contention);
test_compiler_receipt_native.test_language_locks_refuse_a_linked_lock_file. Imports of lock/session in test_watcher and
test_serving_generation moved to prepared_tree (no re-export).
Negative controls: (1) O_NOFOLLOW removed from prepared_tree.lock -> test_lock_refuses_a_symbolic_link_and_leaves_its_target_alone FAILED;
(2) O_NOFOLLOW removed from smart_mo lock -> test_language_locks_refuse_a_linked_lock_file FAILED ("OSError not raised"; the link target
was truncated). Both restored (grep verified).
Targeted: resources, livehtml, search, incremental, conductor, receipt, pins, prewarmed: 273 passed.

## Sub-step 5 — duplicated constants (D13)
Owner common.constants (plain constants): MS_PER_SECOND (8 copies: utils 1000.0, serving, watcher, source_snapshots, mihr_repository,
mihr_keys, private_git, pending_invalidations; now int 1000 everywhere — utils only multiplies float seconds, same value),
LOCK_FILE_MODE (resource_names, heading_cache; watcher's went in step 4), LOCK_SUFFIX (heading_cache, pending._LOCK_SUFFIX,
mihr_repository._LOCK_SUFFIX), DOCTREE_SUFFIX (tracked_documents, document_removals, watcher, mihr_english._, mihr_reconciliation._),
MO_SUFFIX (existing; removed compiler_receipt.MO_SUFFIX, mihr_english._MO_SUFFIX, mihr_reconciliation._MO_SUFFIX — the latter was a
private cross-module import of mihr_multi_render, mihr_fragment, mihr_multi_proof), HTML_SUFFIX (existing; removed
mihr_reconciliation._HTML_SUFFIX (private import by mihr_multi_proof), mihr_authoritative._HTML_SUFFIX), JSON_SUFFIX (compiler_receipt,
environment_git), BUILDINFO_FILENAME (resource_names, tracked_documents), ENVIRONMENT_PICKLE (sphinx_static_assets, warm_start,
mihr_reconciliation._ENVIRONMENT (private import by mihr_multi_proof), environment_authority._NATIVE_ENVIRONMENT).
translations.mihr_keys.TRANSLATED_ATTRIBUTE: the docutils 'translated' attribute (mihr_english, mihr_multi_occurrences, mihr_fragment).
No new enums. Values unchanged.
Not done: slug validator merge (pending_invalidations._slug vs compiler_receipt.safe_slug): pending cannot import compiler_receipt
(compiler_receipt imports pending at module level); merging means moving safe_slug's owner and ~10 importers — an ownership move for C5.
Language-code patterns: different rules on purpose (report: INVESTIGATE). reduced_manual/fixture JSON_INDENT left (fixture tool).
Full suite after steps 1-5: 925 passed, 2 skipped (915 + 10 new tests).

## Sub-step 6 — PO I/O and Git (D11, D10)
PO owner common.po_catalog: search/po_parser.py, translations/sphinx_ui.py and translations/smart_mo_compile.py now import load_po
from common.po_catalog (the same function object; behaviour-neutral; probes keyed on /sphinx_intl/catalog.py load_po unchanged).
po_parser docstring no longer claims a dump_po re-export that did not exist.
Left direct: translations/file_translation_progress.py (run as a script by `make report_po_progress` via
report_translation_progress.py from tools/translations, where `common` is not importable), reduced_manual/fixture.py (fixture tool),
po_delta (Babel read_po on single records: the bounded incremental parser), po_catalog itself.
Git: git_commands stays the Git command owner. Folding it into private_git is not a clear simplification: git_commands (63 lines) builds
sanitized commands and environments and has no ownership logic; private_git owns ownership checks, owned locks and keys; merging saves
only a module header while making the larger module import the command runner. Reported, not done.
Tests: search, receipt, incremental compiler, managed sphinx UI, gettext identity: 107 passed.

## Sub-step 7 — C1 review follow-ups (replacement coverage, durability, persisted names)
Each protection was disabled with the exact edit shown, the test re-run, and the file restored from a byte copy.
All edits are run by /private/tmp/claude-501/s/796286061145/scratchpad/cp8/negctl.sh (copy, replace exactly once, run, restore).

(a) Replacement coverage. The new tests are in tests/resources/test_prepared_tree.py::SurvivingResourceHelpersTests.
  - test_image_inventory_refuses_case_folded_names_and_source_links: real implementation PASS.
      images.py `if key in folded:` -> `if False:` -> FAIL ("ValueError not raised").
      images.py: the `if path.is_symlink(): raise ValueError(...)` pair -> `pass` -> FAIL ("ValueError not raised").
  - test_static_collect_leaves_out_generated_and_templates_and_refuses_case_collisions: real implementation PASS.
    The collision case is a.js in theme/ against A.js in pkg/: different roots, the same name ignoring case.
      static_assets.py `if is_generated_or_template(name): continue` -> `pass` -> FAIL (translations.js and x.js.jinja present).
      static_assets.py `if name.casefold() in folded:` -> `if False:` -> FAIL ("ValueError not raised").
  - test_prepare_through_an_aliased_repository_path_override_then_removal: real implementation PASS.
      prepared_tree.prepare: both `repo = Path(repo).resolve()` lines (prepare and the layout helper) -> `repo = Path(repo)`
      -> FAIL (FileNotFoundError .../vi/_images/a.svg).
      With only prepare's line changed, the test still PASSED: managed_root and the layout helper resolve independently.
      So the alias protection is the pair.

(b) images.atomic_copy durability.
  Finding: the directory entry is not synced, and none is needed. Every reuse of a shared copy re-checks the copy's own
  stat signature against the manifest:
    - sync_shared: old[name] == [sig(source), sig(target)];
    - _verify_shared_files: the same check, for read-only consumers;
    - refresh_shared_images: the manifest compared to signature(destination);
    - the actual-static worker: compares content (sha).
  So a rename lost with its unsynced directory leaves the previous inode (different signature) or no file, and the next
  preparation copies it again.
  No sync_directory was added. That would be an extra fsync per copy pass with no recovery benefit, given the signature check.
  Test: tests/resources/test_prepared_tree.py::SharedCopyRecoveryTests::test_a_lost_rename_or_a_lost_file_is_copied_again.
    It simulates a lost rename: it hard-links the pre-rename inode back over the name after the manifest named the new copy.
    It then simulates a lost first entry (target deleted).
    In both cases the next sync_shared copies again (copied=1, reused=0) and the bytes are correct; a fourth pass reuses.
    Real implementation: PASS.
    Disabled: sync_shared `if target.is_file() and old.get(name) == [sig, signature(target)]:` ->
      `if target.is_file() and (old.get(name) or [None])[0] == sig:` (reuse trusting the source signature only)
      -> FAIL ((0, 1, b'version 1') != (1, 0, b'version 2')): the stale copy is reused.
  The atomic_copy docstring and the test_durability NOT_SYNCED_HERE entry now state this guarantee and name the test.

(c) Persisted names.
  - compiler_keys.ReceiptField.MO_SHARDS = 'mo_shards' restored. compiler_receipt writes **{ReceiptField.MO_SHARDS.value: ...}.
    The JSON is unchanged.
    Negative control: MO_SHARDS = 'mo_shard' -> receipt tests 8 failed / 10 passed. Restored.
  - document_removals.LifecycleAppAttr.OWNERS = '_managed_document_owners' restored. The application attributes are now
    all set and read through LifecycleAppAttr.<X>.value: ADDITIONS, OWNERS, REMOVALS and LIFECYCLE_HTML. Before, three
    were set by literal attribute name and only read through the enum.
    Negative control: `setattr(app, LifecycleAppAttr.OWNERS.value, owners)` -> `pass` ->
      test_document_removals::test_dangling_reference_and_interrupted_retirement FAILED;
      test_document_removals::test_excluded_source_retires_only_after_physical_deletion FAILED. Restored.
  - Duplicate enum merges were not done (C5, per the owner).

(d) Actual-static worker guard order. sphinx_static_assets.worker now refuses a scratch it does not own (RuntimeError
  'Unexpected actual-static scratch scope') before physical_file.resolve() or language_codes([code]) run.
  Test: tests/resources/test_sphinx_static_assets.py::ActualStaticWorkerGuardTests (wrong scratch plus the code
  'not a language!'). Real implementation: PASS.
  Disabled: back to the single combined condition (resolve and language_codes evaluated first) -> FAIL
  ("ValueError: Invalid language code" instead of RuntimeError).

(e) Pickled payloads hold plain strings. The tests are tests/translations/test_incremental_compiler_native.py::PickledPayloadKeyTests.
  They walk every key and value recursively and require `type(x) is str` for every str and no Enum.
  - test_every_written_compiler_pickle_has_plain_string_keys_and_values covers the full compile (vi.pkl, _write_cache) and
    the deferred projection (DeferredCache.persist).
  - test_recovery_baselines_have_plain_string_keys_and_values covers vi.pkl plus vi.recovery-baseline-<sha>.pkl
    (compiler_recovery.baseline).
  Both PASS.
  Finding: the plain-string guarantee has two layers. One is `.value` in _build_shard_cache_payload; the other is
  normalisation in CompilerReceipt.before_cache (`getattr(k, "value", k)`).
    - Dropping one `.value` alone (CacheKey.RAW_HASH.value -> CacheKey.RAW_HASH) still PASSES: before_cache normalises it.
    - Dropping the normaliser alone still PASSES.
    - Both disabled -> both tests FAIL ("vi.pkl key <CacheKey.RAW_HASH: 'raw_hash'>").
    - Dropping `.value` in DeferredCache.persist (`payload[CacheKey.SEMANTIC_HASH] = ...`) also PASSES. The key already
      exists as a plain str, and a dict keeps the existing key object, so that `.value` is not load-bearing.
  Compatibility:
    - test_a_cache_written_with_plain_spelled_keys_is_accepted rebuilds the cache with fresh plain-str keys; _read_cache
      and IncrementalCompiler.prime accept it, and the next compile is tier 1. PASS.
      Disabled: CacheKey.RAW_HASH = "raw_hash_v2" -> FAIL (the stored spellings no longer match the writer).
    - A real HEAD 94efaefa3 writer: `git archive 94efaefa3 tools build_files/extensions tests/translations
      tests/conftest.py` was extracted to scratchpad/cp8/head94. head94_write.py ran HEAD's compiler (full, recovery,
      compaction) and wrote vi.pkl and vi.recovery-baseline-bb68d1….pkl into scratchpad/cp8/head94-pickles.
      head94_read.py, with the current code: non-plain values 0 and 0; the current _read_cache accepts both; members index them.

## Measurements after C2 (working tree; before = HEAD 94efaefa3)
Production tree: tools/, build_files/, manual/conf.py.
  - Before (git archive extracted to scratchpad/cp8/dep/c1): 130 files, 47,831 lines, 39,543 SLOC, 1,675 functions, 249 classes.
  - After (scratchpad/cp8/dep/c2): 130 files, 47,792 lines, 39,509 SLOC, 1,669 functions, 249 classes.
  - git diff --stat -- tools build_files: 51 files, +496 / -535.
Dependency graph: depscripts/graph.py, analyze.py and private.py, the same resolver as report-dependencies.md.
  - Resolved module pairs: 417 -> 440. The added pairs are imports of leaf owners: common.constants 54 -> 67 importers,
    common.durability 17 -> 29.
  - Top-level import cycles: 0 -> 0.
  - All-import strongly connected components: one of 37 modules -> two, of 21 and 4.
    The 21: ext.i18n_shards, incremental_build×3, livehtml.serving, resources.managed_sphinx_hook, search×3 and the
    translations compiler/MIHR core.
    The 4: launcher, livehtml.watcher, resources.managed_command, resources.sphinx_static_assets.
    Left the big cycle: ext.search_index_builder, livehtml (english_edits, reload_response, source_inventory,
    sphinx_documents, watcher), resources.prepared_tree, search.heading_cache, translations (fragment_owners,
    incremental_compiler, mihr_english, prewarmed_sphinx, sphinx_ui), launcher, managed_command and sphinx_static_assets.
  - Two-module cycles: 10 -> 6. Gone: watcher<->prepared_tree, watcher<->sphinx_static_assets,
    watcher<->prewarmed_sphinx and compiler_receipt<->fragment_owners.
  - Private cross-module name uses: 63 -> 42; module pairs 25 -> 20. The mihr_reconciliation _version family,
    compiler_receipt durable_json/_compact_json, smart_mo _atomic_write_bytes and watcher lock/session are gone.
    What remains is mostly incremental_compiler -> smart_mo_compile (15 names), left to C3/C4.
Full suite, once at the end: 1 failed, 932 passed, 2 skipped. The failure was
  test_repeatable_generated_titles::test_a_todo_title_is_the_same_english_occurrence_in_every_language.
  It passed alone, passed in 3 runs of repeatable+resources+build_config with -n 4, and passed in a second full run:
  933 passed, 2 skipped (scratchpad/cp8/full2.txt). It is intermittent, not reproduced, and no failure detail was captured.
  933 = baseline 915 + 10 (steps 1–5) + 8 (step 7).
