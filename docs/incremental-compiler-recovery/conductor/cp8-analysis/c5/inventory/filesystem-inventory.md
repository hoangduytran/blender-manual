# CP8 C5: server filesystem inventory (read-only)

HEAD f75f32827, 2026-12-20. Owner 2026-12-20 01:00 (server filesystem consolidation), 00:02 (retention
inventory), 23:25 (pin retention, steps 1–2), auditor findings FS-1 to FS-6 (conductor note 01:03).
Nothing was deleted, moved or written in the repository, the managed roots or any store. Raw data:
`raw-filename-literals.txt` (every file-name literal in `tools/`, `build_files/`), `raw-constant-references.txt`
(AST: every function that uses each file-name constant), `raw-type-references.txt`.

Method: every server-generated name was found from the literals and constants in `tools/`, `build_files/` and
`manual/conf.py`, then each constant's users were listed by AST (`scripts/refs.py`), including Sphinx hooks
(`managed_sphinx_hook`, `i18n_shards`, `repeatable_builder`, `conf.py setup`) and dynamic imports
(`index_builder`, `heading_cache`, `serve_docs`). The real roots `build-managed/` and `build/` were listed with
`ls`/`stat` only. The auditor's `audits/fs-inventory-cp8.md` is not on this machine's disk (searched `/`), so
FS-1…FS-6 are taken from the conductor note.

Class: **A** authoritative, **D** derived (rebuildable from native inputs), **T** temporary (exists only during
an operation), **R** recoverable (operational record whose loss forces a slower but correct path), **O** obsolete.
"Native inputs" = RST, PO, conf, theme, images. "Sweeper" = a startup or later step that removes a leftover
after a kill.

## 1. Table

### 1a. Managed build root (`<root>` = `build-managed/`, `build/`, Reduced `build/tests/`)

| # | Name (where) | Owner / writer | Readers, purpose | Class | Created / updated / removed | Recoverable from | Startup / shutdown / kill / recovery / rollback | Growth, cleanup |
|---|---|---|---|---|---|---|---|---|
| 1 | `.resource-only-v1` (root) | `resources.prepared_tree.prepare` (`MARKER`) | `managed_root`, `marked_root`, `managed_sphinx_hook.scope`, `heading_cache`, `index_builder`, `reload_response`, `serving._cleanup_abandoned_snapshots`, `incremental_compiler._managed_paths`, `conf.py setup` — "this root is managed" | A (marker) | first managed prepare; never removed | re-created by prepare of an empty root only (an existing unmarked root is refused) | gate for every managed path | 0 B, fixed |
| 2 | `.stable-image-links-v1` (root) | `prepare`, `watcher.run_live` (`STABLE_LAYOUT`) | marks the stable shared-image link layout | A (marker) | first prepare/live start; never removed | re-created | — | 0 B |
| 3 | `.lock` (root) | `resources.resource_names.LOCK_FILENAME`; flock by `managed_command.run_managed`, `prepared_tree._refresh_shared/prepare`, `watcher.LanguageRenders.build`, `run_live.refresh_checksums`, `prewarmed_sphinx._work/_start_english` | serialises shared-resource publication | T-lock (persistent 0-byte flock file) | first use; never removed | — | flock released by the kernel on kill | 0 B, fixed |
| 4 | `.stage6-session.lock` (root) | `prepared_tree.session`, `watcher.run_live` | one integrated build or live session per root; `watcher.request_stop` probes it | T-lock | first use; never removed | — | kernel releases on kill | 0 B |
| 5 | `.stage6-control/` (+ `stop` request) | `watcher.run_live` (mkdir, unlinks the stop request), `request_stop` (touch) | `Routing`: stop request to the live owner | T | live start; dir never removed, request removed at next start | — | stale request removed at start | tiny |
| 6 | `.build_config.json` (root) | `common.build_config.write_snapshots` (`snapshot_path`) | `launcher` diffs against the previous run | R | every launcher run | re-written | — | 5 KB |
| 7 | `.build_config.<fingerprint>.json` (root) | `write_snapshots` (`invocation_snapshot_path`) | handed to children (`build_commands`, `prewarmed_sphinx`, `serve_docs --build-config`) | T-ish | one per distinct configuration; **never removed** | re-written | — | one file per configuration ever used (2 in `build-managed`, 2 in `build`): unbounded, no cleanup (finding F-7) |
| 8 | `.serve_docs_opts` (root) | `serve_docs.main` (`STATE_FILENAME`) | `serve_docs --restart` re-reads options | R | every server start | re-written | — | 145 B |
| 9 | `.serve_docs_reload.<port>` (root) | `serve_docs._serve_until_stopped` (`RELOAD_MARKER_PREFIX`; PID of a reload-capable liveall listener) | `serve_docs --reload` (`_reload_listener`), `tests/manual_livehtml_browser.py` | T | each liveall HTTP listener start; removed in `finally` (SIGTERM handled since 9f51a7d83, 2026-12-15 13:41) | — | **SIGKILL leaves it; no sweeper**; name keyed by port, so an ephemeral port is never reused | **10 stale in `build-managed` (FS-1, §3)** |
| 10 | `.manual-warm-benchmark.lock` (root) | **test only**: `tests/manual_warm_benchmark.py exclusive()`; probed by `tests/conductor/bench_txn.root_locked` | benchmark exclusion | T (test) | each benchmark run; never removed | — | — | **in the production root (FS-3, §3)** |
| 11 | `.images.json`, `.static.json` (root) | `resources` manifests (`resource_names`, `prepared_tree.save_manifest`) | shared image/static manifests; `prewarmed_sphinx` fingerprint inputs | D | prepare / resource refresh | rebuilt by prepare from `manual/images`, theme | — | 0.9 MB / 9.5 KB, replaced |
| 12 | `.stage6-image-geometry.json` (root) | `resources.image_geometry.publish_geometry` (one writer, C5a) | `read_geometry`, `livehtml.sphinx_documents.dimensions`, `warm_start` | D | resource refresh | rebuilt from images | — | 1.2 MB, replaced |
| 13 | `<lang>/.stage6-image-references.json` | `image_geometry` (`REFS`), `sphinx_documents.finish` | `affected_documents`: image → documents impact | D | per render | rebuilt by a full render | — | 0.4 MB/lang |
| 14 | `.stage7-search-sections.json` + `.stage7-search-sections.lock` (root) | `search.heading_cache.build_live_sections` (lock = `cache_path.with_suffix('.lock')`) | managed Find section headings; `warm_start` input | D + T-lock | Find refresh | rebuilt from doctrees | lock persistent 0 B | 1.1 MB |
| 15 | `.warm-start-v1.json` (root) | `incremental_build.warm_start.store` (`RECEIPT`) | `warm_start.matches` (skip-build proof), `watcher.run_live` | R | verified build/live start | absence = full verification | — | 163 B |
| 16 | `<lang>/.external-dependencies-v1.json` | `warm_start.record_dependencies` | `warm_start.inputs/outputs`, `tracked_documents.install` | D | build | rebuilt | — | small |
| 17 | `<lang>/.actual-static.json` | `resources.sphinx_static_assets.publish` (`ACTUAL_MANIFEST`) | `prepared_tree.owned_generated`, `managed_sphinx_hook.prepared` | D | prepare | rebuilt | — | 1.5 KB |
| 18 | `<lang>/.direct-common.json`, `<lang>/.prepared-overrides.json` | `prepared_tree.prepare/_refresh_shared` | `urls.page_context`, `managed_sphinx_hook` | D | prepare | rebuilt | — | tiny |
| 19 | `<lang>/.stage6-resource-reload` | `livehtml.reload_response.touch_reload_markers` | `resource_token`, `serving.dom_fragment` (browser reload token = mtime) | T-token | touched on resource change; never removed | — | — | 0 B |
| 20 | `shared/_images`, `shared/_static`, `<lang>/_images`, `<lang>/_static` | `resources.prepared_tree`, `images.set_link` | HTTP | D | prepare | rebuilt from sources | — | KEEP (owner 01:00) |
| 21 | `<lang>/**.html`, `searchindex.js`, `objects.inv`, `_sources/`, `.buildinfo`, `.htaccess` (`404.py`) | Sphinx HTML builder | HTTP, browser | D | render | native build | — | KEEP |
| 22 | `.doctrees/<lang>/environment.pickle`, `*.doctree` | Sphinx; `prewarmed_sphinx._environment_snapshot` stages then renames | Sphinx, MIHR, `warm_start` | D (native Sphinx working state) | render | native `-E -a` build | MIHR recovery: guard (#24) + Git pin, else fresh native build (6a7c8b7d9) | KEEP |
| 23 | `.doctrees/<lang>/.pending-document-removals.json`, `.pending-document-additions.json` | `incremental_build.document_removals.collect/finish` (`durable_json`) | write-ahead journal of document removals/additions; `pending_changes`, `_verify_lifecycle` | R (journal) | on add/remove; rewritten empty when settled | replay of the journal; absence = no pending work | interruption-safe by design | small |
| 24 | `.doctrees/<lang>/.mihr-environment-git` | `translations.environment_authority.mark` | `guarded`, `needs_native_preparation`: the native pickle must not be trusted | R (guard) | before invalidating the native pickle; removed by `retire_native_guard` | — | forces native preparation at start | 13 B |
| 25 | `.doctrees/<lang>/.included-source-owners.json` | `translations.fragment_owners.publish` | `fragment_owners.read`: include-fragment → documents | D | render | rebuilt by a full read | — | small |
| 26 | `.doctrees/<lang>/.prewarmed-environment-*/` | `prewarmed_sphinx.PrewarmedRenderer.run` (`TemporaryDirectory`), `mihr_multi_render._staging_directory` | environment staging before rename | T | per render; removed on normal exit | — | **kill leaves it; no sweeper** (serving only skips it, `_is_staged_page`) | finding F-9 |
| 27 | `.doctrees/<lang>/.english-edit-<pid>-*/` | `prewarmed_sphinx` English stage | English edit staging | T | per English render | — | **swept** by `discard_stale_stages` when the owner PID is gone | bounded |
| 28 | `.i18n_shards/locale/<lang>/LC_MESSAGES/<doc>.mo` (+ `.retired` render-proof markers) | `smart_mo_compile` / `incremental_compiler`; `build_files/extensions/i18n_shards._finish_render` | Sphinx catalogue discovery | D | per compile | full compile from PO | — | KEEP (MO shards) |
| 29 | `.translation_cache/<lang>.compile-receipt.json` | `translations.compiler_receipt` (durable JSON) | every recovery decision; holds `environment_git` (receipt pin) and `environment_git_completed` | **A** (operational record) | each acknowledged generation | none exact; loss → full native rebuild | central to startup/recovery/rollback; restoring an older receipt rolls the pin back (§5 of mihr-git-inventory) | 1.8 KB |
| 30 | `.translation_cache/<lang>.pkl` | compiler cache (`smart_mo_compile`, `incremental_compiler` `DeferredCache`) | semantic map + shard layout for incremental compile | D | each persisted compile | full compile from PO | — | 26 MB vi (Full) |
| 31 | `.translation_cache/<lang>.po.snapshot` | `smart_mo_compile._publish_po_snapshot`, `DeferredCache.persist`; **skipped** when `catalogue_in_git` (P49), retired by `IncrementalCompiler.prime` | only the conventional compile's `_touch_rsts_for_snapshot_diff` (disabled by `no_touch_rst`, which LiveHTML requires) | D, **duplicate copy of the PO** (FS-4, §3) | after each accepted conventional generation | the PO itself / Git published blob | LiveHTML writes but never reads it when Git is off | 19.6 MB vi, full rewrite each time | **Retired by CP8 C5 L4:** written in no mode; the touch fallback compares new shards with those on disk; `retire_po_snapshot` removes an earlier build's copy.
| 32 | `.translation_cache/<lang>.lock` | `build_config.lock_path`; flock by the compiler | one compiler per language | T-lock | persistent 0 B | — | kernel releases | 0 B |
| 33 | `.translation_cache/<lang>.recovery-baseline-<sha256>.pkl` | `translations.compiler_recovery._baseline_path` | bounded recovery chain baseline | D | on chain restart; older ones removed by `discard_superseded` | full compile | — | bounded by `discard_superseded` |
| 34 | `.translation_cache/<lang>.unresolved-<digest>.json` | `compiler_receipt.unresolved_record_name` | unresolved-reference record | R | on unresolved references; removed by `retire_unresolved` | — | — | bounded |
| 35 | `<lang>/searchindex.pkl.gz` (+ `.searchindex.pkl.gz.*` temp) | `search.index_builder` (`NamedTemporaryFile` then rename), `po_watcher` | `serve_docs` Find | D | per Find publish | rebuilt from PO + RST | temp left on kill (no sweeper) | 6.5 MB/lang |
| 36 | `<lang>/repeatable.po`, `repeatable_mismatch.txt` | `build_files/extensions/repeatable_builder` | translators / find-replace REPEAT workflow (`repeat_0000.po`); QA | D (compat export, REPEAT-JSON §2) | when records change or file missing | rebuilt from `env.repeatable_records` | — | 3.3 MB |
| 37 | `<lang>/reading_hints.json`, `<lang>/manual_config.json` | `repeatable_builder` (hints), `common.build_config.write_client_document` (one writer) / `conf.py` (unmanaged) | browser pills, client configuration | D | per generation / config | rebuilt | — | 2.2 MB / tiny |
| 38 | **`<lang>/repeatable.pkl.gz`, `<lang>/repeatable.fingerprint`** | **none** (writer retired in 32710d5d2, 2026-12-19) | **none** (32710d5d2 also removed the `tests/conductor/cache_inventory.py` listing; docs only) | **O** (FS-2) | left by builds before 32710d5d2 (`build/vi` Dec 14, `build-managed/vi` Dec 15) | — | never touched | 828 KB + 65 B per root. **Resolved:** both pairs quarantined 2026-12-20 ~02:12 (LEDGER P133; owner 02:03 §2); no production reference remains; the retired names are enforced by architecture check h (CP8 C5 L5). The Reduced Manual master's pre-32710d5d2 fixture roots still hold pairs; out of the quarantine's scope, inert |
| 39 | `<root>/.find-native-*/` + `.serving-owner` | `livehtml.serving.NativeSnapshot` (`TemporaryDirectory`) | served native Find view | T | per native snapshot | — | **swept** at serving start by `_cleanup_abandoned_snapshots` (flock on `.serving-owner`) | bounded |
| 40 | `<root>/.shared-publication-*/` | `prepared_tree._refresh_shared` (`TemporaryDirectory`) | shared-resource staging | T | per refresh | — | kill leaves it; no sweeper | F-9 |
| 41 | `<dst dir>/.link-*/`, `NamedTemporaryFile` beside images | `resources.images.set_link` / copy | atomic link/copy staging | T | per image | — | kill leaves it; no sweeper | F-9 |
| 42 | `<checkout>/.actual-static-*/` (**checkout root**, not the build root) | `resources.sphinx_static_assets.prepare_actual` (`TemporaryDirectory(dir=repo)`); `.actual-static-worker-v1` marker (`sphinx_ui`) | static-asset scratch Sphinx | T | per prepare | — | kill leaves it in the checkout; the watcher ignores its events (`EventStream`) | F-9; none present now |
| 43 | `<root>/.sphinx-ui/<lang>/LC_MESSAGES/sphinx.mo` | `translations.sphinx_ui._initialize` | Sphinx UI translation for scratch builds | D | first use | rebuilt | — | tiny |
| 44 | `.<file>.*` durable-write temps | `common.durability.replace_file/durable_json` (`mkstemp` + `os.replace`), `po_catalog` (PO temp beside the catalogue), `prewarmed_sphinx` | atomic writes | T | per write | — | kill between write and rename leaves a temp; no sweeper | F-9 |
| 45 | `/tmp/manual-view-*/control` (outside every root) | `livehtml.watcher.run_live` (`TemporaryDirectory(prefix=SERVING_SOCKET_PREFIX, dir='/tmp')`) | synchronized serving control socket | T | per synchronized live session | — | **127 stale directories in `/tmp` now** (Dec 18–19); kill leaves them; no sweeper | F-10 |
| 46 | `$TMPDIR/manual-render-proof-*` | `render_acknowledgement.run_sphinx` (`TemporaryDirectory`; holds `ticket.json`, `partition.json` (`mihr_multi_render.write_partition`), `.retired` proofs, `SEED_DISCARDED` marker) | render proof of one Sphinx run | T | per render | — | kill leaves it (system temp) | small |
| 47 | `document-state.json` (MIHR proof dir) | `mihr_reconciliation` / `mihr_multi_proof` (`PROOF_FILE`) | MIHR document-state proof | T/R within one generation | per MIHR generation | — | — | small |

### 1b. Private MIHR home (`<private parent>/<checkout>-<key>/`, only when Git persistence is enabled)

Production: **no store exists** (default parent `../livehtml_git_repo` resolves to
`…/en-manual/livehtml_git_repo`, absent; Git persistence is off by default). 339 evidence stores and every
test `tmp_path` store use the layout below. Details, refs and classes: `mihr-git-inventory.md`.

| # | Name | Owner / writer | Purpose | Class | Lifecycle | Kill / recovery | Growth, cleanup |
|---|---|---|---|---|---|---|---|
| 48 | `mihr.git/` (bare) | `translations.mihr_repository.MihrRepository.initialize` (staged in `.mihr-init-*`, renamed) | the single authoritative historical store (owner 01:00) | **A** | created on first use; never removed | `salvage` renames a damaged repo aside | packs: §3 measurements |
| 49 | `mihr.git/objects/pack/pack-*.{pack,idx,rev}`, `multi-pack-index`, `objects/info/packs`, loose objects | Git via `EnvironmentGit._commit` (fast-import), `commit_snapshot`, `compact`, `merge_small_packs`, `refresh_pack_index`, `collect_unreachable` | object store | A | one small pack per environment save; merged in-session at 16 small packs; full rewrite at startup when ≥128 packs or temporaries | `repack -a -d` writes before deleting | grows with history (§3) |
| 50 | `mihr.git/objects/pack/tmp_pack_*`, `tmp_idx_*` | Git, left by a killed Git process | — | T | — | removed by `remove_stale_temporaries` (in-session, older than the Git timeout) and `collect_unreachable` (startup, any) | 3 evidence stores still hold one (runs 32, 33, 36) |
| 51 | `mihr.git/refs/...` | see mihr-git-inventory §2 | — | A / T | — | — | one loose file per ref (no `pack-refs` is ever run) |
| 52 | `.mihr.lock`, `.mihr.init.lock`, `.mihr.maintenance.lock` | `MihrRepository.locked`, `initialize`, `maintenance` (`private_git.owned_lock`) | shared/exclusive repo lock, init lock, single maintenance | T-lock | persistent 0 B | kernel releases | fixed |
| 53 | `.mihr-init-*/` | `MihrRepository.initialize` (`TemporaryDirectory`) | atomic repository creation | T | first use only | kill leaves it; no sweeper | at most one per failed init |
| 54 | `.mihr.git.damaged-<uuid>/` | `MihrRepository.salvage` | damaged repository set aside, never deleted | R (evidence) | on fsck failure | counted (`damaged_copies`) by `retain`, never deleted | owner decision |
| 55 | `index/<lang>` | Git index per language (`stage`, `--index-file`) | stat cache for snapshots | D | updated per stage | re-hashed if missing; deleted by `salvage` | 6 KB/lang |
| 56 | `index/.<lang>.lock` | `MihrRepository.locked(language)` | language lock | T-lock | persistent 0 B | — | fixed |
| 57 | `index/<lang>.lock` | Git's own index lock | — | T | — | stale one removed under the language lock (`locked`) | — |
| 58 | `index/.<lang>.<random>.idx` | `MihrRepository._index_copy` (`mkstemp`) via `stage`/`copy_index` | per-generation staged snapshot | T | removed by `commit_snapshot` (`finally`) or `source_snapshots` | **kill leaves them; no sweeper** (17 in `partition-auth/run7/interrupt`) | F-11 |
| 59 | `<build>-<key>/.<lang>.lock` | `EnvironmentGit._locked` | per-language environment lock | T-lock | persistent 0 B | — | fixed |
| 60 | `<build>-<key>/.environment-pack-*/` | `EnvironmentGit._commit` (`TemporaryDirectory`; pack edges) | fast-import edge file | T | per save | kill leaves it; no sweeper | F-11 |
| 61 | `<build>-<key>/<lang>.git` (legacy) and `.<lang>.git.migrated-<id>` | before P44; `EnvironmentGit._migrate_legacy` renames after fetch | per-language store; kept copy after migration | O (transitional, MIHR-REPOSITORY §9.1) | migrated on first open; copy never deleted | — | removal condition recorded in §9.1 |

## 2. Findings

| ID | Finding | Evidence | Proposal (no change made) |
|---|---|---|---|
| FS-1 | 10 stale `.serve_docs_reload.<port>` markers in `build-managed` | §3 | Root cause found; remove the 10 files (owner-approved step); add a stale-marker check (PID not alive → unlink) in `serve_docs` before writing, or key by PID; keep benchmarks off the real root |
| FS-2 | `repeatable.pkl.gz` + `repeatable.fingerprint` in `build/vi` and `build-managed/vi`: no writer since 32710d5d2, no reader | grep of `tools`, `build_files`, `conf.py`, tests (none since 32710d5d2; an earlier reading said `cache_inventory.py` listed it, which 32710d5d2 had already removed) | **Obsolete**. `build-managed/en` has none. **Resolved:** quarantined (02:03 §2); references retired and enforced (CP8 C5 L5) |
| FS-3 | `.manual-warm-benchmark.lock` in the production managed root | §3 | Test-only lock written by `tests/manual_warm_benchmark.py` whose `--build-root` defaults to `build-managed`; remove the file (approval) and stop the default pointing at the real root |
| FS-4 | `.translation_cache/<lang>.pkl` and `<lang>.po.snapshot` | MIHR-REPOSITORY §10; this table #30–31 | `.pkl` = **derived cache** (projection of the PO, reconstructible, keeps saves incremental). `.po.snapshot` = **full duplicate of the catalogue**: with Git on it is not written and a stale one is retired (P49); with Git off it is the conventional compile's touch baseline and is **written but never read by LiveHTML** (`no_touch_rst`). Not a second authority, but a 19.6 MB redundant write per accepted generation in Git-off LiveHTML  **Resolved by CP8 C5 L4** (MIHR-REPOSITORY §10). |
| FS-5 | (not in the conductor note) | — | — |
| FS-6 | read-only listing of the private mihr.git home | `mihr-git-inventory.md`, `raw-listings/home-*.txt` | production has no store; evidence stores listed |
| F-7 | `.build_config.<fingerprint>.json` accumulate (one per configuration, never removed) | `build_config.invocation_snapshot_path` | bounded only by the number of configurations; no lifecycle owner for old ones |
| F-8 | No owner-recorded lifecycle for persistent zero-byte lock files (`.lock`, `.stage6-session.lock`, `.stage7-search-sections.lock`, `<lang>.lock`, `.mihr*.lock`) | table | acceptable (flock files), record as "kept, 0 B" |
| F-9 | `TemporaryDirectory`/`mkstemp` staging in build roots and the checkout has no sweeper after a kill: `.prewarmed-environment-*`, `.shared-publication-*`, `.link-*`, `.actual-static-*` (checkout root), durable-write temps, `.searchindex.pkl.gz.*` | `raw-constant-references.txt`; only `.find-native-*`, `.english-edit-*` and Git `tmp_pack_*` have sweepers | one startup sweep per root under the session lock (reuse the `.find-native-` pattern), not a new mechanism per name |
| F-10 | 127 `/tmp/manual-view-*` socket directories from killed synchronized sessions (plus 1 `/tmp/test-serving-*` from a test) | `ls /private/tmp` | sweep at live start (no owner process) or place under the build root's session |
| F-11 | Private home: `index/.<lang>.*.idx` copies, `.environment-pack-*`, `.mihr-init-*`, `staging-*` refs survive a kill; no sweeper | `raw-listings/home-1.txt` (17 copies), `home-4.txt` (1 staging ref) | sweep under the exclusive lock at startup retention |
| F-12 | Duplicated authority: none found between the receipt, the native pickle and the Git pins (the receipt names the pin; the pin holds the environment). The only content duplicate is `.po.snapshot` (FS-4) | — | — |
| F-13 | Obsolete: `repeatable.pkl.gz`/`.fingerprint` (FS-2; resolved by the ~02:12 quarantine (LEDGER P133; owner 02:03 §2) and CP8 C5 L5); legacy `<lang>.git` / `.<lang>.git.migrated-*` (transitional, condition recorded) | — | — |

## 3. FS-1 and FS-3: who wrote into the real managed root

Evidence (all `stat` of `build-managed/` and the benchmark output directories in `~/Downloads`):

- `.manual-warm-benchmark.lock`: birth and mtime **2026-12-15 03:18:02 UTC**. The first warm benchmark run
  is `BLENDER-WARM-BENCHMARK-20261215-031802` (same second). Twelve runs follow, 03:18:02–04:40:55, ten of them
  on `build-managed` (`build-managed` named in their `.md`).
- The writer is `tests/manual_warm_benchmark.py` `Job.exclusive()` (line 459: `os.open(self.root/'.manual-warm-benchmark.lock', O_CREAT…)`),
  never removed; its `--build-root` defaults to `build-managed` (line 1378), i.e. the owner's real managed root.
  `tests/conductor/bench_txn.root_locked` only probes it.
- The ten reload markers' mtimes (03:18:06, 03:19:23, 03:21:36, 03:24:11, 03:29:52, 03:42:24, 03:51:38,
  04:05:24, 04:29:26, 04:41:02) are each within seconds of a benchmark run start (031802, 031920, 032132,
  032404, 032948, 034220, 035134, 040516, 042922, 044055). Each run's `start_watcher()` binds an ephemeral
  port (`sock.bind(('127.0.0.1', 0))`, line 526) and starts `liveall --port <port>`; `serve_docs` writes
  `<root>/.serve_docs_reload.<port>` when its liveall listener is ready. `.serve_docs_opts` names the last port,
  60447.
- Why they stayed: at that time (`36cbd7664`, 04:36 UTC) `serve_docs` had no SIGTERM handler (added by
  9f51a7d83 at 13:41 UTC the same day). The watcher stops the server with `launcher.terminate_all`
  (SIGTERM), so the process died without running the `finally` that unlinks the marker. Since 9f51a7d83 a
  SIGTERM unwinds and unlinks; a SIGKILL (the `terminate_all` escalation, or a test kill) still leaves the
  marker, and nothing removes markers for dead PIDs.
- No pytest test writes into `build-managed` (only `tests/manual_warm_benchmark.py` names it; the rollback
  rehearsal `upgrade_rollback_rehearsal.sh` copies it into a disposable checkout).
