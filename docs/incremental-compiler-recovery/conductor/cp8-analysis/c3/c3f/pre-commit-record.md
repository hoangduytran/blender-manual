# CP8 C3f pre-commit record (pre-commit-review §1 to §4, §3a)

Change: `phase2/patch.patch` = `git -C $S/cp8/c3f/wt3 diff c60669244` plus the new evidence files:
C3f rebased onto c60669244 (C5b, RET-5, C5 L1, L2 and their records), with the coordinator's and the
independent review's fixes (§R below). Rebase records: `rebase/rebase-record.md` (70e7c3016, wt2) and
`rebase3/rebase-record.md` (c60669244, wt3). The worktree has
nothing staged; its only untracked files are the new evidence folder
`docs/incremental-compiler-recovery/conductor/cp8-analysis/c3/c3f/` (review N2), which the Conductor
stages explicitly. One deletion: `tests/conductor/eligibility_inventory.py`. Earlier patches are kept:
`phase2/patch-f75f32827.patch` and `phase2/patch-70e7c3016.patch`. The Conductor stages explicit paths; `.cursor/`, the
owner's uncommitted files (`manual/getting_started/configuration/defaults.rst`,
`tests/po_copies/20261218_blender-manual-manual-vi.po`) and `build-managed/` are not part of it.

Decision: owner 01:23 (§Q addendum, CONDUCTOR-RESUME-PROGRAM.md), option B: retire the paragraph
table and BF_LIVEHTML_MIHR_MARKERS; markers are MIHR's only element locator; per-document native
Sphinx is the only fallback; MIHR is enabled nowhere it was off. Architecture review:
`architecture-review-c3f.md` (phase-2 addendum: migration, consumer inventory).

## §1–§2 Diff and additions

- Production (14 files under `tools/` and `build_files/`, +124/−241 after the rebase and fixes;
  `net-reduction.md` counts the pre-rebase 13 files, +112/−230). Additions: `_bounded`
  (the existing bounding loop of `marker_occurrences`, extracted unchanged so it can be unit-tested);
  docstrings; `prewarmed_sphinx` gates `warm()` on BF_LIVEHTML_MIHR (it read the retired switch).
- `tools/livehtml/watcher.py`: exactly 4 lines (import `MAX_MIHR_DOCUMENTS`; docstring line 977;
  comment line 1090; line 1091 `fits_mihr_lane = self.mihr and 1 <= len(pending) <= MAX_MIHR_DOCUMENTS`),
  listed for the coordinator's rebase onto C5b.
- Profile span renamed `validate_paragraph_table` → `validate_occurrence_table` (auditor C3F-2; no
  reader in tools, tests or conductor scripts).
- Tests: 7 new (`coverage-map.md` §F and §G); transfers listed in §E; 177 cases removed, 86 added before the rebase,
  1,514 → 1,423 collected before the rebase; at c60669244, 1,545 → 1,456 (88 added with the M9 and SF3 tests), reconciled id by id (`rebase3/removed.txt`, `rebase3/added.txt`; identical to `rebase/`).
- Architecture: `RETIRED_SYMBOLS` +9 (native_occurrences, _native_positions, render_paragraph,
  is_plain_paragraph, PARAGRAPH_PARENTS, _plain_parent, ENV_MIHR_MARKERS,
  MAX_MIHR_DOCUMENTS_MARKERS, mihr_document_limit), floor 19 (C5 L1) → 28; BF_LIVEHTML_MIHR_MARKERS on
  report-switches.md's "Retired switches (production must not read them):" line (check g).
  In `test_architecture.py` only those parts changed, plus the removal of the
  `mihr_multi_occurrences → mihr_marker_render._render` private-name exception (SF2), with
  `PRIVATE_BASELINE` lowered from 23 to 22.

## §3 Nothing superseded left behind

`grep-retired.txt`: outside the RETIRED_SYMBOLS entries, the retired names occur only in two history
sentences (`tests/README-warm-benchmark.md:166`, `tests/translations/test_mihr_bounds.py:180`); `_render` has no remaining use.
`BaseKey.PARAGRAPHS` stays: it names the receipt rows, which both locators wrote in the same format.
Reviewer-pack scripts and earlier evidence keep the old switch as history; live docs mark it retired
(report-switches.md rows 18 and 48, owner 01:23). Owner files that set the retired switch were listed,
not edited (architecture-review addendum): the Reduced Manual's synced `tools/` copy and
`~/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/run-*.sh`. With C3f they are ignored.

## §3a Seven fields

```
Introduced:                                 _bounded (extracted unchanged from marker_occurrences);
                                            the public name render_marked (was _render, SF2);
                                            7 tests (evicted-message recovery, whole-identity bound,
                                            two paragraph-table receipt upgrade tests, any-parent
                                            eligibility, the 64 limit pin (M9), the final authority
                                            check (SF3)); warm() gated on BF_LIVEHTML_MIHR.
Superseded:                                 the paragraph table (native_occurrences, _native_positions,
                                            _PARAGRAPH, render_paragraph, is_plain_paragraph,
                                            PARAGRAPH_PARENTS, _plain_parent, _markers, _eligible) and
                                            BF_LIVEHTML_MIHR_MARKERS.
Removed:                                    all of the above; ENV_MIHR_MARKERS,
                                            MAX_MIHR_DOCUMENTS_MARKERS, mihr_document_limit(); the
                                            inline= parameters of translated_paragraph/parsed_once;
                                            MultiDocumentProof.confirm's unused tree parameter (SF1);
                                            the function-level imports of mihr_marker_render and
                                            mihr_markers in mihr_multi_occurrences (SF2); three unused
                                            imports in test_mihr_authoritative_faults (N5);
                                            tests/conductor/eligibility_inventory.py; the locator
                                            parametrisation (79 cases), MarkersReconciliationTests
                                            (15 duplicates), 2 table-only tests.
Remains, and why:                           mihr_paragraph_group (marker eligibility and bounds; name
                                            kept, docstring corrected; renaming is optional per C3F-3);
                                            fragments.native_patches (DOM patches of plain <p>, used by
                                            markers); BaseKey.PARAGRAPHS and the row format (receipts in
                                            the field; no format change).
Temporary or experimental code remaining:   none.
Permanent behavioural coverage preserved:   yes. Every paragraph-table case maps to its marker twin
                                            or to the native-equality assertion of the supported path
                                            (coverage-map.md §A–§B); bounds, parent and partition
                                            source tests transferred before deletion (§E).
Unnecessary complexity or duplication:      none.
```

## §4 Validation

| Check | Result | File |
|---|---|---|
| Architecture tests (wt3) | 39 passed (35 before any rebase) | `rebase3/full-suite-wt3-c60669244.txt` |
| Architecture report (script), 4a17fe984 → wt3 (on c60669244 too) | SCCs (2)(14) before and after; runtime edges 429 → 428; top-level edges 325 → 326 (−1 for the switch read, +2 for the SF2 top-level imports); no PROBLEM line. Before the rebase: (2)(14)(4), 431 → 430 | `rebase3/arch-report-*.txt`, `acct/arch-report-*.txt` |
| Full suite, owner command, no path arguments, wt3 at c60669244 | 1,456 collected = 1,454 passed + 2 skipped (env-gated test_incremental_matrix; test_mihr_english_translated:235). Reconciled against 1,545: −177 + 88. Earlier: wt2 1,440 = 1,438 + 2 | `rebase3/full-suite-wt3-c60669244.txt`, `rebase3/rebase-record.md` |
| Post-rebase matrix subset (wt3) | c1, c6-evicted, c7, u1 → u2 + oracle identical in counts to phase 2; c8 one save declined instead of partial (timing under load 22), 9 of 9 kill points ok | `rebase3/rebase-record.md`, `q3/` |
| py_compile, changed .py files (31) | ok | — |
| pyflakes (against 70e7c3016) | no new finding; 8 base findings gone (unused `markers` fixture imports; N5's `json`, `os`, `Path`). Remaining findings are the pytest fixture-import idiom, all present at base | `static-pyflakes.txt`, `static-pyflakes-base.txt` |
| pylint -E | new only in `test_mihr_bounds.py` (E1133/E1135/E1136): pylint infers `_bounded`'s `bounded or None` return as possibly None. Not a defect: the tests assert the table's content, and a None would fail them with TypeError. Base already had the same message for the old table helper. `watcher.py:582` E0606 is pre-existing | `static-pylint-E.txt`, `static-pylint-E-base.txt` |
| Negative controls | 9 mutants, all killed. In `mut/tree`: M1–M8 (switch read, native_occurrences redefined, prefer ignored, tail dropped, no on-demand binding, plain-only, old parents, floor). In `mut9/tree`: M9 (limit 64 → 12), killed by 3 tests since the pin. SF3 protection-off control in `mut-sf3/tree`: the new test fails | `mut/results.json`, `mut9/m9-mutant.txt`, `mut-sf3/protection-off.txt` |
| Fault injection (persistence, recovery) | partition interrupt (9 kill points), maintenance interrupt (SIGKILL in repack) on C3f and on table-era stores | `qualification-report.md` items 10–11 |
| Phase-2 qualification, 15 owner items | all pass except the documented c4 harness gap F1 (c4a, c4b, c9c pass; owner and retirement condition proposed); included-file refusal has unit coverage only; rollback oracle added (N4); quiet-machine latency pending | `qualification-report.md`, `evidence/` |

## §R Rebase and review fixes (in wt2)

- **Rebase** (`rebase/rebase-record.md`, then `rebase3/rebase-record.md`): applied with `--3way`
  each time. The one conflict each time was in `test_architecture.py`, resolved by keeping both sides:
  floor 24 on C5b, then 28 on L1, whose `environment_git` entries are kept. PRIVATE_BASELINE is 22
  against L1's 23. The `watcher.py` hunks are identical to the pre-rebase patch.
- **M9**: `test_the_document_limit_is_64`, plus the document-bound tests slice by the literal 64.
  The mutant was killed in `phase2/mut9/tree` (3 failures).
- **SF1**: `confirm(builder, doc, body, page)`. `i18n_shards.handle_page` no longer passes
  `event_arg` to it. Its `event_arg is None` guard stays: it predates `confirm` (Stage 7B-04,
  79046af27) and selects pages with a doctree.
- **SF2**: top-level imports of `marked_elements` and `render_marked` (`mihr_marker_render`) and of
  the marker types (`mihr_markers`) in `mihr_multi_occurrences`.
  - `_render` is renamed to `render_marked`, and its architecture exception is removed.
  - Official report: runtime edges 428 (unchanged), top-level edges 324 → 326 (the two formerly lazy
    imports), SCCs (2)(14), no PROBLEM line.
  - The lazy import of `livehtml.fragments.native_patches` stays. It is an import from a higher
    layer (livehtml) that only browser DOM patches need, and it is outside SF2.
- **SF3**: `test_the_spliced_page_must_contain_the_body_sphinx_writes` (in
  `test_mihr_markers_native.py`).
  - Every gate before the final one passes, and the stubbed new body differs outside the marked
    element; a positive control in the same test is accepted.
  - Protection-off control in `phase2/mut-sf3/tree`, with the check replaced by `if False:`: the
    test fails (`mut-sf3/protection-off.txt`). Restored afterwards.
- **SF4** (disclosure): the migration note in `report-switches.md` and the commit message now says
  that saves of 13 to 64 pages take the MIHR lane with `SINGLE_JOB`. On refusal their native fallback
  is serial: about 11.5 s against about 7.3 s for 47 pages (P39).
  - **Why the fallback is serial.** A declined multi-document generation returns `_FAILED` from the
    warm renderer (`prewarmed_sphinx._child`: "a fresh native process repairs the entire pending
    generation"). The watcher then runs a cold `sphinx-build` with the same argv. That argv has
    `-j 1` because the save fit the MIHR lane (`watcher.py` `supported_count`).
  - **Why it cannot simply be made parallel.** That native render must still write the durable
    proof: `MIHR_DURABLE_RENDER`, and `i18n_shards`' `handle_page` wrapper with `record_html` and
    `confirm`. These wrappers run in the parent's `handle_page`. With Sphinx's parallel writer,
    `handle_page` runs in forked writer processes, so the parent would record and bind nothing.
    Making the fallback parallel therefore needs one of two things, and I added neither:
    - **(a)** a proof that survives Sphinx's parallel writer (a new mechanism); or
    - **(b)** a cold fallback for more than one page that runs `-j auto` without the durable proof
      and leaves those pages unbound. Since C3f, markers bind an unbound page on demand at its next
      save.

    Option (b) is the smaller one, but it changes what a fallback leaves behind. **Owner decision
    (04:01): option (c).** The serial native fallback and its durable proof stay, and no parallel
    proof mechanism is added during CP8. The cost is recorded as a known limitation, and a follow-up
    investigation is named in the qualification report.
- **N1**: the coverage-map citation now points to `test_mihr_markers.py`
  (`Transaction.verify`).
- **N3**: `tally.py` prints `pins n/a (none checked)` where `pins_checked` is 0. The hand-run pin
  rows `pins-u1/u3` are judged from their `maintenance-interrupt.json` (12 → 12 pins, 4 kills, ok).
- **N4**: rollback oracle added (`memx/u3o/`, identical to native). See qualification item 11.
- **N5**: removed `json`, `os` and `Path` at module level only; the worker scripts' own imports stay.
- **N6**: `_bounded_pool`'s docstring states the exception: a generation of more than 12 pages
  keeps all its own pages.
- **N7**: F1's owner (the Conductor, as harness owner) and retirement condition (expected tokens
  counted per message across all pages) are confirmed by the Conductor.
- **N2**: evidence under `cp8-analysis/c3/c3f/` (`README.md` there maps the files).

## §5 Independent review

C3f retires an owner (the paragraph-table locator) and a switch; the persisted format is unchanged.
The standing auditor reviewed the WIP (c3f-wip-audit-0140, round 43). The independent review
(`$S/cp8/review-c3f.md`) accepts it after fixes. SF1 to SF4 and N1 to N7 are addressed in §R; N8
(copy the review into `tests/project_files/audits/`) is for the Conductor.

## Open observations (not blockers found by this gate)

- Launcher peak RSS (coordinator item 3): isolated as run-to-run variability
  (`memx/report.md`). Not open.
- Latency on a quiet machine: measured in the 04:00 quiet window (qualification report §13).
  Single paragraph: no difference from the paragraph table. Glossary: +50 ms at p50, from on-demand
  binding. Not open.
- SF4: owner chose option (c) at 04:01. It is a known limitation, with a follow-up investigation named.
