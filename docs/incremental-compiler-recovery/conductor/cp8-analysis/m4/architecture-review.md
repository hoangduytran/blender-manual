# CP8 M4 (C5c + C5g2): architecture review (written before any code)

- **Read at:** a074575c4 (main checkout HEAD, read only). Line numbers below are at that commit. No worktree yet,
  no code written.
- **Sources:** handoff `S/cp8/m4/handoff.md`, survey `S/cp8/c5l/C5c/survey-notes.md`, plan `S/cp8/c5/plan.md`
  §C5c/§C5g2/§6, `report-switches.md`, `DEFERRED-MAINTENANCE.md`, the C5h/RC-2 records (format), and every reader
  named below, read in full where it is touched.
- **Owner decisions applied:** 15:04 Q1 (retire `BF_LIVEHTML_FAST` with the warm-native writer and background Find;
  fold SYNC_FIND, DOM, INCREMENTAL_RECOVERY into `BF_LIVEHTML_MIHR`; three modes; mode resolved once; MIHR opt-in);
  13:07 (C5g2 mandatory, C5g deferred); 13:25 (consolidate responsibilities, not names); scope freeze.

## 0. Summary for the Conductor (decisions needed are marked **D**)

1. After the fold, `fast` ≡ `mihr` in the watcher (today `fast = managed and (mihr or FAST)`, and `mihr` already
   requires `managed`). Every `self.fast` branch is therefore either the MIHR path (kept, reads `self.mihr`) or
   the unsynchronized background/warm-native path (retired). Classification in §3.
2. After the fold, a MIHR session always has the serving socket (`endpoint`), and a non-MIHR managed session never
   starts a warm renderer. So the warm-native single-document writer (`prewarmed_sphinx._child` non-MIHR branch,
   `_environment_snapshot`, `_atomic_target_page`, `sidebar_cache`) and the background Find
   (`livehtml/maintenance.py`, `index_builder` concurrent publication) are unreachable: they are C5g2 and must go in
   the same commit as the fold, or the auditor's 3a check (unreachable branches) blocks the commit.
3. Native search stays: `search.index_searcher.run_parallel_search` is `serve_docs`' `/api/search` whenever there
   is no resident view (static `serve`, unmanaged `livehtml`/`liveall`, managed live **without** MIHR). The resident
   Find (`resident_index`, `search_batch`) stays for MIHR. Nothing in search is removed except the background
   publication of `build_compiled_index` (§5.4).
4. **D1 — increments.** Recommended: **two commits.**
   - **M4-a (C5c part 1):** the resolver (`ManagedBuildOptions` → `managed`, `mihr` + `validate`), retire
     `BF_SHARED_STAGE5D/6` and `BF_LIVEHTML_MIHR_PARTITION`, move the configuration checks out of `run_live`. No code
     becomes unreachable.
   - **M4-b (C5c part 2 + C5g2):** fold SYNC_FIND/DOM/INCREMENTAL_RECOVERY into MIHR, retire `BF_LIVEHTML_FAST` and
     `BF_LIVEHTML_BACKGROUND_SEARCH`, and the ~760 lines of C5g2 in the same commit.
   - The alternative (one commit) is also clean; a C5c-only commit with FAST folded but C5g2 not yet retired is
     **not** possible without leaving unreachable code.
5. **D2 — child readers ("resolved once").** The parent resolves once (`ManagedBuildOptions.from_environment` in
   `launcher.main`, `watcher.run_live`, `index_builder.build_compiled_index`). Children learn the folded features
   from the protocol the parent already sends, not from new switch reads: DOM and partition from the serving
   socket (`--serving-socket` / `BLENDER_MANUAL_SERVING_SOCKET`), compiler recovery from `BF_LIVEHTML_MIHR`, which
   `incremental_compiler` already reads. Recommended: stop there. The three pre-existing direct reads of
   `BF_LIVEHTML_MIHR` in children (`compiler_receipt:416`, `incremental_compiler:304`, `prewarmed_sphinx:644`;
   switch report F9) stay as they are and go on the deferred ledger. Routing them through
   `ManagedBuildOptions.from_environment(os.environ).mihr` would require `BF_MANAGED_BUILD` in ~10 MIHR test files and
   would switch on `index_builder`'s managed-root validation in them; that is not needed for any retirement here.
6. **D3 — `ServingState(dom=...)`.** After the fold, production always constructs it with `dom=True`; only tests use
   `dom=False` (the default; ~25 tests in `test_serving_generation.py` and others). Recommended: keep the parameter
   (scope freeze; `serving.py` is also being edited by F1/C5d), `serve_docs` passes `dom=True`, deferred-ledger
   entry. Alternative: retire the parameter and its `False` branch and move the tests to DOM on.
7. **D4 — `Routing` takes the resolved layout** (plan §C5c). `Routing.__init__` calls `project_layout(repo)` in
   the watcher process, from the same environment `config` was resolved from. Not a switch, no parent/child
   disagreement. Recommended: defer to the ledger (scope freeze). Alternative: a `layout` parameter, four test
   constructors and `test_project_layout.py:89` updated.
8. Persisted formats: **none changes.** No receipt, pin, ref, pickle or snapshot field is added or removed.
   `incremental_recovery` stays a receipt field (`compiler_receipt.INCREMENTAL_RECOVERY`); only its switch goes.
9. Switch inventory (check g): 52 documented → **44**; retired 5 → **13**.

## 1. Problem

Owner Q1: three supported modes remain, resolved once:

| Mode | How selected | Renders | Find |
|---|---|---|---|
| Static / offline | no `BF_MANAGED_BUILD` (or managed one-shot `build`) | native Sphinx | native index file, `run_parallel_search` |
| LiveHTML without MIHR | `BF_MANAGED_BUILD=1`, live command | native child per batch (no warm renderers) | native index file, `run_parallel_search` |
| LiveHTML with MIHR | `BF_MANAGED_BUILD=1 BF_LIVEHTML_MIHR=1` | MIHR lane, warm renderers, native fallback | synchronized resident Find + live DOM + compiler recovery |

(The unmanaged `livehtml`/`liveall` commands, `cmd_livehtml` with `serve_docs`, are untouched and keep native
search.) Everything else in the switch staircase retires. Done when: production reads none of the retired names
(check g), the three modes pass Reduced Manual rows (§10), every retired test is classified (§6), and the
retired symbols cannot return (check h).

## 2. Every switch: readers, fate, tests

| Switch | Production readers (a074575c4) | Fate | Tests that touch it |
|---|---|---|---|
| `BF_SHARED_STAGE6` | `build_config:158, 662` (`live = managed or STAGE6`) | **retire** (M4-a). `live` field goes; callers use `managed` | `manual_shared_acceptance.py:32` (sets it; → `BF_MANAGED_BUILD=1`) |
| `BF_SHARED_STAGE5D` | `build_config:159, 666` (`one_shot = live or STAGE5D`) | **retire** (M4-a). `one_shot` field goes; `launcher:537, 544`, `index_builder:399` use `managed` | `test_managed_command.py:254` (fake options `live/one_shot`) |
| `BF_LIVEHTML_MIHR_PARTITION` | `mihr_multi_render:100` | **retire** (M4-a): mandatory (decision 3); `partition_possible` keeps its structural terms (endpoint, not the singleton early page). **Default change** (review F-1): the fallback was opt-in (the soak lane never set it; `PER-DOCUMENT-FALLBACK.md` §3 step 4 "default on after qualification"); now every managed MIHR session with a serving process partitions a mixed generation instead of rendering it wholly natively. Qualified for correctness in LEDGER P49, P52, P55; re-run under the default flags in §R | `test_mihr_partition.py:53, 101`; `partition_interrupt.py:299` |
| `BF_LIVEHTML_MIHR_SYNC_FIND` | `watcher:1382`; `incremental_compiler:246, 354` | **fold** into MIHR (M4-b) | `test_live_validation`, `test_live_session_ownership:114`, `test_watcher:952`, `test_incremental_compiler_native:604`, `test_mihr_multidoc_native:481`, `test_mihr_partition:53` |
| `BF_LIVEHTML_MIHR_DOM` | `watcher:1383`; `serve_docs:1600`; `mihr_multi_render:539` | **fold** (M4-b): DOM ⇔ serving socket | `test_live_validation` |
| `BF_LIVEHTML_INCREMENTAL_RECOVERY` | `watcher:1388`; `incremental_compiler:245` | **fold** (M4-b) | `test_live_validation`, `test_incremental_compiler_native:604`, `test_mihr_multidoc_native:483`, `test_mihr_partition:53` |
| `BF_LIVEHTML_FAST` | `build_config:160, 667`; watcher via `options.fast` (1378) | **retire** (M4-b) with C5g2 | `manual_warm_benchmark.py:399` (`--fast-livehtml`), `oracle_check.py:63` |
| `BF_LIVEHTML_BACKGROUND_SEARCH` | `build_config:161, 668` → `index_builder:403`; set by `watcher:1334` | **retire** (M4-b) with C5g2 | `test_search_invalidation_native.py:235` |
| `BF_LIVEHTML_MIHR` | `watcher:1377`; `compiler_receipt:416`; `incremental_compiler:304`; `prewarmed_sphinx:644` | **keep**; the watcher resolves it through `ManagedBuildOptions.mihr`; child reads stay (D2) | many |
| `BF_MANAGED_BUILD` | `build_config` only | **keep** | many |
| `BF_LIVEHTML_MIHR_ENGLISH` | `english_edits:55` | **keep** (off until qualified). `enabled(environ, *, mihr)` loses its `fast` parameter (≡ mihr) | `test_english_edits` (no `enabled` test today; one added, §8) |
| `BF_LIVEHTML_ENVIRONMENT_GIT{,_AUTHORITATIVE}`, `BF_PATH_FOR_PRIVATE_GIT_LIVEHTML` | `build_config` | **keep**; their two `run_live` checks move into `ManagedBuildOptions.validate` | `test_live_validation` (ported) |

Out of scope, noted for the ledger: `BF_STAGE7_SECTION_DIRTY` and `BF_LIVEHTML_ENVIRONMENT_GIT_COMPACT` are still
"documented" in `report-switches.md` although F1/F3 removed their readers; they could move to the retired line.

## 3. The resolver and the `run_live` chain

`ManagedBuildOptions` (the existing owner, `common/build_config.py:645-670`) becomes:

```
managed: bool      BF_MANAGED_BUILD == '1'
mihr:    bool      managed and BF_LIVEHTML_MIHR == '1'
from_environment(environ)        the one resolver (parent and any child resolve identically)
validate(config) -> None         raises ValueError, in this order:
    destructive server options (DESTRUCTIVE_SERVER_OPTIONS moves here from watcher:113)
    private environment Git requires managed LiveHTML
    authoritative environment Git requires managed MIHR
```

- `live`, `one_shot`, `fast`, `background_search` go. `launcher.main`: `one_shot`/`live` → `managed` (identical when
  STAGE5D/6 are unset, which is the only remaining case). `index_builder:399`: `managed or options.managed`.
- `run_live` calls `options.validate(config)` where it now has the six `if … raise` lines; the HTML-builder and
  `no_touch_rst` checks stay in `run_live` (they are about the live command, not the mode), and so does the
  linked-shard refusal (filesystem state of the selected languages, not configuration).
- Messages are kept verbatim (`'Destructive server options not allowed in live coordinator'`,
  `'Private environment Git requires managed LiveHTML'`, `'Authoritative environment Git requires managed MIHR'`).
  The three refusals that exist only between folded switches go: `'Live DOM updates require synchronized Find'`,
  `'Synchronized Find requires managed MIHR'`, `'Incremental compiler recovery requires synchronized Find'`.
- `synchronized` and `dom` in `run_live` become `mihr`; `endpoint` exists iff `mihr`; `browser_endpoint=endpoint`.

### `self.fast` and `fast` classification (watcher.py)

| Line | Use | After the fold | Fate |
|---|---|---|---|
| 808/812 | `LanguageRenders(fast=…)`, `self.fast` | ≡ `mihr` | parameter **removed**; branches read `self.mihr` |
| 935 | `invalidate_warm`: re-prime after a batch | MIHR warm renderers | **keep** (`self.mihr`) |
| 1042 | duplicate PO notification suppression | MIHR compilers | **keep** |
| 1064 | `ticket(require_persisted_cache=self.fast)` | MIHR deferred cache | **keep** |
| 1080 | re-prime after a cold compile | MIHR | **keep** |
| 1198 | re-prime after a native fallback | MIHR | **keep** |
| 1320, 1337 | `publish_search`: PO signature before the child; a failed index child under a newer PO returns `False` (superseded) | MIHR foreground publication (the Coordinator then marks the PO pending and fails the batch) | **keep** |
| 1333 | set `BF_LIVEHTML_BACKGROUND_SEARCH` when `endpoint is None` | `mihr` ⇒ endpoint, so never | **retire** (C5g2) |
| 1378/1379 | `fast = …`; `english_edits.enabled(…, fast=fast)` | — | **removed** |
| 1509 | `FAST_WATCH_STEP_MS if fast` | MIHR polling | **keep** (`mihr`) |
| 1576-1582 | startup prime + `STAGE6 opted-in fast translation path ready` | MIHR | **keep**; the contract line is printed unchanged |
| 1600 | `background_search=fast and not synchronized` | always False | **retire** (C5g2) |
| 1601, 1603 | `invalidate_warm`, `refresh_checksums` only when fast | MIHR | **keep** (`mihr`) |

## 4. Other readers after the fold

- `incremental_compiler._recovery_enabled()` (245-246): `MIHR == '1'` (recovery is part of the MIHR lane). Line 354
  `synchronized and mihr` → `mihr`; 362 `compact = self._recovery_enabled() and mihr` → `mihr`. Imports of
  `ENV_INCREMENTAL_RECOVERY`, `ENV_MIHR_SYNC_FIND` go. Behaviour change for tests: MIHR alone now seeds recovery and
  writes compact recovery records (Q1 "port tests that rely on MIHR without SYNC_FIND").
- `mihr_multi_render.reconcile_generation` (538-540): `browser = bool(endpoint)`; `partition_possible(endpoint,
  single_early_page)` drops the switch term (M4-a): the per-document fallback becomes the **default** of every
  managed MIHR session with a serving process (review F-1; P49, P52, P55; §R). The `not partition` early refusals stay reachable (no endpoint during
  the startup generation, the singleton early page).
- `serve_docs.main` (1600): `dom` = the serving socket was given; the DOM scripts load whenever `--serving-socket`
  is given; `ServingState(..., dom=True)` (D3).
- `english_edits.enabled(environ, *, mihr)`.
- `prewarmed_sphinx._child`: with `multi is None` (no MIHR durable render requested), always `return _FAILED`
  (native renders it), as it already does today whenever a serving socket is set. The single-document warm-native
  branch below it goes (§5).

## 5. C5g2 retirement list (≈ −760 production lines)

| # | Item | Lines (a074575c4) | Note |
|---|---|---|---|
| 1 | `tools/translations/sidebar_cache.py` (whole module) | 390 | only importer `prewarmed_sphinx._work:636` |
| 2 | `tools/livehtml/maintenance.py` (`SearchMaintenance`, `ActivePublication`) | 98 | only importer `watcher:405` |
| 3 | `prewarmed_sphinx._environment_snapshot` | 334-442 (~109) | only caller `_child:556` |
| 4 | `prewarmed_sphinx._atomic_target_page` | 445-485 (~41) | only caller `_child:557` |
| 5 | `_child` single-document branch + `sidebar` parameter | 548-560 (~13) | replaced by `return _FAILED` |
| 6 | `_work`: `SidebarCache` set-up, ticket `documents`, `worker_warm_sidebar` | 630-639, 685-688, 723-727 (~20) | `_TICKET_DOCUMENTS`, `TICKET_FILENAME` import if unused |
| 7 | prewarmed constants/imports only these used: `_TARGET_PAGE_PROOF`, `_PUBLICATION_SIGNAL`, `_NEW_PAGE_MODE`, `builtins`, `io`, `NamedTemporaryFile`, `PERMISSION_BITS`, `sync_directory`, `sync_fd` (each checked by pyflakes) | ~12 | |
| 8 | `Coordinator`: `background_search` parameter, `self.maintenance`, `poll_maintenance`, `close` body, two barriers (533-535, 704-708) | ~35 | `close()` becomes a no-op → removed with its call in `run_live` |
| 9 | `run_live`: `active`/`MAINTENANCE_POLL_SECONDS` wait, `coordinator.poll_maintenance()` in the idle loop | ~5 | `MAINTENANCE_POLL_SECONDS` constant goes |
| 10 | `LanguageRenders.publish_search`: the BACKGROUND_SEARCH set-up (1333-1334) | 2 | |
| 11 | `index_builder.build_compiled_index`: `concurrent`, `guarded_publish`, the unlocked branch; `write_index`/`build_index` `publish=` parameter (only `guarded_publish` passes it) | ~35 | the locked path is unchanged |
| 12 | `build_config`: `LIVEHTML_FAST`, `LIVEHTML_BACKGROUND_SEARCH` members, `fast`, `background_search` fields | ~6 | |
| 13 | `common/constants`: `ENV_MIHR_SYNC_FIND`, `ENV_MIHR_DOM`, `ENV_MIHR_PARTITION`, `ENV_INCREMENTAL_RECOVERY` and comments | ~6 | |

Kept on purpose: `PrewarmedRenderer` and the environment stage directory (MIHR's `reconcile_generation` uses the
stage), `EnglishRenderer`, `discard_abandoned_environment_stages`, `record_page_writes` proofs (native renders),
`write_index`'s own atomic write.

## 6. Code-retirement classification of every affected test (code-retirement §4)

| Test | Covers | Action |
|---|---|---|
| `translations/test_sidebar_cache_native.py` (95, whole file) | the per-page navigation cache of the warm-native writer only | **delete** |
| `livehtml/test_maintenance_logging.py` (76, whole file) | `SearchMaintenance` step/WARNING of a held background publication | **delete**, with one **transfer**: no test pins the foreground handling of a superseded publication (`publish_search` returns `False` → language back in `pending_po`, update kept, failed-batch line `Newer input superseded search publication for vi`, watcher 714-722). A `test_watcher` test is added for it |
| `test_prewarmed_sphinx.py::test_translated_page_is_replaced_only_after_native_write_proof` | `_atomic_target_page` | **delete** |
| `test_prewarmed_sphinx.py::test_environment_publish_waits_for_success`, `::test_forked_serializer_waits_for_publication` | `_environment_snapshot` | **delete** |
| other `test_prewarmed_sphinx` tests (stage removal, descriptors, renderer reaping, outcome lines) | survivor | keep |
| `test_watcher::test_background_search_coalesces_rapid_po_events` | background coalescing | **delete**; foreground coalescing is `test_watcher` 260-275 (two events, one publication each) — survivor already covered |
| `test_watcher::test_idle_loop_performs_no_filesystem_enumeration_stat_or_open` | idle loop does no I/O | **transfer**: same test without `background_search=True` and without `poll_maintenance` (the idle loop's remaining calls) |
| `test_watcher::test_a_failed_background_publication_logs_the_original_exception` | failed publication → contract line + ERROR traceback | **transfer** to the foreground path (`publish_search` raising in `Coordinator.process`) |
| `test_watcher::test_a_failed_batch_logs_its_traceback_with_and_without_synchronized_find` | traceback logging | keep; the SYNC_FIND sub-cases go (the watcher no longer reads it), assertions unchanged |
| `test_search_invalidation_native::test_background_search_releases_language_lock_and_keeps_old_index` | (a) lock released during preparation — retired; (b) a PO change during preparation refuses publication and keeps the accepted index — **recovery guarantee** | **transfer (b)** to the locked path: change the PO bytes inside the patched `pickle.dump` (no compile, which would deadlock under the lock) → `RuntimeError('PO changed…')`, index unchanged, then a clean rebuild publishes |
| `test_index_stage_lifecycle::test_publish_receives_a_durable_temporary_in_a_stage_beside_the_index` | the `publish=` hook (retired) + "temporary is synced and in a stage on the same device before it is renamed" (survivor) | **transfer** the survivor half: observe `os.replace`'s source on the default path |
| `livehtml/test_live_validation.py` (141) | the chain | **port** (plan): `tests/build_config/` test of `ManagedBuildOptions.validate` (each kept rule, order, messages; unset env; `== '1'` semantics; parent/child agreement), plus one `run_live` smoke that a refusal from `validate` reaches the caller and nothing is opened; the three linked-shard tests stay as they are (MIHR only) |
| `test_live_session_ownership` (`synchronized=True/False`) | socket folder lock held by children | keep; "synchronized" becomes MIHR on/off (`BF_LIVEHTML_MIHR` 1 vs unset); `fast=True` dropped at 255 |
| `test_language_renders.py:134` | — | drop `fast=True` |
| `test_incremental_compiler_native:604` (`enable_recovery`) | recovery | keep; flags become `MIHR_FLAGS`; every MIHR test in the file now runs with recovery: expected-result changes, if any, reported |
| `test_mihr_multidoc_native:481-483` | interrupt boundaries | keep; the two folded env lines go |
| `test_mihr_partition` fixture `served` | partition | keep; folded/partition env lines go |
| `test_mihr_partition::test_without_the_switch_the_whole_generation_stays_native` | negative control of the switch | **transfer** to the structural negative control: no serving socket → whole generation native, artifacts unchanged, ticket kept |
| `test_managed_command.py:254` | launcher root selection | keep; fake options `NS(managed=True, mihr=False)` |
| `architecture/test_architecture.py` | check g, h, RENAMES | updated (§8) |

Harnesses and tools (not run by the suite; code-retirement §3.2): `tests/conductor/soak.py:46-48`,
`repository_sessions.py:49-50`, `oracle_check.py:63`, `soak.sh:82` drop the retired names from their flag lists;
`partition_interrupt.py` drops the PARTITION precondition, and `--restart-unsynchronized` restarts with
`BF_LIVEHTML_MIHR=0` (the only unsynchronized lane left); `manual_warm_benchmark.py` drops `--fast-livehtml`
(its lane no longer exists); `manual_shared_acceptance.py` uses `BF_MANAGED_BUILD=1`.
`docs/.../reviewer-pack/scripts/*` and `REVISION_1.9.md`, `native-acceptance.md`: historical evidence, **not edited**.

## 7. Printed and persisted contracts that must survive

- `STAGE5D: …` lines (`managed_sphinx_hook:347-413`) are printed by the managed hook, not gated by the switch:
  unchanged.
- `STAGE6 …` lines: all kept verbatim, including `STAGE6 opted-in fast translation path ready` (now MIHR only, as
  it always was for MIHR), `STAGE6 batch started/complete`, `STAGE6 ignored duplicate PO notification`,
  `STAGE6 render acknowledged`, `STAGE6 counters`. Only the background route's second print site of
  `STAGE6 batch complete` (`poll_maintenance`) goes; the foreground site (731) remains.
- `MIHR …` outcome lines: unchanged.
- Persisted: no format change (§0.8). Old receipts with `incremental_recovery` stay readable (field kept).
- Docs updated: `tools/INCREMENTAL_MANUAL.md` (57-70, 122-123), `Makefile:220-221` comment,
  `tests/README-warm-benchmark.md` (FAST, PARTITION, SYNC_FIND, RECOVERY), `docs/incremental-compiler-recovery/
  browser-dom.md:11-12`, `environment-git-authoritative.md:31-32`, `report-switches.md` (retired line).

## 8. Architecture checks: switch inventory, RETIRED_SYMBOLS, RENAMES

- **Check g:** one line added to `report-switches.md`:
  `Retired switches (production must not read them): BF_SHARED_STAGE{5D,6}, BF_LIVEHTML_MIHR_{SYNC_FIND,DOM,PARTITION}, BF_LIVEHTML_{FAST,BACKGROUND_SEARCH,INCREMENTAL_RECOVERY}`
  (M4-a puts STAGE5D/6 and PARTITION on it; M4-b the rest). Documented 52 → 44; retired 5 → 13. A test like
  `test_g_the_c3e_lane_switches_are_retired` pins the eight names and plants one read.
- **Check h (`RETIRED_SYMBOLS`, floor 63 → 63 + n):** unqualified where the name is unique: `SearchMaintenance`,
  `ActivePublication`, `SidebarCache`, `poll_maintenance`, `guarded_publish`, `background_search`,
  `MAINTENANCE_POLL_SECONDS`, `ENV_MIHR_SYNC_FIND`, `ENV_MIHR_DOM`, `ENV_MIHR_PARTITION`,
  `ENV_INCREMENTAL_RECOVERY`. Qualified where generic or reused elsewhere:
  `translations.prewarmed_sphinx::_environment_snapshot`, `…::_atomic_target_page`, `…::_TARGET_PAGE_PROOF`,
  `common.build_config::(SHARED_STAGE5D|SHARED_STAGE6|LIVEHTML_FAST|LIVEHTML_BACKGROUND_SEARCH|one_shot)`
  (`SHARED_STAGE6`-like names are Sphinx tag members in `sphinx_ui`, and `live` is a live `ConfigInput`, so neither
  is retired unqualified), `livehtml.watcher::fast`. Deleted modules cannot be qualified owners (check
  `retired_owner_violations`), hence the unqualified class names.
- **RENAMES:** −3 entries (`prewarmed_sphinx::_environment_snapshot`, `…::_atomic_target_page.handle_page`,
  `index_builder::…guarded_publish`); `write_index`'s reason rewritten (no concurrent publication); ceiling
  21 → 18. `PRIVATE_BASELINE` / logging entries naming retired modules, if any, removed and ceilings lowered.
- Graph: no new import. Removed edges: `watcher → livehtml.maintenance`, `prewarmed_sphinx → sidebar_cache`,
  `index_builder → build_config` (if `ManagedBuildOptions` is still needed there, it stays: `options.managed`).
  `build_config` gains no import (`DESTRUCTIVE_SERVER_OPTIONS` is a literal frozenset).

## 9. Concurrency and recovery impact

- Removed: one background thread (`livehtml-maintenance`) and the unlocked index preparation. Search publication is
  then always under `render_lock` on the coordinator thread (as it already is for MIHR, whose background search was
  already off because `synchronized`).
- Removed: the warm-native environment publication (forked serializer, `os.replace` of `environment.pickle` in the
  doctree dir). Non-MIHR managed renders are cold native children; MIHR fallbacks were already native children.
- Recovery: compiler recovery (`incremental_recovery`) is now on for every MIHR session (it was on for every
  qualified MIHR session). Sessions that ran MIHR without RECOVERY leave receipts without the field;
  `IncrementalCompiler.prime` already seeds recovery when the field is missing (`needs_recovery_seed`).
- A user still exporting a retired name gets the mode `BF_MANAGED_BUILD`/`BF_LIVEHTML_MIHR` select; a managed root
  without `BF_MANAGED_BUILD` is refused by the launcher (`managed build root requires BF_MANAGED_BUILD=1`).

## 10. Qualification plan

**Focused:** `tests/build_config`, `tests/livehtml`, `tests/search`, `tests/translations/test_{prewarmed_sphinx,
incremental_compiler_native,mihr_multidoc_native,mihr_partition,search_invalidation_native}`, `tests/resources/
test_managed_command.py`, `tests/architecture`, `tests/test_logging_setup.py`; static: py_compile, pyflakes,
pylint E, pyright on changed files. One pre-commit full run via `run-suite.sh`.

**Reduced Manual** (disposable APFS clone of `blender-manual-test` under `S/cp8/m4/rm*`, synced from the worktree
with `sync_from_production.py`, each under `S/cp8/run-locked.sh build`, driver script with a conservative
`cleanup()` that signals only its own process group and restores the catalogue bytes):

| Row | Mode | Workload | Pass |
|---|---|---|---|
| Q1 | static/offline | `launcher.py build --langs en,vi --local` (unmanaged), then `search-index`; `serve` + `/api/search` | rc 0; `searchindex.pkl.gz` present; a known msgstr found through `run_parallel_search` |
| Q2 | LiveHTML without MIHR | `BF_MANAGED_BUILD=1 launcher.py livehtml --lang vi --local`; one PO msgstr edit; one RST edit; stop | `STAGE6 render acknowledged vi` per edit, no `Prewarmed`/`MIHR` lines, page shows the edit, `/api/search` finds the new token (native search), no `livehtml-maintenance` thread |
| Q3 | LiveHTML with MIHR | `BF_MANAGED_BUILD=1 BF_LIVEHTML_MIHR=1` only; three PO edits incl. a two-page edit; stop; restart | `MIHR … published`, resident Find returns the new token, `/live-dom` answers, receipt has `incremental_recovery` after an edit, restart verifies startup |
| Q4 | MIHR + authoritative environment Git | as Q3 with `BF_LIVEHTML_ENVIRONMENT_GIT{,_AUTHORITATIVE}=1` and a private store under `S` | as Q3, plus pins written |
| Q5 | retired names ignored | Q2 with `BF_LIVEHTML_FAST=1 BF_SHARED_STAGE6=1 BF_LIVEHTML_MIHR_SYNC_FIND=1` exported | same lines as Q2 (no warm renderer, no socket) |

**Negative controls** (disposable worktree copies only):
1. Planted `'BF_LIVEHTML_FAST'` read in `tools/` → check g fails (retired).
2. Planted `def _environment_snapshot` in `prewarmed_sphinx` / `class SearchMaintenance` anywhere → check h fails.
3. Each `validate` rule removed → its ported test fails (three mutants).
4. `browser = bool(endpoint)` → `False` → a DOM test fails; `partition_possible` → `False` → the partition test fails.
5. `incremental_compiler._recovery_enabled` → `False` → the recovery test fails.
6. Transferred locked-path index test: drop `check_input()` from `publish_index` → it fails.
7. Transferred stage-lifecycle test: remove `sync_fd` → it fails.

**Review:** independent review (configuration across processes, retirement), per plan.

## 11. New concepts

None. No module, class, switch, persisted field or dependency is added. `ManagedBuildOptions.validate` is a method
on the existing owner that receives six lines moved from `run_live` (plan §C5c, guidelines §16); `mihr` replaces
four fields. Every other change removes code.

```
Problem:                         three LiveHTML modes, mode resolved once; retire FAST and the unsynchronized lane
Existing implementation(s):      ManagedBuildOptions (resolver), run_live chain, child env reads (§2)
Authoritative owner:             common.build_config.ManagedBuildOptions.from_environment / .validate
Callers / new imports:           launcher.main, watcher.run_live, index_builder.build_compiled_index; no new import
Persisted format change:         none
Concurrency / recovery impact:   one background thread and the unlocked index preparation removed (§9)
New switch:                      none; 8 retired
New concepts:                    none
Tests:                           §6 (3 files/5 tests deleted, 6 transferred, 1 ported), §10 controls
```

## Q. Conductor rulings (go for M4)

- **D1:** two commits. M4-a: the resolver, STAGE5D/6 and PARTITION retired, the validation moved into the
  configuration. M4-b: the fold, FAST and BACKGROUND_SEARCH retired, all of C5g2. Each has its own independent review
  and exact run.
- **D2:** accepted. The three child reads of `BF_LIVEHTML_MIHR` (compiler_receipt, incremental_compiler,
  prewarmed_sphinx) stay; recorded in the deferred ledger (F9).
- **D3:** accepted. `ServingState(dom=False)` stays as a test-only parameter; ledger.
- **D4:** the Routing layout is deferred to the ledger.
- Base 675557e4e (collects 1712); rebase onto F1 (M2) and C5d (M3) as they land.
- When the C5g2 tests go, "a PO change during index preparation keeps the accepted index" stays as a permanent
  behaviour test on the locked path (§6).
- Qualification: Q1–Q5 and the 7 negative controls under `run-locked.sh build`.

## R. M4-a review (ACCEPT WITH FIXES) and rebase

- Rebased onto origin dc05e2a07 (C5d, collects 1750): one conflict, `RETIRED_SYMBOLS_FLOOR` (C5d 80 + M4-a 5 = 85).
- **F-1 (default change):** recorded above (§2, §4), in the pre-commit review and in the commit message. Qualified on
  a disposable Reduced Manual clone with `tests/conductor/partition_interrupt.py`, without any
  `BF_LIVEHTML_MIHR_PARTITION` export (`$S/cp8/m4/q/f1-partition.zsh`, under `run-locked.sh build`; clone
  `$S/cp8/m4/q/rm`). Result: `partition_interrupt.py` on the disposable Reduced Manual clone `$S/cp8/m4/q/rm` (APFS clone of the finished
  L2 lane's `$S/cp8/logimpl/q/rm`, `fixture.py verify` clean before, synced from `wt2`, `tools/` and `build_files/`
  equal), driver `$S/cp8/m4/q/f1-partition.zsh` under `run-locked.sh build`, harness flags only (authoritative
  Git, no `BF_LIVEHTML_MIHR_PARTITION` anywhere: 0 in the environment), `--page
  files/blend/open_save,interface/selecting,interface/undo_redo --refuse-page interface/undo_redo`: **ok, rc 0;
  9/9 kill points reached; 8/9 rounds partitioned** (the `mihr_preparation` kill precedes the decision; 62
  `MIHR partition` lines in the watcher logs), every point consistent for vi and fr at first answer and when idle
  (every edited page new, Find exactly the edited pages, nothing for the previous token), restart to first answer
  7.0-10.4 s, restore after recovery native and acknowledged; PO checksums unchanged before and after the
  harness's restore. Evidence: `q/runs/interrupt-default/` (`partition-interrupt.json`, `command.txt`,
  `harness.out`, `po-*.log`).
- **F-2 (ledger note on `tests/manual_shared_acceptance.py`):** not run; it targets the current default managed root
  (`build-resource-preview-independent`, `.resource-only-v1`, `prepared_tree.py:40-41`); with `BF_MANAGED_BUILD=1`
  it now measures the managed lane (tracked inventory, environment Git allowed, the default root kept), where with
  `BF_SHARED_STAGE6=1` it measured `live=True, managed=False`; its LEDGER R2 evidence predates M4-a.
- F-3, F-4: notes (silent ignore of the aliases as designed; harness lists cleaned in M4-b).
