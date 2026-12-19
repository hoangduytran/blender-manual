CP8 C4 plan: one shared English source capture (§M, §N). Read-only planning at HEAD 5ea90b0e2.

**Two things to know first:**
- **I changed no files.** I ran the architecture walker in memory only (`python3 -B`, `sys.dont_write_bytecode`), editing `g.edges` in memory. I did not run the full suite.
- **I found no blocker and no conflict between your rules and the standards.** Six decisions are yours (§7). One item is not in your C4 brief: the report's C2 notes move the D2 publish-path merge into C4 (`CODE-CONSOLIDATION-REPORT.md` line 183). It is listed below as an optional step.

**Standards I read:** `CLAUDE.md`, `.cursor/rules/architecture.mdc`, `.cursor/rules/development-discipline.mdc`, the skills `architecture-review` and `code-retirement`, `CODE-CONSOLIDATION-REPORT.md` §3–4, `report-duplicates.md` D5–D7 and D2, `report-cycles-ab537aa5.md`, `tests/architecture/test_architecture.py`, CONDUCTOR-RESUME-PROGRAM §L–§N and §Q (06:02, C4), `ENGLISH-RST.md` §6–§6h-5, and the modules you named.

**Corrections to the reports:**
- The two stale claims the C3 planner found are in report-duplicates **D5**, not D7:
  - `eligibility_inventory.py` does not import `capture_source`; it is only in a docstring.
  - `oracle_check.py` does not import `_document`; it is a node attribute.
- D7 is still accurate, except that `source_versions` already lives in `environment_authority` since C3.
- report-cycles §5 says "C4: no change". That still holds for the strongly connected components (§5 below).

Paths below are relative to `/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual`.

## Architecture-review header

- **Problem:** each English edit renderer reads every English page at startup and keeps its own copy for as long as the process lives. A replaced renderer therefore has no previous source ("no captured source", §M run 34), so the edit renders natively. Each save is read 1 + N times, and the English tree is staged into Git N times. Done when:
  - one read per save is shared by all languages;
  - the previous version survives renderer discard and restart;
  - Git on and Git off both work;
  - nothing in the C4 diff writes a PO file.
- **Existing implementations:**
  - stable read: `catalogue_capture.read`/`Capture`;
  - resident source state: `SourceInventory`;
  - Git: `MihrRepository.blob`/`state`, `LiveSnapshots`;
  - edit pins: `pending_invalidations`;
  - upkeep: closures in `run_live`.
- **Owners after C4:**
  - capture type: `catalogue_capture.Capture`, unchanged;
  - who captures: the watcher, through `SourceInventory.classify` and `Coordinator`;
  - each language's rendered revision: `LanguageRenders`;
  - previous version from Git: `LiveSnapshots` over the existing `MihrRepository`;
  - edit pins and environment-Git upkeep: `environment_authority`.
- **New persisted format:** none (see R11).
- **New switch:** none.
- **New module, class or enum:** none.
- **New concepts:**
  - a per-language association, a plain dict of `name -> (Capture, published)` in `LanguageRenders`;
  - an encode and decode pair for a Capture inside `prewarmed_sphinx`'s existing JSON protocol.

## 1. Where English source is read today, and who keeps it

| # | Who / when | Where (file:line) | What is kept, and for how long |
|---|---|---|---|
| 1 | Watcher, at startup: stat only | `watcher.py:1567` `warm.inputs(... source_signatures=)` → `warm_start.py:127` | `source_signatures`: stat rows, no bytes. Seeds `SourceInventory` (`watcher.py:1633`), only when startup was verified and the source has no links |
| 2 | Watcher, every batch: reads and SHA-256-hashes each changed source | `source_inventory.py:93-101` (own open, hash and stability loop), called from `watcher.py:669` | `(version, digest)` in `SourceInventory.files` and `Coordinator.source_updates`. **The bytes are discarded.** |
| 3 | LiveSnapshots, at startup and every batch, **once per language** | `watcher.py:1563-1564` and `:815` → `source_snapshots.py:121-139` `_stage` → `mihr_repository.py:331-346` `git add --all` into `indexes/<lang>` | A private index copy per language. Git stats the tree N times and hashes a changed file N times. The catalogue goes through `read_stable` (`source_snapshots.py:55-63`, a pass-through to `catalogue_capture.read`) |
| 4 | LiveSnapshots, in the background, per language | `source_snapshots.py:160-168` `_inputs_unchanged` → `repository.unchanged` (diff-files); `:170-192` `_persist` | The observed and published refs `refs/sources/{observed,published}/…` |
| 5 | **Each English renderer process, at its start** (en, plus an edit renderer per translation) | `prewarmed_sphinx.py:1014` → `_english_captures` `:819-844` (stable read of every page), `_capture_is_current` `:847-853` | Local `captures` dict in `_work_english`. **N full copies, lost with the process.** |
| 6 | **Each renderer, on each edit** | `prewarmed_sphinx.py:1028` `catalogue_capture.read(doc2path)` | The new capture replaces `captures[doc]` (`:1046`) |
| 7 | Inside `publish_edit` (fork) | `mihr_english.py:410`, `:475` (`signature(source)`), `:400` dependency times; T2 `:102-115` → `environment_authority.source_versions` `:358` | stat only |
| 8 | Coordinator before and after the render and before acknowledgement | `watcher.py:624-634` `verify_sources`, `:823` `before_ack` | stat only |
| 9 | Find publication | `watcher.py:1343` `SourceInventory(...).verify` | stat only |
| 10 | Recovery of partial or edit pins | `environment_authority.py:379-383` `_verify_sources` | stat only |
| — | Native Sphinx's own read of the page in each language | Sphinx | Authoritative; out of scope |

**Duplicates**
- Rows 2 and 6 read the same new bytes 1 + N times per save.
- Row 5 holds N copies of the English tree.
- Row 3 stages the same English tree N times.
- `read_stable` is a pass-through wrapper.
- Rows 5 and 2 are two resident captures of the same files (§N).

**Lifetime dependencies**
- The previous version lives only in row 5, inside the renderer process.
- A renderer is discarded:
  - by any batch other than one page, which closes the edit renderers (`watcher.py:991-1002`);
  - by any refusal or failure (`watcher.py:1250` `discard_renderer`);
  - by every non-one-source batch, for the English renderer.
- `prime` (`watcher.py:1023-1061`) then starts a new renderer. `PRIME_GAP_SECONDS = 0.25` (`watcher.py:63`, `:1674`) is a timing patch (2f162e1c6): if the next save lands before the new renderer has captured, row 5 refuses the page because its file time is later than Sphinx's read, and the edit renders natively.
- Edit-pin logic (`pending_invalidations.py:338-402`) and the environment-Git upkeep closures (`watcher.py:1432-1438` retain, `:1460-1477` compact, `:1479-1520` bootstrap) sit outside `environment_authority`.

## 2. Target ownership

**The one capture**
- An immutable `catalogue_capture.Capture` (frozen: bytes, identity, read time; it already pickles across processes).
- Only the watcher creates one, on the coordinator thread, by one stable read per changed source:
  - with a trusted inventory: `SourceInventory.classify` calls `catalogue_capture.read`, hashes `capture.data`, and keeps the Capture beside its update. The hash and stability loop at `:93-101` goes. The `resolve(strict=True)` link check stays. **`RuntimeError` from `read` must become `ValueError`.** `Coordinator.process` catches only `(OSError, ValueError)` (`watcher.py:670`), so a raw `RuntimeError` would escape the batch.
  - without a trusted inventory: for the one-modified-page case (`watcher.py:766-768`), `Coordinator.process` makes one `catalogue_capture.read` of that page.
- `Coordinator` holds the batch's captures in `source_captures`, parallel to `source_updates` and cleared with them. It passes them to `build(..., captures=)` (`watcher.py:818-830`).

**Each language's rendered revision (§N "source-revision association")**
- `LanguageRenders.rendered_sources[code][name] = (capture, published)`.
- The same Capture object is shared between languages by reference, so there is no copy and no store.
- The tuple is replaced only in `build` after a successful render whose capture was taken before the render, whose identity is unchanged after it (`catalogue_capture.signature(path) == capture.signature`, the §6a verify-after rule) and which is not racy.
- `published` is True only when this language published the capture through MIHR (`edit_published`).
- `discard_renderer` never touches the association, so it no longer depends on renderer lifetime.
- Python frees a capture once no language refers to it.

**How it reaches a renderer**
- `english_edits.publish` and `publish_translation` take `old`, `new` and `old_published` from `build`.
- With no `old`, they return None before the hold or any renderer round trip, and log "not attempted: no previous source". The page renders natively for that language (per-document fallback).
- `EnglishRenderer.publish(doc, old, new, *, old_published, proof=None)` and `run(doc, old, new, old_published, argv, env, check)` send the captures inside the existing JSON request: base64 data, identity list and read time. The two encode and decode helpers are private in `prewarmed_sphinx`, the owner of the protocol (`_Message`).
- Requests are read unbounded (`for request in stream`); only responses are limited (`_MAX_RESPONSE_BYTES`).
- The worker no longer reads RST. It still checks everything against its own environment, in `publish_edit`.

**The previous-version rule moves to `mihr_english`**
- `_cached_doctree_is_capture(old, read_us, *, clock_floor)`.
  - `clock_floor = not old_published`. For an observed capture it also requires `not old.racy()` and `ambiguous_at(..., change_time=False)` with the floor; that is today's `_capture_is_current`.
  - A capture this language published keeps today's no-floor comparison.
- `publish_edit(..., old_published)` gains a keyword.
- Provenance is passed explicitly, not guessed from timestamps (§L).
- Side gain: after a renderer restart, a page MIHR published stays eligible. Today it is lost, because the floor check rejects it at startup.

**Where the previous version comes from, by mode**

| | Git off (`environment_git` false) | Git on |
|---|---|---|
| In the same session | The resident association; no reread | The same. **No Git read while the revision is in memory.** |
| After a renderer restart | The same association: it lives in the watcher | The same |
| Pages not yet rendered this session, after the watcher starts | Q1. Recommended: one watcher read of every English page after startup settles, with a trusted inventory and the adapter on: 1 read instead of N. The association is `observed`, so the renderer applies the floor rule. Alternative: the first edit of each page renders natively | MIHR Git. `LiveSnapshots` records each language's startup commit, published only when the startup inputs were unchanged. On the first edit, `old = Capture(repository.blob(commit, path), startup_signature[name], read_ns)` is stored into the association. The binding is sound: staging (`:1563`) precedes `warm.inputs` (`:1567`), and exactness (`unchanged()`, Git's racy-safe diff-files) covers that window. It needs the startup records drained first (`snapshots.drain()` exists): Q2. Without exactness or a trusted inventory: native first edit |
| Watcher crash | Resident state is lost; Q1 again on restart | Published refs survive; same as the startup row |

**Composition root (`run_live`)**
- It creates the `MihrRepository` once and passes it to `LiveSnapshots(config, repository)`. Today `LiveSnapshots` creates its own (`source_snapshots.py:114`).
- It creates `LiveSnapshots` before `LanguageRenders` and hands it in.
- No service locator and no dependency-injection framework.

**English staging, once per batch (§Q "redundant English staging")**
- `LiveSnapshots.begin` stages the English tree once (`repository.stage(DEFAULT_LANGUAGE, sources)`) and copies the index for each language.
- `commit_snapshot` adds each language's catalogue blob as today, so the trees, commits and refs are byte-identical.
- The per-language `indexes/<lang>` cache files stop being used. They are not deleted (private repository data).

**Edit pins → `environment_authority`, state passed explicitly**
- `edit_pin_base_locked`, `_is_settled_acknowledgement` and `record_edit_pin_locked` move from `pending_invalidations.py:338-402`.
- They read through the public `pending_invalidations.render_snapshot_locked(cfg)`, using `receipt[FIELD]` as `receipt_pin` already does, and `FRAGMENT_BASE`. They write with `durability.durable_json(receipt_path(cfg), …)`, as `record_completed` already does.
- No private cross-module name (`_read` stays private).
- The pin rule of `english_edits.needs_preparation` (`:108-126`) moves as well. `PIN_KIND_FIELD = 'kind'` (`:16`) duplicates `PinKey.KIND` and goes.
- `mihr_english.EnvironmentEdit` calls `environment_authority`.
- The three modules stay separate.

**Environment-Git upkeep → `environment_authority`**
- `bootstrap(config, code, shard, *, startup)`, `retain(store, code, protected)` and `compact(config, shards)` take the per-language `ShardRunConfig` objects built once by the watcher.
- That keeps `authority → smart_mo_compile` out: importing it would merge two cycle groups.
- The background compaction thread starter stays in the watcher; the composition root owns its threads.

## 3. Retirements, with callers and size

| Retired or moved | Lines | Callers to change |
|---|---|---|
| `source_snapshots.read_stable` | 9 (55-63) | `source_snapshots.py:137`; `tests/translations/test_catalogue_capture.py:12,30,37,51,59,69,79` |
| `prewarmed_sphinx._english_captures` | 26 (819-844) | `prewarmed_sphinx.py:1014`; `tests/translations/test_mihr_english.py:400-415` (ported) |
| `prewarmed_sphinx._capture_is_current` | 7 (847-853) | `:842` (rule moves to `mihr_english._cached_doctree_is_capture`) |
| `_work_english` capture handling: `captures` dict, reread, "no captured source", `catalogue_capture` imports | about 12 (991, 1014-1017, 1024-1028, 1046) | — |
| `_Message.CAPTURED`, the READY field and the "captured N pages" log | 3 (86, 800, 1017) | No harness parses it (checked `tests/conductor`) |
| `SourceInventory.classify` hash loop | 9 (93-101) | Replaced by `catalogue_capture.read` plus SHA-256 of `data` |
| Per-language English `git add` in `LiveSnapshots._stage` | about 5 | `source_snapshots.py:121-139` |
| `pending_invalidations.edit_pin_base_locked`, `_is_settled_acknowledgement`, `record_edit_pin_locked` | 65 (338-402), moved | `mihr_english.py:95,132`; `tests/translations/test_mihr_edit_pins.py:26,252-256` |
| `english_edits.PIN_KIND_FIELD` and the pin rule of `needs_preparation` | about 15, moved | `english_edits.py:142`; `tests/livehtml/test_english_edits.py:82-98` |
| Watcher closures `retain_environment_git`, `compact_environment_git`, `bootstrap_environment_git` | about 67 (1432-1438, 1460-1477, 1479-1520), moved | `watcher.py:1271-1278` (`LanguageRenders.build`), `:1621`, `:1683-1686`, `:1704-1705`; `LanguageRenders(bootstrap_environment_git=)` |
| Optional: D2 `mihr_english._stage`/`_replace` | 13 (155-167), plus the `RENAMES` entry `mihr_english::_replace` | `mihr_english.py:439-496` |
| Optional: forwarded names in touched files | 3 imports | `english_edits.py:65`, `prewarmed_sphinx.py:38`: `MIHR_DURABLE_RENDER` from `mihr_reconciliation`; `mihr_english.py:51`: `NATIVE_INDEX` from `mihr_keys`. `ALLOWED_FORWARDING` 6 → 3 |

Kept on purpose:
- `catalogue_capture` keeps its name; only its docstring and error text become "source".
- `PRIME_GAP_SECONDS`: its cause is gone, but removing it is a measured change (Q5).
- `_EnglishInputs` (configuration and resource inputs, not sources).
- `LiveSnapshots._inputs_unchanged` per language.
- All environment-Git migration code (the owner's conditional retirement does not apply).

Net code is roughly −40 to −10 for C4a–C4d, plus 30–40 for C4e. C4 is an ownership change, not a reduction.

## 4. Tests: what to port, what to add, and negative controls

**Port (behaviour kept)**
- `test_catalogue_capture.py`: 6 `read_stable` sites → `catalogue_capture.read(...).data/.signature`. The compiler-reuse test still proves `_LATEST` sharing.
- `test_mihr_english.py::test_startup_captures_leave_a_page_saved_within_a_clock_tick_of_sphinx_read` becomes a test of the renderer check for a supplied *observed* capture: "close" is refused, "far" is accepted, with the same timings. Keep its docstring reference (review of 2b59f799b).
- `test_mihr_edit_pins.py` (11 tests): imports from `environment_authority`; the `_EDIT` script passes `old_published=False`. Bodies unchanged.
- `test_english_edits.py` (8): the fake `Renderer.run`/`publish` gain the capture arguments; the pin-rule tests target `environment_authority`.
- `test_language_renders.py` (5): fake renderer signature; the session fixture gains `captures` and one association.
- `test_source_snapshots.py` (7): unchanged assertions on refs and acknowledgements.
- `test_watcher.py` `SourceInventory` tests (`:335`, `:366`, `:388`): unchanged behaviour.
- Unchanged and must stay green:
  - `test_mihr_english` (16), `test_mihr_english_translated` (12);
  - `tests/conductor/test_english_edit_sequence.py`;
  - `test_pending_invalidations`, `test_compiler_receipt*`, `test_environment_git_startup`, `test_damaged_environment_native`;
  - `tests/architecture`.

**Gaps to close (new tests)**
1. §M regression: v1 → v2 published, renderer discarded (`discard_renderer`), new renderer, v3 is published by MIHR using the association. Neither renderer reads the source.
2. Source reads per save: `catalogue_capture.counts()['reads']` rises by 1 for an en+vi+fr save; today it is 1 + N.
3. Each language keeps its own revision: en publishes v2, vi is refused and native v2, fr fails and keeps v1; the next save sends the right `old` to each.
   - **Amended (C4d, review of 97957bdf2 S1 and B1):** a failed render does **not** keep v1. Sphinx pickles the environment after its read phase, so a render that fails while writing may already have read v2. Each source's entry is removed before the render that reads it and recorded only after a verified success. So fr's next save renders natively: it is sent no `old`. Likewise, after every render (success or failure), a language drops each entry whose file no longer has the capture's identity, because a native render reads every out-of-date page, not only its batch's (B1).
4. The association is not updated when the source changes during the render (verify-after) or the capture is racy.
5. `classify`: a source changing during the read, a linked source and a non-regular source each raise `ValueError` (today untested; see R1).
6. No previous source: the edit is not attempted, there is no renderer round trip and no hold, and the page renders natively.
7. Git on: first edit after restart takes `old` from the language's startup commit; the second edit makes no Git read (counted `blob` calls); a startup snapshot that was not exact gives a native first edit.
8. Git off: the same suite with `environment_git=False` and no `LiveSnapshots`.
9. Staging once: one `stage` per batch for three languages, and the observed trees equal the per-language trees of today (same tree OIDs).
10. No PO rewrite: an English-edit batch leaves each PO file's identity and bytes unchanged.
11. Upkeep units for `environment_authority.bootstrap`:
    - prepared, then reused;
    - authoritative repair after a failing `bootstrap`;
    - `EnvironmentGitStartupError` only at startup in authoritative mode;
    - retention protects an edit pin's base.
12. An old receipt holding an edit pin loads unchanged after the move (bytes identical).

**Negative controls (each must fail)**
- C4a: `catalogue_capture.read` stops storing `_LATEST` → the compiler-reuse test fails.
- C4b:
  - remove `_verify_sources` from `_materialize_edit` → `test_after_a_later_save_recovery_starts_from_the_base…` fails;
  - remove `drop_native` → `test_an_edit_of_the_native_environment_drops_it…` fails;
  - plant `from translations import environment_authority` in `pending_invalidations` → the architecture name ratchet fails;
  - moved bodies AST-identical (reuse `cp8-analysis/d1/ast_identity.py`).
- C4c: remove the startup raise → test 11 fails; drop the base from `protected_revisions` → the retention test fails.
- C4d:
  - clear the association in `discard_renderer` → test 1 fails;
  - put the worker's `catalogue_capture.read` back → test 2 fails;
  - floor off for observed captures → the ported tick test fails;
  - floor always on → `test_the_next_save_of_a_published_paragraph…`, driven through the watcher, fails;
  - leave `RuntimeError` unmapped → test 5 fails;
  - skip verify-after → test 4 fails.
- C4e: skip the exactness or drain check → the not-exact test fails; read Git every time → the blob counter fails.
- C4f: stage per language again → the stage counter fails.
- PO: write the PO file in the English path → test 10 fails.

## 5. Dependency and cycle effect (walker, in memory)

**Baseline at 5ea90b0e2:** 129 modules, 429 runtime module pairs, 309 top-level pairs, strongly connected components [3, 14, 4], 0 violations.

**C4 core** (simulated: pending→authority module imports at `:346`/`:391` removed; authority→pending `render_snapshot_locked`/`FRAGMENT_BASE` added; mihr_english→pending removed; prewarmed's read at `:822` removed; source_inventory→catalogue_capture added at top level):
- Components stay [3, 14, 4].
- Runtime pairs stay 429 (+1 source_inventory→catalogue_capture, −1 mihr_english→pending_invalidations).
- `CYCLE_EDGES` stays at 36.
- **One ratchet failure to record in the same commit:** narrow the `ALLOWED_FEEDBACK_EDGES[(pending_invalidations, environment_authority)]` names from `{None, PIN_COMPLETE, PIN_PARTIAL, RECEIPT_PIN}` to `{PIN_COMPLETE, PIN_PARTIAL, RECEIPT_PIN}`.
- The upkeep move adds no internal edge (authority already imports `environment_git`; the shards are passed in). Watcher→authority may become top-level (downward; no top-level cycle).
- `catalogue_capture` stays a leaf (it imports only `common.durability`).
- `PRIVATE_BASELINE` is unchanged; `LAYER_BASELINE` is unchanged.

**Optional C4h** (pin constants `RECEIPT_PIN`, `RECEIPT_COMPLETED`, `PIN_*` into `compiler_keys`, as report-cycles C2 and C3 propose):
- Components [2, 14, 4]: the knot shrinks to {compiler_receipt, pending_invalidations}.
- `CYCLE_EDGES` 36 → 32.
- `ALLOWED_FEEDBACK_EDGES` 9 → 7.
- The stored spellings must stay byte-identical.

**With the optional forwards fixed:** `ALLOWED_FORWARDING` 6 → 3.

**After C4,** report graph metrics in the standard layout with the walker's `--report`.

## 6. Sub-increments (each committed separately and qualified)

Each step passes the `architecture-review` record, the `implementation-review`, PEP 257 docstrings for everything added or moved (owner 07:05), the focused tests, its negative controls, `tests/architecture`, an exact-commit suite in a clean worktree, and `pre-commit-review`. Independent review is required for C4d and C4e (concurrency and recovery) and recommended for C4b.

1. **C4a: retire `read_stable`.** `_stage` calls `catalogue_capture.read`; port `test_catalogue_capture`. Behaviour-neutral.
2. **C4b: edit pins → `environment_authority`.** Move the three functions and the pin rule of `needs_preparation`; delete `PIN_KIND_FIELD`; update `mihr_english.EnvironmentEdit`; narrow the allowlist entry; port the tests (and the AST identity check).
3. **C4c: environment-Git upkeep → `environment_authority`.** Move `bootstrap`, `retain` and `compact` with explicit `startup` and `shards`; the watcher keeps the thread starter; add upkeep unit tests.
4. **C4d: one shared capture in the watcher (Git on and off alike).**
   - `classify` through `catalogue_capture.read`, with `ValueError` mapping;
   - `Coordinator.source_captures` → `build(captures=)`;
   - `LanguageRenders.rendered_sources` with provenance;
   - protocol carries `old`, `new` and `old_published`;
   - worker no longer reads;
   - floor rule moves into `mihr_english`;
   - retire `_english_captures`, `_capture_is_current` and `CAPTURED`;
   - startup population per Q1;
   - update `ENGLISH-RST.md` §6c and the `EnglishRenderer` docstring.
   - Reduced Manual live qualification (`tests/conductor/english_edit.py`): NONAUTH and authoritative lanes; long-pause, short-pause and burst workloads; one kill-and-restart run.
   - Measure: save-to-visible, durable acknowledgement, native fallback count, renderer start count, source reads per save, lock wait. Quiet machine; record the load.
5. **C4e: MIHR Git as the Git-on previous version.** `MihrRepository` comes from the composition root; `LiveSnapshots` records the exact startup commits; drain at startup (Q2); lazy `blob()` into the association. Repeat the C4d live lanes with Git on and restart runs.
6. **C4f: stage English once per batch.** Run tree-identity and repository-session tests (`tests/conductor/repository_sessions.py` acknowledgement pattern unchanged); measure the per-batch lock wait (§6h-4: 0.4 s).
7. **C4g (optional, Q3): D2.** `mihr_english` publishes through `mihr_multi_render._write_stage`/`_publish`, made public and accepting a missing destination. This tightens the English path with the device check. Drop the `RENAMES` entry (ceiling 24 → 23); run the kill tests in both English test files.
8. **C4h (optional, Q4): pin constants → `compiler_keys`.**
9. **Record.** `CODE-CONSOLIDATION-REPORT.md` §4 row (both line counts, walker numbers, removed and moved symbols, ported tests), LEDGER.

## 7. Risks and owner questions

**Risks**
- **R1:** `catalogue_capture.read` raises `RuntimeError` and makes three attempts; `classify` failed at once with `ValueError`. Map it, or the watcher dies on an unstable save.
- **R2:** `catalogue_capture._LATEST` is a mutable module global. It will also hold each RST's latest capture (same object, no extra bytes, but never evicted). This is existing debt (C5); do not add a second cache.
- **R3:** The provenance flag is load-bearing. A wrong value refuses every consecutive edit (floor) or weakens the same-tick guard (no floor). Both directions are covered by negative controls.
- **R4:** The Git-on binding is sound only with a trusted inventory and an exact startup snapshot. Draining adds startup latency (to be measured). It changes no persisted format.
- **R5:** Request size grows: base64 is about 1.33 × page size, both captures per language, under the 45 s renderer timeout.
- **R6:** More saves now go through MIHR. The equivalence with native Sphinx must be shown again (fixture oracles, plus final-state sha256 on the Reduced Manual).
- **R7:** Staging once: the unused per-language index files remain (not deleted); trees must be proven identical.
- **R8:** D2 changes the exception path and adds a device check to the English path.
- **R9:** PO files: no step writes them; test 10 guards this.
- **R10:** Git off: startup population costs one full read in the watcher (today N in the renderers); the memory is one copy of the English tree.
- **R11:** Persisted formats are unchanged: receipt edit-pin keys and bytes, MIHR trees, commits and refs, and pickles. Recovery readers are untouched.
- **R12:** Concurrency. Parallel language builds happen only for catalogue-only batches, so there are no English edits there. Each language's association is touched only by its own build. Captures are immutable. The startup commits handed from `_persist` are read only after `drain()` (it waits on the queue's future).

**Owner questions**
- **Q1 (Git off):** read every English page once at startup to keep first-edit eligibility (recommended), or let the first edit of each page render natively?
- **Q2 (Git on):** wait for the startup durable records before serving (recommended; measured), or render first edits natively until they are recorded?
- **Q3:** do the D2 publish merge in C4 (as the C2 notes say), or in C5?
- **Q4:** move the pin constants to `compiler_keys` in C4 (knot 3 → 2), or keep that for C5?
- **Q5:** retire `PRIME_GAP_SECONDS` after a short-pause measurement in C4, or in C5?
- **Q6:** fix the three forwarded names in files C4 already touches now?

### Critical Files for Implementation
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/tools/livehtml/watcher.py
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/tools/translations/prewarmed_sphinx.py
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/tools/translations/mihr_english.py
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/tools/translations/environment_authority.py
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/tools/livehtml/source_snapshots.py
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/tools/livehtml/source_inventory.py
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/tools/translations/pending_invalidations.py
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/tests/architecture/test_architecture.py

## Conductor decisions (within owner instructions 06:02, 07:09, 07:10)
- Q1: yes. Under Git off, the watcher reads every English page once after startup settles (one read instead of N; "capture once and share").
- Q2: yes. Under Git on, drain the startup durable records before serving. Measure the latency and report it.
- Q3: D2 publish merge goes to C5, not C4 (keeps C4 to ownership of the capture).
- Q4: yes. C4h moves the pin constants to compiler_keys (owner 07:09: resolve cycles mostly in C3/C4). Stored spellings stay byte-identical.
- Q5: PRIME_GAP_SECONDS goes in C5, after a short-pause measurement.
- Q6: yes. Fix the three forwarded names in files C4 already touches.
