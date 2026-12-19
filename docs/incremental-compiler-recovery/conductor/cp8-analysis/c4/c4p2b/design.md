# CP8 C4p-2b design: publication consistency of the reading-hint resources

Base: HEAD dc62b87d9, branch feature/new_make_for_foreign_languages. No commit, no stage.

## Problem

1. **Native publication window (owner 15:00 R6, 16:19 item 4).** In managed LiveHTML a native render
   is protected by `ServingState.native_begin` / `native_commit`: old pages are served from a
   `NativeSnapshot` until the new HTML and Find switch together. `reading_hints.json` is not in the
   snapshot (`PAGE_GLOB = "*.html"`, serving.py:45; copy loop serving.py:487-509) and every non-HTML
   file is served straight from disk (serve_docs.py:888-892). Between the render's `build-finished`
   (which rewrites the hints) and `native_commit`, a browser can pair the old HTML with the new hints.
2. **Hints regeneration depends on repeatable.po (16:19 item 2).** `_export_reading_hints`
   (repeatable_builder.py:454-486) derives whenever `po_rewrite_reason(...) != NONE`
   (repeatable_builder.py:364-376). With `is_check_repeatable` off the catalogue is never written,
   so the reason is always MISSING and the derivation (about 0.3 s on Full vi) runs on every build
   (review C4p-1 N10). With it on, the 15 ms schema parse still runs on every build.
3. **S4 (review-cp8-c4p1).** Managed renders (`shared_stage5d`) write no `manual_config.json`:
   conf.py connects `_write_client_configuration` only in its unmanaged branch (conf.py:723-759),
   because MIHR accepts only native or managed `build-finished` listeners
   (`mihr_authoritative._listeners_are_native_or_managed`, :78-88, `_MANAGED_LISTENERS` :50-53).
   A managed one-shot static build is therefore hosted without configuration. In addition the
   managed warm-start receipt (`incremental_build.warm_start.inputs`, :128-168) does not cover the
   client projection, so a pilling toggle would skip the managed build and leave a stale file.

## Existing mechanisms reused

| Need | Existing mechanism | Where |
|---|---|---|
| Records and their revision, rolled back with every pin | Sphinx environment attributes `RepeatableEnv.RECORDS`, `REVISION`, `REVISION_TIME`, minted in `on_env_updated` before Sphinx pickles the environment | repeatable_builder.py:324-353; constants.py:391-402 |
| Rollback, older pins, restart | `EnvironmentGit.recover` / `materialize` restore the whole native pickle (env attributes included); `environment_authority.prepare_native` materializes the receipt pin, else the completed pin | environment_git.py:753-774; environment_authority.py:468-509 |
| Forcing a pickle when nothing was read | `on_env_updated` returns `[root_doc]` | repeatable_builder.py:352 |
| Derivation of the hints | `repeatable_json.encode_reading_hints` (pure, canonical bytes) | repeatable_json.py:227 |
| Write only changed bytes (ETag kept) | `common.durability.replace_if_changed` | durability.py:309 |
| Native publication protection | `NativeSnapshot`, `native_begin`, `ServingState._page` fallback, `native_commit` single visibility point | serving.py:195-210, 303-323, 487-509, 561-584 |
| Snapshot copy | `_page_copy` (APFS clone, else `copy2`) | serving.py:170-192 |
| Revalidated serving | `serve_revalidated_asset` (weak ETag from `file_stamp`, 304, HTTP/1.1 + close) | reload_response.py:150-178 |
| Client document | `MultiLanguageBuildConfig.client_document` + `durable_json` (canonical JSON + newline, identical bytes kept) | build_config.py:1183-1193; durability.py:346 |
| Managed render `build-finished` | `resources.managed_sphinx_hook.finish`, an accepted managed listener; app attributes `ManagedRenderAttr` are its existing channel | managed_sphinx_hook.py:32-38, 399-419 |
| Managed warm start | `warm_start.inputs` fingerprint | warm_start.py:128-168 |

## Design

### A. Hints derived from the environment, independent of repeatable.po

- New environment attribute `RepeatableEnv.READING_HINTS = "repeatable_reading_hints"`, a plain
  tuple `(READING_HINTS_SCHEMA_VERSION, sha256 hex | "")`: the digest of the bytes
  `encode_reading_hints` derives from the records the REPEAT revision names ("" when the records are
  refused: no file must exist).
- Set in `on_env_updated`, **in the same step that mints the revision** (records changed, fresh or
  pre-revision environment), plus once for an environment that lacks it or names another schema. The
  bytes derived there are kept on `_BuildState` for `build-finished`, so the derivation still runs once
  per record change. Like the revision, an environment that read nothing asks for the root document so
  Sphinx pickles it (existing mechanism, one time per environment).
- `build-finished` (successful build): the catalogue is still removed first when not current
  (C4p-1c ordering kept). The hints are then compared with the recorded digest: read the file and hash
  it (about 3 ms for 2.2 MB). Equal: nothing to do. Different, missing or damaged: write the bytes
  derived this build, or derive them again (rollback, deleted or edited file); `replace_if_changed`
  keeps an unchanged file's stamp. `""`: the file is removed.
- Failed build that changed records: unchanged (catalogue and hints removed).
- Why it is correct after a stop, a rollback, an older pin or a restart: the digest is pickled with
  the records it describes, before the file is written, and travels with every pin
  (`recover`/`materialize` restore the whole pickle). Whatever the on-disk file holds, the next
  build compares it with the digest of the records it actually holds. No ordering between files is
  needed, so the C4p-1c crash is covered without depending on the catalogue; the C4p-1c removal order
  stays for the catalogue itself (F2 test).
- Gains: no derivation on a build whose records are unchanged, whatever `is_check_repeatable` says;
  a hand-edited but valid file is now detected (review C4p-1 N6 limitation closed).

### B. Native publication: the hints switch with the HTML

- `serving.py`: `GENERATION_RESOURCES = (READING_HINTS_FILENAME,)`, the non-page files a native
  render rewrites that describe the published pages.
- `native_begin` also copies each existing generation resource into the same `NativeSnapshot`
  (`_page_copy`) and records the live file's `file_stamp` (checked unchanged across the copy). An
  absent resource is recorded as absent.
- New `ServingState.generation_resource(language, path)`: under the serving lock, opens the visible
  generation's copy: the snapshot copy while `state.fallback` is set, the live file otherwise; returns
  the open stream and the stamp that names it (the recorded live stamp for a snapshot copy, so an
  unchanged file keeps its ETag across the window). Returns `None` for any other path. Opening under
  the lock means `native_commit`'s cleanup cannot remove the copy between selection and read.
- `reload_response`: `serve_revalidated_asset` is split into opening the file and the existing send
  logic `send_revalidated(handler, stream, content_type, identity=None)`; no second ETag/304 code.
- `serve_docs.do_GET`: for a managed language, a non-HTML request first asks
  `serving.generation_resource`; other files keep `serve_revalidated_asset`.
- MIHR publications (`commit`) cannot change the hints (MIHR refuses REPEAT changes,
  `repeat_unchanged`), so the resource needs nothing in the MIHR path. After `native_commit` the
  existing reloads apply (DOM 409 reload, poll token), and a reloaded page revalidates.

### C. manual_config.json for managed renders (S4): as implemented (supersedes the first draft below)

- **Writer.** There is one writer, `MultiLanguageBuildConfig.write_client_document`. It is reached
  through `MultiLanguageBuildConfig.publish_client_documents()`, which runs for HTML builders only.
- **Callers.**
  - `write_snapshots()`, through `launcher.announce`: unmanaged commands, the non-verified managed
    one-shot path, and the managed live start (after `run_live`'s receipt check).
  - `managed_command.run_managed`, before its warm-start check. This covers the verified early return,
    `snapshot` and every other managed one-shot command (review-c4p2b B1).
  - conf.py's unmanaged `build-finished`, which also covers a bare sphinx-build.
- **Warm start.** `warm_start.outputs` leaves `UNBUILT_OUTPUT_FILES = {manual_config.json}` out of
  every language's output fingerprint. Publishing the file therefore never makes a build look stale
  (review-c4p2b B2), and the client projection is no warm-start input (auditor R18-1).
- **No publication:** a managed live `stop` and `restart-server`.

**Superseded first draft (auditor R18-1: a toggle would have rendered; reverted):**

- One writer: `MultiLanguageBuildConfig.write_client_document(output_dir)` beside `to_json`
  (the owner already writes its own snapshot): `durable_json(<out>/manual_config.json,
  self.client_document(), mode=OPEN_FILE_MODE)`.
- Unmanaged builds: conf.py `_write_client_configuration` calls it (behaviour unchanged).
- Managed renders: conf.py's `shared_stage5d` branch passes the bound writer to the managed render
  hook through its existing app-attribute channel (`ManagedRenderAttr.CLIENT_CONFIGURATION`); the hook's
  `finish` calls it after its resource checks pass, on a successful build. The listener stays the
  managed hook's, so MIHR's listener gate is unchanged. Not in launcher.py or managed_command.py.
- `warm_start.inputs` adds the client projection to the build record, so a pilling toggle makes the
  managed build run (0 documents outdated) and republish the file.
- Ownership test extended: only `build_config` names `CLIENT_CONFIG_FILENAME`.

## Alternatives rejected

1. **Store the REPEAT revision the file was derived from in the environment.** Sphinx pickles the
   environment after reading and before writing (sphinx/builders/__init__.py:418-428); the file is
   written at `build-finished`, so the pickle cannot record a later write. Recording the intended
   revision at `env-updated` would claim a file that a stop before `build-finished` never wrote, and
   the file cannot carry the revision (addendum: it would change the ETag on unrelated edits). A digest
   of the derived bytes can be recorded before the write and checked against whatever is on disk.
2. **A sidecar file naming the revision** (`reading_hints.revision`, unlinked before and written after
   the hints). Works, but adds a persisted artifact in served output and an ordering protocol, and
   does not detect a hand edit. Rejected: no new persistent store.
3. **Keep the catalogue as the gate and write a catalogue header even with QA off.** That is the
   300 ms catalogue write the owner asked to remove.
4. **Serve the hints from memory** (bytes in `PublishedView`, like MIHR pages). 2.2 MB per language
   resident, and a second serving path for one file. The snapshot already exists for this purpose.
5. **Hard link instead of a copy in the snapshot.** `link()` changes the inode's ctime, so the live
   file's ETag would change on every native render.
6. **manual_config.json from resource preparation** (`prepared_tree.prepare` /
   `sphinx_static_assets.prepare_actual`): that publishes Sphinx-generated static assets keyed by Sphinx
   values; the client projection is deliberately not a Sphinx value, and it would add a second producer.
7. **Connect conf.py's listener in managed renders and widen MIHR's listener gate.** A gate exception.
8. **The managed hook re-reading the build-config snapshot itself** (`sphinx_config_for_this_process`).
   A second capture of what conf.py already resolved; the composition root passes the callable instead.

## Persisted state

- New pickled environment attribute `repeatable_reading_hints` (plain tuple). Owner:
  `repeatable_builder`. Old environments: computed once, root document re-read so it is saved
  (the same one-time path as a pre-revision environment). This is a persisted-field addition the
  architecture-review skill asks to flag; the brief named the Sphinx environment as the candidate.
- No other persisted format changes. No new file, no SQLite.

## Concurrency and recovery

- `generation_resource` holds `ServingState.lock` only to select and open (the HTML fallback reads
  under the same lock); the body is read and sent after the lock with the open descriptor.
- A crash at any point of `build-finished` leaves a file that the next build compares with the
  pickled digest; a crash inside `native_begin` cleans up the snapshot as before.
- Restart: a new `ServingState` serves disk files, which the completed render made equal to its
  digest; abandoned snapshots are removed by `_cleanup_abandoned_snapshots`.

## Tests (each with a protection-off proof; regression tests fail on dc62b87d9)

- Builder: QA off and no record change → no derivation; hand-edited valid file → corrected;
  rollback with QA off → hints of the restored records; older environment without the attribute →
  computed once; S1 crash test now proves the digest is the protection (negative control: digest
  check disabled) and that the catalogue is not needed (catalogue removal disabled: still current).
- Serving: during native_begin→native_commit a new on-disk file is not served, the snapshot copy is,
  with the old ETag (304); after commit the new one; an absent-before file is 404 in the window;
  restart serves the disk file; negative control: no snapshot copy → new hints with old HTML.
- Managed: `finish` writes manual_config.json through the passed writer, not on failure; conf.py's
  managed branch passes it (real Sphinx app with the `shared_stage5d` tag); warm-start fingerprint
  changes with the pilling setting; ownership AST test.
