# Independent review: CP8 C3e (the four MIHR lane switches folded into BF_LIVEHTML_MIHR)

Scope:    the uncommitted working tree compared with HEAD 7e705b562 (28 files; the owner's defaults.rst and
          tests/po_copies are excluded). Local, unpushed commits under it: de396d74e (C3c) and 7e705b562 (C3d).
Reviewer: independent-review lane. Read-only: no repository file, index or Git state was touched.
Verdict:  **accept after fixes.** Nothing is blocking. Four should-fix items follow, and C3c, C3d and C3e must be published together.

## Method

- **Read in the repository:**
  - the full diff of tools/, build_files/, tests/ and docs/;
  - compiler_receipt.py `Receipt.__init__`, `pending_mo(s)` and `finish` (:400-470, :600-612), and `input_signature` (:112);
  - durability.py `file_stamp` and `file_version`;
  - mihr_multi_proof.py `_snapshot`;
  - incremental_compiler.py `_compile_locked`;
  - watcher.py `LanguageRenders.build` (:1160-1200) and `run_live` (:1350-1390);
  - prewarmed_sphinx.py :475-505 (the outcome log lines) and mihr_multi_render.py `reconcile_generation` and `_decline_refused`;
  - mihr_multi_occurrences.py `prepare_document` (:375-427) and mihr_parse.py `translated_paragraph`;
  - build_config.py (how the shard root is built);
  - test_architecture.py `switch_violations`, `missing_module_violations` and `documented_switches`.
- **Scratch copies.** Everything ran in /private/tmp/claude-501/s/796286061145/scratchpad/cp8/c3e-review/, always with
  `PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3 -B`:
  - `wt/` is an rsync of the working tree.
  - `wt-head/` is the same copy with every changed tools/ and build_files/ file restored from HEAD (`git show HEAD:<f>`).
- **Focused tests (wt):**
  - tests/architecture, test_incremental_compiler_native, test_mihr_reconciliation_native and test_language_renders: 92 passed.
  - test_mihr_one_document_native, _bounds, _multidoc_native, _markers_native, _edit_pins, _paragraph_parents, _authoritative_native and
    tests/livehtml/test_watcher: 228 passed.
- **Negative controls (wt-head, which has the new tests on the HEAD code):**
  - `test_mihr_switch_alone_publishes_one_document_directly` fails, with KeyError DOCUMENTS (both locators).
  - The MIHR subtest of `test_documents_and_pending_shards_are_tracked_only_under_mihr` fails, with `[None] != [['x']]`.
  - `test_old_pending_mo_signatures_lead_to_recovery_not_failure` passes at HEAD too. It is a compatibility test, which is
    expected, not a regression detector.
- **My own probes:**
  - `wt/tests/translations/test_zz_probe_symlink.py`: the shard language directory is replaced by a link, with a pending document. I ran it in
    wt and in wt-head. (This file and `wt/tests/architecture/test_zz_nc_arch.py` remain in the scratch copy: `rm` was denied by permissions.)
  - `chain.py` runs `run_live` for all 64 combinations of the switches, with and without authoritative Git. Output: chain-wt.txt and
    chain-wt-head.txt.
  - `plant.py` runs 17 planted imports of my own against `missing_module_violations` and `all_violations`. Output: plant-out.txt.
  - The architecture negative control: `missing_module_violations` forced to return `[]`. Both new NegativeControls tests then fail.
- **Not run:** the full suite (as instructed), and any Reduced or Full Manual run.

## Findings

### SF1 · should-fix · compiler_receipt.py `Receipt.pending_mo`: under `BF_LIVEHTML_MIHR=1` alone, a linked shard directory now stops every compile while documents are pending (the earlier N4 item is now a real behaviour change)
- **The cause.** `pending_mo` now always uses `lstat` and requires `path.resolve() == path`. HEAD's MIHR-only branch used `input_signature` (`stat`).
  - `Receipt.__init__` calls it through `pending_mos` whenever MIHR is on, there is a previous compilation and 1..limit documents are pending.
  - `finish` (:608) calls it too.
  - The native compiler (`smart_mo_compile.py:2025`) opens the same receipt transaction.
- **Probe.** `.i18n_shards/locale/vi` is replaced by a link to a real directory, with `x` pending:

  | Build | MIHR | Receipt() | incremental compile | native compile |
  |---|---|---|---|---|
  | C3e | 0 | ok | None (falls back) | ok |
  | C3e | 1 | RuntimeError 'Invalid compiler shard refused …/x.mo' | None | **RuntimeError** |
  | HEAD | 1 | ok | None | ok |

- **Assessment.**
  - This is exactly what the qualified MULTIDOC lane did at HEAD: the multidoc branch had the same check.
  - Under HEAD MIHR-only, the durable render already failed in `MultiDocumentProof` (`file_version`, earlier N4). So the user-visible session was
    already broken there. Now it fails earlier, with a clear message, and the native compile fails too.
  - It is not reachable from layouts the project creates:
    - `build_config` resolves `build_dir`, and the shard root is `build_dir/.i18n_shards/locale`.
    - No code creates links there.
    - The owner's build/ and build-managed/ have real `.i18n_shards` directories.
  - It is reachable only if a user links `.i18n_shards` (or a language directory below it) by hand. The language then stays unable to compile
    until the link is removed. The receipt stays PREPARED, and the next `__init__` raises again.
- **Fix (either):**
  - pin the stricter rule with a test under MIHR=1 alone (a linked shard parent refuses with this message), and record it in the LEDGER/README
    as an accepted consequence of the fold; or
  - refuse a linked shard root once at session start (prepared-tree checks), so the failure is not per compile.
- I do not recommend relaxing `pending_mo`: `_snapshot`'s `file_version` would refuse the render anyway.

### SF2 · should-fix · watcher.py `run_live`: the reworded validation chain has no test
- **The order is preserved**, as my probe of all 64 combinations shows:
  1. authoritative Git without MIHR, then
  2. DOM without SYNC_FIND, then
  3. SYNC_FIND without MIHR, then
  4. INCREMENTAL_RECOVERY without SYNC_FIND.
- **What changed.**
  - The only differences from HEAD are the intended ones: "multi-document MIHR" becomes `BF_LIVEHTML_MIHR`, and the messages are reworded:
    - 'Authoritative environment Git requires managed MIHR';
    - 'Synchronized Find requires managed MIHR'.
  - At HEAD, MIHR together with all four lane switches gives the same accept/refuse pattern as C3e with MIHR alone. This follows by construction
    (`multidoc` = `mihr and multidoc_enabled()`).
- **The gap.** No test anywhere asserts these messages or the order (`grep` of tests/ for each message and for `run_live(`: no hits). C3e changed
  the conditions of two of them. A parametrised test of the four refusals and the accepted combinations would pin this cheaply. My chain.py shows
  that `run_live` can be driven to its validation with a SimpleNamespace config and a stubbed `marked_root`.

### SF3 · should-fix · tests/manual_warm_benchmark.py:608-612 and tests/README-warm-benchmark.md:185-190: a "decline" is not always logged
- **Resolved:** S5. The three matched strings exist exactly as prefixes in prewarmed_sphinx.py:
  - :496 'MIHR multi-document state published ';
  - :492 'MIHR multi-document eligible pages published ';
  - :500 'MIHR multi-document reconciliation requires native recovery'.
- **The gap.** The line at :500 is printed only when an *exception* escapes `reconcile_generation`. Silent declines print nothing and still return
  `_FAILED`. These are:
  - `Reconciliation.DECLINED` from `_declined`, from `_plan` returning None, and from `_decline_refused` for unbound or stale pages;
  - `_TRACKED_DOCUMENTS_INSTALLED` unset.
- **Consequences:**
  - `mihr_native_recoveries` undercounts declines. The README's "… requires native recovery for a decline" is wrong for the common case: the first
    save after a seed, with an unbound or stale base.
  - The retired `fragment_matches` counter has no successor. That is acceptable, because the lane is gone.
- **Fix (either):** reword the README and rename the counter (for example `mihr_reconciliation_errors`), or log one line for every DECLINED
  outcome. The second is a small production change; C5 could take it.

### SF4 · should-fix (tooling) · test_architecture.py `switch_violations`: a retired switch can come back unnoticed
- `documented_switches` still returns `BF_LIVEHTML_MIHR_FRAGMENT`, `_AUTHORITATIVE`, `_GROUPED` and `_MULTIDOC`. I checked this. report-switches.md
  keeps them as history, marked "(removed C3e)".
- Check g is one-directional (production name ⊆ documented). So `os.environ.get('BF_LIVEHTML_MIHR_FRAGMENT')` added back to production passes the
  check.
- **Fix:** treat rows marked removed or folded as retired, and fail when production reads them. This is the switch analogue of S6.

### Notes
- **N1 · persistence, older receipts (question 1).** Removing `track_multidoc_mo` and the `input_signature` branch is safe. Every older receipt is
  *read* and never refused; a mismatch only marks it interrupted and recovers it once.
  - Old MULTIDOC receipts: the format is identical (lstat `file_stamp` list per document), so they are current.
  - Old MIHR-only, one-document receipts: `input_signature` = `stat` stamp, which equals the `lstat` stamp for a regular unlinked file. Links were
    refused before either. So they are current.
  - Old MIHR-only receipts with 2..limit documents: no PENDING_MO was written (`pending_mos` returned `{}`). Each present shard now mismatches, so
    the receipt is interrupted and recovered once. Recovery also drops `fragment_base`, so the next save renders natively once.
  - Old MIHR-off receipts read with MIHR on: as before C3e (HEAD also mismatched `None != signatures`), recovered once.
  - MIHR=0: `checks_pending_mo` is False, `pending_mos` returns `{}`, no DOCUMENTS are recorded, and the scope is one message or one document.
    This is the same as HEAD without MULTIDOC. The only difference is the incoherent HEAD combination MIHR=0 with MULTIDOC=1, which used to
    record documents and no longer can.
  - Generation identity, acknowledgement (`pending_invalidations`) and the retry-once path are untouched.
  - **N4 test claim:** correct for values. `test_old_pending_mo_signatures_lead_to_recovery_not_failure` writes the stat stamp
    (`input_signature`) and the lstat comparison accepts it. It does not cover the linked-parent case, where the values are equal but the new code
    refuses (SF1).
- **N2 · question 2, MIHR=1 alone.**
  - Routing (`fits_mihr_lane`) equals HEAD's `fits_multi_lane` with `multidoc` replaced by `mihr`.
  - The compiler records DOCUMENTS and LOCATIONS (with SYNC_FIND) and compacts recovery records exactly as the MULTIDOC lane did.
  - No regression for symlinked *roots*: `build_dir` and the project root are resolved before use. The only difference is the linked shard
    directory (SF1).
- **N3 · question 4, `missing_module_violations`.**
  - **Correct on the real tree:** `missing` is `[]` and `all_violations` is `[]`.
  - **My 17 plants.** Caught as a missing module:
    - from-import, aliased import, the `from translations import mihr_fragment` form;
    - an import inside `try/except ImportError` (so optional internal imports are flagged — none exist today);
    - an import under `TYPE_CHECKING`;
    - `__import__` and `importlib.import_module` with a constant (including the relative name plus package form);
    - relative imports at levels 1 and 2;
    - the `build_files.extensions` → `ext.` mapping (`ext.gone`).
  - **A missing name of an existing module** (`translated_text`, `multidoc_enabled`, `ENV_MIHR_MULTIDOC`) is caught by the re-export check, with
    a misleading "re-exported internal name" message, but it does fail.
  - **Not caught:**
    - a wholly absent top-level package (`import gonepkg.mod`): `packages` is built from existing edges;
    - flat extension imports (`import gone_extension`): documented.
    - External imports (`sphinx.gone_thing`, `yaml`) are correctly ignored.
  - **Negative control:** forcing the function to return `[]` makes both new NegativeControls tests fail.
- **N4 · question 5.**
  - **`replace_leaves`:** the simplification is sound.
    - `prepare_document` returns None whenever any `parsed_once` patch is None.
    - Every replacement is `occurrence_copy` of a `type(...) is nodes.paragraph` patch.
    - `translating` only wrapped the parse, which is already done in `parsed_once`.
    - The `False` return became the `update is None` raise in `_prepare_one`, with the same message.
    - pyflakes is clean on the touched modules.
  - **`translated_text`:** it had no production or test caller at HEAD (`git grep`). Its behaviour is covered by
    `test_translated_text_comes_from_sphinx_parse_and_smartquotes` through `translated_paragraph(...).astext()`. The test name now refers to a
    retired function (cosmetic).
- **N5 · question 6, docs.**
  - report-switches.md: the C3e status block is accurate. Four of the seven F5 names are done; SYNC_FIND, DOM and INCREMENTAL_RECOVERY are left
    for C5.
  - README: matches the code. The limits of 12 and 64 come from `mihr_document_limit`, and the PARTITION mention matches. See SF3 for the decline
    wording.
  - browser-dom.md and environment-git-authoritative.md now show a command different from the one "Revision 1.9 was qualified at 379ebdf87"
    used. The added sentence explains it. Consider keeping the qualified command as history beside the new one.
  - The reviewer-pack `benchmark_state.py` still sets the retired switches and reads `fragment_publications`. It is frozen evidence (Q5) and must
    not be edited, but it no longer reproduces its mode distinction on the current tree.
- **N6 · test helper.** `mihr_alone` deletes `BF_LIVEHTML_MIHR_*` names after `patch.dict.start()`. `patch.dict.stop()` restores the full original
  mapping, so nothing leaks.

## Earlier findings (review-c3cd.md)

| Id | Status | Evidence |
|---|---|---|
| S1 | resolved in the working tree | The compiler records DOCUMENTS and stamps under MIHR alone. `test_mihr_switch_alone_publishes_one_document_directly` and the compiler subtest fail on HEAD code (negative control above) and pass on C3e. |
| S2 | resolved | `translated_text` removed; coverage via `translated_paragraph` (N4). |
| S3 | resolved | `str` branch, comment and imports removed (N4). |
| S4 | resolved | owner `T + 'render_acknowledgement'`, retirement `'C5'`. |
| S5 | resolved, with gap SF3 | Strings exist exactly. |
| S6 | resolved, with gaps N3 and SF4 | My 17 plants and the negative control. |

## Question 7: publication

- **C3c and C3d must not be published without C3e.** Under `BF_LIVEHTML_MIHR=1` alone they decline every one-document save and fall back to a
  cold render (S1, verified again here by the negative control).
- **C3e depends on both**: it removes `multidoc_enabled` callers that C3c/C3d already reduced.
- **The trio is publishable together** once:
  - C3e is committed through pre-commit-review;
  - the pre-push gate has qualification evidence for each of de396d74e, 7e705b562 and the C3e commit (CLAUDE.md rule 4);
  - SF1–SF4 are fixed or explicitly accepted by the Conductor.
- **Bisect caveat:** the two intermediate commits carry the S1 behaviour. Record this in the LEDGER entry for the push.
