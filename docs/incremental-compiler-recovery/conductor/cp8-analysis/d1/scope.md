# CP8 D1 — scope (docstrings only)

Base: HEAD b57f7f1ba. Branch-touched = `git diff --name-only a6c2c2b34 HEAD -- tools build_files/extensions`,
`.py` files that still exist, minus `tools/sha1_to_rev.py`: 95 modules (`all_touched.txt`).
In scope: 54 modules (`inscope.txt`). Excluded: 41 modules, listed below with the increment that restructures them.
Rule applied: any module named by C3–C5, on a C3/C5 cut edge (`report-cycles-ab537aa5.md` §4), or in
`report-oversized.md`, is excluded; doubtful modules are excluded too.

| Module | Increment | Reason |
|---|---|---|
| tools/translations/mihr_authoritative.py | C3 | MIHR rendering lane; edge A1 and `mihr_authoritative → mihr_reconciliation` retire with the single-document lane |
| tools/translations/mihr_fragment.py | C3 | Single-document lane (`FragmentRender`) is removed; `FragmentUpdate` moves |
| tools/translations/mihr_reconciliation.py | C3 | `ReconciliationProof` / `reconcile_fragment` retired; edges A1, A2, C4 |
| tools/translations/mihr_multi_proof.py | C3 | `acknowledge_reconciled` becomes multi-only here (A2) |
| tools/translations/mihr_multi_render.py | C3, C5 | Rendering lane; oversized list; `serving_call` edge C7 |
| tools/translations/mihr_multi_occurrences.py | C3 | Receives `FragmentUpdate` (cycle report §4) |
| tools/translations/mihr_markers.py | C3 | "Markers versus paragraph table" decision |
| tools/translations/mihr_marker_render.py | C3 | Same decision (marker rendering) |
| tools/translations/mihr_paragraph_group.py | C3 | Paragraph-table side of the same decision |
| tools/translations/mihr_keys.py | C3 | Single-proof format and MIHR mode flags folded into `BF_LIVEHTML_MIHR` |
| tools/translations/mihr_parse.py | C3/C4 (unsure) | Shared Sphinx parse of the rendering lane and the English adapter |
| tools/translations/mihr_profile.py | C3 (unsure) | Renderer timing across the MIHR process boundary |
| tools/translations/mihr_repository.py | C4, oversized | MIHR Git repository; C4 takes previous versions from it; in `report-oversized.md` |
| tools/translations/mihr_english.py | C4 | English source capture/rendering (§M/§N) |
| tools/translations/mihr_rst_edit.py | C4 | English RST input adapter |
| tools/translations/mihr_rst_index.py | C4 | English RST paragraph index for the adapter |
| tools/translations/render_acknowledgement.py | C3 | Calls `acknowledge_reconciled`, rerouted by A2 |
| tools/livehtml/fragments.py | C3 (unsure) | Browser occurrence proofs, part of the markers/paragraph decision |
| tools/livehtml/english_edits.py | C4, C5 | English edit pins (C4) and LiveHTML switch resolution (C5 W4) |
| tools/livehtml/source_snapshots.py | C4 | Per-renderer capture (`read_stable`) retired in favour of the watcher's single read |
| tools/livehtml/source_inventory.py | C4 (unsure) | Classifies touched English source paths for capture |
| tools/translations/catalogue_capture.py | C4 (unsure) | The shared capture renderers will read from |
| tools/translations/compiler_receipt.py | C5 | Named by C5; oversized; receives locked receipt transactions (C1/C3 edges) |
| tools/translations/pending_invalidations.py | C5 | Named by C5; oversized; edges C1, C2 move code out |
| tools/translations/environment_authority.py | C4, C5 | Named by C5; receives edit-pin logic and environment-Git upkeep (C4, W2) |
| build_files/extensions/i18n_shards.py | C3, C5 | Named by C5; edge C6; C3 removes its reconciliation/fragment parameters |
| tools/livehtml/watcher.py | C5 | Named by C5; oversized; `run_live`, `process`, `build` split |
| tools/livehtml/serving.py | C5 | `serving_call` moves out (edge C7) |
| tools/livehtml/sphinx_documents.py | C5 | `GEOMETRY` name moves to resources (edge C9) |
| tools/resources/images.py | C5 | Receives image geometry from the watcher (W1, C9) |
| tools/resources/prepared_tree.py | C5 | Receives `lock` / `marked_root` / `session` (W1) |
| tools/resources/managed_command.py | C5 | Edge C9 (geometry import) |
| tools/resources/managed_sphinx_hook.py | C5 | Edge C8 (tracked-document install moves to the extension setup) |
| tools/resources/sphinx_static_assets.py | C5 | Edge C10 (`configure` deleted, functions take `config`) |
| tools/incremental_build/document_removals.py | C5 | Edges C5/C6 (`unlink_artifact` moves out, page-write recorder moves in) |
| tools/translations/smart_mo_compile.py | C5 | Oversized (tier-4 tail merge, S1–S3) |
| tools/serve_docs.py | C5 | Oversized list |
| tools/common/build_config.py | C5 | Oversized; absorbs LiveHTML mode resolution (W4) |
| tools/translations/prewarmed_sphinx.py | C5 | Oversized; duplicated warm start merged |
| tools/translations/environment_git.py | C4, C5 | Oversized; environment-Git upkeep and migration retirement |
| tools/translations/incremental_compiler.py | C5 (unsure) | `_recovery_enabled` switch resolution (W4) and S3 private-API surface |

Note: `CODE-CONSOLIDATION-REPORT.md` has no §7/§8 at b57f7f1ba (sections 1–4 only); the C3–C5 plan in §3 was used.
