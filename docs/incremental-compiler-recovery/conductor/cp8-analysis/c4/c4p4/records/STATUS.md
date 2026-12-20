# CP8 C4p-4 STATUS: qualification and documentation of the C4p programme

Base: HEAD e17494ad5 (pushed), feature/new_make_for_foreign_languages, main checkout.
**Nothing was staged, committed or pushed, and no branch was created.** Measurements ran on disposable Reduced
Manual copies, using code from detached worktrees (since removed) or `git archive`.
The owner's `defaults.rst`, `tests/po_copies/...vi.po`, `build-managed/`, `tests/po_db` and `.cursor` were not
touched. No Full Manual run was made, and no production cache or service was touched.
All paths are under S=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p4/.

**Current state (refreshed after review-c4p4, 2026-12-19).** C4p-4 is 057cb039c and C4p-4b is 59ff879ff;
the coordinator's 202ff3c7a (no pin deletion at startup) is HEAD. C4p-4c, the fix of review-c4p4 S1-S5, N1,
N3, N5, is uncommitted in the main checkout (patch3.patch, files3.txt). No owner decision is open in this
round: the §2.3 finding was fixed in C4p-4b and corrected in C4p-4c; retention is C5 (owner 23:25).

| Deliverable | File |
|---|---|
| C4p-4c patch (10 files against 202ff3c7a; the owner's files excluded) | patch5.patch, files5.txt (patch4: before review-c4p4c; patch3: before RET-2/R37-1) |
| Full suite, corrected command | full5.txt: **1512 passed, 2 skipped, 1514 collected** (full4.txt 1510/2 of 1512 before review-c4p4c; full3.txt 1506/2 of 1508 before RET-2/R37-1) (earlier rounds: full.txt 1500/2/1 xfailed of 1503; full2.txt 1501/2 of 1503) |
| Gate records | architecture-review-c4p4bc.md (written before the code, RET-2 addendum), pre-commit-review-c4p4bc.md, commit-msg-c4p4c.txt |
| C4p-4c protection-off proofs | evidence/c4p4c/mutations.txt (names its disposable copy), mutations.py: 16 of 16 killed |
| C4p-4c static checks | evidence/c4p4c/pyflakes.txt (clean), pyright_new.txt / pyright_base.txt |
| C4p-4c real pending-startup run | evidence/c4p4c/pending_startup/ (SUMMARY.md) |
| C4p-4 deliverables | patch.patch, files.txt, full.txt, evidence/item1 … item5 |
| C4p-4b deliverables | patch2.patch, files2.txt, full2.txt, evidence/c4p4b/ |

### C4p-4c: review-c4p4 fixes

- **S1 (publication blocker, owner 23:25).** A seed Sphinx does not use now enters the existing fresh native
  build: the child stops at `builder-inited`, before reading or writing
  (`render_acknowledgement.stop_if_seed_discarded`, exit `SEED_DISCARDED_STATUS`), and `run_sphinx` runs the
  same transformation as `prepare_native`'s fresh branch (`_fresh_native_build`: `-E -a`, no filenames, no
  durable proof, seed, tracked documents or source events), then acknowledges natively. Test
  `test_a_targeted_recovery_over_a_discarded_seed_writes_every_page`: stale output planted in every page, a
  render targeted at z, all four pages byte-equal to an independent `-E -a` build.
- **S2.** `test_a_valid_current_pin_stays_durable_through_recovery`: a valid current pin, targeted recovery,
  durable acknowledgement, no fresh build, pages byte-equal to the clean build. Kills the reviewer's M1 and M3.
- **S3.** `guard_sphinx` records why (`SEED_DISCARD_REASON_ATTR`): "Sphinx discarded it: <error>" (captured from
  Sphinx's own load failure) or "the native recovery guard refused it: ..." (also printed by the guard). The log
  line is now "MIHR Git environment of <lang> not used (<reason>); rendering a fresh native build". Test
  `test_a_seed_the_guard_refuses_is_named_and_renders_the_fresh_build`.
- **S4.** MARKER-INVESTIGATION: the measured subset (vi 119 of 174, fr 7 of 13, two saves per language).
  REPEAT-JSON and the retirement record: any discard, the fresh build, the valid seed, no pin deletion at
  startup (64-pin window withdrawn).
- **S5.** This refresh and the two gate records.
- **N1.** The `i18n_shards → environment_authority` import is gone; the decision lives in
  `render_acknowledgement`, which `_start_render` already imported.
- **N3.** REPEAT-JSON states the baselines: start 16.2–16.8 s, 12.4–13.0 s over the 3.81 s restart and
  9.3–9.9 s over the 6.92 s one (n = 1 per case).
- **N5.** The three type-ignore comments in test_repeatable_builder.py are reverted (pyright shows the 3
  import-not-found errors that file had at 057cb039c).
- **Real run.** Reduced Manual copy, v5 pin and a pending edit at fee3681b8, then 202ff3c7a + patch3: served at
  34.0 s with the "not used (Sphinx discarded it: BuildEnvironmentError: build environment version not
  current)" line, no retry, pin cleared, guard retired; en/vi/fr 59/59 byte-identical to a fresh build; 0 pin
  refs or commits lost.
- **Auditor R35-1/R35-2.** Bounded re-render (`_RENDER_ATTEMPTS = 2`, raises otherwise; test
  `test_a_recovery_renders_at_most_twice`) and the exact Sphinx reason asserted by the pending-generation test.
- **Retirement gate 0007 and auditor round 37.**
  - **RET-1 (recorded):** the count-deletion path that 202ff3c7a keeps (`EnvironmentGit.retain(keep=N)`, used by
    tests only) is justified for now. Retirement condition: it is removed in the first C5 retention commit.
  - **RET-2:** architecture check h (`RETIRED_SYMBOLS`, AST names only, 7 entries with their `Entry`): production
    must not define, use or import gains_reading_hint, PILL_*_CSS_CLASS, i18n_en_hint, i18n_native_hint,
    is_reading_hints_document, mark_seed_discarded or UNBUILT_OUTPUT_FILES. String constants are not checked (the
    pill class values are the browser's live classes; docstrings keep history).
  - **R37-1:** `RETIRED_SYMBOLS` is a floor (`RETIRED_SYMBOLS_FLOOR = 7`), not in CEILINGS; shrinking it needs
    the owner's approval. Negative control `test_h_the_retired_list_never_shrinks`.
  - **RET-4:** evidence/c4p4c/mutations.txt names its disposable copy; the 202ff3c7a stopgap proof was re-run in
    the disposable worktree `$S/cp8/retention-stopgap/wt-202ff3c7a` (removed): `../retention-stopgap/protection-off-worktree.txt`.
  - **RET-6/RET-7:** commit-msg-c4p4c.txt (seven-field retirement summary of the unpushed series) and the
    pre-commit record (§2 inventory, §3a assessment, SCCs 3 → 3, focused recovery/interruption runs).
- **Re-review review-c4p4c (accept after fixes), all fixed:** C1 `PILL_(?:\w+_)?CSS_CLASS` (PILL_CSS_CLASS);
  C2 `_names` reads keywords, global/nonlocal, except-as, match captures; identifier-shaped strings outside
  docstrings count (0 findings on the real tree); 7 more absent C4p-3 symbols, floor 14; A1 one fixture
  builder and RepeatWorkspace.render with `documents`/`before_child` (`_render` deleted); A2 addendum to the
  architecture record (written before these changes); commit message and pre-commit record corrected.
- **Open for the Conductor:** independent review of C4p-4c (recovery change), then commit, exact-commit
  qualification and LEDGER P130/P131.

## 1. MIHR eligibility gained by removing `gains_reading_hint` (owner 21:32 item 1, review S1)

Method:
- The P33 rule (`tests/conductor/marker_coverage.py`) on fresh builds of fee3681b8 and e17494ad5.
- The gate decision comes from the fee3681b8 code's own `gains_reading_hint()` on every node, with its marker
  unwrapped. That agrees with detecting the `NodeKey.HINT` inline on every message (`methods_disagree = 0`).
- evidence/item1/eligibility_gate.py, join_gate.py, newly_eligible.json, marker_coverage_{base,head}.json.

### Newly eligible messages (the whole population, by shape)

| | vi | fr |
|---|---|---|
| Translated messages | 4226 | 3982 |
| Refused by the gate at base, any shape | 1673 | 184 |
| **Newly eligible, `marker_live` (marker path, not REPEAT)** | **174** | **13** |
| Newly eligible, fragment path (markers off) | 2 | 2 |
| `marker_live` coverage: base after the gate → e17494ad5 | 57.71 % (2439) → 61.83 % (2613) | 61.15 % (2435) → 61.48 % (2448) |
| marker coverage: base after the gate → e17494ad5 | 58.16 % → 76.24 % | 74.66 % → 75.89 % |
| fragment coverage | 19.31 → 19.36 % | 25.54 → 25.59 % |

- The marker figure also counts 764 vi and 49 fr REPEAT messages. Those are not real gains: their saves still go
  native through `repeat_unchanged`. The real gain is `marker_live`: **vi +174, fr +13**.
- The vi gains are mostly field bodies (140, mainly `:menuselection:` / `:guilabel:` labels).

### Actual successful incremental renders (MIHR publication, no native fallback)

These were driven through `tests/conductor/oracle_check.py`'s Oracle harness:
- managed warm build, then `liveall` with MIHR, Sync Find, DOM, authoritative environment Git and markers on;
- three saves: edit / restore / edit, with the `R<n>Z` token put before the last bracket, so the hint stays at
  the end;
- then a conventional build to compare against.

Round 0 is native by design, so it is not counted. The harness also needs one occurrence per page, catalogue
references that match the doctree, and a one-line msgstr. That leaves vi 119 of the 174 messages (27 pages) and
fr 7 of the 13 (2 pages). The harness's population is therefore a subset, not the whole set.

| Run (evidence/item1/runs/…) | Counted saves | MIHR, no native fallback | Native fallback | Oracle body / doctree | Served Find |
|---|---|---|---|---|---|
| base vi, 119 messages / 27 pages | 2 | 0 | 2: every page refused, "A new translation gains a reading hint" | 27/27 / 27/27 | identical |
| **head vi, 119 / 27** | 2 | **2**: all 27 pages per save, 238 message edits | 0 | 27/27 / 27/27 | identical |
| base fr, 7 / 2 | 2 | 0 | 2 (the gate) | 2/2 / 2/2 | identical |
| **head fr, 7 / 2** | 2 | **2** (14 message edits) | 0 | 2/2 / 2/2 | identical |
| sample base vi 9/3, fr 4/2 | 2 each | 0 | 2 each | identical | identical |
| sample head vi 9/3, fr 4/2 | 2 each | 2 each | 0 | identical | identical |

- **Acknowledgement time, base → head:** vi ≈ 9.2–9.8 s → 1.55–1.60 s per save; fr ≈ 1.1 s → 0.41 s.
- **On-disk `searchindex.pkl.gz` at head:** it differs from the conventional build, while the served Find is
  identical. This is the documented synchronized-publisher behaviour (oracle_check), also seen in C3.
- **Three fr edits** ("Wolf", "Horse", "Shark" with the token added) no longer trip the gate once edited. The
  base refusal of their pages came from the other edits.

## 2. env_version 5 → 6: upgrade, rollback, older pins (owner 21:32 item 2, review S2)

Setup: one disposable copy, switched in place with `fixture.py sync` between fee3681b8 and e17494ad5, with
authoritative environment Git, MIHR and the English lane. Evidence is in evidence/item2/. The harness scripts
are in scripts/.

### 2.1 One-time rebuild cost

Every switch logs "build environment version not current" and re-reads 56 of 56 documents per language.

| Run | Total | en | vi | fr |
|---|---|---|---|---|
| One-shot forward, old → new | 12.48 s | 1.72 s | 3.94 s | 3.05 s |
| One-shot rollback, new → old | 12.09 s | 1.61 s | 3.58 s | 3.10 s |
| One-shot warm, no code change | 0.18–0.19 s | | | |
| liveall start, new code, v5 complete pins | 16.81 s | 1.82 s | 3.83 s | 3.06 s |
| liveall start, new code, v5 edit pins | 16.68 s | 2.03 s | 3.51 s | 3.03 s |
| liveall start, old code, v6 pins (rollback) | 16.22 s | 1.69 s | 3.63 s | 3.18 s |
| liveall restart, no code change | 3.81 s / 6.92 s | | | |

### 2.2 Rollback and forward, older pins, history, markers

- **Every switch, done twice (one-shot and live):**
  1. The other version's complete pin is materialised.
  2. Sphinx refuses it.
  3. A fresh environment is read.
  4. The native result becomes a new completed pin.

  No traceback appeared. A v5 edit pin went through the edit-base fallback first.
- **Prewarmed and English renderers with a v5 seed (probe, evidence/item2/probe_v5_seed.txt):**
  - `recovered.setup(app)` raises `sphinx.errors.BuildEnvironmentError: build environment version not current`.
  - v6 pins pass.
  - In real restarts this path is never reached, because startup consumes the v5 receipt pin natively before
    any renderer is seeded.
- **New permanent test:** `tests/translations/test_mihr_older_env_version_pins.py` records a *real* v5 pin.
  The workspace's conf.py lowers the extension version while the pin is recorded. The test then checks:
  - the real `prewarmed_sphinx._work` and `_start_english` refuse the pin with `BuildEnvironmentError`, and leave
    the pin, its commit and the native state unchanged;
  - native recovery materializes the pin, Sphinx discards it, and 4 of 4 pages are read again;
  - the new text is served and no server markup appears;
  - every earlier pin ref still names its commit, and the v5 pin still loads.

  Protection-off proofs:
  - env_version kept at 5: 4 tests fail.
  - `_work` accepts another version: fails.
  - `_start_english` accepts another version: fails.
- **Git history:** across 10 snapshot pairs, no pin ref or commit was lost (pin refs 37 → 115, reachable commits
  82 → 271). The old heads are ancestors of the new ones.
- **Stale markers:** after all the switches, en, vi and fr are 59/59 pages byte-identical to a fresh e17494ad5
  build, and `reading_hints.json` is identical. There are 0 hits of `data-reading-hint=`, `manual_reading_hint`
  or the pill classes, and 0 doctree hits (evidence/item2/compare_fresh.txt).

### 2.3 FINDING (fixed in C4p-4b, corrected in C4p-4c; see the top): a pending generation over a v5 receipt pin stopped LiveHTML from starting

Evidence: evidence/item2/pending_startup/ (run13–run19, failure_lines.txt, store snapshots).

**Sequence:**
1. On fee3681b8, a MIHR save leaves v5 receipt pin `7c9b774a`, and LiveHTML is stopped cleanly.
2. A vi catalogue message is edited while LiveHTML is stopped.
3. The checkout is upgraded to e17494ad5 and `liveall` is started.

**Log at startup:**
- `complete pin materialized`
- `version not current`, then 56 documents are re-read
- `MIHR document state proof unavailable: PO, MO or source versions changed during multi-document MIHR`
- `MIHR retrying native document reconciliation`, and the same again
- `managed live: Missing or invalid durable MIHR document state proof`
- **liveall exits with code 1 after about 28 s, before serving.**

A second start fails the same way.

**Recovery:** a managed one-shot `build` (9.5 s) clears the pending generation and the pin, and the page is then
served correctly.

**Controls:** both of these start normally, render the pending generation, and later saves go through MIHR:
- e17494ad5 with a v6 pin and an offline edit;
- fee3681b8 with a v5 pin and an offline edit.

**Cause** (code reading, confirmed in pytest):
- `render_acknowledgement.run_sphinx`'s recovery keeps `MIHR_DURABLE_RENDER` when `prepare_native` materializes
  a pin.
- Sphinx then discards that environment for its version.
- The cold environment cannot prove the MIHR document state.
- The watcher's single retry keeps the durable flag, and `prepare_native` re-materializes the same pin, so the
  retry fails identically.

This is generic: any future extension or Sphinx environment-version change hits it, not only C4p-3.

**Covered** by the strict xfail `test_a_pending_generation_over_an_older_pin_renders_durably`. The workaround is
documented in REPEAT-JSON.md: one managed build after an upgrade.

**Options:**
- (a) **Fix in a small C4p-4b increment** (recommended):
  - Before rendering durably, `run_sphinx` / `prepare_native` treats a materialized environment whose
    `env.version` differs from the current registry as fresh: drop the durable flag, render every page, and
    acknowledge natively, as the "requires a fresh native build" branch already does.
  - Or the retry drops `MIHR_DURABLE_RENDER`.
  - This touches recovery code, so it needs an independent review.
- (b) Accept the documented workaround, and defer the fix to C5 (managed command and recovery).

I did not change production recovery code without that decision.

**Also recorded:** the follow-up runs took vi above 64 pin refs in the *disposable* store. Startup retention,
which kept the newest 64 per language whatever the env_version, then dropped 10 old vi pin refs. (Superseded: 202ff3c7a, owner 23:25, startup deletes no completed pin; retention is C5.)
- The commits are still reachable through the history.
- This is the existing count-based retention, not the version bump. It is consistent with "never delete only
  because older".
- I am stating it because the brief says never to delete historical pins.

## 3. Cumulative code accounting, 579ff72ad^ → e17494ad5 (owner 21:32 item 3)

Method:
- C5a's `code_categories.py`, unchanged: six categories, production = build_files/, tools/ and manual/conf.py.
- AST statements: every `ast.stmt` except docstrings, imports and def/class statements, which is C4p-3's rule.
- Documentation: numstat of non-Python files under docs/ and tests/project_files/, plus *.md / *.txt elsewhere.
- Evidence: evidence/item3/accounting.txt, accounting.json, scripts/c4p_accounting.py, and measure/ (per-revision
  CSV and summary.json).

The range contains the four C5a commits (marked). They are excluded from the C4p-only total.

| Commit | Prod. physical | Prod. executable | AST stmts | Declarations | Headers | Prod. docs (comments+docstrings) | JS | CSS | Tests (physical) | Docs (net) | Evidence .py |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 579ff72ad C4p-1a | +159 | +26 | +31 | +22 | +9 | +84 | 0 | 0 | +344 | 0 | 0 |
| b2e25212c C4p-1b | +213 | +61 | +78 | +37 | +10 | +76 | 0 | 0 | +332 | 0 | 0 |
| 055f5e8cb C4p-1c | +4 | −2 | −2 | −3 | 0 | +9 | 0 | 0 | +170 | 0 | 0 |
| ec477e112 C4p-1d | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | +50 | 0 | 0 |
| 1e35ff2fa C4p-1 record | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | +605 | 0 |
| a986a089f C4p-2 | +12 | +7 | +3 | +1 | 0 | +4 | +540 | −21 | +1025 | +1 | 0 |
| 7f06f88f1 C4p-2c | +34 | +3 | +6 | +6 | +1 | +22 | +43 | 0 | +812 | 0 | 0 |
| 1e17882db C5a | +171 | +20 | −5 | +5 | +10 | +126 | 0 | 0 | +157 | 0 | 0 |
| 4cd6dfeaf C5a-b | +45 | +3 | +5 | +2 | +1 | +37 | 0 | 0 | +176 | 0 | 0 |
| 11f9f810f C5a-c | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | +95 | 0 | 0 |
| b2f8ac636 C5a record | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | +1888 | +852 |
| ae30d2f26 C4p-2d | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | +38 | 0 | 0 |
| dc62b87d9 C4p-2/C5a record | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | +3328 | +316 |
| cee5462b0 C4p-2b | +231 | +71 | +76 | +11 | +11 | +115 | 0 | 0 | +336 | 0 | 0 |
| 580345c7f C4p-2b-2 | +19 | −1 | +3 | 0 | 0 | +21 | 0 | 0 | +225 | 0 | 0 |
| 5324400b4 C4p-2b-3 | −19 | +3 | +2 | −1 | 0 | −21 | 0 | 0 | +84 | 0 | 0 |
| 3c97d505d C4p-2b-4 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | +36 | 0 | 0 |
| fee3681b8 C4p-2b record | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | +1833 | +525 |
| 4f1512040 C4p-3 | −388 | −129 | −136 | −56 | −25 | −118 | −2 | 0 | +95 | 0 | 0 |
| e17494ad5 C4p-3 record | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | +2861 | +571 |
| **All 20 commits** | **+481** | **+62** | **+61** | **+24** | **+17** | **+355** | **+581** | **−21** | **+3975** | **+10516** | **+2264** |
| **C4p only (C5a excluded)** | **+265** | **+39** | **+61** | **+17** | **+6** | **+192** | **+581** | **−21** | **+3547** | **+8628** | **+1412** |

- Production blank lines, C4p only: +11. Physical = executable + declarations + headers + documentation + blank:
  39 + 17 + 6 + 192 + 11 = 265.
- **Reading:**
  - The C4p programme ends with **+39 executable lines and +61 AST statements** of production Python, 72 % of
    its +265 physical lines being comments and docstrings.
  - Its browser side is **+581 JS lines** and −21 CSS lines.
  - The client configuration (C4p-1a: +26 executable) and the derived hints (C4p-1b/1c/2b: ≈ +132 executable) are
    roughly offset by the C4p-3 retirement (−129).
- **This increment's own patch:** 0 net production lines (two renames, 12 lines changed). Tests +5.

## 4. Real cold LiveHTML start (owner 21:32 item 4, conductor 20:40)

Run on a disposable copy at e17494ad5, with no `build/` at the start. Command:
`BF_MANAGED_BUILD=1 BF_LIVEHTML_MIHR=1 BF_NO_TOUCH_RST=1 python3 -B tools/launcher.py liveall --build-root build/tests --langs en,vi,fr --jobs auto --local --no-open --port 18433`.

Evidence: evidence/item4/ (cold_live.py, report.json, summary.json, three liveall logs, three stop logs).

| Check | Result |
|---|---|
| Cold start | **pass**: 26.8 s to 200 on all languages with nothing pending (full first build, 56 added, 0 tracebacks) |
| `manual_config.json` exists and is current, en/vi/fr | **pass**: written after the start; equal to the `get_config` body; served byte-identical |
| `reading_hints.json` served | **pass**: vi 200 (168,594 B, weak ETag), then 304 with an empty body; fr 200 (13,848 B), then 304; en 404 by design; ETags stable across 3 sessions |
| `GET /api/get_config` | **pass**: 200 HTTP/1.1, `Connection: close`, ETag = fingerprint, `Cache-Control: no-cache`; body `{"config":{"available_languages":["en","fr","vi"],"languages":["en","vi","fr"],"pilling_repeatable":false},…}`; secret scan clean |
| Pills toggle (`IS_PILLING_REPEATABLE=1`), restart, toggle back | **pass, no render**: `CLIENT: pilling_repeatable: False -> True` and back; "STAGE6 startup verified; build stages skipped"; get_config and all three `manual_config.json` change; 0 lines of reading, writing, MIHR, MO or REPEAT; 184 fingerprinted files (pages, repeatable.po, reading_hints.json, searchindex.js) keep their bytes and mtimes; restart 3.06 s |
| Stop with the launcher | **pass**: `launcher.py stop` rc 0 in 0.44–0.54 s; liveall exits 0; no process left; port free |

**Observation for C3f/C5, not an item-4 failure:** each start logs "The configuration has changed (4 options:
html_css_files, html_js_files, html_static_path, pygments_dark_style)" once per translated language in the
prewarmed MIHR renderer, even on a root that liveall built itself. A first MIHR save may then go native.

## 5. Review S4 and N1 (owner item 5)

- **The `:kbd:` trailing-colon strip:** `test_record_hint_of_a_shortcut_uses_the_label_before_the_key` now
  asserts `(source, exact) == ("Greater than", True)`, and that a bracket keeping the colon is a near miss.
  Mutant "S4-kbd" (colon kept) is killed.
- **The `_hint_row` delimiter check:** new test `test_a_hint_span_that_is_not_one_delimited_group_is_left_out`,
  in which a split one character off gets no row and no export entry. Mutant "S4-delim" is killed.
- **N1:** `is_sentence_like` → `_is_sentence_like`, `explicit_reference_label` → `_explicit_reference_label`.
  - Only `repeatable_extract` uses them; their unit tests name them directly.
  - `PRIVATE_BASELINE` is unchanged at 24: the check counts production cross-module uses only, and none exists.
  - The ceiling was not raised.
- Proofs: evidence/item5/mutations.txt. Each mutant runs on a scratch copy, so the main checkout is only read.

## 6. Documentation (review S3)

- **REPEAT-JSON.md:**
  - The consumer table now shows the browser reading `reading_hints.json` behind `get_config`, and navigation
    hints retired.
  - New upgrade note for env_version 6, with the measured cost, the pin handling, and the open limitation with
    its workaround.
- **report-switches.md:** `IS_PILLING_REPEATABLE` is reconciled: one owner, client projection only, no server
  effect.
- **MARKER-INVESTIGATION.md:** the gate paragraph is marked superseded, with the C4p-4 eligibility gain.
- **Code-retirement record:** docs/…/cp8-analysis/c4/c4p4/retirement-record.md. It holds the §1 record, the
  decision that **R23-1 supersedes plan v2's "legacy nodes plain"** (c4p-plan-v2.md:259), N1, and the recovery
  compatibility kept, including the open finding.
- No other live doc still describes the server-side pilling. The remaining hits are dated analyses and audits
  (cp8-analysis/report-*.md, d1/, enclosure/) and historical LEDGER rows, kept as history.

### LEDGER drafts (for the Conductor to commit)

P130 row:
```
| P130 | CP8 C4p-4 (owner 21:32): qualification and records of the C4p programme. MIHR eligibility from removing gains_reading_hint (P33 method): newly eligible marker_live vi +174, fr +13 (marker_live 57.71 -> 61.83 % vi, 61.15 -> 61.48 % fr); oracle-harness edits of all harness-eligible ones (vi 119 msgs/27 pages, fr 7/2): base 0 MIHR / all native by the gate, head 2/2 saves MIHR with no native fallback, oracle identical, ack vi 9.5 -> 1.6 s. env_version 5->6 with authoritative Git: 56/56 docs re-read per language each way (one-shot ~12 s, live start 16.2-16.8 s: +12.4-13.0 s over the 3.81 s restart, +9.3-9.9 s over the 6.92 s one), v5 pins refused by both renderers (BuildEnvironmentError) and recovered natively, no pin or commit lost, pages identical to a fresh build, no markers; new test_mihr_older_env_version_pins (real v5 pin; 3 mutants killed). FINDING: a generation pending at startup over a v5 receipt pin failed the durable native render twice and liveall exited; fixed in C4p-4b and corrected in C4p-4c (P131: a seed Sphinx does not use renders the fresh native build, all pages; valid seed stays durable). Real cold liveall: 26.8 s, manual_config.json current en/vi/fr, reading_hints.json 200/304, get_config, pills toggle + restart publishes with no render, clean stop. S4 tests (:kbd: colon, _hint_row delimiter), N1 privatised; docs S3 and retirement record. Accounting 579ff72ad^..e17494ad5, C4p only: production +265 physical / +39 executable / +61 AST statements / +17 declarations; JS +581, CSS -21, tests +3547, docs +8628 (1500 passed, 2 skipped, 1 xfailed; 1503 collected) | test, measurement | `cp8-analysis/c4/c4p4/` | C3f, C5b-C5k |
```

O8 (status unchanged, PARTIAL because of G-1). Replace the Evidence cell:
```
`repeatable_builder.py`, `repeatable_json.encode_reading_hints`, `reading_hints.js`; pills are browser-only since C4p-3 (4f1512040), no server pill path remains (P129, P130)
```

Q4: replace the Evidence cell. `reading_hint_metadata.py` is retired, so it is no longer evidence:
```
`reading_hints.js` with `reading_hints.json` behind `get_config`/`manual_config.json`; server mechanism retired (P129); toggle publishes with no render (P130 cold liveall)
```

## 7. Qualification of the owner's C4p lists (14:52 and 15:00)

Test files: CC = tests/build_config/test_client_config.py, BR = tests/repeatable/test_reading_hints_browser.py,
EX = tests/repeatable/test_reading_hints_export.py, SB = tests/repeatable/test_repeatable_sphinx_build.py,
ID = tests/build_config/test_sphinx_config_identity.py, H11 = tests/livehtml/test_revalidated_http11.py,
SG = tests/search/test_serving_generation.py, CP = tests/resources/test_client_configuration_publication.py.

| Requirement | Covered by |
|---|---|
| Default off | BR `test_pills_off_by_default_create_nothing_and_fetch_no_hints`; item 4 cold start (`pilling_repeatable:false`) |
| Enabled | BR `test_enabled_pills_exactly_the_recorded_occurrences_and_their_ranges`; C4p-3 browse3 (vi 5,705 / fr 417 pills) |
| Configuration change without a rebuild | CC `test_a_pilling_toggle_is_reported_in_the_client_projection_only`; CP `test_a_verified_managed_build_publishes_a_toggled_setting_without_rendering`; ID `test_pilling_repeatable_toggle_preserves_native_identity`; EX `test_a_pilling_setting_is_no_input_of_the_export`; item 4 real restart (0 files changed) |
| Git on | EX rollback/digest tests (pins restore `repeatable_reading_hints`); item 2 real runs with authoritative Git (reading_hints.json identical to a fresh build after all switches); item 1 runs (Git on, oracle identical); test_mihr_older_env_version_pins |
| Git off | EX and SB (native builds); C4p-3 compare_html (Git off) |
| Static / offline | BR `test_static_pages_read_manual_config_json`, `test_file_urls_leave_pills_off`; ID `test_static_builds_derive_manual_config_json_from_the_client_projection`, `test_only_html_builds_write_manual_config_json`; CP `test_a_managed_snapshot_publishes_the_setting` |
| Load and repeated MIHR DOM updates | BR `test_dom_replacements_reuse_the_data_and_never_nest`, `test_a_dom_replacement_with_find_and_pills_active`, `test_repeated_application_keeps_the_highlight_and_adds_nothing` |
| Missing, stale or corrupt resource | BR `test_invalid_or_stale_hints_leave_the_html_unchanged`; EX `test_a_missing_or_damaged_file_is_derived_again`, `test_a_stale_file_is_corrected_when_the_catalogue_is_stale`, `test_a_stop_before_the_catalogue_then_a_rollback_derives_the_hints_again` |
| REPEAT JSON and repeatable.po unchanged | C4p-3 compare_extra (records equal, revision line only); SB catalogue tests; EX `test_a_pilling_setting_is_no_input_of_the_derivation`; item 4 (repeatable.po bytes unchanged across toggles) |
| find-replace compatibility | REPEAT-JSON.md §2 contract (the PO format is unchanged); SB `test_vi_po_loads_with_sphinx_intl`. **Not re-run against the find-replace tool itself in C4p** (format unchanged, so not required) |
| MIHR coverage before and after the gate | §1 (this increment) |
| Server code removed | C4p-3 retired_symbol_search.txt; review §1; architecture retired-module case |
| One configuration owner | CC `test_build_config_is_the_one_owner_of_the_client_configuration`, plus negative controls for a second writer and a second reader |
| Complete client-safe retrieval | CC `test_client_document_holds_exactly_the_client_fields_and_no_server_value`, `test_negative_control_a_leaked_or_unlisted_field_is_detected` |
| One browser object | BR `test_one_configuration_request_per_page_across_components_and_tabs`; tests/repeatable/test_reading_hints_js_contract.py |
| No duplicate requests | BR `test_one_configuration_request_per_page_across_components_and_tabs`, `test_the_browser_revalidates_the_hints_and_downloads_them_only_when_changed` |
| Invalid responses | BR `test_invalid_configuration_responses_give_the_defaults`, `test_a_failed_configuration_refresh_gives_the_defaults_once` |
| Server restart and reconnect | BR `test_a_poll_mode_restart_with_another_setting_reaches_the_open_tab`, `test_a_dom_mode_restart_reloads_the_tab_which_reads_the_new_configuration`; SG `test_a_restarted_server_serves_the_rendered_hints`; item 4 |
| Multiple tabs | BR `test_one_configuration_request_per_page_across_components_and_tabs`; H11 `test_concurrent_clients_each_get_their_own_answer` |
| No disclosure of sensitive values | CC client-document tests; item 4 secret scan |
| Measured resource size | Reduced vi 168,594 B and fr 13,848 B (item 4); Full vi 2,163,390 B from the production pickle (P126). **Full Manual build measurement deferred to the authorised CP9 qualification** |
| Matching reliability | C4p-2 tables2 and C4p-3 tables (record nodes vi 1885/1885, fr 141/141 kept; losses only in the owner's 14:52 categories) |
| Performance benefit | P126 (parse 5.0 ms, lookup 14.7 ms, 304 navigation); P128 (warm export 22.5–26.2 → 0.17–0.19 ms); §1 ack times. Full Manual deferred to CP9 |
| Lost-pill count | C4p-3 tables/old_vs_new.txt (vi 236 non-record short paragraphs + 2 + 16; fr 15 + 40 + 3) |
| 15:00: plain JSON, no compression | EX canonical encoding tests; served without Content-Encoding (H11, item 4 headers) |
| 15:00: fetched only when pills are enabled | BR `test_pills_off_by_default_create_nothing_and_fetch_no_hints` |
| 15:00: same ETag and 304 when unchanged, new ETag when changed | EX `test_an_unrelated_change_keeps_the_file_and_its_etag`, `test_a_changed_hint_gets_a_new_file_and_a_new_etag`; BR revalidation test; SG `test_unchanged_hints_keep_their_etag_through_a_native_publication`; item 4 (304 and stable ETags) |
| 15:00: not rewritten for an unrelated translation or a pill-setting change | EX `test_an_unrelated_change_keeps_the_file_and_its_etag`, `test_a_pilling_setting_is_no_input_of_the_export`; item 4 |
| 15:00: consistent with the REPEAT revision and the displayed generation | SG `test_native_publication_switches_the_reading_hints_with_the_html`, `test_hints_absent_from_the_published_view_stay_absent_until_the_commit`, `test_hints_removed_by_a_native_render_are_served_until_the_commit`; EX `test_the_export_equals_the_derivation_from_the_current_records` |
| 15:00: JS reuses the data across MIHR DOM updates | BR `test_dom_replacements_reuse_the_data_and_never_nest` |
| 15:00: existing serving, caching and publication reused | H11 and CC `test_every_static_file_is_revalidated_in_native_serving`, `test_static_json_keeps_its_etag_until_rewritten` |
| Full Manual | **Deferred to the authorised CP9 qualification** (not measured here) |

**Uncovered:**
- A live test against the find-replace tool itself. The format is unchanged, so this is not required.
- The durable path for a pending generation over an older pin (§2.3; strict xfail).

## 8. Clean-up and leftovers

- The detached worktrees (item 1, item 2, and the pyright base) were removed with `git worktree remove`.
- Disposable copies kept for inspection:
  - `work/item2/rm`, `work/item2/fresh` and `work/item2/private`, the disposable environment Git store holding
    the test pins;
  - `work/item4/rm` and `work/item4/tree`;
  - `work/item5/trash/` (mutation copies);
  - `trash/item1/` (item 1 copies and the failed first attempt).
- None is a production cache. They can be moved aside once the Conductor has the evidence.
- Every catalogue in every copy is byte-equal to the original Reduced Manual. No LiveHTML process is left
  running.
