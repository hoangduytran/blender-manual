# CP8 C4p-3 STATUS: server-side reading-hint (pilling) mechanisms retired

Base: HEAD fee3681b8, feature/new_make_for_foreign_languages, main checkout. **Nothing staged, committed or pushed.**
The owner's `defaults.rst`, `tests/po_copies/...vi.po` and `build-managed/` were not touched. No production cache was touched.
All paths below are under `/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p3/`.

| Deliverable | File |
|---|---|
| Inventory and plan (written before coding, then revised) | plan.md |
| Patch (`git diff HEAD` of the 18 files) | patch.patch |
| Changed files | files.txt |
| Full suite | full.txt: **1446 passed, 2 skipped** (C4p-2b at 3c97d505d: 1441 passed, 2 skipped) |
| Protection-off proofs | mutations.txt (9 of 9 killed), scripts/mutations.py; new_tests_at_head.txt |
| Output equivalence | compare_html.txt, compare_extra.txt, compare_upgrade.txt, compare_v5_negative.txt, compare_B1_vs_B2_final_code.txt |
| Browser equivalence | browse3.json, tables/head_vs_new.txt, tables/old_vs_new.txt, scripts/browse3.py, scripts/tables3.py |
| Line accounting | measure/six_categories.txt, measure/ast_statements.txt, measure/ast_statements_tests.txt, measure/c4p2b_six_categories.txt, measure/numstat_reference.txt, measure/files-*.csv |
| Static checks | pyright_base.txt / pyright_new.txt (normalised), pyflakes_base.txt / pyflakes_new.txt |
| Retired-symbol search | retired_symbol_search.txt, sccs.txt, utf16_owner.txt |

## 1. What was retired

| Removed | Where |
|---|---|
| The whole module `reading_hint_metadata.py` (230 lines): `ReadingHintAttr`, `ReadingHintSide`, `NodeKey`, `reset_navigation_cache`, `_mark`, `_has_marker`, `mark_document` (doctree marking), `navigation_hints` (navigation cache), `_navigation_candidates`, `mark_navigation`, `install_navigation` (the `ReadingHintTranslator` subclass and the `render_partial` interception), its UTF-16 copy | build_files/extensions |
| `on_doctree_resolved`, `on_builder_inited`, their `connect` calls, the three `reset_navigation_cache` calls, the `mark_document` call at doctree-read, the import block | repeatable_builder.py |
| Legacy nodes `i18n_en_hint`, `i18n_native_hint`, `visit_legacy_hint`, `depart_legacy_hint`, `_LEGACY_MSGID_KEY`, their `add_node` registrations (auditor R23-1, see §3) | repeatable_builder.py |
| `_install_reading_hints` and its two calls | prewarmed_sphinx.py |
| The navigation-hint element of the sidebar cache key and `_READING_HINTS_INSTALLED_ATTR` | sidebar_cache.py |
| The MIHR gate `gains_reading_hint`; its callers in `mihr_english` (Refused) and `mihr_multi_render` (`verify_reading_hints` span, now-unused `has_repeat_extension` import) | mihr_authoritative.py, mihr_english.py, mihr_multi_render.py |
| `PILL_EN_CSS_CLASS`, `PILL_NATIVE_CSS_CLASS`, `PILL_CSS_CLASS` and their comment | common/constants.py |
| `message_reading_hint` and `is_reading_label` folded into their only caller `record_reading_hint` (no wrapper left) | repeatable_extract.py |
| `legacyMarker` (skipping server markers, now never emitted); its browser fixture element `neg-marker` | reading_hints.js, test_reading_hints_browser.py |
| Stale comments | conf.py (2), constants.py (READING_HINTS env_version note), repeatable_builder docstrings, sidebar_cache docstring |

**MIHR gate verified unused.** It only asked whether `mark_document` would mark a replaced node, to keep MIHR equal to
native marker output (LEDGER P33). With no doctree marking there is nothing to keep equal. REPEAT equality is still
enforced by `repeat_unchanged` / `_check_repeat`. The replacement tests below show MIHR now publishes those
translations and equals native; both fail at HEAD (new_tests_at_head.txt).

**Helpers that stay public** (still used across modules or by conductor harnesses): `is_sentence_like`,
`is_repeatable_message`, `classify_terminal_hint`, `normalized`, `explicit_reference_label`.

Retired-symbol search (retired_symbol_search.txt): the only hits are in tests that name the retired things on purpose
(the retired-module architecture case and the retired-node pickle test). No production, Makefile or shell reference remains.

## 2. env_version 5 → 6 (needed; proven)

`mark_document` ran at doctree-read (priority 350), before Sphinx's TOC collector, so cached doctrees and `env.tocs`
held `nodes.inline` markers. Without the translator subclass the native writer renders them as bare `<span>`.

| Run (Reduced Manual, in place, warm from a HEAD build) | Result |
|---|---|
| This change (env_version 6) | Sphinx: "build environment version not current", 56 of 56 documents read again. Output equals a fresh build of this change: every page and `reading_hints.json` identical; only `repeatable.po`'s revision header and date and the en `searchindex.pkl.gz` location order differ (compare_upgrade.txt) |
| Negative control: this change with env_version kept at 5 (aftertree_v5) | "targets for 0 source files": 56 pages per language keep the server markers. The pages Sphinx rewrites anyway (genindex, search, 404) carry the cached markers as bare spans: vi genindex has 55 `<span>` against 1 (compare_v5_negative.txt) |

Permanent test: `test_the_extension_env_version_invalidates_marked_doctrees` (M9 kills it).

## 3. Auditor round 23

- **R23-1, legacy nodes: retired.** The former pill renderer wrote them only up to env_version 3 (ff8f5f38e to
  980247ac6). Versions 4, 5 and now 6 discard those environments, and no current cache needs the classes:
  - Sphinx's own environment load treats an unpickling failure as a fresh environment.
  - MIHR pins are materialized through `environment_authority`, whose `except Exception` falls back to "requires a
    fresh native build".
  - `environment_git.bootstrap` reads only the current native pickle.

  Test: `test_a_cached_environment_holding_a_retired_pill_node_is_read_again`, run for an older and the current
  env_version. A pickle naming `repeatable_builder.i18n_en_hint` gives a fresh environment, every document is read
  again, and the page has no pill markup. M8, which keeps the class, kills it.
- **R23-2, UTF-16 helper: done, by retirement of the duplicate.** There is now one implementation,
  `repeatable_json._utf16_length` (utf16_owner.txt: no other UTF-16 code under tools/ or build_files/). Its only
  caller is `_hint_row`. Tests:
  - `test_offsets_count_utf16_code_units` uses `𝔸`. It was already there and is kept.
  - `test_the_exporter_and_the_browser_agree_on_ranges_and_provenance` now also exports `𝐀 Máy [Cam]` with the real
    encoder and asserts that Chromium pills `Cam`. This tests Python-to-JS offset correctness end to end.

  M3, which counts code points, kills both.
- **R23-3, accounting:** the six-category method (C5a's `code_categories.py`, unchanged) and an AST statement count.
  See §6. The git numstat is given for reference only.

## 4. Output equivalence, Reduced Manual (disposable copies; no production cache touched)

The builds ran in rmA (the HEAD fee3681b8 implementation, from git archive and `fixture.py sync`) and rmB (the same plus
this patch), each with `make build local BF_LANGS="en vi fr"`, fresh.

**HTML** (compare_html.txt):
- Every page is byte-identical after two normalizations:
  - the `reading_hints.js?v=` checksum in 58 pages per language, because the JS changed;
  - unwrapping A's server markers: vi 6,013 marker spans, fr 483; en has none.
- `reading_hints.json` is identical.
- `.htaccess`, `manual_config.json` and the static files are identical.

**The remaining differences are all explained** (compare_extra.txt):
- `searchindex.js` (en, vi, fr) differs only by `"envversion": {"repeatable_builder": 5 → 6}`.
- `repeatable.po` differs only by the `# REPEAT revision:` token and `POT-Creation-Date`, as with any fresh environment.
  The REPEAT records are equal (vi and fr: 56 docs, 1,955 records each), and so is the recorded hints digest.
- en `searchindex.pkl.gz` holds the same records; only the order of the locations inside 32 records differs.
  - That order comes from the parallel read: the en build runs none of the retired code.
  - Two fresh builds of this change differ in the same way (compare_B1_vs_B2_final_code.txt).
- `env.tocs` marker inlines: in A, vi 509 and fr 36; in B, 0.

REPEAT JSON (Git on) was not exercised: these builds run with Git off. The records are equal, so the JSON encoder sees
identical input.

**Browser, with pills enabled** (`manual_config.json` served with `pilling_repeatable: true`; scripts/browse3.py,
headless Chromium):
- **HEAD JS on build A against this change on build B** (tables/head_vs_new.txt): vi 5,705 = 5,705 pills, fr 417 = 417,
  0 nested.
  - Every pill matches on text offset, group, side, host tag, class, text and region.
  - The host DOM path differs in 29 vi and 8 fr pills, and only by the server marker `<span>` that A had around those
    hosts.
  - `ManualReadingHints.stats` is equal on every page.
  - **So C4p-3 changes no browser pill.**
- **Old server-side pills (pre-C4p-2 marker JS on A) against this change** (tables/old_vs_new.txt, C4p-2's tables2
  classification):

  | | vi | fr |
  |---|---|---|
  | Record nodes kept | 1885 / 1885 | 141 / 141 |
  | Chrome navigation kept | 3628 / 3628 | 260 / 263 |
  | Special-page navigation kept | 108 / 108 | 8 / 8 |
  | Lost: non-record short paragraphs (owner 14:52) | 236 | 15 |
  | Lost: empty msgstr (D2) | 2 | 40 |
  | Lost: body navigation references without one bound target hint (D3) | 16 | — |
  | Lost: chrome navigation (empty msgstr) | — | 3 |
  | Gained | 0 | 0 |

  These are the same categories as C4p-2's accepted table (owner 14:52, D2, D3); counts are for this Reduced Manual
  (56 documents). New-JS stats as reported by the page: vi 1 missing, fr 4 rejected; these are equal for HEAD JS and new JS.

## 5. Tests

| Retired or retained behaviour | Test | Protection-off proof |
|---|---|---|
| No server pill markup; literal text and link targets kept | `test_vi_html_has_no_server_pill_markup_and_keeps_literal_text` (replaces 4 HTML-attribute tests) | M2 killed; fails at HEAD |
| The labels the markers carried are in the export (Node Wrangler, Mask, Stable Release link, native glossary side, Child Page title and root toctree entry) | `test_vi_reading_hints_carry_the_labels_the_server_used_to_mark` | M5 killed |
| Classification transferred from the 3 `mark_document` tests: punctuation in the label, untranslated and unrelated parentheticals, `:kbd:` labels, explicit-link labels, the reading-label filter | 5 `test_record_hint_*` tests | M4, M5, M6, M7 killed |
| MIHR equals native without the gate (replaces the gate test in test_mihr_markers) | `test_a_translation_that_gains_a_reading_hint_publishes_as_native` (multi lane, `LabelDocument`, both locators); `test_a_translated_label_with_a_reading_hint_publishes_as_native_sphinx` (English lane re-wrap) | M1 (a planted doctree-read annotation) killed; both fail at HEAD with "gains a reading hint" |
| env_version bump | `test_the_extension_env_version_invalidates_marked_doctrees` | M9 killed; fails at HEAD |
| Legacy nodes retired | `test_a_cached_environment_holding_a_retired_pill_node_is_read_again` (2 params) | M8 killed |
| UTF-16 owner | unit test plus the browser astral case | M3 killed |
| Architecture | `PRIVATE_BASELINE` entry `(mihr_authoritative, ext.reading_hint_metadata, '_has_marker')` removed, ceiling 25 → 24; retired-module case `build_files.extensions.reading_hint_metadata` added | Stale-entry and ceiling checks pass |

- Count: net +5 collected tests against C4p-2b's exact-commit run (1441 → 1446).
- SCCs are unchanged at [2, 4, 14]; the edges to `ext.reading_hint_metadata` went from 4 to 0 (sccs.txt).
- Limitation: a *flat* planted `import reading_hint_metadata` is not caught by check a. As documented, flat extension
  imports look external. It would fail at import time.

## 6. Net executable reduction (owner 16:19 item 6; auditor R23-3)

**Six categories** (measure/six_categories.txt; HEAD tree → temp-index tree of this change; the real index was not
touched). Per-file rows are in the file.

| Production Python | physical | executable | declaration | headers | documentation | blank |
|---|---|---|---|---|---|---|
| C4p-3, 10 changed files | 6347 → 5959 (**−388**) | 2374 → 2245 (**−129**) | −56 | −25 | −118 | −60 |
| Whole production | 40,465 → 40,077 | 18,422 → 18,293 | 5,029 → 4,973 | 2,269 → 2,244 | 9,530 → 9,412 | 5,215 → 5,155 |
| C4p-2b, for comparison (cee5462b0^ → fee3681b8) | +231 | +73 | +10 | +11 | +115 | +22 |
| **C4p-2b + C4p-3** | **−157** | **−56** | −46 | −14 | −3 | −38 |

**Largest per-file changes:**

| File | Physical | Executable |
|---|---|---|
| reading_hint_metadata | −230 | −83 |
| repeatable_builder | −85 | −27 |
| repeatable_extract | −15 | −2 |
| constants | −15 | 0 |
| mihr_authoritative | −13 | −3 |
| prewarmed_sphinx | −11 | −4 |
| mihr_multi_render | −9 | −4 |
| sidebar_cache | −8 | −4 |
| mihr_english | −2 | −2 |
| conf.py | 0 | 0 |

JS: reading_hints.js 2,681 → 2,679 physical lines across production JS (−2); CSS is unchanged.

**AST executable statements**, which line splitting cannot change (measure/ast_statements.txt):

| | Statements (excl. imports, def/class, docstrings) | Imports | def/class |
|---|---|---|---|
| Production, C4p-3 | 2434 → 2298 (**−136**) | −12 | −25 |
| C4p-2b, same script | +81 | | |
| Net of both | −55 | | |

Tests: +95 physical, +34 statements.

**C4p-2b's net +231 production lines are fully offset.** Physical −388 against +231, executable −129 against +73, and
statements −136 against +81. For reference, numstat gives net −390 here, against C4p-2b's +231.

## 7. Static checks

- **Pyright, run on the same 17 files** (plus the retired module at HEAD): 103 errors at HEAD, 92 after.
  - New errors after normalising line numbers: **none**.
  - Removed: the retired module's own 2 errors, plus the unresolved `reading_hint_metadata` imports and their uses.
- **Pyflakes:** 13 messages before, 13 after. All are pre-existing: `tags` in conf.py, `markers` fixture redefinitions
  in test_mihr_one_document_native.
- **Architecture suite:** passes.

## 8. Optional JS reduction: not done beyond `legacyMarker`

The reviewer's other ideas would change behaviour or remove guards:
- the M3 and `range.toString` checks are verification steps under owner 16:19 item 3;
- the test-only API and occurrence ids need the owner's agreement.

So they were left out. B1 still holds: the whole browser suite passes, including the Find tests.

## 9. Open items for the conductor

- Independent review, since this retires an owner (MIHR gate, server presentation) and bumps a persisted format version.
- Commit (explicit paths from files.txt), with the exact-commit suite.
- Docs and LEDGER (C4p-4 scope): REPEAT-JSON.md §2, report-switches.md, LEDGER O8/Q4 and a P-row, §Q code-retirement
  record.
- The plan v2 text "the legacy nodes plain" is superseded by R23-1 (retired); record that decision.
- Upgrade cost: one full re-read per language at the first build after deployment.
  - The Reduced Manual took 56 documents per language.
  - MIHR pins recorded at env_version 5 are refused once and render natively.
  - repeatable.po gets one new revision header.
- Scratch build roots rmA, rmB, rmD, aftertree, aftertree_v5 and headtree (about 1.5 GB) can be moved aside when no
  longer needed. headtree/tests holds copies of the new test files, used for the HEAD runs.
