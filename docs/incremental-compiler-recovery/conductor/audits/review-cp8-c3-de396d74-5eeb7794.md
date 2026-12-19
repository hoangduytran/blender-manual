# Independent review: CP8 C3 (single-document MIHR lane retired)

Commits reviewed: C3c de396d74e, C3d 7e705b562 and C3e 5eeb77947, compared with 1977113de. The range also contains C3a (6b2c3add3) and C3b (52ca380f5), which ported the tests, so the test accounting covers the whole range.

Reviewer: independent thread, read-only. Date: 2026-12-19.

**Method**
- `git archive` copies of both commits, checked with system python3 using AST scripts for test inventory and the dependency graph. The copies have since been removed.
- Read the production diffs, the reconciliation table (`cp8-analysis/c3/test-reconciliation.md`), the negative-control logs and LEDGER P118.
- I could not run pytest here (the pyenv is macOS-only). Pass counts (1097 / 1090 / 1103 passed, 2 skipped) are the agent's exact-commit logs.

## Verdict

C3 is sound, and the counts are accurate.
- **Test migration:** all 31 removed test functions have a named port that still exists at 5eeb77947. No `skip` or `xfail` remains in the range.
- **Fault points:** every fault-injection point of the old lane is still exercised.
- **Negative controls:** recorded and specific.
- **Shard-folder refusal:** justified and safe.
- **Production size:** production code shrank by 568 lines.

Gaps found:
1. No test compares a one-document PO publication with authoritative Git against native Sphinx byte for byte (§2).
2. The refusal at session start covers a linked shard folder, but a linked shard file still makes every MIHR compile fail, including the native one (§5).
3. Two smaller standing-check items: log lines that the benchmark parses are duplicated as literals, and two compound conditions have no name (§7).

## 1. Every old-lane test migrated (checked against the code, not the table)

I listed every test function under `tests/` at both commits with AST: 799 before, 808 after, 31 removed and 40 added. I compared each removed function with its row in the reconciliation table and checked that the port exists at 5eeb77947:

| Removed (1977113de) | Count | Port at 5eeb77947 | Found |
|---|---|---|---|
| `test_mihr_fragment_native.py::NativeMIHRFragmentTests` (whole file) | 9 | `test_mihr_one_document_native.py` `test_fragment_*` ×7, `test_direct_publication_equals_native…`, `test_mihr_multidoc_native::test_one_document_one_message_without_git_matches_native`, and `RN::test_native_html_and_doctree_complete_current_generation` | yes |
| `test_mihr_authoritative_native.py` (11 tests ×2 for REPEAT, plus 1 REPEAT-only) | 12 functions | OD `test_direct_*`, `test_empty_fuzzy_and_structural_translations[3]`, and others, all `WITH_AND_WITHOUT_REPEAT` | yes |
| `test_mihr_grouped_native.py` (whole file) | 5 | OD `test_group_*` (same parameters: 2/5/50 messages; 5 interruption points) | yes |
| `test_durability.py` owned-output and early-fragment tests | 2 | `test_a_published_mihr_output_keeps_its_bits…`, `test_a_staged_mihr_output_is_not_published…_or_from_another_device` | yes |
| `test_mihr_bounds.py::ParagraphBoundTests` (3) | 3 | `OccurrenceBoundTests` 256 rows and 48,000 characters; `test_multi_document_occurrence_table_enforces_both_bounds` | yes |
| `test_mihr_paragraph_parents.py` | 1 | `test_multi_line_source_paragraph_proves_its_occurrences[paragraph-table, markers]` | yes |

- **Locators:** OD runs every port on both locators (`LOCATORS`: paragraph table and markers). Coverage roughly doubled.
- **Reconciliation tests:** `test_mihr_reconciliation_native.py` went from one class of 14 tests to two classes (`NativeMIHRReconciliationTests` and `MarkersReconciliationTests`). Both run the one lane, and C3c adds an N2 test to each.

**Fault injection.** The old fault points were:
- authoritative: `exit` (environment), `exit-index`, `exit-before-ack`;
- grouped: html, index, doctree, environment, before-ack;
- fragment: exit after the page.

All are ported as `exit-<file>` hooks on `os.replace` in `_WORKER`:
- OD direct: `exit-environment.pickle`, `exit-searchindex.js`, `exit-after`;
- OD group: all 5;
- OD fragment-abort: exit before the doctree rename.

`test_mihr_authoritative_faults.py` and the Git fault tests in `test_mihr_multidoc_native.py` are unchanged apart from imports.

One assertion was legitimately dropped:
- **Test:** the `exit-searchindex.js` port.
- **What changed:** it no longer asserts that the doctree is unchanged, because the multi lane renames the doctree before the index.
- **Why that is acceptable:** the ticket stays pending, and the test proves that native repairs it.
- **Record:** documented in the table.

**Negative controls.** All are committed in `cp8-analysis/c3/`, with their output.
- **C3b NC1:** removing the `_publish` version check fails both durability ports.
- **C3b NC2:**
  - making the proof-current check a no-op fails 12 multi-lane ports;
  - the same mutation leaves the 14 single-lane originals passing, which proves the ports test the new code.
- **C3b NC3:** skipping `acknowledge_multi_locked` fails all 24 interruption ports.
- **C3c:** reverting page-first, and restoring the old single acknowledgement, each fail their tests.
- **C3d/C3e:**
  - planted re-imports of retired modules fail the architecture check;
  - so do planted retired switch reads and a reciprocal MIHR edge.

The NC2 control (single-lane originals passing while the ports fail) is the right design.

**Behaviour changes, all named in the table and each compared with native:**
- `markup`, `structural` and `title+paragraph` with markers: these now publish directly, or bind on demand and refuse, where the old lane fell back to native. Each port asserts the published result equals native.
- `independent_paragraph_requires_its_own_native_baseline`: adapted. The multi base covers the whole page, so the "no baseline" case is now a page with no MULTI base. Safety is unchanged: an unproven page still renders natively first.

## 2. One-document renders against native Sphinx, Git on and off

**Git off: covered.**
- `OD::test_direct_publication_equals_native_and_normal_incremental_reuses_state` (plain and REPEAT, both locators) compares page, index, doctree, environment fields and unchanged sources through `assert_native_equal`. Then a normal incremental build reuses the state.
- `MD::test_one_document_one_message_without_git_matches_native` compares every artifact through `assert_native_render_matches`.
- `test_mihr_switch_alone_publishes_one_document_directly` proves the C3e S1 fix: MIHR alone, with no other switch, now publishes directly.

**Git on: partly covered (gap).** One-document PO saves with authoritative Git go through the one lane in:
- `test_git_commit_interruptions_keep_the_receipt_pin` (×3);
- `test_missing_git_ref_forces_a_fresh_native_build`;
- `test_interrupted_materialization…` (×3);
- `test_damaged_history…`;
- `test_git_ack_rejects_artifact_replaced_after_proof` (×4);
- `test_interruption_after_receipt_commit…`.

These tests check pins, receipts, recovery and `all_docs`. None compares the published one-document result with a clean native build. The `clean_native` oracle comparisons with Git on are in `test_mihr_partial_pins` (multi-document, partial) and `test_mihr_edit_pins` (English edits).

This is not a regression: before C3, authoritative Git already required the multi lane, and the retired single lane never ran with Git. But the claim "one-document renders match native with Git on" is not proven by a test.

**Fix:** parametrize `OD::test_direct_publication_equals_native…`, or the N1 test, with `git_workspace`. Then compare `published()` with `clean_native()` from `test_mihr_partial_pins`.

## 3. English RST, PO, mixed and per-document native fallback

- **English RST:** `test_mihr_english.py` and `test_mihr_edit_pins.py` change only the switch dictionary, and both pass in the C3e exact log. `english_edits.start` no longer passes on the retired FRAGMENT switch, which is correct.
- **PO:** the OD and MD suites above.
- **Mixed:** `MD::test_mixed_generation_stages_without_publishing_before_native_fallback` and `test_shared_repeated_included_and_distinct_edits_match_native` are unchanged.
- **Per-document native fallback:**
  - `test_mihr_partial_pins` (oracle comparison) and `test_mihr_partition` are unchanged apart from imports;
  - C3e adds `test_linked_shard_directory_still_compiles_natively_under_mihr`, `test_documents_and_pending_shards_are_tracked_only_under_mihr` and `test_old_pending_mo_signatures_lead_to_recovery_not_failure` (N4: old 4-field `input_signature` stamps lead to recovery, never a refusal).

## 4. Atomic publication, interruption, restart, rollback

- **Atomic publication:** unchanged code path (`mihr_multi_render._publish` and its version and device check). The two durability ports cover it, and NC1 proves that.
- **Interruption and restart:** covered as listed in §1. Each test ends with a native render that clears the ticket.
- **Rollback:** the Git and pin rollback tests are unchanged (`test_mihr_authoritative_faults`, `test_damaged_history…`, `test_interrupted_materialization…`).
- **Old-format proof:** C3c's N2 test proves that a single-format proof from an earlier release is refused (`Missing or invalid durable MIHR document state proof`) and repaired natively.
- **Bisect caveat:** C3c and C3d on their own decline one-document saves under MIHR alone. LEDGER P118 records this ("published together").

## 5. The linked-shard-folder refusal at session start

**Code:** `watcher.run_live` (`:1387-1394`), under MIHR, raises `ValueError` when `record.shard_lc_dir.resolve() != record.shard_lc_dir` for any translated language.

**Justified.**
- `Receipt.pending_mo` stamps each pending shard by its unlinked path with `lstat`, and `MultiDocumentProof` proves those stamps.
- Review C3e SF1 showed that, before the fix, a linked shard folder under MIHR alone made even the native compile raise on every save.
- C3e fixed both halves:
  - `pending_mo` now returns `None` for a shard under a linked folder, so the native compile completes (test above);
  - the session refuses the layout once, with the folder named.

**Safe against false refusals.**
- `MultiLanguageBuildConfig.from_inputs` resolves the project root and `build_dir` (`build_config.py:844, 850`), and `shard_lc_dir` is `<resolved build_dir>/.i18n_shards/locale/<lang>/LC_MESSAGES`. So a repository or build root reached through a symlink, such as `/tmp` or `/var` on macOS, does not trigger the refusal. Only a link inside the build tree does.
- A shard folder that does not exist yet is accepted (test).
- Without MIHR nothing changes (test).
- It uses the same rule as `incremental_compiler._owned_path`.

**Behaviour change.** A session with MIHR and a linked shard folder used to run with every save falling back to native. Now it refuses to start. The layout is generated by the build, so a link there is unusual, and the error names the folder. I accept the change. The `run_live` docstring documents it.

**Gap: a linked shard file is handled inconsistently.**
- `pending_mo` still raises `RuntimeError('Linked compiler shard refused')` when the `.mo` file itself is a link (`compiler_receipt.py:455-456`).
- `Receipt.__init__` calls it under MIHR, and the native compiler opens the same receipt. So a hand-made link to one shard makes every compile fail, native included: the SF1 symptom, for a file instead of a folder.
- The compiler's own `replace_file` replaces a link with a regular file, so this happens only if someone plants a link that is never rewritten.
- **Fix:** either return `None` there too, like the folder case, or include shard files in the session-start check.
- A link created after session start is handled safely: the stamp is `None`, the proof refuses, and the render goes native.

## 6. Cycle and private-name counts

I counted independently, with my own AST resolver over `tools/` and `build_files/extensions/`, imports at any depth:

| | 1977113de | 5eeb77947 | Agent's claim |
|---|---|---|---|
| Modules | 126 | 125 | 129 → 128 files |
| Import edges | 432 | 414 | 415 → 398 internal imports |
| Top-level import cycles | none | none | none |
| Cycle groups | 21 + 4 | 14 + 4 + 3 | 21 + 4 → 3 + 14 + 4 |
| Two-module cycles | 6 | 4 | |
| Private cross-module names (distinct) | 37 | 25 | 37 → 25 |

**The cycle and private-name counts match exactly.**
- The 21-module group lost `mihr_fragment`, `mihr_reconciliation`, `mihr_multi_occurrences` and `compiler_recovery`, and split in two:
  - a 14-module group, from `i18n_shards` through `smart_mo_compile`;
  - a 3-module group: `compiler_receipt`, `environment_authority`, `pending_invalidations`, all function-level imports.
- The edge totals differ from the agent's by about 17. That fits a different resolver scope, and the change (−17 to −18) agrees.
- The 25 remaining private names include:
  - 14 for `incremental_compiler` → `smart_mo_compile`;
  - `_record_page_writes`, used from `document_removals`;
  - `_build_context` and `_has_marker`, used from `mihr_authoritative`.

  These are the C5 targets.

## 7. Standing checks on the C3 production diff

**Literals and enums**
- **Log lines used as a contract.** `prewarmed_sphinx.py:492-504` prints four outcome lines ("MIHR multi-document state published", "eligible pages published", "generation declined", "reconciliation requires native recovery"). `tests/manual_warm_benchmark.py:609-613` counts them by repeating the same literals. A one-word change in either place silently makes the benchmark count zero. **Fix:** a `MihrOutcome(StrEnum)` of prefixes, imported by both.
- **Refusal text.** `'Managed MIHR refuses a linked compiler shard directory'` is written in `watcher.py:1394` and again in `test_live_validation.py:34`. Use a module constant, as other refusals in the module do.
- **`acknowledge_reconciled` (`mihr_multi_proof.py`, moved code):**
  - `encoding='utf-8'`, where `FILE_ENCODING` already exists;
  - `'documents'`, where `TicketKey` or `ProofKey` should be used.
- **`prewarmed_sphinx.py:434`** uses `proof/'0'`, the "file named by its position" convention of `_record_page_writes`, as a bare literal. Name it once, for example `FIRST_PAGE_PROOF = '0'`, or as a helper `page_proof(directory, index)`.
- **Done well:** `_CAPTURE_PRIORITY = 19` (`i18n_shards`) is named, with its why-comment.

**Named booleans**
- `watcher.py:1393`: `if record.is_translated and record.shard_lc_dir.resolve() != record.shard_lc_dir:`. **Fix:** `has_linked_shards = …`.
- `compiler_receipt.pending_mo`: `path.is_symlink()` raises, then `is_unlinked_regular_file` returns `None`. The two outcomes for links are not named as a decision (§5).
- **Done well:**
  - `_start_render`'s `is_single_document` / `puts_page_first`;
  - `source_versions`'s `has_only_owned_names`;
  - `Receipt`'s `checks_pending_mo` / `is_tracked`.

**Docstrings**

C3 is much better documented than earlier steps. These have Sphinx-style sections (Parameters, Returns, Raises, Side effects):
- `_record_page_writes`, `_write_translation_first` and `CaptureFragmentSource` in `i18n_shards`;
- `_start_render` and `_finish_render`, which also note their lock side effects;
- `acknowledge_reconciled`, `source_versions` and `FragmentUpdate`;
- `pending_mo` and `pending_mos`;
- `_atomic_target_page`;
- the new module docstrings for `mihr_authoritative` and `mihr_reconciliation`.

Gaps:
- `mihr_authoritative.replace_leaves` has no Raises section.
- The patch helper after it has a one-line docstring only.
- `IncrementalCompiler._compile_locked` gained a summary but has no Returns or Raises sections.
- The `run_live` docstring mixes `:raises ValueError:` field-list style with the `Raises:` sections used in the same file (`LanguageRenders.build`). Choose one style per module.

**Abstraction for its own sake: none added; overhead removed.**
- Production −568 lines, 36 fewer functions, 4 fewer environment switches.
- `RenderAppAttr.MIHR_RECONCILIATION`, an alias of `MIHR_MULTI`, was removed.
- `multi = reconciliation = …` double naming was removed.
- `track_multidoc_mo` was removed (it was equal to `track_pending_mo`).

Remaining items:
- **Function-level import:** `render_acknowledgement` imports `acknowledge_reconciled` from `mihr_multi_proof` at function level, to keep it off a top-level cycle. It is recorded in the architecture baseline with C5 retirement, which is acceptable as a temporary step.
- **Inline publish:** `prewarmed_sphinx._atomic_target_page` writes its own sync-then-rename (staged page, `sync_fd`, `os.replace`) outside `common.durability`. It is one more of the sites listed in my C2 review §1.2. It is stage-then-verify, so `replace_file` doesn't fit directly. It should be named in the durability catalogue as a deliberate exception.

## 8. Actions

1. Add a one-document, Git-on comparison with the native oracle (§2).
2. Make a linked shard file consistent with a linked folder: return `None` or refuse at start (§5).
3. Put the four MIHR outcome log prefixes and the linked-shard refusal text in shared constants (§7).
4. Small items:
   - name `has_linked_shards`;
   - use `FILE_ENCODING` and key enums in `acknowledge_reconciled`;
   - name the `'0'` page proof;
   - fill the remaining Raises/Returns gaps;
   - use one docstring style per module.
