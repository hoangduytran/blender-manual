# C5 logging L3a, revision 2: pre-commit review (on origin HEAD 7d5993e13)

- **What it is:** L3a rebased from 06bb78140 onto 7d5993e13 (C5 L5), with the Conductor's ruling on review S1
  applied.
- **Earlier records:** the reviewed revision is `../L3a/`, and the review is `../L3a/review-logl3a.md` (ACCEPT,
  with S1, S2, N1 and N2).
- **Architecture review:** `../architecture-review.md`, revised for S1, S2, N1, N2 and the L3f ruling.

## 1. Complete diff read (`patch.patch`, 2 files, +113/−11)
**Rebase.** `git apply --3way` applied both files cleanly. L5 (b9ad6c901) touches neither file.

**`tools/common/scratch.py`.** It is as reviewed, except for the level:
- `import sys` is removed;
- `_logger = sphinx.util.logging.getLogger(__name__)`, which gives `sphinx.common.scratch`;
- **both records are now `_logger.info`** (S1 ruling). The per-folder record keeps `exc_info=exc`;
- the docstring says why INFO: a folder kept for the next sweep is no defect of a build, so the report never fails a
  `-W` build once the sweep runs inside Sphinx.

**`tests/test_common_scratch.py`**
- `test_a_failed_removal_is_reported_kept_and_the_sweep_goes_on` asserts two **INFO** records, through `caplog`. As
  reviewed, it compares the raw `msg % args`.
- `test_in_a_configured_process_the_report_is_a_process_log_record_with_its_traceback` (renamed from `…_warning_…`)
  asserts:
  - two `LOG_FORMAT` INFO lines at the default level, with `BF_VERBOSE` unset;
  - the traceback;
  - an empty stdout.
- **New: `test_a_sweep_failure_inside_a_sphinx_build_never_fails_dash_w`** (the S1 test, cheap at about 1 s). It is
  the reviewer's probe made into a test:
  - a one-page project whose extension runs the sweep in `build-finished`, on a folder whose removal fails
    (`chmod 0500`);
  - `python -m sphinx -W -b html` must exit 0;
  - stdout must show both messages and the `PermissionError` traceback at Sphinx's default verbosity, and no
    `WARNING`.

## 2. Inventory of additions
- One logger and one import; 2 tests added, 1 test migrated to `caplog`.
- **Architecture report** (`arch-report-l5base.txt` against `arch-report-l3a2.txt`): no PROBLEM line, and the same
  modules, edges and SCCs. The only difference is 2 lock-line numbers in `common.scratch`.
- **Import cost** (N1, `import-cost.txt`, 5 runs, cumulative `-X importtime`):

| Module | Before | After |
|---|---|---|
| `common.scratch` | about 19 ms | about 40 ms |
| `translations.mihr_repository` | about 35 ms | about 48 ms |
| `livehtml.watcher` | median 159 ms | median 157 ms (noise) |

  - `livehtml.watcher` now loads `sphinx` and `sphinx.util.logging` at import; it did not before.
  - This is accepted (L3-R6): those processes use Sphinx later anyway, and `common.po_catalog` already depends on it.
  - It is a new import cost, though not a new kind of dependency.

## 3. Nothing superseded left behind
- Both prints and `import sys` are gone.
- **`check_prints`** (the `.cursor` checker run with `--all`, absolute paths): 7d5993e13 gives 66 / 95 / 171, and
  L3a gives 66 / 93 / 171. The two WARNs removed are exactly scratch's; nothing is added.
- **N2, noted and not changed here.** Those two WARNs suggested `logging.getLogger`, which LR-1 forbids for this
  Sphinx-side module. check_prints looks only one import level deep. Check i is the authority, and the Conductor
  decides the checker fix separately.
- pyflakes is clean. No debugging statement, no commented-out code, and no added line over 120 characters.

### 3a. Code-retirement audit
```
Introduced:        common.scratch _logger (sphinx.common.scratch); 2 INFO records, the first with exc_info; a
                   configured-process subprocess test; a sphinx-build -W test with a build-finished sweep.
Superseded:        discard_abandoned_scratch's 2 print(..., file=sys.stderr) diagnostics.
Removed:           both prints and common.scratch's `import sys`.
Remains, and why:  the rest of logging L3 (../architecture-review.md): L3b (V4 fixture, V5 rule; ready), L3c, L3d,
                   L3e after the lifecycle lane's L3c-1, L3f (ruled: option (b)) after L3e. smart_mo_compile's
                   "shard diff empty" (L4-1) stays with the smart_mo_compile increment.
Temporary or experimental code remaining:  none.
Permanent behavioural coverage preserved:  yes. The sweep assertions are unchanged; added: the configured-process
                   path and the in-Sphinx -W path.
Unnecessary complexity or duplication:  none.
```

## 4. Validation (on 7d5993e13)
1. **Full suite** (`full.txt`): **1556 passed + 2 skipped = 1558 collected**. The base, 7d5993e13, collects 1556 (`base-collect.txt`), so the
   expected total is 1558 (+2 new tests). Collected must equal passed + skipped.
2. **Negative controls** (`negative-controls.txt`, `$S/cp8/logimpl/tools/nc_l3a2.zsh`, on l3a2nc = 7d5993e13 +
   patch). All 7 fail as required, and every mutation was reverted:

| NC | Mutation | Result |
|---|---|---|
| NC1 | bare stderr print | 3 tests fail |
| NC2 | `exc_info` dropped | 3 fail |
| NC3 | stdlib logger in this Sphinx-side module | check i fails (LR-1) |
| NC4a | **both records at WARNING** (the S1 hazard) | 3 fail; the `-W` test fails on rc 1 |
| NC4b | summary at DEBUG | 3 fail: hidden at the default level |
| NC4c | per-folder record at WARNING only | 3 fail |
| NC5 | summary dropped | 3 fail |

3. **Behaviour change (visible).**
   - **In a project process:** the two lines are stderr records at INFO, `time INFO process[pid]
     sphinx.common.scratch: …`, with the OSError traceback. They show by default.
   - **Inside a Sphinx build** (from L3c-2 on): Sphinx prints them at default verbosity, hides them under `-q`, and
     they never fail `-W`.
   - **Parsers:** only this test file reads the text.
4. **Callers and `-W`** (review S2). Today no caller of `discard_abandoned_scratch` runs inside a Sphinx application:
   - the `sphinx_static_assets` parent (never the `--worker`);
   - `livehtml.serving` (serve_docs);
   - `livehtml.watcher`.

   **L3c-2 is the declared dependent that puts the sweep inside Sphinx:** `index_builder.write_index` and
   `shared_assets._sync_shared_theme_static` from `build-finished`. Its precondition is S1's INFO ruling, met here and
   pinned by the `-W` test.

## 5. Independent review
The reviewer accepted L3a (`../L3a/review-logl3a.md`) and raised S1, S2, N1 and N2. They are handled as follows:
- **S1:** INFO, with a test (above).
- **S2:** recorded here (§4.4) and in L3-R2.
- **N1:** measured and recorded (§2, L3-R6).
- **N2:** noted (§3, L3-R7).

The Conductor will verify before committing.

## 6. Qualification
No Reduced Manual run is needed. The records appear only when a proven-abandoned folder cannot be removed. The two
subprocess tests cover the configured-process path and the in-Sphinx `-W` path end to end.
