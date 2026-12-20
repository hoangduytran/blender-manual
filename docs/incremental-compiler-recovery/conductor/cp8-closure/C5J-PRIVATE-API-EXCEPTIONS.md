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
| 4 | `_index_messages_by_id` (:846) | :225 | `{identity: Message}` for effective translations: the same projection tier-4 builds | B, shard projection | Accepted private exception (§3) |
| 5 | `_build_msgid_to_docs` (:816) | :305 | Document ownership from `#:` locations, including `included_sources`, compared with the cached `MSGID_TO_DOCS` | B | Accepted private exception |
| 6 | `_build_doc_shard` (:1238) | :346, :349 | The sub-catalogue of one document, in tier-4's message order | B | Accepted private exception |
| 7 | `_serialize_catalog_to_bytes` (:963) | :347, :350 | The canonical MO bytes (`write_mo`) that tier-4 writes | B | Accepted private exception |
| 8 | `_hash_sub_catalog` (:1157) | :351 | The `DOC_HASHES` value: alias of `_hash_catalog` | B (alias) | Accepted private exception; `_hash_catalog` is a string patch target (§4) |
| 9 | `_shard_target_path` (:970) | :342 | `<shard_lc_dir>/<slug>.mo` | B, path geometry | Accepted private exception |
| 10 | `_rst_path_for_slug` (:1230) | :397 | `<srcdir>/<slug>.rst` exists: the shard belongs to a live document | B, path geometry | Accepted private exception |
| 11 | `_write_shard_if_changed` (:986) | :375 | Atomic replace that skips identical bytes; records the mutation in the active receipt (`compiler_receipt.before_mutation`/`record_mutation`); `durable=True, sync_parent=False` leaves directory sync to the caller, which syncs every target directory once (:376-377) | B, durability | Accepted private exception. The `durable`/`sync_parent` contract is in its docstring and in the rename catalogue |
| 12 | `_existing_shard_slugs` (:975) | :95 | The set of shard slugs on disk equals the cached `DOC_HASHES` keys | B | Accepted private exception |
| 13 | `_partial_cache_inputs` (:1253) | :83 | The four cache indexes validate (string keys and values, set-like values) | C, cache schema | Accepted private exception |
| 14 | `_read_cache` (:694) | :216 (also `search.index_builder:388,464`) | Load and validate the pickled tier cache (version, required fields); never raises | C | Accepted private exception. The search importer is a separate baseline entry (`search.index_builder`) |

**Groups:**
- **A (3 names):** one-line forwarders over `common.semantic_identity`. The owner already exists and is public, so
  pointing the caller at it is an ownership fix, not a rename, and it removes 3 exceptions without new names.
- **B (9 names):** the shard-projection and shard-publication functions of the tier-4 commit sequence.
- **C (2 names):** the tier-cache schema reader and validator.

## 3. Decision (owner, 13:25, Option 1): accepted private exceptions

The plan (§5 C5j) left the choice open between making `incremental_compiler` a mode of the compiler's commit
sequence and documenting the compiler's internals as its API. An earlier version of this section recommended
publishing groups B and C as a public API. **The owner decided otherwise:** "consolidate responsibilities, not
names". Renaming private names to public ones only to satisfy the architecture checker is not consolidation
(owner 06:02).

- **Groups B and C (11 names) stay private.** They are accepted architectural exceptions, not permanent ones. Each is
  recorded in `PRIVATE_BASELINE` with its justification, owning module (`smart_mo_compile`) and known consumers
  (§2, §4). A future genuine consolidation may remove them.
- **`incremental_compiler` stays a separate module.** It has its own lifetime: in-memory state retained across
  saves, a retained-generation token, `DeferredCache.persist`, and the compact recovery records of
  `compiler_recovery`. Folding it into `smart_mo_compile` (2,165 lines) would mix the one-shot CLI process with
  the LiveHTML coordinator's thread state.
- **Group A (3 forwarders) is retired.** Callers use `common.semantic_identity` directly. This happens only after
  every consumer has been verified: direct, indirect, dynamic and string-based (the `sitecustomize` patch targets,
  LN-3).
- **No new private cross-module dependency may be admitted by extending `PRIVATE_BASELINE` alone.**
- **No forwarding wrapper, public alias or new abstraction** may be added to satisfy the checker.
- **The inventory is reassessed after M3 and after M4.** Exceptions that have become unnecessary are removed.
- Compiler ownership, lock ordering, receipt compatibility, recovery and durability are preserved.

The resulting count is 11 `_COMPILER_INTERNALS` entries, plus the separate `search.index_builder` →
`_read_cache` entry. The code step (group A, and the `PRIVATE_BASELINE` justifications) follows M1 for
`test_architecture.py` and M3 for `incremental_compiler.py`.

## 4. Hazards for the code step (group A; after M1 and M3)

1. **String patch targets.** (They matter only if a name is retired or a module moves.) `tests/manual_phase_profile/sitecustomize.py:35-44` patches `_index_messages_by_id`,
   `_build_msgid_to_docs`, `_hash_shard_layout`, `_write_or_delete_doc_shard`, `_touch_rsts_for_changed_shards`
   and `_write_cache` by name. `tests/manual_read_audit/sitecustomize.py:32-35` patches `_sha256_file`, `_hash_catalog`,
   `_hash_shard_layout` and `_shard_tier4_run`. A retirement or module move that misses one makes the profiler stop measuring
   without failing. **LN-3:** any such change adds a test showing that every string patch target in both
   `sitecustomize.py` files resolves to an attribute of the named module.
2. **Test patch targets.** `test_incremental_compiler_native.py:108, 211, 406` patch
   `compiler._write_shard_if_changed` with `patch.object`. The caller looks it up on the module at call time
   (`compiler._write_shard_if_changed(...)`). Under Option 1 the name does not change; any later move must keep
   that call-time lookup, or the fault injection silently stops applying (plan §6 risk 1).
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
  - after the group-A retirement, `test_incremental_compiler_native`'s `patch.object` of `_write_shard_if_changed`
    still triggers its fault path.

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

## 7. Recorded in `PRIVATE_BASELINE`, and reassessed after M3 (origin `fe6558890`)

- **Recorded.** Each Group B and C name has its own `PRIVATE_BASELINE` entry. The entry gives the justification
  from §2, the owning module (`translations.smart_mo_compile`) and its production consumers, and it is marked
  "accepted, not permanent (C5j Option 1)". The search reader `_read_cache` keeps a separate entry, with
  `search.index_builder` as its consumer. Tests and string patch targets that also use these names are the ones
  listed in §4; they are checked before any retirement, not repeated in the entries.
- **The MIHR entry (review C5jb-S1, owner-proxy answer).** `translations.mihr_authoritative` (`:318-323`, the
  REPEAT check) reuses `repeatable_builder._build_context`, the extraction context of REPEAT records. It is
  recorded as an accepted, existing exception owned by `ext.repeatable_builder`, under the same principle; it no
  longer asks for a public name. Check c's failure message now says that the fix for a new private cross-module
  use is to move the responsibility to its owner, and that neither a rename nor a `PRIVATE_BASELINE` entry is a
  fix. Wording only: the baseline keeps its 21 keys.
- **The `_SEARCH` reason.** It no longer says "make them public". It now says: a helper shared by sibling search
  modules and owned once (no copy); it goes when its responsibility moves, not by a rename.
- **No growth.** `PRIVATE_BASELINE_DECIDED` writes out the keys the owner accepted. A test fails if
  `PRIVATE_BASELINE` holds a key outside that set, so a swap at the same count is caught as well as growth.
  `CEILINGS` still bounds the count. A second test requires every Group B/C and search entry to be marked accepted
  and every compiler entry to name its consumers.
- **Group A.** Retired after M4-b (origin `0e105b8bc`), see §9.
- **Reassessment after M3 (C5d).** All 14 compiler uses still exist: check c finds each one, and none is stale.
  C5d moved the pending-state model into `compiler_receipt` but changed none of these calls, so no exception has
  become unnecessary. The next reassessment is after M4.

## 8. Rules conflict to confirm (review C5jb-N1)

`.cursor/rules/architecture.mdc` principle 6 (and `architecture-technique-guidelines.md:201-208`) says that a
helper used by another module gets a documented public name in its owning module. The owner's 13:25 decision
(Option 1, "consolidate responsibilities, not names") accepts the names above as documented private exceptions
instead. Until the owner confirms an amendment, **the 13:25 decision governs** for these names. Suggested
amendment of principle 6, for the owner: "...gets a documented public name in its owning module, unless the owner
has accepted it as a documented private exception (`PRIVATE_BASELINE_DECIDED`); never rename only to satisfy the
checker." `.cursor/` is not edited by this lane.

## 9. Group A retired (after M4, origin `0e105b8bc`)

- **Consumers, re-verified on `fe364f92b`.**
  - Direct: `incremental_compiler.py:92, :308, :310-312` and `tests/translations/test_gettext_identity_native.py:143`.
  - Inside the owner module: `smart_mo_compile.py:456-457, :585, :588, :848, :2132`.
  - Dynamic: no `getattr` on the compiler module names them.
  - String: only the `PRIVATE_BASELINE` keys. Neither `sitecustomize` profiler names them, and no test data or
    pickle does.
- **Change.** Every caller now calls the owner, `common.semantic_identity` (`message_key(m.id, m.context)`,
  `message_value(m.string)`, `effective_translation(m)`), and the three forwarders are deleted. No wrapper or alias
  is added. They are now in `RETIRED_SYMBOLS`, qualified to `smart_mo_compile`. `PRIVATE_BASELINE` goes from 21 to
  18 keys (`CEILINGS` 18, `PRIVATE_BASELINE_DECIDED` reduced by the same 3).
- **LN-3.** `tests/architecture/test_profile_patch_targets.py` checks that every name both profilers compare
  still names a function its file defines: the table entries and the inline tests
  (`function == 'run' and filename.endswith(...)`) that name a file of this repository, and the read audit's
  resource-digest names. Each name is checked the way its profiler compares it, as read from the profiler: the
  phase profiler by `co_qualname` (a plain name must be top-level), the read audit by `co_name`.
- **Reassessment after M4.** The 11 Group B/C uses and the search `_read_cache` use all remain (check c reports
  nothing stale), so no further exception has become unnecessary.
- **Unchanged.** Compiler ownership, lock order, receipt compatibility, recovery and durability: the calls compute
  the same values through the same owner.
