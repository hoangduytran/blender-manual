# Independent review: 4f1512040, "CP8 C4p-3: retire the server-side reading-hint mechanisms"

Scope: one commit, base fee3681b8, on feature/new_make_for_foreign_languages (local, not pushed).
Files: 18 (10 production Python, 1 JS, 7 test files). Lanes: independent-review and code-retirement.

Reviewer scratch (everything below is reproducible from it):
`/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p3-review/`. It holds compare.py, mutate.py,
utf16_check.py, compare_html.txt, compare_upgrade.txt, compare_v5_negative.txt, mutations.txt, full.txt,
measure/ and the build logs.

## Verdict

**Accept.** Nothing is blocking. The retirement is complete in code, and the persisted-format change is
needed, sufficient and proven both ways. I reproduced the output equivalence myself on fresh copies of the
Reduced Manual. The line accounting is exact.

Four should-fix items (S1–S4) belong in C4p-4 or in the commit's record. None of them changes the code
verdict.

## Method

**Read**
- The diff in full.
- The implementer's STATUS.md and plan.md, read for claims only. I reused none of their scripts.
- Owner §Q addenda 14:52, 15:52 and 16:19.
- c4p-plan.md §3–§4, and c4p-plan-v2.md §C4p-3 and its addendum.
- `environment_authority` (`prepare_native`, `bootstrap`, `guard_sphinx`).
- `environment_git` (`bootstrap`, `recover`, `materialize`, `_load_native`).
- `prewarmed_sphinx` (`_work` / `_start_english`, both `PreinitializedSphinx._init_env`, and the refresh path).
- `mihr_authoritative.repeat_unchanged` / `verified_repeat` / `index_terms`.
- `repeatable_json._hint_row` / `_utf16_length`.
- Sphinx 9.1.0 `BuildEnvironment.setup` (environment.py:258-263).

**Run**
- Detached worktrees `wt_base` (fee3681b8), `wt_new` (4f1512040) and `wt_mut` (4f1512040, for mutations).
- Two copies of `blender-manual-test`, made with rsync and excluding build/. The original was not modified.
  - Each copy was synced by `fixture.py sync --production <worktree>`.
  - Sync A was repeated once, so both copies use the same fixture.py. The first sync ran an older fixture.py,
    which produced a different index.rst toctree.
  - The copies then differ only in the 11 implementation files.
- `make build local BF_LANGS="en vi fr"`, fresh, in each copy.
- Then the upgrade and negative-control builds **in place**. Copying a built tree changes `srcdir`, and Sphinx
  then rejects the environment for "source directory has changed", which would mask the version check. My first
  upgrade attempt hit this, and I discarded it (moved to trash/).
- My own comparator (compare.py):
  - Strips only the `reading_hints.js?v=` checksum.
  - Unwraps `<span data-reading-hint…>` with a tag stack, so nested spans are handled.
- My own mutation runner (mutate.py), 10 mutants.
- My own UTF-16 check, Python against Node.
- `code_categories.py` (C5a's tool, not the author's) on cee5462b0^, fee3681b8 and 4f1512040.
- pyflakes on the 8 changed production .py files (clean before and after).
- The full test suite at 4f1512040.

## Findings

| id | severity | file:function | problem | evidence |
|---|---|---|---|---|
| S1 | should-fix | (qualification) mihr_english.publish_edit, mihr_multi_render._prepare_one | Owner 14:52 asks for "MIHR coverage before and after the gate is removed", and c4p-plan.md §3 asks to measure it "with the P33 realized-coverage method on the Reduced Manual, for vi and fr". Neither the commit nor STATUS measures it, and STATUS §9 does not list it as open (it lists only docs and LEDGER for C4p-4). The two new tests prove single cases. They are not a coverage measurement. | STATUS.md §5 and §9; c4p-plan.md:134-136; CONDUCTOR-RESUME-PROGRAM.md 14:52 "Qualification" list |
| S2 | should-fix | prewarmed_sphinx._work / _start_english, `PreinitializedSphinx._init_env` | Under authoritative Git, a receipt pin recorded at env_version 5 is recovered by `store.recover()` and handed to `recovered.setup(self)`. Sphinx 9.1 `BuildEnvironment.setup` then raises `BuildEnvironmentError('build environment version not current')`. That exception is uncaught there: the renderer fails to start, and the page relies on the generic "renderer failed → native" path. That path then goes through `prepare_native` → materialize → Sphinx load → version mismatch → fresh environment, which is correct. My conclusion that no v5 pickle with markers is ever rendered comes from reading the code. No test covers the bump on this path. The only env_version test is the native Sphinx one, and STATUS's "MIHR pins recorded at env_version 5 are refused once and render natively" is an assertion. Owner 16:19 item 4 asks for coverage of "materialisation of older pins". | sphinx/environment/\_\_init\_\_.py:258-261; prewarmed_sphinx.py (4f1512040) :590-598 and :885-894; environment_authority.prepare_native :468-509 |
| S3 | should-fix | docs (C4p-4 scope) | Live documents still describe the retired mechanism. REPEAT-JSON.md:44 lists "Navigation hints (`reading_hint_metadata.navigation_hints`)", and report-switches.md is not yet reconciled. Plan v2 assigns both to C4p-4, so this is not a defect of this commit. Without the record the retirement is not complete under code-retirement §1 and §5: no §Q code-retirement record or LEDGER row exists yet, and plan v2's "the legacy nodes plain" was superseded by R23-1 without a recorded decision. | `git grep reading_hint_metadata 4f1512040 -- docs/.../REPEAT-JSON.md`; STATUS §9 |
| S4 | should-fix | tests/repeatable/test_repeatable_builder.py (record_hint tests) | My own mutants show the transferred classification tests leave three branches of `record_reading_hint` / `_hint_row` unpinned. **R2:** the `:kbd:` label keeps its trailing colon (`removesuffix(':')` dropped). The `greater` case asserts only `.bracket`, never `.source` or `exact`. With the mutant, `"X [Greater than:] …"` gets source `Greater than:` and `exact=True` instead of `exact=False`. **R4:** `_hint_row`'s `is_delimited` check removed. **R5 / R6:** the `if not msgstr` early return removed, and the link fallback made unconditional. R5 and R6 look equivalent (`classify_terminal_hint("", …)` gives None, and a msgid that matches whole cannot also be one explicit link), so those two lines are only redundant. R2 is a real gap, but the old `mark_document` test had the same gap. R4 is pre-existing defensive code. | mutations.txt (R2, R4, R5, R6 SURVIVED) |
| N1 | note | repeatable_extract | `is_sentence_like` and `explicit_reference_label` are now used only inside `repeatable_extract` and by tests. The retired module was their only cross-module caller. STATUS §1 says they stay public because they are "still used across modules or by conductor harnesses". That holds for `is_repeatable_message` (tests/conductor/marker_*.py) and `normalized`, but not for these two. Candidates for `_`-private in a later clean-up. | grep over build_files, tools and tests (see Method) |
| N2 | note | environment_git (stores) | The legacy-node premise is slightly understated. Environment Git stores (e38f8de18, 2026-12-16) existed while env_version 3 was current (a6c2c2b34 2026-12-06 to 980247ac6 2026-12-19), so retained pins in existing stores can hold pickles naming `repeatable_builder.i18n_en_hint`. The fall-back is still safe on every unpickling path. `prepare_native` and `_materialize_edit` catch `Exception` and fall back to the completed pin or a fresh native build. The prewarmed `_init_env` fails the start, as in S2. `bootstrap` reads only the freshly rendered native pickle. Sphinx `_load_existing_env` catches and starts a fresh environment. Such pins were refused at v4 and v5 for the version anyway. | `git merge-base --is-ancestor e38f8de18 980247ac6` gives true; the code paths cited |
| N3 | note | en searchindex.pkl.gz | My A/B builds differ in record order and in location order throughout the en Find index: 3,901 of 3,938 positions differ. The implementer reported only location order inside 32 records. The two indexes are equal as multisets once each list field is sorted. The en build runs none of the changed code, so this is the known parallel-read nondeterminism (their B1/B2 control shows the same class). The implementer's description understates its extent. It is not a regression. | Reviewer script output in the Output-equivalence section |
| N4 | note | measurement | Both Reduced Manual copies now build 56 documents. The implementer's copies had 56 too. Pages per language: 59 (56 + genindex, search and 404). The two extra `modeling/curves*/selecting` toctree entries come from the newer fixture.py and appear in both copies. | syncA2.log, syncB.log |

No blocking findings.

## Focus questions

### 1. Completeness of the retirement: complete in code

`git grep` at 4f1512040, outside docs/ and tests/project_files, finds none of these names in any .py, .js,
.sh, Makefile, .toml, .cfg, .json or .yml file:

```
reading_hint_metadata, gains_reading_hint, mark_document, navigation_hints, install_navigation,
mark_navigation, reset_navigation_cache, ReadingHintTranslator, ReadingHintAttr, ReadingHintSide,
_install_reading_hints, PILL_EN_CSS_CLASS, PILL_NATIVE_CSS_CLASS, PILL_CSS_CLASS, message_reading_hint,
is_reading_label, legacyMarker, visit_legacy_hint, i18n_native_hint, verify_reading_hints,
manual_reading_hint, _reading_hint_metadata_installed, DOCUMENT_MARKED, i18n_en_hint, data-reading-hint
```

- The remaining hits are deliberate and correct:
  - the retired-module architecture case;
  - the two pickle tests that build the old structures on purpose;
  - one test docstring;
  - a historical plan under tests/.
- `data-reading-hint` survives only as `data-reading-hint-styled`, the JS's own marker.
- The CSS classes `i18n-en-hint` and `reading-hint-delimiter` are still written by `reading_hints.js`. They are
  correctly kept.
- No forwarding wrapper is left. `record_reading_hint` absorbed `message_reading_hint` and `is_reading_label`,
  with no `has_reference` parameter.
- The prewarmed renderer has no install call, and the sidebar key has no hints element. The sidebar cache is
  in-memory only (`SidebarCache.entries`), so the change in tuple shape needs no migration.
- MIHR: the gate, both callers, the `verify_reading_hints` span and the now-unused `has_repeat_extension`
  import in mihr_multi_render are gone. `has_repeat_extension` stays, because `mihr_authoritative` uses it.
- pyflakes is clean on all 8 changed production files.
- Live docs: see S3.

### 2. env_version 5 → 6: needed and sufficient

**Needed.** In my in-place negative control (rvA built at base, then synced to the commit with env_version forced back to 5):
- Sphinx built "targets for 0 source files".
- 56 pages per language kept the stale server markers: 5,851 in vi and 471 in fr.
- All 56 vi doctrees still held `manual_reading_hint`.
- The pages Sphinx rewrites regardless (genindex, search, 404) carried bare `<span>` from the cached tocs: 55
  against 1 in each.
- Evidence: compare_v5_negative.txt, and a byte scan of .doctrees/vi.

**Sufficient.** In my in-place upgrade (rvD fresh at base, then synced to the commit):
- Sphinx reported "loading pickled environment... failed: build environment version not current" and
  "targets for 56 source files" for en, vi and fr.
- Every page of all three languages and both reading_hints.json files are **byte-identical** to the fresh
  build of the commit. Evidence: compare_upgrade.txt.
- 0 doctrees and 0 environment occurrences of `manual_reading_hint` remain.

**Other consumers of a v5 environment.** Each refuses it or falls back:

| Consumer | What happens to a v5 environment |
|---|---|
| Native `_load_existing_env`, including `guard_sphinx`'s wrapper | Catches the error and starts a fresh environment |
| `environment_authority.prepare_native` / `_materialize_edit` | Re-pickles the recovered environment unchanged (`env.version` keeps 5). Sphinx then refuses it as above |
| Prewarmed refresh `app._load_existing_env` | `fresh_env_used`, so a RuntimeError, so native |
| Prewarmed and English `_init_env` with a seed | `recovered.setup()` raises (S2: correct, untested) |
| `mihr_authoritative.index_terms` | Compares the frozen search `envversion`: a ValueError, so native |
| `bootstrap` | Commits the new v6 native pickle as a new baseline (the stamp differs) |

No path renders a v5 environment with marker inlines.

### 3. Removing the MIHR gate `gains_reading_hint`

The gate refused one case: a changed node that `mark_document` would mark. Since that marking no longer
exists, there are two sub-cases:

- **(a) A non-record node gaining a bracket.**
  - Native HTML now has no marker either, so MIHR's HTML equals native's.
  - Such nodes have no row in reading_hints.json, which is derived from REPEAT records only
    (`encode_reading_hints`).
  - Proven by both new tests. My mutants R8 and R9 re-add a gate on each lane, and each kills its test.
- **(b) A REPEAT record node whose translation changes, and so its hint row.**
  - Still refused by `repeat_unchanged`, which compares the full record tuples.
  - `verified_repeat` refuses any page that was not checked.
  - Records equal implies equal input to `encode_reading_hints`, so reading_hints.json is equal too.
  - My mutant R1 (`repeat_unchanged` always true) is killed by the pre-existing
    `test_a_publication_that_would_change_repeat_records_renders_natively`.
- **Navigation hints** (titles in other pages' toc and sidebar) were derived from records, so (b) covers them.

Equality is still enforced for every case the gate covered. What has not been measured is the coverage
gain (S1).

### 4. Legacy node retirement (R23-1): safe on every unpickling path

See N2 for the list.

- The test `test_a_cached_environment_holding_a_retired_pill_node_is_read_again[5,6]` proves the native-Sphinx
  path, with the pages free of pill markup.
- My R10 mutant (env_version 5) does not affect it, as expected: that test is about unpickling, not the
  version. Its protection-off proof is the implementer's M8.

### 5. UTF-16 single owner (owner 15:52)

- `repeatable_json._utf16_length` is the only UTF-16 computation under tools/ and build_files/. I confirmed this
  by grep.
- `_hint_row` takes code-point positions from `len(hint.lead)` and converts each prefix `text[:start]` and
  `text[:end]` to UTF-16 units. That is correct for any content, because it measures prefixes rather than
  adding per-character widths.
- My own check ran `_hint_row` at 4f1512040, sliced the result with JS `String.prototype.slice` in Node, and got
  the exact bracket in all 7 cases:
  - astral in the lead (`𝐀`, `😀😀`, the regional-indicator pair `🇻🇳`);
  - astral inside the bracket (`Cam𝐀`, `[… 𝔸]` on the native side);
  - combining marks in NFD in the lead (`Ma\u0301y`) and inside the bracket (`Cafe\u0301`);
  - whitespace runs.
- Combining marks are one code unit per code point in both languages. Neither side normalises NFC/NFD, and the
  DOM text comes from the same msgstr, so the forms match.
- Mutant R7 (a BOM-counting UTF-16 encoder, off by one) is killed.

### 6. Output equivalence: reproduced independently

Fresh builds of the base (A) and the commit (B) on disposable copies (compare_html.txt):

```
en: 59 pages; 1 raw-equal; 58 equal after the reading_hints.js?v= checksum only; 0 different
vi: 59 pages; all equal after unwrapping 6,013 server markers (and the checksum); 0 different; reading_hints.json identical
fr: 59 pages; all equal after unwrapping   483 server markers (and the checksum); 0 different; reading_hints.json identical
```

The marker counts match the implementer's (6,013 and 483). The other differences are all explained:

- **`searchindex.js` (en, vi, fr):** identical once `"repeatable_builder":6` is mapped to 5.
- **`repeatable.po` (vi, fr):** only the `# REPEAT revision:` line differs.
- **`.build_config*.json`:** identical modulo the copy's path.
- **compile receipts and translation caches:** epoch, mtimes and paths.
- **en `searchindex.pkl.gz`:** equal as multisets (N3).

I did not redo the Chromium pill comparison. The JS change only removes the `legacyMarker` exclusion, and from B
onwards no element carries `data-reading-hint`, so the JS behaviour on B is unchanged. The browser suite runs in
the full suite.

### 7. Line accounting: correct

I ran `code_categories.py` (C5a's) myself. Production group totals:

| | physical | executable | declaration | headers | documentation | blank |
|---|---|---|---|---|---|---|
| cee5462b0^ → fee3681b8 (C4p-2b) | +231 | +73 | +10 | +11 | +115 | +22 |
| fee3681b8 → 4f1512040 (C4p-3) | **−388** | **−129** | −56 | −25 | −118 | −60 |
| Net | **−157** | **−56** | −46 | −14 | −3 | −38 |

- This equals the commit message and STATUS §6 exactly.
- Per-file physical counts, from `git show | wc -l`, match the implementer's table.
- C4p-2b's +231 also checks against numstat: production .py outside tests/ and docs/ gives net +231.
- JS: 2,681 → 2,679.
- Owner 16:19 item 6 is met.
- Caveat for the record: about 115 of C4p-2b's added documentation lines remain, so the net reduction is
  executable and declaration code, not documentation. The commit message states this correctly by quoting only
  physical and executable.

### 8. Test quality: my own mutants

From mutations.txt, run in wt_mut; each file was restored afterwards and `git status` is clean:

| Mutant | Result |
|---|---|
| R1 `repeat_unchanged` always true | KILLED (pre-existing REPEAT test) |
| R2 `:kbd:` label keeps its colon | SURVIVED (S4) |
| R3 native bracket accepted without letters | KILLED |
| R4 `_hint_row` delimiter check dropped | SURVIVED (S4: pre-existing defensive code) |
| R5 empty-msgstr early return dropped | SURVIVED (equivalent) |
| R6 link fallback unconditional | SURVIVED (equivalent) |
| R7 UTF-16 with a BOM | KILLED |
| R8 gate re-added on the multi lane | KILLED |
| R9 gate re-added on the English lane | KILLED |
| R10 env_version 5, run against the retired-node test only | not killed, as expected; M9 is the right test |

Test transfer (code-retirement §4):
- The 3 `mark_document` tests became 5 `record_reading_hint` tests.
- The 4 HTML-attribute tests became 1 inverted test plus 1 export test.
- The gate test became 2 equality tests, both failing at base.
- No assertion was weakened to pass. The sidebar `(Child Page)` navigation check moved to the export's `toc`
  entry, and the browser placement of that entry is the C4p-2 browser suite's job.

**Full suite at 4f1512040:** see full.txt, summarised in the Full suite section.

## Earlier findings

| id | status |
|---|---|
| Auditor R23-1 (legacy nodes) | Resolved in 4f1512040: retired, tested (`…retired_pill_node_is_read_again`), fall-back verified on every path (N2) |
| Auditor R23-2 (UTF-16 duplicate) | Resolved in 4f1512040: one owner, astral tests in Python and Chromium, my own astral and combining check |
| Auditor R23-3 (accounting) | Resolved: the six-category figures reproduce exactly |
| Plan v2 "legacy nodes plain" | Superseded by R23-1. The decision still has to be recorded (S3) |

## Full suite
**My run at 4f1512040:** `pytest -q` in a clean detached worktree, serial (no xdist):

```
1496 passed, 2 skipped, 32 subtests passed in 788s
```

That is 0 failures. Evidence: c4p3-review/full.txt.

**The implementer's run:** an xdist run ("bringing up nodes") that reported 1446 passed, 2 skipped and 28
subtests.

**N5 (note):** I did not investigate the difference of 50 collected tests between the two runs. Both runs pass.
For the exact-commit record, the conductor should state the command it used, so the two counts can be compared.

## Clean-up

- The worktrees `wt_base`, `wt_new` and `wt_mut` were removed with `git worktree remove`.
- The Reduced Manual copies (rvA, rvB, rvD, about 1 GB) and trash/ remain under c4p3-review/ as evidence. They
  can be moved aside when no longer needed.
- No production cache, main-checkout file or the original blender-manual-test was modified.
