# C5 logging L3f: pre-commit review

## Revision 5: re-stacked on e980f5a5c + L3e r5 (patch byte-identical to revision 4)
- **Negative controls:** unchanged since revision 4 (12 of 12). The code under them is unchanged.
- **Collected:** 1676. **Architecture report:** no PROBLEM line.
- **check_prints (auditor R78-2).** All four increments were rescanned with one checker,
  `.cursor/skills/translation-workflow/check_prints.py`, from the main checkout. `../check_prints_record.zsh` writes
  a header into each record: root, HEAD, uncommitted count and the checker's sha256. Each scan ran from the
  worktree root with explicit paths `tools build_files manual/conf.py`.

  | Tree (worktree) | Record | ERROR | WARN | legitimate |
  |---|---|---|---|---|
  | e980f5a5c, clean (`basee980`) | `L3e/check_prints-base-e980f5a5c.txt` | 28 | 83 | 172 |
  | + L3e (`e6`) | `L3e/check_prints-L3e.txt` | 4 | 83 | 172 |
  | + L3f (`f5`) | `L3f/check_prints-L3f.txt` | 0 | 81 | 172 |
  | + LOG-CHK (`chk4`) | `LOG-CHK/check_prints-LOG-CHK.txt` | 0 | 81 | 172 |
  | + L3g (`g4`) | `L3g/check_prints-L3g.txt` | 0 | 81 | 172 |

  **Why the reviewer saw 28/83/172 on the stack.** With no path arguments, the checker scans its defaults under
  its own repository, which `_find_repo_root(Path(__file__))` resolves to the main checkout, whatever the working
  directory. So the run scanned the main checkout at e980f5a5c, which is the base.
  - `L3g/check_prints-L3g-checker-defaults.txt` (run in `g4` without paths) and
    `L3g/check_prints-main-checkout-defaults.txt` are identical to the clean-base scan, apart from the path
    prefix.
  - The 28 errors are the base's: in `serve_docs`, the `debug_log` definition and its 23 calls (24), which L3e
    retires; and `index_builder`'s 4 prints, which L3f converts. This confirms the auditor's reading. None is
    a real error in the stack.
  - **A caveat for every run:** the checker always computes the Sphinx side from its own repository's
    `manual/conf.py` import closure, not from the scanned tree's. Here the two have the same code tree (e980f5a5c).
  - My earlier records passed `conf.py`, which does not exist at the root and was silently skipped. The figures
    are the same with `manual/conf.py`.


## Revision 4: rebased onto 9aa951936 (L3c-3) + L3e r4 (offsets only)
- The patch applies to 9aa951936 + L3e r4 without conflict (first done on 0ab5f056d, which has the same code tree).
  It is regenerated in `l3f4` (6 files, +133/−16), with the same hunks as revision 3.
- **Negative controls:** 12 of 12 fail again. Focused tests: 84 passed, including `test_prewarmed_sphinx`, which
  C5e-1 changed.
- **check_prints:** 0/81/172. **Architecture report:** no PROBLEM line. **Collected:** 1676 = 1672 + 4.
- **Full suite:** the Conductor runs the exact-commit suite. Revision 3's run is in `full.txt` (1652 + 2 = 1654 on
  5260af70e).

## Revision 3: rebased onto 5260af70e (F2 committed) + L3e revision 3
- **Base:** 5260af70e + L3e r3 (`../L3e/patch.patch`, staged in `l3f3`). `patch.patch` is the L3f diff alone (6 files,
  +133/−16). Only the hunk offsets in `tools/search/index_builder.py` changed: L3c-2 (60780cfae) added lines above
  them. The code and tests are those of revision 2, which `review-logl3f.md` accepted.
- **Negative controls:** 12 of 12 fail again, on `l3f3nc`, and every mutation was reverted.
- **Focused tests:** 28 passed, including `tests/search/test_index_stage_lifecycle.py` from L3c-2.
- **check_prints:** 0/81/172 on `l3f3`. **Architecture report:** no PROBLEM line.
- **Full suite:** through `run-suite.sh`; see §4. Revision 2's run was never completed: it was queued, then stopped
  for this rebase.

## Revision 2: re-stacked on 0639a9e6f + F2 + L3e (revision 2), with the review's fixes (`review-logl3f.md`: accepted)
- **Base now:** 0639a9e6f + F2 (`../F2/patch.patch`) + L3e revision 2 (`../L3e/patch.patch`), both staged in
  `l3f2`.
  - The revision 1 patch applied unchanged.
  - `patch.patch` (6 files, +133/−16) is the L3f diff alone.
- **S1:** `test_watcher_children_publish_an_rst_edit_and_restore_with_unchanged_po` asserts
  `'STAGE7 search_sections '` in the index CLI's stdout, next to `"scanned": 1`. NC10 (review M7: the prefix
  renamed in `heading_cache.py`) fails it.
- **N1:** a new test asserts that `prewarmed_sphinx._logger` is a stdlib `logging.Logger` named
  `translations.prewarmed_sphinx`. NC11 (review M3: the Sphinx adapter) fails it. LOG-CHK will add the general
  check-i rule (no Sphinx logger outside conf's import closure; L3d N1).
- **N2:** a new test, `test_search_inputs_parsed_from_po_are_an_info_record`, removes the compiler cache, so the PO
  itself is parsed, and pins "SEARCH inputs parsed from PO (compiler projection unavailable)" at INFO, with no SEARCH
  text on stdout. NC12 (review M8: DEBUG) fails it.
- **N3**, recorded: the `# stdout-contract` marker is enforced only by `check_prints` (in `.cursor`), not by pytest.
  Removing it (review M9) survives pytest. This is acceptable while `check_prints` remains a pre-commit gate.
- **N4**, recorded, a visible change: the environment-Git failure now appears once, as one stdout line. Before, it
  appeared as a stderr copy plus a bare stdout line, so a terminal user now sees one line instead of two. The
  renderer's WARNING with its traceback, on stderr, is the accepted duplicate (ruling 2), and the module comment
  documents it.
- **check_prints correction** (from the worktree root; `check_prints-root-l3f2.txt`):

  | Tree | ERROR | WARN | legitimate |
  |---|---|---|---|
  | 0639a9e6f | 28 | 83 | 172 |
  | + F2 + L3e | 4 | 83 | 172 |
  | **+ L3f** | **0** | **81** | **172** |

  - The 83 in revision 1's L3f row was measured on d8c2bdacb, which still had the 2 `livehtml/watcher.py` prints
    that L3d removes. On top of 0639a9e6f, L3f gives 81, as the reviewer found.
  - The 0639a9e6f row is 83, not 81, because the 2 `environment_authority` WARNs are still there; L3f removes them.
  - With or without `conf.py` in the arguments, the figures are the same.
- **Negative controls:** 12 of 12 fail as required (NC1–NC9 as in revision 1, plus NC10–NC12), and every mutation
  was reverted (`negative-controls.txt`, `nc_l3f.zsh`).
- **Full suite:** see §4.

## Revision 1 (below)

- **Architecture:** `architecture-review.md` in this folder, written before the code, with its addendum for the
  Conductor's three rulings, which arrived before the code was finished.
- **Base:** d8c2bdacb + L3c (`../L3c/patch.patch`, bc72eb2d…) + L3e (`../L3e/patch.patch`, 45e01a3c…), both staged.
  `patch.patch` is the L3f diff alone.
  - Commit order: L3c, L3d, L3e, then L3f. L3f shares no file with L3d.
  - L3c is now committed locally as 309f32968. Its tree should equal the staged L3c patch; I did not re-base onto
    the commit.

## 1. Complete diff read (`patch.patch`, 6 files, +106/−16)
**`tools/translations/environment_authority.py`: `report_bootstrap_failure`, LOG-2, ruling (b) with the severity**
- The two prints (`LEVEL: message` to stderr, bare `message` to stdout) become one stdout line:
  `print(f'{level}: {message}', flush=True)  # stdout-contract: tests/conductor/soak.py:431`.
- The docstring names the consumer and the ruling.
- The authoritative-startup raise is unchanged. `sys` is still used elsewhere in the module.

**`tools/translations/prewarmed_sphinx.py`: ruling 2, no silent loss**
- `import logging`. `_logger = logging.getLogger(__name__)` with a comment: not Sphinx side, LR-1; records go to the
  process handler, not through Sphinx's warning stream.
- `:589`'s print becomes `_logger.warning('LiveHTML environment Git unavailable for %s: %s', code, exc,
  exc_info=exc)`, with a comment that it is a known, accepted duplicate in the common path and the only report
  under a receipt pin.
- Nothing is edited in `:44–45` (C5e-1).

**`tools/search/index_builder.py`: N5**
- `print(UNCHANGED_INDEX_MESSAGE)` ×2, "SEARCH inputs parsed from PO …" and "SEARCH inputs reused from compiler"
  become `_logger.info(…)` on the module's existing Sphinx adapter.
- The constant stays.

**Tests**
- **`test_environment_git_startup.py`:**
  - the authoritative-after-startup case gives exactly `ERROR: … fr: disk full\n` on stdout and an empty stderr;
  - the mirror case (both stages) gives exactly `WARNING: … vi: fast-import failed\n` and an empty stderr, and
    the soak's substring is present;
  - the two Git-backed upkeep tests read stdout and assert an empty stderr.
  - Both levels are pinned.
- **`test_prewarmed_environment_git_report.py`** (new, 1 test): `_work('vi', None)` runs with stubbed collaborators
  (`MultiLanguageBuildConfig.from_json`, `managed_root`, `ShardRunConfig.from_build_config`, an unusable
  `environment_git.for_language`). It is stopped by the next step, `read_pin`. It asserts exactly one WARNING record
  on the module's logger, with the text and `exc_info` of the raised error.
- **`test_search_invalidation_native.py`** (1 new test): two in-process `build_compiled_index` calls, on a fresh
  compile and then with nothing changed.
  - They give INFO "SEARCH inputs reused from compiler", then INFO `UNCHANGED_INDEX_MESSAGE`, on the index_builder
    logger. The test reads the raw `msg`, because of the translation lesson from L3a.
  - No "SEARCH " text reaches stdout, which keeps its `STAGE7 search_sections` contract line.

## 2. Inventory of additions
- **Architecture report:** identical to the base (`arch-report-base-l3e.txt` against `arch-report-l3f.txt`).
- **Consumers:**
  - "Git unavailable": `soak.py:431` only, an unanchored substring match.
  - The SEARCH lines: none in code. They appear only in archived evidence under `docs/…/reviewer-pack/data/`.

## 3. Nothing superseded left behind
**check_prints, run from the worktree root** (reviewer V1; output in `check_prints-root-*.txt`):

| Tree | ERROR | WARN | legitimate |
|---|---|---|---|
| L3c (`l3c2`) | 28 | 85 | 172 |
| L3e (`l3e`), the base | 4 | 85 | 172 |
| **L3f** | **0** | **83** | **172** |

- The 4 errors were `index_builder`'s prints (N5).
- The 2 WARNs were `environment_authority`'s two prints. One is now a marked contract, which the checker classes as
  "stdout contract (marked)".
- `prewarmed_sphinx`'s "CLI output" line went.
- **Corrections to my earlier records (V1):** my L3c, L3d and L3e figures were taken from another working directory,
  where the checker does not classify the Sphinx side. From the root:
  - L3c: 70 → 28 (not 66 → 24);
  - L3d: 70/85 → 70/83;
  - L3e: 28 → 4 (not 24 → 0).
  - The deltas were right; the absolute counts were not. Each folder now carries `check_prints-root-*.txt` and a
    note.
- pyflakes is clean, and no added line is over 120 characters.

### 3a. Code-retirement audit
```
Introduced:        the single stdout contract line "<LEVEL>: <message>" (# stdout-contract, soak.py:431);
                   prewarmed_sphinx's stdlib logger and its WARNING record with exc_info; index_builder's four INFO
                   records; tests/translations/test_prewarmed_environment_git_report.py (1 test); 1 test in
                   test_search_invalidation_native.py; exact-line assertions in test_environment_git_startup.py.
Superseded:        LOG-2's stderr copy and bare stdout copy; prewarmed_sphinx's print; index_builder's four prints.
Removed:           the stderr print in report_bootstrap_failure (the bare stdout print became the one line);
                   the print at prewarmed_sphinx.py:589 (now a record); 4 prints in index_builder.
Remains, and why:  the renderer's record duplicates the watcher's line in the common path: known and accepted
                   (Conductor ruling 2), since under a receipt pin it is the only report. Migrating the soak
                   consumer from the contract line to a record is a later increment.
Temporary or experimental code remaining:  none.
Permanent behavioural coverage preserved:  yes; added: both levels as one stdout line with an empty stderr, the
                   renderer's WARNING with its exception, and the SEARCH lines as INFO records.
Unnecessary complexity or duplication:  reduced: LOG-2's three prints become one line plus one renderer record.
```

## 4. Validation
1. **Full suite, revision 3** (`full.txt`, run by `$S/cp8/run-suite.sh`): **1652 passed + 2 skipped = 1654 collected**, exit 0, on 5260af70e + L3e r3 (10 uncommitted paths, the two patches); 1650 + 4 new tests.
   - Revision 1, on d8c2bdacb + L3c + L3e: 1624 passed + 2 skipped = 1626, exit 0 (`full-on-d8c2bdacb.txt`).
   Revision 1, as first recorded: **Full suite** (now `full-on-d8c2bdacb.txt`; complete output, with `uptime` before and after): **run 2: 1624 passed + 2 skipped = 1626
   collected**, exit 0, in 456 s. The base (d8c2bdacb + L3c + L3e) collects 1624 (`base-collect.txt`); the 2 new
   tests account for the difference. The 5-minute load was 9.94 at the start and 51.16 at the end, because other
   lanes' runs started during it.
   - **Run 1** (`full-run1-timing.txt`, complete output) gave 1 failed + 1623 passed. The failure was
     `ArchitectureTests.test_runs_quickly`: 5.63 s against a limit of 5.0, with the 1-minute load at 41 by the end.
     That is a timing test, and L3f adds no module edge (the architecture report is identical).
   - The architecture tests alone, rerun right after (`architecture-rerun.txt`): 50 passed.
   - R66-1 (990e5614a, in the committed L3c's history) speeds up that very check.
2. **Negative controls** (`negative-controls.txt`, with the complete pytest output of each; `nc_l3f.zsh`; on l3fnc =
   base + this patch). All 9 fail as required, and every mutation was reverted:

| NC | Mutation | Fails |
|---|---|---|
| NC1 | the stderr copy restored | the 6 tests that read the line |
| NC2 | the severity dropped from the contract line | the same 6 |
| NC3 | the contract line removed | the same 6 |
| NC4 | the levels swapped | the same 6 |
| NC5 | the renderer report removed | the renderer test |
| NC6 | the renderer report without `exc_info` | the renderer test |
| NC7 | the renderer report back to `print` | the renderer test |
| NC8 | an index_builder line back to `print` | the SEARCH test |
| NC9 | the unchanged-index line at DEBUG | the SEARCH test |

3. **Qualification.** No Reduced Manual run.
   - The changes touch failure paths (LOG-2), plus 1–2 INFO lines per search-index child run.
   - The soak's reading is pinned by the substring assertion.

## 5. Independent review
Due before commit. Points to check:
- the contract line and its consumer;
- that no anchored reader exists;
- the renderer record's channel: it must not reach Sphinx's warning stream;
- the N5 channel change, stdout to stderr, in the search child;
- that nothing touches `prewarmed_sphinx:44–45`.

## 6. Applies to the committed L3c
L3c is committed as 309f32968, on top of R66-1 (990e5614a, which refactors `test_architecture.py`'s graph walk) and
PE-1 (ae01872e9). In a scratch worktree at 309f32968, `git apply --check` succeeds in turn for:
- L3e's patch;
- L3f's patch, after L3e;
- L3d's patch.

None of these files carries an R66-1 or PE-1 hunk that conflicts. The suites in these records ran on the
d8c2bdacb-based stack, so the exact-commit suites remain the Conductor's.
