# CP8: import cycles at ab537aa55 (exact graph, ownership and history)

> **Superseded (CP8 M10, 2026-12-20).** This report is the state at ab537aa55 and is kept as history. The graph after
> C5 and M4 is `report-cycles-fe364f92b.md`: there are no runtime import cycles, and `CYCLE_EDGES` and
> `ALLOWED_FEEDBACK_EDGES` are both empty.

Read-only. Source: `git archive ab537aa55` (tools/**, build_files/**, manual/conf.py; 130 modules). Tools: `scratchpad/cp8/depscripts2/` (graph2.py, scc2.py, cycles2.py, layers.py, simulate.py, percycle.py). Every elementary cycle is listed in `scratchpad/cp8/cycles-ab537aa5.txt`. The draft regression test (`scratchpad/cp8/dep-check-draft.py`) reproduces these numbers independently: it passes 10/10 on the ab537aa55 tree in 1.1 s.

## 1. Headline

| Measure | Value |
|---|---|
| Import records (per imported name) | 1,303: 1,031 top-level, 258 function-level, 10 dynamic, 3 TYPE_CHECKING, 1 dynamic with a computed name |
| Module edges (runtime / top-level only) | 444 / 319 |
| Top-level imports used only in annotations | 13 (they still run at import time, so they count as runtime edges). 2 are unused re-export shims (`shared_stage5d_guard_preview`, `shared_stage6_document_preview`) |
| **SCCs, runtime graph** | **2: 21 modules and 4 modules** |
| **SCCs, top-level graph** | **none**: every cycle is held together by at least one function-level import |
| Elementary cycles | 197 in the 21-module SCC (length 2 to 16), 5 in the 4-module SCC |
| Two-module cycles | 6 (the old report counted 10 at an earlier tree. C2 removed the four watcher↔resource pairs) |
| Minimum feedback edge set (exact, MILP) | 7 + 2 = 9 edges |
| **Ownership feedback set (recommended)** | **12 edges: 2 go with C3, 10 are C5 moves.** Removing them leaves the graph acyclic. Each points against the owner's layering |
| Edges for C4 (shared English capture) | **none**. `mihr_english`, `catalogue_capture`, `mihr_repository` and `environment_git` are in no cycle |

The 21-module SCC matches the earlier count. It contains `compiler_recovery` only through runtime edges (`search.index_builder`, `livehtml.serving` and `smart_mo_compile` all import it lazily). The exact minimum set of 9 cuts some edges in the wrong direction, for example `receipt→pending` rather than `pending→receipt`. The 12-edge set follows the owner's ownership table, which is what the report recommends.

Dynamic edges: `conf` loads 9 Manual extensions through `ManualExtension.*.value`, and `search_index_builder` calls `app.setup_extension(native_index_entries)`. Neither closes a cycle. `conf.has_module(__import__(name))` only probes third-party extensions.

## 2. The groups

**SCC-1 (21):** `ext.i18n_shards`; `incremental_build.{document_removals, tracked_documents, warm_start}`; `livehtml.serving`; `resources.managed_sphinx_hook`; `search.{index_builder, index_searcher, resident_index}`; `translations.{compiler_receipt, compiler_recovery, environment_authority, pending_invalidations, smart_mo_compile, render_acknowledgement, mihr_authoritative, mihr_fragment, mihr_reconciliation, mihr_multi_occurrences, mihr_multi_proof, mihr_multi_render}`. It has 63 internal module edges.

**SCC-2 (4):** `launcher`, `livehtml.watcher`, `resources.managed_command`, `resources.sphinx_static_assets`.

Target layering used to choose the feedback edges (low → high): `compiler_keys` → `pending_invalidations` (state) → `compiler_receipt` (representation, I/O) → `compiler_recovery` → `environment_authority` (recovery, pins) → `smart_mo_compile` → `document_removals` → MIHR renderer (reconciliation → authoritative → multi_occurrences → multi_proof → multi_render) → `render_acknowledgement` → `warm_start`/`tracked_documents` → search → `livehtml.serving` → `i18n_shards` (Sphinx composition) → `managed_command` → `watcher` → `launcher`. The resource modules (`prepared_tree`, `managed_sphinx_hook`, `sphinx_static_assets`) sit at the bottom.

## 3. Two-module cycles: original edge, reverse edge, first commits

| # | Cycle | Original (downward) edge: first commit | Reverse edge that closed it: first commit | Closed |
|---|---|---|---|---|
| 1 | compiler_receipt ↔ pending_invalidations | receipt:23 `from translations import pending_invalidations as pending`: 5ae3418ac 2026-12-14 *Stage 7B-03: Persist pending document invalidations* | pending:199 local `from translations.compiler_receipt import receipt_path, read_previous`, with the comment "Local import avoids a cycle": **the same commit** | 5ae3418ac |
| 2 | environment_authority ↔ pending_invalidations | authority:67… local imports of pending `FIELD, render_lock, reopen_locked`: 9d049b083 2026-12-16 *Persist qualified LiveHTML environments through receipt-pinned Git commits* | pending:302/346/391 imports authority: **the same commit** (extended by e485d97a3 on 12-19, T2 edit pins) | 9d049b083 |
| 3 | compiler_receipt ↔ environment_authority | authority:158… `read_previous, receipt_path`: 9d049b083 (12-16) | receipt:377 `RECEIPT_COMPLETED, RECEIPT_PIN`: 015cc5d1f 2026-12-18 *Partial and completed environment pins* | 015cc5d1f |
| 4 | mihr_authoritative ↔ mihr_reconciliation | authoritative:31 `_inputs, _source_names, source_versions`: 9d4a23949 2026-12-16 *Persist authoritative state for verified MIHR paragraph edits* | reconciliation:176 `native_baseline`: **the same commit** | 9d4a23949 |
| 5 | mihr_multi_proof ↔ mihr_reconciliation | multi_proof:24 `_PROOF_FILE, _outputs, incremental_changes, source_versions`: a8b5fe42c 2026-12-16 *Reconcile multi-document MIHR generations…* | reconciliation:203 `acknowledge_multi_locked`: **the same commit** | a8b5fe42c |
| 6 | livehtml.watcher ↔ resources.managed_command | watcher:948 `select` (then shared_stage6_watch_preview → launcher_stage5d_preview): 3108dc149 2026-12-14 *Stage 6* | managed_command:79 `GEOMETRY, startup_geometry`: 7034f4f84 2026-12-15 *Stage 7B-09* | 7034f4f84 |

In four of the six pairs, one commit introduced both directions. The cycle was designed in and hidden with a local import, rather than drifting in later.

## 4. Feedback edges: what, why, owner, fix, increment

"Cycles" is the number of elementary cycles that run through the edge. "First" is the commit that first introduced the import, traced through the 07e8c74ff package move to the pre-move path.

| # | Edge (file:line, kind) | Symbols: what the code uses them for | Still needed? | Owner | Resolution | Inc. | Cycles | First |
|---|---|---|---|---|---|---|---|---|
| A1 | mihr_reconciliation:176 → mihr_authoritative (fn) | `native_baseline`: `ReconciliationProof.finish` seeds the single-document fragment base | No. Single-document proof format | MIHR renderer | Retire `ReconciliationProof` and the single format | **C3** | 93 | 9d4a23949 |
| A2 | mihr_reconciliation:203 → mihr_multi_proof (fn) | `acknowledge_multi_locked`: `acknowledge_reconciled` sends multi-format proofs on and handles single ones itself | The dispatch is not needed. The multi path stays | MIHR renderer (multi_proof) | Make `acknowledge_reconciled` multi-only in multi_proof. render_acknowledgement:11 and watcher:37 call it there | **C3** | 86 | a8b5fe42c |
| C1 | pending_invalidations:199,240,274,390,413 → compiler_receipt (fn) | `receipt_path, read_previous, CACHE_DEFERRED`: `_read`, `render_snapshot_locked`, `acknowledge_locked`, `record_edit_pin_locked` and `reopen_locked` read, then rewrite, the receipt | The read/rewrite is needed. It sits in the wrong module | compiler_receipt (receipt I/O). Pending keeps the pure state: `load / prepare / complete / validate` | Move the locked receipt transactions (`render_lock`, ticket, acknowledge, reopen) beside receipt I/O in compiler_receipt, which already imports pending. The pending functions take and return state dicts | C5 | 38 | 5ae3418ac |
| C2 | pending_invalidations:302,346,391 → environment_authority (fn) | `PIN_COMPLETE, PIN_PARTIAL, RECEIPT_PIN`, and `receipt_pin, same_pin, PIN_EDIT` in `edit_pin_base_locked` and `record_edit_pin_locked` | Yes. Edit-pin rules | environment_authority (edit-pin rules); pin key names go to compiler_keys | Move `edit_pin_base_locked` and `record_edit_pin_locked` into environment_authority. Pin constants go to compiler_keys. `acknowledge_locked` receives the pin record as a parameter | C5 | 82 | 9d049b083 |
| C3 | compiler_receipt:377 → environment_authority (fn) | `RECEIPT_PIN, RECEIPT_COMPLETED`: `Receipt.__init__` carries pins into the next receipt | Yes, but these are only field names | compiler_receipt / compiler_keys (`ReceiptField`) | Move both names into `ReceiptField` | C5 | 82 | 015cc5d1f |
| C4 | environment_authority:360 → mihr_reconciliation (fn) | `source_versions`: `_verify_sources` re-verifies a pin's page versions | Yes | environment_authority (pin evidence) | Move `source_versions` into environment_authority. multi_proof already imports authority at top level. Do this while C3 reshapes mihr_reconciliation | C5 (best done in C3) | 167 | 015cc5d1f |
| C5 | smart_mo_compile:1133 → incremental_build.document_removals (fn) | `unlink_artifact`: no-follow descriptor walk, unlink, directory sync | Yes | common.durability (atomic and durable writes) | Move `unlink_artifact` and `safe_parts` to common.durability. document_removals imports it from there | C5 | 6 | 823279983 |
| C6 | document_removals:141/145 → ext.i18n_shards (fn) | `_record_page_writes`, a private function: wraps `builder.handle_page` to prove that each HTML page was fully written | Yes. Both lifecycle and MIHR rendering need it | The verified-HTML-write recorder: it belongs below both Sphinx consumers | Move the recorder to a lower existing module, recommended `incremental_build.document_removals` itself. i18n_shards then imports it, a downward edge. C3 first removes its `reconciliation` and `fragment` parameters | C5 | 158 | 99d520e0a (recorder: 79046af27) |
| C7 | mihr_multi_render:24 → livehtml.serving (**top**) | `serving_call`: a 15-line Unix-socket client that sends `COMMIT` and `NATIVE_BEGIN` to the serving process | Yes | The serving control protocol, not the server | Move `serving_call` and its constants (`PROTOCOL_LIMIT`, `CONTROL_TIMEOUT_SECONDS`, `PROTOCOL_LINE_END`, `ControlField`) into `livehtml.http_names`, the protocol-names leaf. Alternatively, `reconcile_generation`'s caller passes in the client, as it already passes `endpoint` | C5 | 87 | cd46bfb0e |
| C8 | resources.managed_sphinx_hook:307 → incremental_build.tracked_documents (fn) | `install`: the resource hook's `BUILDER_INITED` listener also installs tracked-document reuse | Yes, but not from resources | Composition root (the Sphinx extension setup) | The hook records `deferred` on the app (`ManagedRenderAttr`). The extension's `setup` connects `tracked_documents.install` at a later priority | C5 | 17 | e05e30b4e |
| C9 | resources.managed_command:79 → livehtml.watcher (fn) | `GEOMETRY` (re-exported from `livehtml.sphinx_documents`), `startup_geometry` | Yes | prepared_tree / resources.images (resource geometry) | Move `startup_geometry`, `geometry_snapshot`, `decode_geometry`, `affected_documents` and the GEOMETRY name to resources. The watcher imports them | C5 | 2 | 7034f4f84 |
| C10 | resources.sphinx_static_assets:83 → launcher (fn) | `launcher._parse, resolve, PROJECT_ROOT`: `configure()` rebuilds the launcher config inside a resource module | No. Both callers already hold a resolved config | Composition root (launcher) | `prepare_actual` and `run_native` take `config` as a parameter. Delete `configure` | C5 | 4 | 6002108b2 |

The C3 lane also removes four edges that are not in the feedback set: `mihr_authoritative:31 → mihr_reconciliation` (used only by the retired `reconcile_fragment` lane), `i18n_shards:269/273/358 → ReconciliationProof / FragmentRender / CaptureFragmentSource`, `mihr_fragment → mihr_reconciliation`, and `mihr_multi_occurrences:12 → mihr_fragment.FragmentUpdate`. **`FragmentUpdate` survives: move it into multi_occurrences, or the edge remains.** Prerequisite: `mihr_authoritative._supported`, which reads `document_removals._read_journal`, survives because `native_baseline` and `_baseline_current` use it. That edge points downward. Its private access should become a public `pending_changes(app)` in document_removals.

**Downward edges hidden as local imports.** environment_authority has 13 local imports of receipt and pending, and pending has 5 local imports of receipt. Once C1 to C3 land, these should become top-level imports. The check then sees any regression at import time.

## 5. Effect by increment (simulated on the ab537aa55 graph)

| Applied | Runtime SCCs |
|---|---|
| none | 21, 4 |
| C3 only (single lane retired, `FragmentUpdate` moved) | 14 (i18n_shards, document_removals, tracked_documents, warm_start, serving, managed_sphinx_hook, 3× search, authoritative, multi_proof, multi_render, render_acknowledgement, smart_mo_compile), 4 (receipt, pending, authority, reconciliation), 4 (SCC-2) |
| C5 only | 5 (authoritative, fragment, multi_occurrences, multi_proof, reconciliation) |
| **C3 + C5** | **none** |
| C4 | no change: it touches no cycle edge |

This supports the owner's recommendation, with one correction. C3 removes the MIHR cycles. The receipt/pending/authority knot and the resource/composition edges are C5 ownership moves, not C4. C4 has no cycle work at ab537aa55.

## 6. Tests each change needs

| Edge(s) | Regression / recovery tests to keep green, and what to add |
|---|---|
| A1, A2 | tests/translations/test_mihr_multidoc_native.py, test_mihr_authoritative_native.py, test_mihr_authoritative_faults.py (`acknowledge_reconciled`), test_mihr_grouped_native.py. Add: an old single-format proof file is refused (`ReconciliationError`) and the pages are rendered natively. Partial acknowledgement is still refused when the proof is not multi-format |
| C1, C2, C3 | tests/incremental/test_pending_invalidations.py, test_compiler_receipt.py, tests/translations/test_compiler_receipt_native.py, test_incremental_compiler_native.py, test_damaged_environment_native.py, test_environment_git_startup.py, tests/livehtml/test_render_settled.py, test_language_renders.py, test_english_edits.py (edit pins). Add: interrupted acknowledgement (crash between the state change and `durable_json`) leaves the previous receipt valid; a stale ticket is refused; a partial pin keeps the refused pages pending; an edit-pin parent mismatch raises; an old receipt with pins still loads after the key move (the field spellings must stay byte-identical) |
| C4 | Pin verification with a changed source raises. Each test must fail with its protection disabled |
| C5 | tests/incremental/test_document_removals.py (`unlink_artifact` with a symbolic-link component is refused; the directory is synced); smart_mo stale-shard removal |
| C6 | test_document_removals.py lifecycle HTML (`_require_lifecycle_html`): a page that is not written raises |
| C7 | tests/livehtml/test_language_renders.py, test_watcher.py, test_mihr_multidoc_native.py (COMMIT, NATIVE_BEGIN, oversize request refused) |
| C8 | tests/incremental/test_tracked_documents.py. Add: the tracked install runs only when the resource state has `deferred`, as now |
| C9, C10 | tests/livehtml/test_watcher.py, tests/resources/test_managed_command.py, test_sphinx_static_assets.py (wrong repository refused, which must now be checked by the caller) |
| all | Update every `mock.patch` target that names a moved symbol. A patch of the old location passes silently, so every moved test needs its protection-off check again |

## 7. Dependency-check test (draft at `scratchpad/cp8/dep-check-draft.py`)

Proposed location: `tests/test_architecture_dependencies.py`. It uses unittest and the standard library only, and it parses modules without importing them. It runs in 1.1 s at ab537aa55.

- **Graph:** the same production module set and resolution as above: relative imports; `from pkg import submodule`; extensions imported flat or as `build_files.extensions.X`; function and lambda scope recorded as *function*; `importlib.import_module`, `__import__` and `setup_extension` with constant names, plus conf's `ManualExtension` list, recorded as *dynamic*; `if TYPE_CHECKING:` recorded as *type-only* and excluded. External libraries resolve to nothing.
- **Checks:**
  1. Runtime graph minus `ALLOWED_FEEDBACK_EDGES` is acyclic. A failure prints the shortest cycle with file:line and kind for each hop.
  2. The top-level graph is acyclic, with no exemptions.
  3. Ratchet: each allowlisted edge must still exist, must not gain a kind (for example function → top), and must still lie on a cycle. Otherwise the test demands that the entry be deleted.
  4. No module outside `CYCLE_MEMBERS_BASELINE` may join a cycle, so an exempt edge cannot absorb new modules.
  5. No new import of a re-exported internal symbol (6 current forwards are allowlisted; `__all__` facades are allowed).
  6. No new dynamic import with a computed name.
- **Allowlist:** the 12 edges in §4, each with its increment (C3 or C5), kinds and a one-line reason. It can only shrink.
- **Negative controls, all passing:** a synthetic tree with a function-level cycle, a dynamic cycle, a TYPE_CHECKING plus external import (ignored), and a re-export; on the real tree, an injected `common.durability → compiler_receipt` edge fails, and dropping one allowlist entry fails.
- `--report` prints the SCCs and the present/gone state of each allowlist entry, for the reports after C3, C4 and C5.

## 8. Caveats

- History comes from `git log -S` pickaxe on each import line, traced across the 07e8c74ff rename. A per-commit SCC sweep over all 266 branch commits was blocked by the session's auto-mode classifier and was not run. Each "Closed" commit is therefore the later of the two edge commits, not a measured first SCC appearance. Multi-module closure commits (C6 to C10) are the feedback edge's own commit, whose downward path already existed, except where noted.
- conf.py:712 adds the stage5d/stage6 preview extensions as string names. The checker does not resolve them, and neither closes a cycle.
- The C6 home (document_removals) and the C7 home (http_names) are judgement calls within "no new modules". The alternative for C7 is explicit parameter passing.
