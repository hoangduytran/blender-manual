# Independent review: C5 logging L3f (Conductor rulings 1–3 on LOG-2, the renderer report and N5)

## What was reviewed
- **L3f:** `L3/L3f/patch.patch`, sha256 `d985dac3d94b…`. It is stacked on L3e, `L3/L3e/patch.patch`, sha256
  `45e01a3cb8b7…`. Both hashes match the brief.
- **Worktree:** fresh at `$S/cp8/l3f-review/wt`, on origin 0639a9e6f, which already has L3c and L3d. I applied L3e
  then L3f with `git apply --3way`. Every file applied cleanly. I did not use `git stash`. The worktree is removed
  after the review.

## Verdict: accept
There is one should-fix item (S1, a test gap) and four notes. None of them blocks the commit.

## 1. Contract consumers
- **Where I searched:**
  - code (`*.py`, `*.sh`, `*.zsh`, Makefiles, `*.bat`): `tools`, `tests` (soak, acceptance, benchmark and `manual_*`
    scripts), `build_files` and `manual/conf.py`;
  - the find-replace repo, read only.
- **What I searched for:** "Git unavailable", "SEARCH unchanged", "SEARCH inputs", `UNCHANGED_INDEX_MESSAGE` and
  `"SEARCH `.
- **"environment Git unavailable":**
  - The only reader is `tests/conductor/soak.py:431`. It does an unanchored substring test, `'environment Git
    unavailable' in log`.
  - The soak starts the server with `stderr=subprocess.STDOUT`, so it reads both channels merged.
  - The new single stdout line still contains the substring, so the soak's reading is unchanged.
  - The renderer's report now goes to stderr through the process handler. It reaches the same merged log and still
    matches, as the renderer's stdout print did before. The soak's `unavailable` flag therefore keeps its meaning.
  - The find-replace repo has no match.
- **`report_bootstrap_failure`:**
  - Its only caller is `environment_authority.bootstrap`, which runs in the LiveHTML watcher process
    (`watcher.py:265/1229/1652/1673`). It is never called inside Sphinx.
  - `check_prints` classes `environment_authority` as "imported inside Sphinx (by `manual/conf.py`)". The single
    print is marked `# stdout-contract` and reported as legitimate, so the classification has no bearing on it.
- **SEARCH lines:**
  - No code reads them. The only hits are historical evidence logs under `docs/…/reviewer-pack/data` and
    `cp8-analysis/*/evidence`. Those are data, not parsers.
  - Where the lines go now:
    - CLI (`index_builder --compiled`, configured): stderr, as `LOG_FORMAT` INFO records on
      `sphinx.search.index_builder`. They are visible because `sphinx.search` is an INFO twin.
    - Inside a Sphinx process: they go through Sphinx's status stream.
  - The find-replace repo has no match.

## 2. The renderer's logger and LR-1
- **LR-1 is applied correctly.**
  - `prewarmed_sphinx` is not in the Sphinx import closure. `check_prints`, run from the worktree root, classes its
    prints as "CLI output".
  - Its `__main__` calls `configure_process_logging()` before any Sphinx object exists.
  - A stdlib logger named `translations.prewarmed_sphinx` propagates to the root's owned handler. Sphinx's handlers
    (`WarningStreamHandler`, the `-W` filter) are on the non-propagating `sphinx` logger, which this record never
    reaches.
- **Probe** (`configure_process_logging()`, then `Sphinx(..., warningiserror=True)`):
  - I emitted the WARNING through `logging.getLogger('translations.prewarmed_sphinx')` three times:
    - after the app was created;
    - in `builder-inited`;
    - in `env-updated`.
  - Result after `app.build()`: `statuscode 0`, `_warncount 0`, and Sphinx's warning stream was empty.
  - All three records appeared on stderr in `LOG_FORMAT`, with their exception.
  - So the new WARNING cannot count as a Sphinx warning under `-W`.
- **Timing:** in `_work` the report is emitted before the Sphinx application is created, so even in the wrong
  namespace it would come before Sphinx's handlers. LR-1 is still what keeps the record out of Sphinx's stream for
  any later report. See N1 for the guard.

## 3. STAGE7
- `heading_cache.py:173` still prints `'STAGE7 search_sections ' + json.dumps(metrics)` to stdout. L3f does not
  touch it.
- The new test, `test_search_reports_its_inputs_and_an_unchanged_index_as_info_records_not_stdout`, asserts that no
  `"SEARCH "` text reaches stdout. It does **not** assert that the STAGE7 line is there.
  - The CLI test (`test_search_invalidation_native.py:64-65`) asserts `'"scanned": 1'` and
    `'"full_metadata_scan": false'` in the CLI's stdout. That holds the channel: my M6, which moves the line to a
    logger, is killed.
  - Nothing holds the prefix that `tests/manual_acceptance_metrics.py:31-32` parses, `STAGE7 search_sections `. My
    M7, which renames the prefix, survives. This is S1.

## 4. Negative controls and mutants
These ran in the worktree, with reference copies of every changed file plus `heading_cache.py`. Every mutation was
reverted, and no unstaged diff was left.

### The author's 9 controls: all fail as recorded

| NC | Mutation | Result |
|---|---|---|
| NC1 | stderr copy restored | 6 failed |
| NC2 | severity dropped from the line | 6 failed |
| NC3 | contract line removed | 6 failed |
| NC4 | levels swapped | 6 failed |
| NC5 | renderer report removed | 1 failed |
| NC6 | renderer report without its exception | 1 failed |
| NC7 | renderer report back to `print` | 1 failed |
| NC8 | a SEARCH line back to `print` | 1 failed |
| NC9 | unchanged-index line at DEBUG | 1 failed |

### My mutants

| # | Mutation | Result |
|---|---|---|
| M1 | contract line printed to stderr | killed (6) |
| M2 | contract text reworded ("not available"), which breaks the soak substring | killed (6) |
| M3 | renderer `_logger` through `sphinx.util.logging.getLogger` (an LR-1 violation) | **survives** (N1) |
| M4 | renderer report at ERROR | killed |
| M5 | an `index_builder` SEARCH line on a stdlib logger (LR-1 in a Sphinx-side module) | killed (test and check i) |
| M6 | STAGE7 line moved to a logger | killed (CLI test) |
| M7 | STAGE7 prefix renamed | **survives** (S1) |
| M8 | "SEARCH inputs parsed from PO" at DEBUG | **survives** (N2) |
| M9 | `# stdout-contract` marker removed | survives pytest (N3) |
| M10 | the first UNCHANGED line back to `print` | killed |

### S1 (should-fix): pin the STAGE7 prefix
- `manual_acceptance_metrics` parses the prefix, but no automated test holds it.
- **Fix:** add `self.assertIn('STAGE7 search_sections ', log)` next to `test_search_invalidation_native.py:64`.
  Alternatively, assert in the new SEARCH test that its captured stdout contains the line, if that call scans.
- Without this, the claim that the new SEARCH test holds STAGE7 in place is only half true: it keeps SEARCH text out
  of stdout, but nothing guards the contract line itself.

## 5. Full suite, `check_prints`, architecture report
- **Full suite** in the worktree, with the standard command from the worktree root (`$S/cp8/l3f-review/full-l3f.txt`):

| | Value |
|---|---|
| Start | 10:01:41, `vm.loadavg` `{ 1.94 9.87 19.35 }`: 5-minute **9.87** (I waited for it to drop below 10) |
| End | 10:09:23, `{ 31.43 32.11 27.40 }`: other lanes started during the run |
| Result | **1635 passed, 2 skipped, 50 subtests passed, rc 0**, 462 s |
| Collected | **1637**, as expected |

  The skips are the usual two.
- **`check_prints`** (`--all tools build_files`, run with cwd = the worktree root, as V1 of the L3c review requires):
  - **0 ERROR / 81 WARN / 172 legitimate.**
  - The author's root record is 0 / 83 / 172. The 2 WARNs in it that are not in mine are `livehtml/watcher.py`
    prints, which L3d, already in origin 0639a9e6f, removes. They come from the base, not from L3f.
  - From L3e to L3f:
    - `index_builder`'s 4 Sphinx-side ERRORs are gone;
    - `environment_authority` loses 2 WARNs: the stderr print and the bare stdout print become one marked contract
      line.
    - Nothing is added.
- **Architecture report:** rc 0, no PROBLEM line, 131 modules, 451 runtime edges.

## 6. Notes
- **N1. M3 survives: nothing pins the renderer logger's namespace.**
  - The test reads `prewarmed_sphinx._logger.name`, so it follows whatever logger is used.
  - Check i does not forbid the Sphinx adapter in a non-Sphinx module.
  - Today's harm is nil, because the report precedes the app. But the logger is module-level, and a later report
    through `sphinx.*` in a renderer with a live app would hit Sphinx's `-W` stream.
  - **Fix:** one assertion, `prewarmed_sphinx._logger.name == 'translations.prewarmed_sphinx'`, or a check-i rule
    for modules outside the closure. Either kills M3.
- **N2.** The "parsed from PO (compiler projection unavailable)" branch has no level test (M8). Its sibling is
  covered, so this is low value.
- **N3.** The `# stdout-contract` marker is enforced only by `check_prints` (`.cursor`), not by pytest (M9). This is
  acceptable while `check_prints` is a gate. Record that it is.
- **N4. Visible change.** The ERROR/WARNING line now appears once, on stdout, where before there was a stderr copy
  plus a bare stdout line. A terminal user sees one line instead of two. The accepted duplicate on the common path is
  the renderer's WARNING with a traceback, on stderr, in the same merged log. It is intended (ruling 2), and the
  module comment documents it.

---

## Verification of fixes (revision 2)

**Verdict: accept.** S1, N1 and N2 are fixed, and the `check_prints` record is corrected. One records point is open:
the mirror is stale (below).

### Patch identity
- **What I verified:** the master copy `$S/cp8/logimpl/L3/L3f/patch.patch`, sha256
  `907c7df92a1a4b57e9e3e71cb3b4d7736b11fc4c531571a774d59aaa74f9969f` (written 10:11).
- **The mirror is stale.** At the time of review, `tests/project_files/c5-logging/L3/L3f/patch.patch` still has the
  revision-1 sha256 `d985dac3…`. It must be refreshed. Then check that it hashes to `907c7df9…` and that this matches
  the sha the author reports.
- **Stack:** fresh worktree `$S/cp8/l3f-review/v2` at 0639a9e6f. I applied F2 (`F2/patch.patch`, sha256
  `813f16fd…`), then L3e r2 (`fa6d4169…`, matching the brief), then L3f r2, each with `git apply --3way`. All
  applied cleanly.
- **What changed from revision 1:** only tests.
  - S1: `self.assertIn('STAGE7 search_sections ', log)` in the CLI test.
  - N1: a new test asserting that `prewarmed_sphinx._logger` is a `logging.Logger` named
    `translations.prewarmed_sphinx`.
  - N2: a new test, `test_search_inputs_parsed_from_po_are_an_info_record`, which unlinks the compiler projection so
    the PO is parsed.
  - The production diff is unchanged.

### Mutants rerun (all 19, on v2)
Each mutation was reverted from reference copies, and the tree equals the index afterwards.

| Item | Status | What kills it |
|---|---|---|
| NC1–NC9 | all killed | — |
| M1, M2, M4, M5, M6, M10 | killed | — |
| **M3** (renderer logger through the Sphinx adapter) | **now killed** | `test_the_renderer_logs_through_the_standard_library_not_sphinx`: `'sphinx.translations.prewarmed_sphinx' != 'translations.prewarmed_sphinx'` |
| **M7** (STAGE7 prefix renamed) | **now killed** | the CLI test: `'STAGE7 search_sections ' not found in 'STAGE7 sections {...}'` |
| **M8** ("parsed from PO" at DEBUG) | **now killed** | `test_search_inputs_parsed_from_po_are_an_info_record`, and also `test_watcher_children_publish_an_rst_edit_and_restore_with_unchanged_po` |
| M9 (marker removed) | survives pytest, as accepted in N3 | `check_prints` is the gate |

### `check_prints` and the architecture report (from the worktree root)
- **`check_prints --all tools build_files`:** 0 ERROR / 81 WARN / 172 legitimate. This matches the corrected record.
- **Architecture report:** rc 0, no PROBLEM line, 131 modules, 451 runtime edges.

### Full suite: `$S/cp8/run-suite.sh v2 …/full-v2.txt`, the serialised runner gated on load
- Header: HEAD 0639a9e6f (with the three patches applied), start 10:54, load 6.29 / **6.83** / 11.05.
- **1646 collected.** That is 1642 plus L3f's 4 tests: 2 from revision 1 and the 2 new N1 and N2 tests.
- **1644 passed, 2 skipped, 50 subtests passed, exit 0**, 207.95 s. The skips are the usual two.
- End 10:57, load 5.39 / 6.05 / 9.78.
