# CP8 C3b–C3d — test reconciliation (code-retirement §4)

C3d update: every single-lane original marked **retired in C3d** was deleted with its code in C3d (`tests/translations/test_mihr_fragment_native.py` and `test_mihr_grouped_native.py` as whole files; `test_mihr_authoritative_native.py` keeps only `test_additions_journal_must_be_a_valid_empty_list`). Its port, named in the same row, is the surviving coverage. In C3c the originals that could no longer reach the single lane were skipped (reason "C3d: single lane unreachable since C3c; ported in C3b"): the 8 fragment tests, the 11 authoritative class tests ×2 + 1 REPEAT-only, and the 11 grouped items.

Base: HEAD c6ce4658f + C3a working tree. "Port" = the behaviour re-expressed on the multi lane
(`MultiDocumentProof` / `reconcile_generation`) for a one-document ticket, run with
`BF_LIVEHTML_MIHR_MARKERS` 0 (paragraph table) and 1 (markers). The single-lane originals stay in C3b;
C3d deletes them (and their code). Abbreviations: `OD` = `tests/translations/test_mihr_one_document_native.py`
(new), `RN` = `tests/translations/test_mihr_reconciliation_native.py`, `MD` = `test_mihr_multidoc_native.py`.

Status values: **ported** (passes on both locators); **ported, path differs** (same published result, the
multi lane takes another path for one locator: named in the test); **replaced** (the behaviour retires with
the single lane; the surviving behaviour is covered by the named test); **xfail C3c** (written, strict xfail
until C3c); **C3c/C3e** (not a C3b port: a later sub-increment changes it); **kept** (the code under test
survives; the test stays as is).

## test_mihr_fragment_native.py (9 tests)

| Original test | Behaviour | Port target | Status |
|---|---|---|---|
| `test_early_html_matches_native_output_before_doctree_acknowledgement` | early fragment page (capability b), equal to native | `MD::test_one_document_one_message_without_git_matches_native` (N1, C3a) and `OD::test_direct_publication_equals_native_and_normal_incremental_reuses_state` | replaced (capability b retires) — **retired in C3d** |
| `test_durable_render_without_fragment_opt_in` | durable native render without the fragment switch acknowledges | `RN::MultiLane*::test_native_html_and_doctree_complete_current_generation` | replaced (the FRAGMENT switch goes in C3e) — **retired in C3d** |
| `test_process_exit_after_publication_keeps_native_reconciliation_pending` | exit after the page is published: new page, old doctree/env, ticket pending; native gives the same page | `OD::test_fragment_abort_after_page_publication_keeps_native_reconciliation_pending` (exit before the doctree rename) | ported — **retired in C3d** |
| `test_markup_uses_native_rendering` | inline markup | `OD::test_fragment_inline_markup` | ported, path differs: table refuses (exception → native), markers publish directly = native — **retired in C3d** |
| `test_duplicate_paragraphs_use_native_rendering` | message twice in one page | `OD::test_fragment_duplicate_paragraphs_publish_every_occurrence` | ported, path differs: the multi lane binds both occurrences and publishes directly (= native); the single lane fell back — **retired in C3d** |
| `test_resolved_class_and_matching_raw_html_cannot_seed_a_fragment` | resolved class + raw HTML holding the old text are not patched | `OD::test_fragment_resolved_class_and_matching_raw_html_render_natively` | ported (declines: the unknown listener makes MIHR unsupported) — **retired in C3d** |
| `test_same_msgid_in_title_and_paragraph_uses_native_rendering` | shared message: title and paragraph | `OD::test_fragment_same_msgid_in_title_and_paragraph_renders_natively` | ported, path differs: table declines, markers bind on demand then refuse (both native) — **retired in C3d** |
| `test_changed_rst_uses_native_rendering` | RST changed with the PO | `OD::test_fragment_changed_rst_renders_natively` | ported — **retired in C3d** |
| `test_unverified_html_uses_native_rendering` | page edited outside the build | `OD::test_fragment_unverified_html_renders_natively` | ported — **retired in C3d** |

## test_mihr_authoritative_native.py (1 module test, 11 class tests × {plain, REPEAT}, 1 REPEAT-only)

All class-test ports run on `OneDocument` and `RepeatDocument` (`WITH_AND_WITHOUT_REPEAT`), as
`AuthoritativeMIHRRepeatTests` ran them. The `_DIRECT` subprocess (`reconcile_fragment`) is replaced by
`MD._WORKER` (`apply`, `exit-<file>`, `exit-after`, `repeat-changed`).

| Original test | Behaviour | Port target | Status |
|---|---|---|---|
| `test_additions_journal_must_be_a_valid_empty_list` | `_supported` and the additions journal | (unchanged) | kept (`_supported` survives; now calls `document_removals.pending_changes`) — kept in C3d (the module keeps only this test) |
| `test_direct_and_native_outputs_match_and_normal_incremental_reuses_state` | direct = native (page, index, doctree, env fields, sources untouched) | `OD::test_direct_publication_equals_native_and_normal_incremental_reuses_state` | ported — **retired in C3d** |
| `test_interrupted_direct_publication_stays_pending_and_native_repairs_it` | exit at the environment rename | `OD::test_direct_interruption_stays_pending_and_native_repairs_it[exit-environment.pickle]` | ported — **retired in C3d** |
| `test_exit_after_html_before_native_index_preserves_pending_ticket` | exit at the index rename | `…[exit-searchindex.js]` | ported; the multi lane renames the doctree before the index, so only index and environment are asserted unchanged (the original also asserted the doctree) — **retired in C3d** |
| `test_subsequent_edit_and_restore_matches_native_term_postings` | term postings after edit + restore | `OD::test_direct_edit_and_restore_matches_native_term_postings` | ported — **retired in C3d** |
| `test_independent_paragraph_requires_its_own_native_baseline` | a paragraph without a baseline goes native first | `OD::test_a_document_without_a_multi_base_renders_natively_first` | ported, behaviour adapted: the multi base covers the whole page, so a second paragraph publishes directly; a page without a MULTI base (`_declined`) declines, renders natively, then publishes directly — **retired in C3d** |
| `test_empty_fuzzy_and_structural_translations_use_native_rendering` | empty / fuzzy / structural msgstr | `OD::test_empty_fuzzy_and_structural_translations[empty,fuzzy,structural]` | ported, path differs for structural: table refuses (native), markers publish directly = native — **retired in C3d** |
| `test_rst_edit_after_direct_publication_reuses_current_translation` | | `OD::` same name | ported — **retired in C3d** |
| `test_newer_compilation_between_direct_publication_and_ack_stays_pending` | | `OD::` same name | ported — **retired in C3d** |
| `test_process_exit_after_all_direct_writes_does_not_acknowledge` | exit after every write, before the acknowledgement | `OD::test_direct_interruption_stays_pending_and_native_repairs_it[exit-after]` | ported — **retired in C3d** |
| `test_modified_native_index_requires_fallback_before_html` | | `OD::test_modified_native_index_declines_before_any_page_is_published` | ported — **retired in C3d** |
| REPEAT: the 11 above | with `repeatable_builder` | `OD::…[repeat-…]` | ported — **retired in C3d** |
| `test_a_publication_that_would_change_repeat_records_renders_natively` | | `OD::` same name | ported (the refusal is an exception, status 1, then native) — **retired in C3d** |

## test_mihr_grouped_native.py (5 tests)

| Original test | Behaviour | Port target | Status |
|---|---|---|---|
| `test_grouped_edits_match_independent_native_state[2,5,50]` | one save, N messages, one page; bytes outside the changed rows unchanged; timings; = native; restore | `OD::test_group_edits_match_independent_native_state[2,5,50]` | ported (50 messages pass on both locators; the 12-page limit does not apply to one page) — **retired in C3d** |
| `test_duplicate_new_text_and_shifted_untouched_span_survive` | | `OD::test_group_duplicate_new_text_and_shifted_untouched_span_survive` | ported — **retired in C3d** |
| `test_one_structural_member_requires_native_for_whole_group` | | `OD::test_group_with_one_structural_member` | ported, path differs: table refuses the whole group (nothing published), markers publish both directly = native — **retired in C3d** |
| `test_grouped_interruption_keeps_whole_generation_pending[5 points]` | | `OD::test_group_interruption_keeps_whole_generation_pending[exit-y.html, exit-searchindex.js, exit-y.doctree, exit-environment.pickle, exit-after]` | ported — **retired in C3d** |
| `test_newer_group_supersedes_published_group_before_acknowledgement` | | `OD::` same name | ported — **retired in C3d** |

## test_mihr_reconciliation_native.py (14 tests)

Ported by subclassing in the same module: `MultiLaneParagraphTableReconciliationTests` and
`MultiLaneMarkersReconciliationTests` set the lane's switches (`lane`) for the whole test, every assertion
unchanged. In C3d the base class takes the multi lane and the subclasses collapse.

| Original test | Status |
|---|---|
| `test_native_html_and_doctree_complete_current_generation` | ported; the original class runs the one lane since C3c (kept) |
| `test_html_only_child_success_cannot_acknowledge` | ported; the original class runs the one lane since C3c (kept) |
| `test_environment_lost_after_native_html_cannot_acknowledge` | ported; the original class runs the one lane since C3c (kept) |
| `test_native_process_interrupt_after_html_cannot_acknowledge` | ported; the original class runs the one lane since C3c (kept) |
| `test_native_sync_failure_after_html_cannot_acknowledge` | ported (message `Missing or invalid durable MIHR document state proof` kept); the original class runs the one lane since C3c (kept) |
| `test_corrupt_managed_mo_cannot_acknowledge` | ported; the original class runs the one lane since C3c (kept) |
| `test_valid_mo_from_previous_generation_requires_compiler_recovery` | ported; the original class runs the one lane since C3c (kept) |
| `test_missing_environment_with_include_has_safe_native_retry` | ported; the original class runs the one lane since C3c (kept) |
| `test_dependent_html_write_failure_preserves_pending_ticket` | **passes since C3c** (xfail marks removed; was strict xfail): `page_order` is `['x','y']`, expected `['y','x']` — capability (c), page first for one document |
| `test_doctree_disappears_after_child_returns` | ported; the original class runs the one lane since C3c (kept) |
| `test_stale_doctree_replaced_after_child_returns` | ported; the original class runs the one lane since C3c (kept) |
| `test_po_changes_between_child_and_acknowledgement` | ported; the original class runs the one lane since C3c (kept) |
| `test_included_source_changes_between_child_and_acknowledgement` | ported; the original class runs the one lane since C3c (kept) |
| `test_newer_compilation_between_child_and_acknowledgement` | ported; the original class runs the one lane since C3c (kept) |
| (new) N2: an old single-format `document-state.json` is refused and renders natively | **added in C3c**: `RN::*::test_old_single_document_proof_is_refused_and_the_page_renders_natively` (all three classes) |

## Other files

| Original test | Behaviour | Port target | Status |
|---|---|---|---|
| `test_durability.py::test_an_owned_mihr_output_keeps_its_bits_and_a_concurrent_change_is_refused` (`_write_owned`) | exact bits and mode; no rename over a concurrently replaced file | `test_durability.py::test_a_published_mihr_output_keeps_its_bits_and_a_concurrent_change_is_refused` (`_write_stage` + `_publish`) | ported — **retired in C3d** |
| `test_durability.py::test_an_early_fragment_page_is_not_published_over_a_changed_proof` (`publish_page`) | no rename over a target the proof no longer describes | `test_durability.py::test_a_staged_mihr_output_is_not_published_over_a_changed_proof_or_from_another_device` | ported (capability b retires; the protection is `_publish`'s version and device check) — **retired in C3d** |
| `test_mihr_bounds.py::ParagraphBoundTests::test_paragraph_table_is_capped_at_256_rows` | | `OccurrenceBoundTests::test_occurrence_table_is_capped_at_256_rows` (`native_occurrences`, `_splice`) | ported (paragraph-table locator; the markers have their own bound, `test_multi_document_occurrence_table_enforces_both_bounds`) — **retired in C3d** |
| `…::test_paragraph_table_is_capped_at_48000_characters` | | `OccurrenceBoundTests::test_occurrence_table_is_capped_at_48000_characters` | ported — **retired in C3d** |
| `…::test_assemble_page_refuses_tables_beyond_either_bound` | | `test_multi_document_occurrence_table_enforces_both_bounds` (exists) | replaced (already covered) — **retired in C3d** |
| `test_mihr_bounds.py::DocumentBoundTests` (2) | 12 documents, `MULTIDOC` scope | (unchanged) | C3e (drops `MULTIDOC` with the switch fold) |
| `test_mihr_paragraph_parents.py::test_multi_line_source_paragraph_proves_its_gettext_message` (`capture_source`) | | `test_multi_line_source_paragraph_proves_its_occurrences[paragraph-table, markers]` (`capture_occurrences`) | ported (markers also capture the definition term) — **retired in C3d** |
| `test_incremental_compiler_native.py` :244, :432 `{ENV_MIHR_MULTIDOC: '0'}` scopes | | | C3e |
| `tests/livehtml/test_language_renders.py:90` `multidoc=True` | | | C3e |
| `test_mihr_authoritative_faults.py` `_RECEIPT_FAULT` import of `acknowledge_reconciled` | already multi-lane | | done in C3c (imports `mihr_multi_proof.acknowledge_reconciled`) |

## Gaps flagged for C3c

1. Capability (c), page first for a one-document ticket: `RN::MultiLane*::test_dependent_html_write_failure_preserves_pending_ticket` (strict xfail).
2. N2 (old single-format proof refused → native) and N4 (old `PENDING_MO` `input_signature` → recovery, C3e).
3. One-document routing in the watcher (`1 <= len(pending)`): the ports call the multi lane directly (worker/durable render); the watcher route itself changes in C3c.

## Negative controls (C3b)

`/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c3/c3b-negative-controls.txt`:
`_publish` version check removed → both durability ports fail; proof-current check a no-op → the six
after-child gate ports fail on both locators while the single-lane originals pass; `acknowledge_multi_locked`
skipped → all 24 interruption/abort ports fail.


## C3c/C3d additions

| Test | Sub-increment | Covers |
|---|---|---|
| `RN::*::test_old_single_document_proof_is_refused_and_the_page_renders_natively` (×3 classes) | C3c (N2) | an old single-format proof is refused (`Missing or invalid durable MIHR document state proof`), the ticket stays pending, the native retry renders and acknowledges; negative control: with the single acknowledgement of 64cba6342 restored the proof is accepted and the test fails |
| `RN::*::test_dependent_html_write_failure_preserves_pending_ticket` (×3) | C3c (capability c) | page first for a one-document durable ticket; negative control: page-first reverted → fails |
| `tests/architecture` `test_a_planted_cycles_fail_on_the_real_tree` | C3d | the planted import inside a cycle moved from `mihr_reconciliation` (no longer on a cycle) to `mihr_multi_proof`; new plant: the retired reciprocal edge `mihr_reconciliation → mihr_multi_proof` → "Unlisted runtime import cycle" |
| `ParagraphBoundTests` | C3d | keeps `test_multi_document_occurrence_table_enforces_both_bounds` only (its three paragraph-table tests retired; ports in `OccurrenceBoundTests`) |
