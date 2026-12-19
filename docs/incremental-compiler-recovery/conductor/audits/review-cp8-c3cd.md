# Independent review: CP8 C3c + C3d (one MIHR lane; the single-document lane is retired)

Scope:    the uncommitted working tree compared with HEAD 64cba6342, without defaults.rst and tests/po_copies. That is 27 files, including the
          deleted tools/translations/mihr_fragment.py, tests/translations/test_mihr_fragment_native.py and
          test_mihr_grouped_native.py. The C3c-only diff is at cp8/c3/c3c.patch.
Reviewer: independent-review lane. Read-only: no repository file, index or Git state was touched.

## Method

- **Code read in the repository:**
  - the full source diff;
  - the HEAD versions of mihr_reconciliation.py (ReconciliationProof, the single `acknowledge_reconciled`, `_inputs`) and mihr_fragment.py;
  - compiler_receipt.py:400-470 and :590-605 (`track_multidoc_mo`, `pending_mo(s)`, PENDING_MO);
  - incremental_compiler.py:275-375;
  - mihr_multi_proof.py (`_snapshot`, `MultiDocumentProof`, `acknowledge_reconciled`);
  - mihr_multi_render.py `_changes`/`_declined`;
  - prewarmed_sphinx.py `_child`;
  - watcher.py `LanguageRenders.build`;
  - render_acknowledgement.py;
  - the architecture test.
- **Read for context, not taken as fact:** plan.md (with "Conductor decisions"), test-reconciliation.md and the implementer's evidence files.
- **Run in a scratch copy** (`/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c3-review/wt`, an rsync of the tree plus manual/conf.py), always with
  `PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3 -B`:
  - `pytest tests/architecture`: 24 passed.
  - `pytest -n 6` on test_mihr_reconciliation_native, test_mihr_bounds, test_mihr_paragraph_parents, test_mihr_authoritative_native,
    test_durability and test_mihr_authoritative_faults: 125 passed.
  - `pytest -n 8 tests/translations/test_mihr_one_document_native.py`: 86 passed.
  - My own walker script (`build_graph`/`strongly_connected`): 430 runtime edges; strongly connected components (SCCs) of 3, 14 and 4 modules;
    `all_violations` is empty; every CEILINGS value equals its current count.
  - Nine planted violations of my own (`cp8/c3-review/plant.py`, output in `plant-out.txt`), listed under A1 below.
  - An experiment: OD `test_direct_publication_equals_native_and_normal_incremental_reuses_state` run with `LANE_FLAGS` reduced to
    (`BF_LIVEHTML_MIHR`,), and again to (`BF_LIVEHTML_MIHR`, `BF_LIVEHTML_MIHR_MULTIDOC`). Results under S1.
- **Not run:** the full suite (as instructed), and any Reduced Manual run.

## Findings

### S1 · should-fix (blocking if C3c/C3d are published before C3e) · the implementer's deviation statement is wrong, and `BF_LIVEHTML_MIHR=1` alone loses the warm fallback on every save
- **The claim.** The implementer reports that with `BF_LIVEHTML_MIHR=1` alone a one-document durable render "can publish directly without the old
  opt-ins". With MIHR=1 alone it cannot:
  - The incremental compiler writes `ChangeKey.DOCUMENTS` into each change row only when `ENV_MIHR_MULTIDOC` is set (incremental_compiler.py:286, :308).
  - `mihr_multi_render._changes` (:131-149) returns `None` when a row has no owners. `_declined` then declines the whole generation.
  - **Verified:** with only `BF_LIVEHTML_MIHR` set, the OD worker exits **84 (DECLINED)** where 0 was expected. With MIHR+MULTIDOC the same test
    passes (4 passed).
  - So the claim holds only when `BF_LIVEHTML_MIHR_MULTIDOC=1` is also set.
- **The real change for MIHR=1 alone, with no serving socket and no authoritative Git:**

  | | Fork (prewarmed_sphinx.py `_child`) | Result |
  |---|---|---|
  | HEAD | `multi` is None. The fork ran a warm native build, then `ReconciliationProof.finish` | accepted warm |
  | Now | Every durable render has a `MultiDocumentProof`, which declines (`_changes` None, or `_TRACKED_DOCUMENTS_INSTALLED` unset), so the fork returns `_FAILED` | see below |

  - After `_FAILED` the watcher calls `discard_renderer`, adds the language to `needs_prime` and runs a cold `run_child` render (watcher.py:1243-1255).
  - This happens on **every** one-document save, not only on an occasional decline. R1 was accepted as "a decline … costs speed only"; this
    scope is wider.
  - It is temporary: C3e folds MULTIDOC into `BF_LIVEHTML_MIHR`, and the compiler then records DOCUMENTS.
- **Fix:**
  - Correct the deviation text, and the LEDGER entry if one was written.
  - Either publish C3c–C3e together, or measure the cost and record the owner's acceptance.
  - Add a test: a prewarmed durable one-document render under MIHR=1 alone declines, renders cold once and acknowledges (see N8).

### S2 · should-fix · tools/translations/mihr_parse.py:`translated_text` is now dead in production
- Its only production importer was mihr_fragment.py, now deleted.
- `tests/translations/test_mihr_paragraph_parents.py::test_translated_text_comes_from_sphinx_parse_and_smartquotes` is the only thing that still
  uses it.
- The code-retirement skill applies. Retire it, and point the test at `translated_paragraph(...).astext()`, which is the surviving behaviour.

### S3 · should-fix · tools/translations/mihr_authoritative.py:`replace_leaves`: the `str` branch is dead code (the question you asked)
- The only producer of `FragmentUpdate` is `mihr_multi_occurrences.prepare_document` (:398, :427). It always supplies
  `occurrence_copy(patch)` of a `parsed_once` patch.
- `translated_paragraph` returns only `type(patch) is nodes.paragraph` (mihr_parse.py:57).
- The moved annotation already says `tuple[tuple[nodes.paragraph, nodes.paragraph], ...]`.
- **What to remove:**
  - the `isinstance(value, nodes.paragraph) else translated_paragraph(...)` fallback;
  - the comment "a plain msgstr is parsed here";
  - the `translated_paragraph` import (mihr_authoritative.py:22).
- `translating` is still used.

### S4 · should-fix · tests/architecture/test_architecture.py: the RA→MP `CYCLE_EDGES` entry uses `Entry('C5', 'C5', …)`
- `Entry.owner` is documented as "its owner". Every other entry names a component (`_MIHR`, `_COMPILER`, `_ROOT`).
- `'C5'` passes `test_every_entry_has_an_owner…` only because the string is not empty.
- The Conductor decision R2 says "owner C5", so this follows an instruction, but it is the wrong field. Use `_MIHR` (or `_KNOT`) as the owner
  and keep retirement `'C5'`. I report this as a conflict between the instruction and the record's meaning.

### S5 · should-fix · tests/manual_warm_benchmark.py:608-609 counts log lines that C3d removed
- It counts 'MIHR fragment published ' and 'MIHR native page matches published fragment'. prewarmed_sphinx no longer prints either line, so both
  counters are now always 0, without any error.
- Plan §5 and R3 say to retarget these counters to the multi-lane lines. Do it now, or record it explicitly in the C3e scope. The C3d "search the
  whole repository, harnesses included" step missed emitted strings.

### S6 · should-fix (tooling) · the architecture walker does not detect a re-import of a retired module
- I added `def _planted(): from translations.mihr_fragment import FragmentUpdate` to mihr_multi_occurrences.py. Result: `all_violations` is
  empty, and `pytest tests/architecture` gives 24 passed.
- An unresolvable internal module is treated as external.
- The implementer's C3d-NC1/NC2 controls plant a *test file* import. That only proves the ImportError, not the "architecture check fails" that the
  plan asked for. NC4 (the whole module restored) does fail, but a lazy, dangling production import would only fail at runtime.
- Suggestion: make the walker report imports under `translations.`, `livehtml.`, `ext.` and the other internal packages that do not resolve.

### Notes
- **N1 · watcher.py:1171-1172.**
  - The routing change does not change routing. `len(pending) == 1 or (multidoc and 1 <= n <= limit)` gives the same set as before
    ({1} ∪ {2..limit if multidoc}).
  - The per-render change is in `_start_render`. The comment "One MIHR lane for any number of documents up to the bound" is true only when
    `multidoc` is set; without it, more than one document is never durable.
- **N2 · `acknowledge_reconciled` move (mihr_multi_proof.py:249).**
  - It runs the same checks in the same order: completed versus ticket, then the ticket, then the format.
  - It keeps the same lock order: `render_lock` → `acknowledge_multi_locked`, unchanged from HEAD.
  - It keeps the same messages, with one exception. A *partial* acknowledgement of a non-multi proof used to raise 'Only a multi-document
    generation can be acknowledged in part'; it now raises 'Missing or invalid durable MIHR document state proof'. In practice this cannot
    happen, because a partition only arises from a multi proof.
  - The function-level imports in `run_sphinx` (:111) and `acknowledge_partition` (:126) are both correct. They keep `launcher`'s top-level chain
    free of mihr_multi_proof. Making the import top-level fails the walker ("New import inside a cycle … ['top']"), which I verified.
- **N3 · the N2 test premise.**
  - `PROOF_FILE` is written to a per-render `TemporaryDirectory` (render_acknowledgement.py:88), so an old-format proof cannot survive an
    upgrade. N2 proves that the format is refused, not that an upgrade works.
  - The persisted upgrade artefacts are the receipt's `mihr_fragment_base` and PENDING_MO.
    - An old single-format base (no `version: 3`) is declined by `_declined` (`is_multi_base`). The native render then re-seeds or pops it
      (pending_invalidations.py:298-301). This happens once.
    - No test plants an old single-format base. `test_a_document_without_a_multi_base_renders_natively_first` deletes the base, which takes
      the same branch.
- **N4 · PENDING_MO with `ENV_MIHR_MULTIDOC` off (your question).** No permanent failure is introduced.
  - Without multidoc, `pending_mo` records `input_signature(path)` = `list(file_stamp(path.stat()))`, and only for `len(documents) == 1`.
  - `_snapshot` compares `file_version(path)` = `list(file_stamp(lstat))`.
  - Both give the same value for a regular, unlinked shard, and both refuse links (`is_symlink` before either variant).
  - A one-document ticket under MIHR=1 alone therefore matches. HEAD's `_inputs` required `PENDING_MO == {doc: file_version}`, which is the same
    condition.
  - **Pre-existing, not a regression:** a shard directory under a symlinked parent makes `file_version` raise inside the
    `MultiDocumentProof` constructor, as it did in `ReconciliationProof._inputs`. Builder-inited then fails, which is not a
    `ReconciliationError`, so every save fails.
- **N5 · retry exactly once.**
  - The watcher (:1250-1256) catches `ReconciliationError` once and retries with `MIHR_DURABLE_RENDER` still set.
  - A second refusal propagates out of `build`, and the ticket stays pending.
  - There is no loop and no lost ticket: the acknowledgement is only written by `acknowledge_multi_locked` on success. This is unchanged from HEAD.
- **N6 · `environment_authority.source_versions`.**
  - Its body is identical to HEAD's.
  - Its function-level `safe_slug` import uses the existing, recorded EA→CR function edge inside the 3-module compiler knot. All of
    EA's compiler_receipt imports are function-level. A top-level import fails the walker (planted).
  - It hides no new cycle. mihr_reconciliation now imports only common.constants, compiler_keys and mihr_keys, and it is on no cycle.
  - `safe_slug` is a generic path predicate and arguably belongs in `common` (C5).
- **N7 · docstrings (PEP 257).** The added and moved functions are documented. Minor gaps:
  - `_write_translation_first`: its parameter is still called `reconciliation`, now receives a `MultiDocumentProof`, and is not documented.
  - `multidoc_enabled`: the docstring is stale. It now governs only the watcher's routing of more than one document.
  - `_start_render` Raises: omits the `MultiDocumentProof` refusals (paths, MO shards).
  - `LanguageRenders.build` Raises: omits `ValueError('Unsafe document name')` and a second `ReconciliationError`.
  - `EnvironmentEdit.sources` Raises: omits `RuntimeError` from `source_versions`.
  - `CaptureFragmentSource` keeps "Fragment" in its name. The plan kept it, so this is acceptable.
- **N8 · coverage.**
  - Every deleted test has its named port. I diffed the test names between HEAD and the working tree, and every port in OD, test_durability,
    test_mihr_bounds and test_mihr_paragraph_parents exists and passes.
  - The OD ports all run with all five lane flags.
  - The MIHR=1-only, cold path is covered by `NativeMIHRReconciliationTests`, which has no lane switches.
  - Not covered: the MIHR=1-only, **prewarmed** path (S1), and watcher routing (a no-op, N1).
- **N9 · retired symbols.** A grep of tools, build_files, tests, docs and .github is clean in code: `FragmentRender`, `ReconciliationProof`,
  `reconcile_fragment`, `_write_owned`, `_index_data`, `_posting_holds`, `_check_*`, `paragraph_nodes`/`capture_source`/`native_paragraphs`/
  `assemble_page`, `MIHR_FRAGMENT`/`MIHR_RECONCILIATION`, the Lane-B `TimingMetric` keys and `BaseKey.IDENTITY`/`VALUE`. The remaining mentions
  are in analysis docs and test docstrings, as history. Separate issues: `translated_text` (S2) and the log strings (S5).
- **N10 · `CaptureFragmentSource` behaviour.** It now captures only through `MIHR_MULTI`. HEAD's fragment branch captured the same document set,
  limited to `doc == proof.doc`. `multi.capture` filters on `doc in self.sources` and on `native_only`. Equivalent.
- **N11 · `_start_render` page-first.** For a durable one-document ticket the call is `_write_translation_first(doc, multi)`. For a durable ticket
  of more than one document it is `(None, multi)`. For a non-durable one-document ticket with PRIORITIZE it is `(doc, None)`. Otherwise it is not
  called. This matches HEAD plus capability (c). The negative control from the evidence, re-checked by reading the code: reverting `first` breaks
  the `page_order` test on all three classes.

## Architecture-check edits (A1)
- **Removed entries.** The walker is clean, so every in-SCC edge is listed and none is stale, and the C3 feedback entries really are gone.
  `PRIVATE_BASELINE` and `RENAMES` report no stale entries. The removed entries were stale.
- **CEILINGS** equal their counts: ALLOWED_FEEDBACK 9, CYCLE_EDGES 36, PRIVATE 25, RENAMES 24.
- **RA→MP** is function-level (render_acknowledgement.py:111, :126) and points down.
  - The path MP→RA exists only through MP→mihr_authoritative→document_removals→**i18n_shards** (document_removals→i18n_shards is the allowed
    C5 feedback edge) →RA.
  - It replaces the RA→R top-level `acknowledge_reconciled` import, and CYCLE_EDGES shrank. This is justified, apart from the owner field (S4).
- **My planted violations:**

  | Plant | Result |
  |---|---|
  | R→MP, function-level | fails (also "Unlisted runtime import cycle") |
  | R→A `native_baseline` | fails |
  | RA→MP made top-level | fails |
  | new private import MR→MP `_routes` | fails |
  | EA→CR private `_UNSAFE_SLUG_SEGMENTS` | fails |
  | EA→CR `safe_slug` made top-level | fails |
  | R→EA `source_versions`, i18n_shards→R | 0 violations; correct, because neither forms a cycle any more |
  | re-import of the retired `translations.mihr_fragment` | **0 violations** (S6) |

## Earlier findings
- C3b test reconciliation: every row marked "retired in C3d" has a port present and passing (N8).

## Verdict
**Accept after fixes.** No finding blocks as long as C3c–C3e are published together. If C3c/C3d are to be published ahead of C3e, S1 becomes
blocking until the cost is recorded and the owner accepts it. S2–S5 are small. S6 is a gap in the checker.
