CP8 C3 plan: one MIHR rendering mechanism. Read-only planning at HEAD d5df50a7a.

**Two things you need to know first:**
- **I did not write `/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c3/plan.md`.** You asked for it, but my operating rules forbid creating any file, /tmp included. The full plan is below; please save it there yourself.
- **I ran the walker in memory, not on a scratch copy.** I used `python3 -B` with `sys.dont_write_bytecode`, imported `tests/architecture/test_architecture.py`, built the graph with `build_graph()` and edited `g.edges` in memory. No repository file was touched. The full suite was not run.

**Standards I read:** `CLAUDE.md`, `.cursor/rules/architecture.mdc`, `.cursor/rules/development-discipline.mdc`, the skills `architecture-review` and `code-retirement`, `CODE-CONSOLIDATION-REPORT.md` §3, and the `report-duplicates`, `report-cycles-ab537aa5`, `report-switches` and `report-tests-diagnostics` reports.

**Two stale claims in report-duplicates.md D5 and D6** (written at b78a2c8f8):
- "`eligibility_inventory.py` imports `capture_source`" is false. It is only mentioned in a docstring.
- "`oracle_check.py` imports `_document`" is false. It is a node attribute.

Paths below are relative to `/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual` unless given in full.

## Architecture-review header

- **Problem:** two MIHR lanes produce the same output, a translated page published after a native-equivalent proof.
  - Single lane: `reconcile_fragment`, `FragmentRender`, `ReconciliationProof`.
  - Multi lane: `MultiDocumentProof`, `mihr_multi_render`, `mihr_multi_occurrences`.
  - Four switches select between them, and the proof modules import each other.
- **Owners after C3:**
  - `mihr_multi_proof`: the proof, plus its acknowledgement.
  - `mihr_multi_render`: generation and publication.
  - `mihr_multi_occurrences`: element location and `FragmentUpdate`.
  - `mihr_reconciliation`: shrinks to shared constants, `ReconciliationError`, `incremental_changes`, `outputs` and the proof file name. With the optional move, it becomes a leaf.
  - `i18n_shards`: the Sphinx hooks, including `CaptureFragmentSource`.
- **New switch:** none. Four are removed.
- **New concepts:** none.
- **Persisted format:** `document-state.json` loses its single-proof variant. `PENDING_MO` loses its `input_signature` variant (`compiler_receipt.py:416`). See R4.

## 1. Call graph of both lanes

**Shared entry points**
- `launcher.run_sphinx` at `tools/launcher.py:333`.
- `managed_command.py:100`.
- `watcher.LanguageRenders.build` at `tools/livehtml/watcher.py:1060`, which goes through `render = launcher.run_sphinx` at :1067.
- From those, `render_acknowledgement.run_sphinx`, which calls `acknowledge_reconciled` at `render_acknowledgement.py:111`.
- The prewarmed path: `watcher.prime` (:1021) creates `PrewarmedRenderer` (:1024/1057). `PrewarmedRenderer.run` (`prewarmed_sphinx.py:227`) forks `_child` (:442).

**Where the lane is selected (four places, one switch staircase)**
- **S1, the watcher** (`watcher.py:1353-1366`): `mihr = managed and BF_LIVEHTML_MIHR`; `multidoc = mihr and multidoc_enabled()`. The validation chain is:
  - authoritative Git requires multidoc;
  - SYNC_FIND requires multidoc;
  - DOM requires SYNC_FIND;
  - INCREMENTAL_RECOVERY requires SYNC_FIND.
- **S1, the render path** (around :1144-1245): `is_multidocument = self.multidoc and 1 < len(pending) <= mihr_document_limit()`.
  - `verify_document_state` sets `MIHR_DURABLE_RENDER`.
  - A `ReconciliationError` causes a native retry.
- **S2, Sphinx start** (`i18n_shards._start_render`, `build_files/extensions/i18n_shards.py:232-286`):
  - `if _env_flag(MIHR_DURABLE_RENDER)`:
    - if `multidoc_enabled()`: `MultiDocumentProof` (:235), then `_write_translation_first(builder, None, …)`;
    - otherwise: `ReconciliationProof` (:269), plus `FragmentRender` if `ENV_MIHR_FRAGMENT` (:273). The page is written first for a one-document ticket.
  - `setup` (:357-358) imports `CaptureFragmentSource` from `mihr_fragment`.
- **S3, the prewarmed child** (`prewarmed_sphinx._child`, :442-537):
  - the multi branch (:472-497) returns `_FAILED` on a decline;
  - :498-500 returns `_FAILED` when Git is authoritative or a serving socket exists;
  - the single lane:
    - `reconcile_fragment` (:505-518) when AUTHORITATIVE is on;
    - `fragment.publish` early (:519-524);
    - then a warm native build in the same fork, sealed by `ReconciliationProof.finish` (:525-533);
    - `_atomic_target_page(fragment=…)` (:405, :424-433) reuses the early page.
- **S4, the compiler:**
  - `compiler_receipt.py:416`: `track_multidoc_mo = track_pending_mo and ENV_MIHR_MULTIDOC`. Single mode stores `input_signature`; multi mode stores a `file_stamp` list.
  - `incremental_compiler.py:286`: `multidoc` decides `ChangeKey.DOCUMENTS` and the `fits_scope` rule, together with SYNC_FIND at :335-336.

**Lane B: single authoritative**

`prewarmed _child` → `mihr_authoritative.reconcile_fragment` (:427-511), which does the following in order:
- reads `_inputs`/`_source_names` from reconciliation (:29) and the native baseline;
- calls `FragmentRender.prepare_authoritative`;
- uses `_index_data` (:264-301), its own copy of `NativeIndexUpdate`;
- writes outputs with `_write_owned` (:304-330);
- applies `_read_after` and `_proof_still_current`;
- writes a single `ReconciliationProof`;
- logs timing keys that only this lane emits: `PREPARE_AND_PUBLISH_MS`, `DOCTREE_PREPARATION_AND_NATIVE_SEARCH_MS`, `DOCTREE_WRITE_MS`, `VERIFY_MS` (:503-507).

The acknowledgement goes through the single branch of `acknowledge_reconciled` (`mihr_reconciliation.py:208-220`).

**Lane C: early fragment page**

`FragmentRender` (`mihr_fragment.py:101-312`) runs `capture`, `seed`, `prepare`, `publish`/`publish_page` and `reuse_page`. It uses the paragraph-group helpers `native_paragraphs`, `assemble_page`, `capture_source` and `MAX_CHANGES` (`mihr_paragraph_group.py:14, 169-255`). It writes the `BaseKey.IDENTITY`/`VALUE` fragment base (`mihr_fragment.py:184-199`), which only this lane writes.

**Lane D: single durable proof**

`ReconciliationProof` (`mihr_reconciliation.py:101-183`) seals a native build. `finish` imports `native_baseline` at :176, which is the R→A edge.

**Lane A: multi**

The chain is: `MultiDocumentProof.capture` → `mihr_multi_render.reconcile_generation` (:536) → `classify_documents` (:341) → `prepare_document` (`mihr_multi_occurrences.py:345-405`, which returns `FragmentUpdate`).

The element locator is chosen by `BF_LIVEHTML_MIHR_MARKERS`:
- markers: `marker_occurrences`, `_marker_fragments`, `bind_published`;
- paragraph table: `native_occurrences`, `_native_positions`.

After that, `_publish`, then `MultiDocumentProof.finish`/`write`, then `acknowledge_multi_locked` (`mihr_multi_proof.py:247`).

Per-document fallback goes through `partition_possible` (`mihr_multi_render.py:89-101`) and `acknowledge_partition`.

**Capabilities only the single lane has, and what happens to each**
- **(a) Warm native build inside the prewarmed fork after a decline**, with a durable proof (`prewarmed_sphinx.py:525-533`). On a decline the multi lane returns `_FAILED`, and the watcher runs a cold native child.
  - In the qualified configuration (serving socket or authoritative Git) this already happens today at :498.
  - So it is lost only for the unserved, non-authoritative MIHR set-up, and only in speed, not in correctness.
  - **Flagged as R1.**
- **(b) Non-authoritative early fragment page** published before the native build (`FragmentRender.publish` with `reuse_page`). Authoritative publication supersedes it; nothing qualified uses it. Retire it.
- **(c) Page-first write order for a one-document durable render.** The single branch calls `_write_translation_first(builder, ticket.documents[0])`; the multi branch passes `None`. `test_mihr_reconciliation_native.py::test_dependent_html_write_failure` asserts `page_order == ['y','x']`.
  - **The multi lane must gain this:** pass the document when `len(ticket.documents) == 1`.
  - This is a behaviour move, not a new mechanism.
- **(d) One document, one message.** The watcher only routes `1 < len(pending)` to multi, so a single-document save never reaches the multi lane today. **This is the main behavioural change of C3:** the S1 condition becomes `1 <= len(pending) <= limit`.
  - Nothing in `MultiDocumentProof`, `reconcile_generation` or `classify_documents` assumes two or more documents; I found no length guard. It still needs a dedicated test.
- **(e) Coverage gap, not a capability.** Every native multi-lane suite sets `ENV_MIHR_MARKERS=1`:
  - `test_mihr_multidoc_native.py`, `test_mihr_markers_native.py`, `test_mihr_partition.py`, `test_mihr_partial_pins.py`, `test_mihr_edit_pins.py`.
  - So the markers-off locator, which is the default, has no native end-to-end test.
  - Ported tests must run with markers off and on.
- **(f) Timing keys** emitted only by Lane B (listed above). `tests/manual_warm_benchmark.py:607-609` counts the log lines `'MIHR fragment published '` and `'MIHR native page matches published fragment'`, and so does the evidence script `reviewer-pack/scripts/bench/grouped-mode.py`. Evidence scripts stay untouched; retire the live harness counters (see 6/C3e).

## 2. Retirement list

Line counts are from HEAD; each entry lists its callers.

**`tools/translations/mihr_fragment.py`: the whole file (312 lines)**
- Helpers `_is_paragraph_html`:35, `_is_changed_message`:40, `_sole_paragraph`:48, `_row_binds`:60, `_proof_unchanged`:65.
- `FragmentRender`:101-312.
  - Callers: `i18n_shards.py:273`, `prewarmed_sphinx.py` (:405-433, :505-524), `mihr_authoritative.reconcile_fragment`, `test_mihr_fragment_native.py`, `test_durability.py:309`.
- `CaptureFragmentSource`:77-89 **moves** to `i18n_shards`; drop its fragment branch at :87-89. Caller: `i18n_shards.setup`:358.
- `FragmentUpdate`:92-98 **moves** to `mihr_multi_occurrences`. Callers: `mihr_multi_occurrences.py:12`, :405.

**`tools/translations/mihr_authoritative.py` (about 240 of 511 lines)**
- `_posting_holds`:259 and `_index_data`:264-301, the index copy.
- `_write_owned`:304-330. Caller: `test_durability.py:287`.
- `_read_after`:408.
- `_proof_still_current`:413-424.
- `reconcile_fragment`:427-511. Callers: `prewarmed_sphinx.py:509` and the `_DIRECT` subprocess in `test_mihr_authoritative_native.py`.
- The import at :29.
- Keep: `_supported`, `_has_pending_document_changes`, `native_baseline`, `_baseline_current`, `_replace_leaves`, `_index_terms`, `pickle_doctree`, and the repeat-QA helpers.

**`tools/translations/mihr_reconciliation.py` (about 170 of 250 lines)**
- `multidoc_enabled`:40-43. Callers: `watcher.py:38`, `i18n_shards.py:235`.
- `_document`:50, `_inputs`:57, `_source_names`:93.
- `ReconciliationProof`:101-183. Caller: `i18n_shards.py:269`.
- The single branch of `acknowledge_reconciled` (:208-220).
- `_check_authoritative_artifacts`:227-237, `_check_single_proof_current`:240-250.
- The messages `_CHANGED_DURING_RECONCILIATION`/`_CHANGED_BEFORE_ACKNOWLEDGEMENT` if nothing else uses them; check with grep.
- Imports that go: `PENDING_MO`, `input_signature`, `FIELD`, `FRAGMENT_BASE`, `acknowledge_locked`, `render_snapshot_locked`.
- `acknowledge_reconciled` itself **moves** (section 4).

**`tools/translations/mihr_paragraph_group.py` (about 90 of 255 lines)**
- Retire `MAX_CHANGES`:14, `paragraph_nodes`:169, `capture_source`:184, `native_paragraphs`:189-224, `assemble_page`:227-255.
- `_PARAGRAPH`:16 moves to `mihr_multi_occurrences`, its only user (:15).

**`build_files/extensions/i18n_shards.py`**
- The single branch of `_start_render` (:259-286).
- The `reconciliation` and `fragment` parameters of `_record_page_writes` (:162; fragment branch :197-201).
  - Its other caller, `document_removals.py:155`, passes `None` and must keep working.
- The `mihr_fragment` import at :358.

**`tools/translations/prewarmed_sphinx.py`**
- Lines :498-533 in `_child`; the decline already returns `_FAILED`.
- The `fragment` parameter of `_atomic_target_page` (:405, :424-433).

**`tools/translations/mihr_keys.py`**
- `ProofFormat`'s docstring stops mentioning the single format.
- `BaseKey.IDENTITY`/`VALUE` go if Lane C was their only writer.
- `TimingMetric` loses the four Lane-B keys.

**`tools/common/constants.py`**
- `RenderAppAttr.MIHR_FRAGMENT`:102.
- `ENV_MIHR_FRAGMENT/AUTHORITATIVE/GROUPED/MULTIDOC`:165-168.

**`tools/livehtml/english_edits.py:63-73`:** the `ENV_MIHR_FRAGMENT` pop.

**Tests whose code goes:** they are ported, never just deleted (section 3).

**`tests/architecture/test_architecture.py` entries** (stale entries fail the check):
- RENAMES: `mihr_authoritative::_write_owned` and `mihr_fragment::FragmentRender.publish_page`.
- The `PRIVATE_BASELINE` entries for C3 (11, so 37 → 26), plus the C5 `_PARAGRAPH` entry once it moves.
- `ALLOWED_FEEDBACK_EDGES`: both C3 entries, R→A and the other reciprocal edge. 12 → 10, or 9 with the optional move in section 4.
- The `CYCLE_EDGES` entries the walker lists (section 4).
- Lower the ceilings to the new counts.

## 3. Test inventory: single-lane tests and their port targets

"Port" means re-express the test on the multi lane for one document, parametrised with markers 0 and 1, keeping the asserted behaviour.

**`tests/translations/test_mihr_fragment_native.py` (274 lines, 9 tests)**

| Test | Port target |
|---|---|
| Early page published | Retire with capability (b); its behaviour is replaced by "one message, one document, authoritative publication equals native", which is a new test (N1) |
| Abort after fragment | Multi interrupt-after-publish test (`test_mihr_multidoc_native` interruption pattern, one document) |
| Inline markup | Port |
| Duplicate messages | Port |
| Resolved class with raw HTML | Port |
| Title and paragraph sharing one msgid | Port. **This is the shared-message case the owner listed.** |
| Changed RST goes native | Port |
| Unverified HTML refused | Port |

**`tests/translations/test_mihr_authoritative_native.py` (372 lines)**
- 1 module test of `_supported`: keep as is, since the function stays.
- 11 class tests, run twice through the REPEAT subclass, plus 1 REPEAT-only test. Replace the `_DIRECT` subprocess (`reconcile_fragment`) with the `git-direct` worker used by `test_mihr_authoritative_faults.py`.

| Behaviour | Port |
|---|---|
| Direct publication equals native | Port |
| Interruption after the exit / after the exit-index / before the acknowledgement | Port |
| Term postings: edit then restore | Port |
| A paragraph needs its own baseline | Port; multi needs a MULTI base (`_declined`, `mihr_multi_render.py:306`) |
| Empty, fuzzy and structural messages go native | Port |
| RST edit after direct publication | Port |
| Newer compilation before the acknowledgement | Port |
| Modified native index refused | Port; `'Native search or QA changed'` already exists in multi |
| REPEAT unchanged | Port |

**`tests/translations/test_mihr_grouped_native.py` (174 lines, 5 tests):** the count parametrisation (2, 5, 50), duplicate new text, one structural member, interruption at 5 points, and "a newer group supersedes".
- All five port to one document with N messages.
- At 50 messages the paragraph-table route's 12-page limit does not apply, because it is one document. Check the per-document message bound in `test_mihr_bounds`.

**`tests/translations/test_mihr_reconciliation_native.py` (280 lines, 14 tests):** the native durable-proof gates.
- Port each onto `MultiDocumentProof`.
- `test_dependent_html_write_failure` must keep `page_order == ['y','x']`; this needs capability (c).
- The regex `'Missing or invalid durable MIHR document state proof'` stays: keep the message in the moved `acknowledge_reconciled`.
- Add N2: an old single-format `document-state.json` is refused and the page renders natively.

**`tests/translations/test_mihr_authoritative_faults.py` (355 lines, 7 tests):** already multi-lane. Only `_RECEIPT_FAULT` changes, at :86 and :114: it imports `acknowledge_reconciled` from its new owner.

**`tests/translations/test_mihr_bounds.py` (242 lines, 6 tests)**
- `DocumentBoundTests` drops `MULTIDOC`.
- The three `ParagraphBoundTests` move from `native_paragraphs`/`assemble_page` to `native_occurrences` and the occurrence-table validation/splice in `mihr_multi_occurrences`.
- `test_multi_document_occurrence_table_enforces_both_bounds` stays.

**`tests/translations/test_mihr_paragraph_parents.py`:** `test_multi_line_source_paragraph…` moves from `capture_source` to `capture_occurrences`.

**`tests/translations/test_durability.py`**
- :287 `test_an_owned_mihr_output_keeps_its_bits_and_a_concurrent_change_is_refused` moves from `_write_owned` to `mihr_multi_render._publish`, covering version, device and concurrent change. `_publish` has a RENAMES entry at `test_architecture.py:328`.
- :309 `test_an_early_fragment_page_is_not_published_over_a_changed_proof` retires with capability (b). Its "changed proof" protection is covered by the multi proof-current check; port it as a `_publish` refusal over a changed proof.

**`tests/translations/test_incremental_compiler_native.py:244, :432`:** the `{ENV_MIHR_MULTIDOC:'0'}` scopes become "MIHR off".

**`ReconciliationError` imports**
- `test_mihr_grouped_native.py:14` and `test_mihr_multidoc_native.py:24`: unchanged, because the class stays in `mihr_reconciliation`.
- `test_mihr_authoritative_native.py:25`: same.

**`tests/livehtml/test_language_renders.py:90` (`multidoc=True`):** the watcher's `multidoc` parameter (`watcher.py:1501`) goes, so this keyword goes too.

**Tests with no multi-lane equivalent today (flagged)**
1. Capability (c), page first: add it in C3c.
2. One-document routing: there is no multi test for `len(pending) == 1`. Add N1.
3. Markers-off native end-to-end: none at all. Add N3.
4. Old-format compatibility: add N2 for the proof and N4 for the receipt (`PENDING_MO` holding an `input_signature` leads to recovery).

**Owner qualification list mapped to tests**

| Case | Tests |
|---|---|
| One message | N1, fragment ports |
| Several messages | grouped ports |
| Several documents | `test_mihr_multidoc_native` |
| Shared messages | title/paragraph port, duplicates |
| RST, PO and mixed | RST ports, `test_mihr_edit_pins` |
| Git on and off | authoritative faults for on; the reconciliation-gate ports for off |
| Fallback | `test_mihr_partition`, `test_mihr_partial_pins` |
| Interruption / restart / rollback | interruption ports, faults, `tests/conductor/partition_interrupt.py` on the Reduced Manual |
| Native equivalence | "equals native" ports; `tests/conductor/oracle_check.py` on the Reduced Manual |

**Lines:** the ported files total about 1,342 lines, plus the bounds, parents, durability and compiler sections, which is about 1,500 lines. That is within the owner's 1,450–1,700 estimate.

## 4. Ownership moves and the resulting edges

**Moves**
1. **`FragmentUpdate`** goes to `mihr_multi_occurrences`, its constructor (:405). This removes MO→F.
2. **`CaptureFragmentSource`** goes to `i18n_shards`, next to `_start_render`/`_record_page_writes`. It calls `multi.capture(doc, document)` on the proof object `i18n_shards` already holds, so no new import is needed. This removes i18n→F at :358.
3. **`acknowledge_reconciled`** becomes multi-only and moves into `mihr_multi_proof`, beside `acknowledge_multi_locked`. It keeps its name and its error messages.
   - `render_acknowledgement.py:11` drops it from its top-level import. `run_sphinx` (:111) imports it from `mihr_multi_proof` at function level, which keeps `launcher`'s top-level import chain light; `launcher.py:61` imports `render_acknowledgement` at top level.
   - This removes R→MP (:203), R→pending, and R→receipt except `safe_slug`.
4. **Public names for cross-module private imports** (the "no private cross-module APIs" rule):
   - `mihr_reconciliation`: `_PROOF_FILE` → `PROOF_FILE` (callers `mihr_multi_proof.py:25`, `prewarmed_sphinx.py:549`); `_outputs` → `outputs` (`mihr_multi_proof.py:25`).
   - `mihr_authoritative`: `_baseline_current`, `_index_terms`, `_replace_leaves` lose the underscore (callers `mihr_multi_render.py:27-31`).
   - `mihr_multi_proof`: `_versions` → `versions` (caller `mihr_multi_render.py:37`).
   - `document_removals`: add a public `pending_changes(app)` for `mihr_authoritative._has_pending_document_changes`:80, which uses `_read_journal` today.
   - Each rename removes one `PRIVATE_BASELINE` entry. These are renames, not wrappers.
5. **Retirement** removes A→R (:29), F→R, i18n→R (:235, :269), `watcher→R.multidoc_enabled` and `prewarmed→A.reconcile_fragment`.
6. **Optional, recommended:** move `source_versions` (`mihr_reconciliation.py:85`) to `environment_authority`. This is the C4 edge of report-cycles, assigned to C5 but marked "best done in C3".
   - Callers: `environment_authority.py:360` (becomes local), `mihr_english.py:103`, `mihr_multi_proof.py:25`.
   - `mihr_reconciliation` then imports nothing from `translations`.

**What `mihr_reconciliation` keeps:** `MIHR_DURABLE_RENDER`, `PROOF_FILE`, `ReconciliationError`, `incremental_changes`, `outputs`, and `source_versions` unless move 6 is done.

**Walker results (in-memory edit of `build_graph().edges`)**

| State | Runtime module edges | SCC sizes | `all_violations` |
|---|---|---|---|
| HEAD | 447 | 21, 4 | empty |
| After retirement only (C3d) | 435 | 19, 4 | 8 `CYCLE_EDGES` entries stale |
| Final, without move 6 | 434 | 4, 14, 4 | see below |
| Final, with move 6 | 431 | 3, 14, 4 | see below |

- The 8 stale entries after retirement: i18n→F, i18n→R, A→R, F→R, MO→F, MP→MO, MR→MO, R→A.
- **Without move 6:**
  - SCCs: {compiler_receipt, environment_authority, mihr_reconciliation, pending_invalidations}; {i18n_shards, document_removals, tracked_documents, warm_start, serving, managed_sphinx_hook, index_builder, index_searcher, resident_index, mihr_authoritative, mihr_multi_proof, mihr_multi_render, render_acknowledgement, smart_mo_compile}; and the 4-module launcher/watcher composition SCC.
  - `mihr_reconciliation` imports only `common.*`, `compiler_keys`, `mihr_keys` and `compiler_receipt.safe_slug`. **It no longer imports `mihr_authoritative`, `mihr_multi_proof` or `pending_invalidations`.**
  - Importers of R: environment_authority, mihr_english, mihr_multi_proof, prewarmed_sphinx, render_acknowledgement, watcher.
- **With move 6:** {compiler_receipt, environment_authority, pending_invalidations} plus the same 14 and 4. `mihr_reconciliation` leaves every cycle; its only importers are mihr_multi_proof, prewarmed_sphinx, render_acknowledgement and watcher.
- In both final variants:
  - the graph minus the remaining (C5) feedback edges is acyclic;
  - both C3 `ALLOWED_FEEDBACK_EDGES` entries become stale and must be deleted;
  - with move 6, the C5 entry `(environment_authority, mihr_reconciliation)` is stale too.
- **The check will report one new problem:**
  - "New import inside a cycle (`render_acknowledgement → mihr_multi_proof`, function)".
  - The edge points down in the target layering and replaces RA→R (`acknowledge_reconciled`). It sits inside the 14-module C5 knot.
  - It needs an **owner-recorded `CYCLE_EDGES` entry** with retirement C5, swapped for the stale RA→R entry. The rules forbid adding an edge inside an SCC without that record (see R2).
  - Alternatively, use the edge `render_acknowledgement → mihr_multi_proof` only if the owner accepts it.
- About 32 `CYCLE_EDGES` entries become stale as the SCCs shrink (35 with move 6). The walker lists them by name; delete exactly those.
- The simulation also showed "re-exported internal name" warnings for `acknowledge_reconciled` and `source_versions`. **These come from the simulation, not the code:** it added edges without moving the definitions. They disappear when the definitions really move.

## 5. Switches to fold or remove (`report-switches.md` records)

Remove these four. They are the staircase steps that select the lane (report-switches F5, table rows :75-78):

| Switch | Record | Read today at | Disposition |
|---|---|---|---|
| `BF_LIVEHTML_MIHR_FRAGMENT` (`constants.py:165`) | F5 row :75 | `i18n_shards.py:272`, `mihr_reconciliation.py:40-43`, `english_edits.py:73` | Remove |
| `BF_LIVEHTML_MIHR_AUTHORITATIVE` (:166) | :76 | `mihr_fragment.py:118`, `mihr_reconciliation`, `prewarmed_sphinx.py:508` | Remove |
| `BF_LIVEHTML_MIHR_GROUPED` (:167) | :77 | `mihr_fragment.py:119`, `mihr_reconciliation` | Remove |
| `BF_LIVEHTML_MIHR_MULTIDOC` (:168) | :78 | `compiler_receipt.py:416`, `incremental_compiler.py:286`, `mihr_reconciliation` | Fold: those two read `BF_LIVEHTML_MIHR` (`ENV_LIVEHTML_MIHR`) |

- Also remove `RenderAppAttr.MIHR_FRAGMENT` (`constants.py:102`) and `multidoc_enabled`.
- The watcher chain (`watcher.py:1353-1366`) reduces to these rules:
  - authoritative Git requires `BF_LIVEHTML_MIHR`, which report-switches row :39 already anticipates;
  - SYNC_FIND requires `BF_LIVEHTML_MIHR`.
- **For the owner:** F5 counts 7 names. SYNC_FIND, DOM and INCREMENTAL_RECOVERY are serving and recovery features, not lane selectors. I recommend folding them in a separate step after C3 (see Q1).
- PARTITION (F6) and MARKERS (F7) are not lane switches; they stay for C3.
- `BF_MIHR_DURABLE_RENDER` stays: it is the parent-to-child protocol, not a user switch.
- **Documents to update:** `report-switches.md` (F5 status, the staircase at :63-78, the counts at :147); `docs/incremental-compiler-recovery/browser-dom.md:11-13`; `environment-git-authoritative.md:31-32`; `tests/README-warm-benchmark.md:174-246`.
- **Harness flag tuples:**
  - `tests/conductor/soak.py:45-47` and `tests/conductor/repository_sessions.py:49-51`: drop the four names.
  - `tests/manual_livehtml_lifecycle.py:389` sets FRAGMENT without MULTIDOC, which is the single lane. Change it to `BF_LIVEHTML_MIHR` only (Q4).
  - `tests/manual_warm_benchmark.py:607-609` and its `--mihr-paragraph` mode: retarget the counters to multi-lane log lines.
- Leave the reviewer-pack evidence scripts unchanged (`bench/benchmark_state.py:168`, `bench/grouped-mode.py`, `run-*.sh`); they are evidence.
- `tests/conductor/reduced_workloads.py:75` reads the `mihr_fragment_base` receipt field, which still exists through the multi base. Check it is populated.

## 6. Ordered sub-increments

Each can be committed on its own, passes the architecture check, and goes through the `pre-commit-review` gate. Qualification runs only on the Reduced Manual.

**C3a: preparation, no behaviour change**
- Changes:
  - make the private names public (section 4, move 4);
  - add `document_removals.pending_changes`;
  - move `FragmentUpdate` and `_PARAGRAPH` into `mihr_multi_occurrences`. `mihr_fragment` imports `FragmentUpdate` from there for now; that is the owner import, not a forwarding wrapper.
  - update `PRIVATE_BASELINE`, `CYCLE_EDGES` (MO→F goes, F→MO is new inside the SCC, which needs a record) and the ceilings.
- Tests:
  - N3: a markers-off multi native suite, `test_mihr_multidoc_native` parametrised over `ENV_MIHR_MARKERS` 0/1;
  - the gap test N1 for one document, one message, Git off, written against the multi lane and run by calling `_start_render`/`MultiDocumentProof` directly with a one-document ticket.
- Negative control: N1 must fail when `classify_documents` declines (for example by forcing a structural message), and N3 must fail with markers forced on.

*Fallback ordering:* to avoid the F→MO record, C3a can skip the `FragmentUpdate` move and fold it into C3d.

**C3b: port the tests to the multi lane**
- Port everything in the section 3 table, parametrised markers 0/1.
- Keep the single-lane originals in this commit so both lanes stay green. The tests stay; the code they test goes later.
- Negative controls for each ported group:
  - break `_publish`'s version check, and the durability port must fail;
  - make the proof-current check a no-op, and the reconciliation-gate ports must fail;
  - skip `acknowledge_multi_locked`, and the interruption ports must fail.
- Record the test reconciliation table (code-retirement skill).

**C3c: one lane for any number of documents**
- Changes:
  - watcher S1: `1 <= len(pending) <= limit`;
  - `i18n_shards._start_render`: `MultiDocumentProof` whenever `MIHR_DURABLE_RENDER` is set, and `_write_translation_first(builder, ticket.documents[0] if len(ticket.documents) == 1 else None, …)` for capability (c);
  - move `CaptureFragmentSource` into `i18n_shards`;
  - move `acknowledge_reconciled` into `mihr_multi_proof` (multi-only) and change the import in `render_acknowledgement`;
  - add the RA→MP `CYCLE_EDGES` record (R2).
- Tests: the C3b ports, now on the only lane; N2 (old proof refused, native render); `test_dependent_html_write_failure`.
- Negative control: revert the page-first change, and `page_order` must fail.

**C3d: retirement**
- Delete:
  - `mihr_fragment.py`;
  - `reconcile_fragment` and its helpers;
  - `ReconciliationProof` and the single branch of `acknowledge_reconciled`;
  - the `_record_page_writes` fragment and reconciliation parameters;
  - `prewarmed_sphinx._child` :498-533 and the `_atomic_target_page` `fragment` parameter;
  - the paragraph-group helpers;
  - the single-lane originals of the tests ported in C3b.
- Remove:
  - the stale `ALLOWED_FEEDBACK_EDGES` (both C3 entries), `CYCLE_EDGES` (the walker list), `PRIVATE_BASELINE` and `RENAMES` entries;
  - the Lane-B `TimingMetric` and `BaseKey` members.
- Lower the ceilings.
- Optional move 6 here.
- Search the whole repository, including docs and harnesses, for every retired symbol.
- Negative control: the architecture check must fail if any retired symbol is re-imported (try `from translations.mihr_fragment import …` in a scratch test).

**C3e: switch fold**
- Remove the four switches; `compiler_receipt.py:416` and `incremental_compiler.py:286` read `BF_LIVEHTML_MIHR`.
- Simplify the watcher validation; drop `multidoc=` (`watcher.py:1501`, `test_language_renders.py:90`); drop the `english_edits` pop.
- Update the docs, the harness tuples and `report-switches.md`.
- Tests:
  - N4: an old receipt with `PENDING_MO` holding an `input_signature` leads to recovery;
  - `test_incremental_compiler_native` scopes.
- Negative control: with `BF_LIVEHTML_MIHR=0` the compiler must not track `DOCUMENTS`.

**C3 qualification, after C3e (the owner's list), on the Reduced Manual**
- `tests/conductor/soak.py` with Git on and with `--non-authoritative`;
- `oracle_check.py`, for native equivalence;
- `partition_interrupt.py`, for interruption, restart and rollback;
- `--refuse-page`, for per-document fallback.
- Run each with markers 0 and 1.
- Full Manual runs need the owner's approval.

**C3f (later): markers versus the paragraph table.** See section 8.

## 7. Risks and open questions for the owner

- **R1, warm fallback lost.** Without serving and without authoritative Git, a MIHR decline used to fall back to a warm native build in the fork. After C3 it falls back to a cold native child. This changes speed only. Accept it, or keep the decline path in a fork? A fork would be a second mechanism, so I advise against it.
- **R2, new edge inside the C5 knot.** `render_acknowledgement → mihr_multi_proof` (function) lands inside the 14-module SCC. It needs an owner-recorded `CYCLE_EDGES` entry (retirement C5) that replaces RA→R. Approve?
- **R3, one-document saves now take the multi lane.** This changes `_record_page_writes` order (capability c) and the timing log lines that benchmarks parse. Check `tests/manual_warm_benchmark.py` and the soak parsers.
- **R4, persisted formats.**
  - An old single `document-state.json` is refused (`ReconciliationError`) and the page renders natively.
  - An old `PENDING_MO` `input_signature` mismatches and leads to recovery.
  - Is a one-time native render after upgrade acceptable? `upgrade_rollback_rehearsal.sh` should cover it.
- **R5, markers-off qualification.** The default locator has no native end-to-end test today, and C3 makes it the only path for every single-document save while markers stay off. N3 must land before C3c.
- **R6, document limit.** `mihr_document_limit()` is 12 with markers off and 64 with markers on. One document is under both limits, so there is no change.
- **Q1:** Do SYNC_FIND, DOM and INCREMENTAL_RECOVERY fold in C3e, which F5 counts as 7 names, or later?
- **Q2:** Move `source_versions` to `environment_authority` now (move 6)? Moving it removes one more C5 feedback entry and takes `mihr_reconciliation` out of every cycle.
- **Q3:** Should `MIHR_DURABLE_RENDER` move to `render_acknowledgement`?
  - `english_edits.py:66` already imports it from there; that is a re-export from reconciliation.
  - Moving it makes RA the owner.
  - It also creates a watcher→RA import, which the walker flagged as a re-export until the definition really moves.
- **Q4:** `tests/manual_livehtml_lifecycle.py:389` is the only harness on the single lane. Move it to `BF_LIVEHTML_MIHR` only?
- **Q5:** `BaseKey.IDENTITY/VALUE` and the Lane-B `TimingMetric` names appear in reviewer-pack evidence scripts. Are those scripts frozen evidence (leave them) or living tools (update them)?

## 8. Preliminary note: markers versus the paragraph table

**Outcome (C3f, owner 01:23):** markers kept; the paragraph table, `BF_LIVEHTML_MIHR_MARKERS`,
`MAX_MIHR_DOCUMENTS_MARKERS` and `mihr_document_limit()` retired (measurements: `cp8-analysis/c3/c3f/`).
The table below is the state before C3f.

Both locators do the same operation (find the translated elements of a document and replace them in place), but they do not cover the same cases:

| | Paragraph table | Markers |
|---|---|---|
| Code | `native_occurrences` / `_native_positions` / `render_paragraph` | `marker_occurrences` / `_marker_fragments` / `bind_published` |
| Default | yes (markers off) | no |
| Elements | plain `<p>` only (`is_plain_paragraph`) | any marked parent (`is_marked_paragraph`) |
| Render | per paragraph | the whole document |
| Document limit | 12 | 64 |
| On-demand binding (`mihr_multi_render.py:367`) | no | yes |
| Native test coverage | none end to end | all multi suites |
| Qualified on the Reduced Manual | no | yes (P31/P32/P39) |
| Prewarm cost | none | `prewarmed_sphinx.py:612` warm-up |

Markers cover more and are the only qualified path, so the likely outcome is to keep markers and retire the paragraph table. That would also remove `BF_LIVEHTML_MIHR_MARKERS` (F7) and one eligibility predicate. Two things are still unknown:
- the cost of markers when the page is cold;
- whether the paragraph table is faster for one paragraph.

N3 from C3a gives the data for both. Decide this in a separate sub-increment (C3f) after C3, using `tests/conductor/marker_coverage.py` and `marker_workloads.py` on the Reduced Manual.

### Critical Files for Implementation
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/tools/translations/mihr_reconciliation.py
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/tools/translations/mihr_multi_proof.py
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/build_files/extensions/i18n_shards.py
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/tools/translations/prewarmed_sphinx.py
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/tests/architecture/test_architecture.py

## Conductor decisions on R1–R5 and Q1–Q5 (within owner instructions 06:02/07:07/07:09/07:10)

- R1: accept. A decline without serving or authoritative Git falls back to a cold native child; this costs speed only. Keeping a warm fallback in the fork would be a second mechanism ("no new renderer", one mechanism). Record the change in the C3 report.
- R2: accept, if the entry is recorded. `render_acknowledgement → mihr_multi_proof` (function level) replaces RA→R in CYCLE_EDGES, with owner C5, retirement C5 and the reason given. It points down, the CEILING must not grow (it replaces a stale entry), and the independent review must check it.
- R3: the multi lane must keep the order for one document (capability c). Retarget the benchmark and soak parsers. Evidence scripts stay unchanged.
- R4: accept. An old single-format proof or an old PENDING_MO input_signature is refused and goes through per-document native fallback or recovery, once. Add tests N2 and N4.
- R5: N3 (multi native with markers off) must land before C3c.
- Q1: leave SYNC_FIND/DOM/INCREMENTAL_RECOVERY for C5 (switch resolution). C3e removes only the four lane switches.
- Q2: yes. Do move 6 (source_versions → environment_authority) in C3d (owner 07:09: resolve most cycles in C3/C4).
- Q3: leave for C5.
- Q4: yes. manual_livehtml_lifecycle uses BF_LIVEHTML_MIHR only.
- Q5: reviewer-pack scripts are frozen evidence; leave them. Living harnesses under tests/ are updated.
- C3a: skip the FragmentUpdate move (do it in C3d) to avoid the temporary F→MO record.
