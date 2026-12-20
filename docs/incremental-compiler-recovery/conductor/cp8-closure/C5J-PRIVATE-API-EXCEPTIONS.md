# C5j: private API exceptions between `incremental_compiler` and `smart_mo_compile`

Read-only analysis at origin `a0e684815` (2026-12-20). Deferred item C5j (owner 13:07 and 13:12). **This file is the
single list of these exceptions.** The M10 docs reconciliation links here and does not repeat it.

The exceptions are catalogued in `tests/architecture/test_architecture.py`, `PRIVATE_BASELINE` (check c): the
14 names under `_COMPILER_INTERNALS` plus the search reader `('search.index_builder', 'smart_mo_compile', '_read_cache')`.
Line numbers refer to `tools/translations/smart_mo_compile.py` (2,165 lines) and
`tools/translations/incremental_compiler.py` (438 lines) at that commit.

## 1. Why the dependency exists

`IncrementalCompiler` (the warm, in-memory tier used by LiveHTML) patches the MO shards of one PO save under
`pending_invalidations.render_lock`, inside `compiler_receipt.transaction(..., warm=True)`. The native tier-4
compiler (`smart_mo_compile`) remains the authority for what a shard contains. The warm tier is correct only if
its shard bytes, identities, document ownership and cache projections are **exactly** the ones tier-4 would
produce. It achieves that by calling the compiler's own functions, not copies of them, and it checks the result:
before patching a shard it rebuilds the shard's current content with `_build_doc_shard` and
`_serialize_catalog_to_bytes`, and gives up (returning `None`, so the native compiler runs) unless the bytes equal the
file on disk (`incremental_compiler.py:346-348`).

The direction is correct. `incremental_compiler` depends on the compiler, which never imports it, and
`smart_mo_compile` sits lower in the layering. The exception concerns only the visibility of the names. The edge
is not a layering violation, so **sharing these functions is the design and must not be replaced by copies.**

## 2. The exceptions

| # | Name (smart_mo_compile line) | Caller (incremental_compiler line) | What the caller relies on | Group | Proposed resolution |
|---|---|---|---|---|---|
| 1 | `_msgid_of` (:442) | :310 | `message_key(message.id, message.context)`: the gettext identity used as the key of `OLD_MAP` and `MSGID_TO_DOCS` | A, forwarder | Call the owner `common.semantic_identity.message_key` directly; one-line forwarder |
| 2 | `_msgstr_of` (:438) | :92, :311, :312 | `message_value(message.string)`: the canonical value stored in `OLD_MAP` | A, forwarder | Call `common.semantic_identity.message_value` directly |
| 3 | `_is_effective_translation` (:446) | :308 | `effective_translation(message)`: header, fuzzy and empty entries are excluded, as in tier-4 | A, forwarder | Call `common.semantic_identity.effective_translation` directly |
| 4 | `_index_messages_by_id` (:846) | :225 | `{identity: Message}` for effective translations: the same projection tier-4 builds | B, shard projection | Documented compiler API (see §3) |
| 5 | `_build_msgid_to_docs` (:816) | :305 | Document ownership from `#:` locations, including `included_sources`, compared with the cached `MSGID_TO_DOCS` | B | Documented compiler API |
| 6 | `_build_doc_shard` (:1238) | :346, :349 | The sub-catalogue of one document, in tier-4's message order | B | Documented compiler API |
| 7 | `_serialize_catalog_to_bytes` (:963) | :347, :350 | The canonical MO bytes (`write_mo`) that tier-4 writes | B | Documented compiler API |
| 8 | `_hash_sub_catalog` (:1157) | :351 | The `DOC_HASHES` value: alias of `_hash_catalog` | B (alias) | Documented API; the alias itself can go if the caller uses the one name (but see §4: `_hash_catalog` is a string patch target) |
| 9 | `_shard_target_path` (:970) | :342 | `<shard_lc_dir>/<slug>.mo` | B, path geometry | Documented API (or a `ShardRunConfig` method, since the config owns the geometry) |
| 10 | `_rst_path_for_slug` (:1230) | :397 | `<srcdir>/<slug>.rst` exists: the shard belongs to a live document | B, path geometry | Same as #9 |
| 11 | `_write_shard_if_changed` (:986) | :375 | Atomic replace that skips identical bytes; records the mutation in the active receipt (`compiler_receipt.before_mutation`/`record_mutation`); `durable=True, sync_parent=False` leaves directory sync to the caller, which syncs every target directory once (:376-377) | B, durability | Documented API. The `durable`/`sync_parent` contract is already in its docstring and in the rename catalogue |
| 12 | `_existing_shard_slugs` (:975) | :95 | The set of shard slugs on disk equals the cached `DOC_HASHES` keys | B | Documented API |
| 13 | `_partial_cache_inputs` (:1253) | :83 | The four cache indexes validate (string keys and values, set-like values) | C, cache schema | Documented API of the cache-schema owner |
| 14 | `_read_cache` (:694) | :216 (also `search.index_builder:388,464`) | Load and validate the pickled tier cache (version, required fields); never raises | C | Public reader in the compiler (`read_cache`). The search importer is a separate baseline entry (`search.index_builder`) |

**Groups:**
- **A (3 names):** one-line forwarders over `common.semantic_identity`. The owner already exists and is public, so
  pointing the caller at it is an ownership fix, not a rename, and it removes 3 exceptions without new names.
- **B (9 names):** the shard-projection and shard-publication functions of the tier-4 commit sequence.
- **C (2 names):** the tier-cache schema reader and validator.

## 3. Mode of the commit sequence, or documented API?

The plan (§5 C5j) left this open.

**Recommendation: documented API. Keep `incremental_compiler` as a separate module.**
- `incremental_compiler` has its own lifetime: in-memory state retained across saves, a retained-generation
  token, `DeferredCache.persist`, and the compact recovery records of `compiler_recovery`.
- Folding it into `smart_mo_compile` would grow the largest translation module (2,165 lines) by about 440 lines,
  and would mix the one-shot CLI process with the LiveHTML coordinator's thread state.
- Groups B and C would become the compiler's public "shard projection" API, with Sphinx-style docstrings stating
  the byte-identity contract: shard bytes equal tier-4's for the same catalogue.
- Group A would be retired in favour of `common.semantic_identity`.
- `PRIVATE_BASELINE` would lose all 14 `_COMPILER_INTERNALS` entries, and the search `_read_cache` entry would
  move with #14.

The owner has said "renaming private to public is not consolidation" (06:02). For group A, retiring the forwarders
is a real ownership change. For groups B and C, the ownership is already right: `smart_mo_compile` produces the
shard bytes and owns the cache schema. The change makes this *documented and enforced*, with the contract in
the docstrings and a guard test (§5), rather than tolerated as a baseline exception. If the owner prefers that
B and C stay private, the alternative is to keep them as permanent `PRIVATE_BASELINE` entries with this file as
their justification, and the residual count is 11.

## 4. Hazards for any code change (C5j code waits for M3; #14 also for M4)

1. **String patch targets.** `tests/manual_phase_profile/sitecustomize.py:35-44` patches `_index_messages_by_id`,
   `_build_msgid_to_docs`, `_hash_shard_layout`, `_write_or_delete_doc_shard`, `_touch_rsts_for_changed_shards`
   and `_write_cache` by name. `tests/manual_read_audit/sitecustomize.py:32-35` patches `_sha256_file`, `_hash_catalog`,
   `_hash_shard_layout` and `_shard_tier4_run`. A rename that misses one makes the profiler stop measuring
   without failing. **LN-3:** any rename adds a test showing that every string patch target in both
   `sitecustomize.py` files resolves to an attribute of the named module.
2. **Test patch targets.** `test_incremental_compiler_native.py:108, 211, 406` patch
   `compiler._write_shard_if_changed` with `patch.object`. The caller looks it up on the module at call time
   (`compiler._write_shard_if_changed(...)`), so a renamed function must keep that call-time lookup, or the
   fault injection silently stops applying. A protection-off check is needed per rename (plan §6 risk 1).
3. **Other test users** of the names: `test_gettext_identity_native`, `test_touch_recovery_native`,
   `test_compiler_receipt_native`, `test_old_compiler_pickles` (`_read_cache` with `allow_legacy`).
4. **Persisted formats.** None change. The cache pickle and the receipts are untouched; only names change.
5. **Crossing.** `incremental_compiler.py` is in M3 (C5d) and M4 (C5c). `search/index_builder.py` is in M3 and M4.
   `smart_mo_compile.py` is in no M-item.

## 5. Tests for the code step

- Existing coverage: `test_incremental_compiler_native` (warm patch equals native, kill points, recovery),
  `test_touch_recovery_native`, `test_gettext_identity_native`, `test_compiler_receipt_native`, `test_old_compiler_pickles`.
- To add:
  - the sitecustomize target-resolution test (LN-3);
  - a byte-identity test, where one save goes through the warm patch and the native tier-4, and the shard
    bytes and `DOC_HASHES` must be equal (check whether an existing test already does this before adding one).
- Negative controls:
  - a planted private cross-module import fails check c with the baseline lowered;
  - an unresolvable sitecustomize target fails the new test;
  - patching out `_write_shard_if_changed` under its new name still triggers the fault path.

## 6. Correctness, recovery and durability findings

**No defect found** at this boundary. These observations were checked and are not defects:

- **O1.** `_cache_matches_receipt` validates the cache with `_partial_cache_inputs`, but later reads the raw
  `MSGID_TO_DOCS`/`DOC_TO_MSGIDS` values (:313, :343). Those values may be lists in older pickles. In that case
  `ownership.get(identity) == docs` is false, so the warm tier returns `None` and the native compiler runs. The
  result is a fail-safe fallback, not a wrong shard.
- **O2.** `_build_msgid_to_docs` runs before `receipts.transaction` (:305), so `_msgid_to_locations` records no
  unresolved locations for the warm path. This is correct: the warm path proceeds only when the ownership equals
  the cached ownership, which tier-4 recorded with its own unresolved entries.
- **O3.** `_write_shard_if_changed` skips identical bytes without syncing. The caller syncs every target
  directory, not only the rewritten ones (:372-377, review of 6248bd934). A retry after a kill therefore cannot
  acknowledge an unsynced rename.
- **O4.** Shard writes happen inside `compiler_receipt.transaction`, whose `ContextVar` makes `_receipt.active()`
  the warm receipt. `before_mutation`/`record_mutation` in #11 therefore record the warm generation's mutations
  in the right receipt.

If the code step changes any of O1–O4, that change is a recovery change and needs independent review.
