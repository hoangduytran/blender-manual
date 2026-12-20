# CP8 C5 L4: retire `<lang>.po.snapshot` (architecture review, before code). **STOP: retiring it alone would weaken Git-disabled recovery.**

- **Base:** 91cd75731, in the disposable worktree `$S/cp8/c5l/L4/wt`. The main checkout, L3 and L3b are untouched.
- **Owner 02:03 §3:** "subject to recovery qualification and Git-disabled operation". The Conductor's
  instruction is to stop and report, before writing any code, if retirement would weaken Git-disabled recovery.
  It would, in one narrow case (§4). No code has been written.

## 1. What it is

`<build>/.translation_cache/<lang>.po.snapshot` holds the last accepted catalogue bytes: 19.6 MB for vi and
18.4 MB for fr on the Reduced Manual. It is a duplicate of the PO (inventory row 31, FS-4).

## 2. Every consumer

### Writers

| Writer | Where | Condition |
|---|---|---|
| `smart_mo_compile._publish_po_snapshot` → `_write_po_snapshot`, or `durability.replace_file` | the conventional compile: partial (`smart_mo_compile.py:1866`), full (`:1957`), recovery replacement (`:2221`) | always, **except** `catalogue_in_git` (LiveHTML + environment Git + `no_touch_rst`), which retires it instead |
| `incremental_compiler.DeferredCache.persist` (`incremental_compiler.py:153–178`) | LiveHTML's deferred cache install | `copy = not catalogue_in_git`; with Git it is retired (`:178`) |

### Retirer

`smart_mo_compile.retire_po_snapshot`, called from:
- `_publish_po_snapshot` when `catalogue_in_git`;
- `DeferredCache.persist` without a copy;
- `IncrementalCompiler.prime` when `catalogue_in_git` (`incremental_compiler.py:213`).

### Reader (the only one)

`smart_mo_compile._touch_rsts_for_snapshot_diff` (`:732`). It is reached only from the **full** compile path
(`:1942–1951`), and only when both of these hold:
- `not no_touch_rst` (touching mode: `launcher … --touch-rst`, or `BF_NO_TOUCH_RST=0`; the default is
  `no_touch_rst=True`, `build_config.py:707,715`);
- `_touch_rsts_for_doc_hash_diff` returns `None`, meaning the compiler cache carries no trustworthy
  `DOC_HASHES`.

The partial path touches through `_touch_rsts_for_doc_slugs` and never reads the copy.

### Configuration

`TranslationField.SNAPSHOT_PATH` (`build_config.py:263`), the language record's `snapshot_path`
(`:797`), and its serialisation into the invocation config JSON (`:1087`), which child processes read.

Not related: the configuration snapshot `MultiLanguageBuildConfig.snapshot_path` and
`invocation_snapshot_path`, `launcher.py:186`, and `po_watcher._load_po_snapshot` (an in-memory parse of the
PO for Find).

### Tests

| File | What it checks |
|---|---|
| `tests/translations/test_incremental_compiler_native.py:141–176, 591–619` | copy kept as the Git-off baseline; retired with Git; retired by `prime`; fingerprint stable across recovery |
| `tests/translations/test_gettext_identity_native.py:114–144` | reads the copy as the semantic baseline |
| `tests/build_config/test_build_config.py:485–509` | path layout |
| `tests/architecture/test_architecture.py:225` | `_write_po_snapshot` in `DIRECTORY_SYNCS` |
| `tests/manual_phase_profile/sitecustomize.py:41`, `tests/manual_read_audit/sitecustomize.py:36–37` | profiling labels |

**No permanent test exercises `_touch_rsts_for_snapshot_diff`.** The only reader has no coverage.

### Docs

- `MIHR-REPOSITORY.md` §9 item 4 and §10;
- `tests/smart_mo_compile_docstring_concise.md:169–221`;
- the `smart_mo_compile` module docstring (`:193, :225`);
- the C5 inventory (row 31, FS-4, F-12);
- `reviewer-pack/scripts/run-mihr-repo-live12.sh:15`, which is history.

## 3. What recovery uses it for today

In touching mode, when the compiler cache cannot provide per-document hashes, the copy is the baseline used
to find which RST files to touch. The cache cannot provide them when it was deleted or is corrupt, when
`compiler_recovery.replay` rejects the recovery chain, or when the cache schema or identity is being
migrated (`migrating_identity`). The copy's diff touches both the current *and the previous* locations of
every msgid that changed or was removed.

The other mechanisms that cover the same situation:

1. **Environment-pickle purge** (`_purge_stale_environment_pickle`). It runs only when
   `first_shard_run and not migrating_identity and not has_previous_compilation`. It forces a full re-read,
   but it is *not* used when a receipt records a previous compilation, nor during identity migration.
2. **`i18n_shards._env_get_outdated`.** This extension is always loaded (`manual/conf.py:105`). It marks a
   document outdated when its shard `.mo` is newer than Sphinx's last read. Changed shards are rewritten
   (`_emit_shards` writes only when the bytes differ), so every document whose translation or message
   locations changed is caught **as long as its shard still exists**.
3. **Managed builds.** The receipt plans every shard plus every existing slug when the cache is unusable
   (`planned = (set(shards) | existing_slugs) - retained`, with `retained` empty). The managed render reads
   exactly the receipt's documents (`RenderAppAttr.DOCUMENTS`, `i18n_shards.py:102`).

## 4. The gap that retirement opens (Git-disabled)

The case is an **unmanaged or conventional touching build with Git disabled**, where all of the following
hold:
- the compiler cache is unusable while a previous compilation is recorded, or an identity migration is
  running, so there is no purge and no doc-hash diff;
- and since the last build, a document has **lost all of its translations**, so its shard is deleted by
  `_unlink_stale_shards`.

Today the snapshot diff touches that document's RST through its *previous* locations, so it is re-read and
rendered untranslated.

Without the snapshot:
- `i18n_shards` cannot see a shard that no longer exists (`if not mo_path.is_file(): continue`);
- there is no doc-hash diff;
- there is no purge.

The page keeps serving the old translation. Managed builds are not affected, because their receipt plans the
existing slugs. Git-on LiveHTML already accepted the same gap in P49 ("the same as a first build"), but for
Git-disabled operation the gap would be new.

The other Git-off configuration, LiveHTML with `no_touch_rst`, **never reads** the copy. Every accepted
generation still writes 19.6 MB there that nothing reads (FS-4).

## 5. Proposed replacement (needs a decision, not yet implemented)

**R-A: close the gap without the copy.**
- In touching mode, when the doc-hash diff is `None`, touch the RSTs of the documents whose shards the full
  compile **deleted**: `existing_slugs - shards`, which `_emit_shards` already computes. This goes through the
  existing `_touch_rsts_for_doc_slugs`.
- Changed and new shards are already covered by `i18n_shards` (rewritten bytes give a newer mtime).
- Together these cover what `_touch_rsts_for_snapshot_diff` covers today:
  - changed msgstr → the shard is rewritten;
  - a location moved → both shards are rewritten;
  - a document lost all its translations → the deleted-shard touch;
  - orphan messages → the snapshot diff counts them as `missing` and touches nothing, so nothing is lost.
- **Then remove:**
  - `_touch_rsts_for_snapshot_diff`, `_changed_msgids_vs_snapshot`, `_write_po_snapshot` and
    `_publish_po_snapshot`;
  - the `DeferredCache.persist` copy;
  - `catalogue_in_git`'s copy role (the flag stays if anything else uses it).
- **Keep** `retire_po_snapshot`, renamed for its one remaining job: removing leftover copies at the start of
  a compile, for one release.
- **Configuration:** drop `snapshot_path` and `TranslationField.SNAPSHOT_PATH`. This is a configuration JSON
  field, so children and parents must change together in this commit.
- **Tests and docs:**
  - migrate the tests above;
  - add a permanent test for the case in §4 (cache unusable, previous compilation, a document loses all its
    translations, the document's RST is touched), with negative controls;
  - add the reverse check that an unchanged document is not touched.
- **Qualify** on the Reduced Manual:
  - Git-disabled touching build after a cache deletion and after an identity migration;
  - a document's translations removed;
  - Git-on and Git-off LiveHTML sessions;
  - recovery replay rejection.
- **Cost:**
  - a Git-off LiveHTML generation saves the 19.6 MB rewrite;
  - the conventional full compile saves the snapshot write and, in the fallback, the second catalogue parse
    (`load_po(snapshot)`). That parse has not been measured yet; measuring it is part of qualification.

**R-B: partial, with no behaviour change.** Stop writing the copy whenever `no_touch_rst` (its reader is then
disabled), and retire a stale one there, as P49 does for Git. This removes the FS-4 waste in Git-off
LiveHTML. A *later* touching build whose cache is then also unusable finds no copy, however, so R-B alone
re-opens the §4 gap for that sequence. R-B is safe only together with R-A.

**Recommendation:** R-A. It replaces the copy's single recovery role with data the compile already has, and
adds the missing test. It needs the owner's or the Conductor's go-ahead, because it changes the touching-mode
fallback and a persisted configuration field.

## 6. Ownership and sequencing

- **Files:** `smart_mo_compile.py`, `incremental_compiler.py`, `common/build_config.py`, the tests above and
  the docs. None of them is in the logging lane's list. The `mihr_*` modules are not involved.
- **Depends on neither L3 nor L3b.** None of these files is in L3 or L3b.
- **Commit order:** independent of L3 and L3b, but committed after them so that the C5 increments stay in
  order.

## 7. Addendum: the approved design, as implemented (written before code; amended where the code taught us)

**Base.** 3472d419e (the Conductor moved the base from 943da929a; the difference is
`tests/conductor/legacy_view_quarantine.py` only, committed by the Conductor as evidence tooling, auditor
R57-1). That supersedes the earlier request to record a keep/commit decision for the tool here.

**Correction to §4 found by the test-first step.** §4 assumed that a document which lost every translation
loses its shard. It does not: `_add_empty_shards_for_untranslated` gives every source document a shard,
empty when untranslated. So "touch the deleted slugs" alone (R-A as first written) would have missed the gap
case: the test written first (`test_touch_recovery_native.py`) showed y's shard is rewritten empty, not
deleted. The fallback is therefore **every shard whose new bytes differ from the shard on disk, plus every
shard that is deleted** (`_touch_rsts_for_changed_shards`). This is the same information the cached
`DOC_HASHES` comparison uses (hash of each shard's bytes), taken from the previous compile's output instead
of from the cache. The orphan shard is excluded (Sphinx reads it for no document), as in the hash path.

**Equivalence to the snapshot diff.** The snapshot diff named every document that references a msgid whose
effective translation changed (by the *new* catalogue's locations, plus the old ones). A shard's bytes change
exactly when an effective translation it contains changes, a message is added or removed, or the runtime
metadata changes; a location move changes both shards. Over-inclusion relative to the old diff: a metadata
change (e.g. plural forms) touches every document, which the old diff did not, and is correct (every shard
changes). Under-inclusion: none, because a document's translations are all in its shard.

**Cost.** The fallback serializes each new shard once and hands the bytes to `_emit_shards`, which no longer
serializes them again; it reads each existing shard once (the same bytes `_write_shard_if_changed` reads).
Removed: one full normalized catalogue write per accepted generation (19.6 MB vi) and, in the fallback, a
second full catalogue parse.

**Persisted configuration.** `translation.snapshot_path` appears in the configuration snapshot JSON
(`write_snapshots`) and in the translation fingerprint. `from_json` rebuilds from stored *inputs*, never from
projections, so an old file is read unchanged; the launcher's diff reports the field once as removed. The
warm-start fingerprint already includes the `tools/` tree, so this change invalidates it no more than any
tools change. No shim. Test: `test_a_snapshot_written_before_the_catalogue_copy_was_retired_is_still_read`.

**Remains.** `retire_po_snapshot` computes the legacy path itself (`LEGACY_PO_SNAPSHOT_SUFFIX`) and runs at
each compile under the language lock and at `IncrementalCompiler.prime`. It can be retired once no build root
written before L4 is in use (the owner's production roots run one build with L4).

**Also removed as dead after the change.** `_msgid_to_translation` (only the snapshot diff used it),
`source_bytes` plumbing in the compile (it existed to publish the copy), `DeferredCache.source`,
`ShardRunConfig.catalogue_in_git` and `.snapshot_path`, `TranslationField.SNAPSHOT_PATH`,
`TranslationCacheSuffix.SNAPSHOT`, the `snapshot_contexts`/`write_po_atomic` imports in the compiler.
