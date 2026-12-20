# M10 (C5z docs reconciliation): pre-commit review

Base: `0e105b8bc` (code `fe364f92b`). Worktree `scratchpad/cp8/m10/wt`. Patch `scratchpad/cp8/m10/patch.patch`.
The diff covers 18 files, all documentation or recorded data: 15 modified, 3 added, +507/−11 lines.
`git diff --check` is clean.

## 1. Diff read in full; explicit paths (files.txt)

The patch changes no `.py`, test, `.cursor/`, `defaults.rst`, `tests/po_copies`, `tests/po_db` or `build-managed/`
file. It leaves alone the files the parallel lane is editing (`test_architecture.py`, `test_profile_patch_targets.py`,
`mihr_english.py`, `test_catalogue_capture.py`, `test_watcher.py`) and the C5J doc.

## 2. Additions

| Item | Why necessary | Why no existing one serves |
|---|---|---|
| `cp8-analysis/report-cycles-fe364f92b.md` | The checklist M10 row requires a graph report after C5 | Historical reports are not overwritten. It uses the same format as `report-cycles-ab537aa5.md` |
| `cp8-analysis/cycles-fe364f92b.txt` | Raw output of the committed generator, so the figures can be reproduced | Same pattern as `cycles-ab537aa5.txt` |
| `cp8-analysis/fe364f92b.json` | Metrics for the §5 comparison row | Same kind as `<rev>.json`, from `code-metrics.py` |
| §5 in `report-switches.md` and in `CODE-CONSOLIDATION-REPORT.md` | Post-M4 state; sections 1 to 4 are kept | These are the living documents |
| `### Modes` in `tools/INCREMENTAL_MANUAL.md` | The user guide did not describe the three modes or the MIHR switch | — |
| One "Retired switches" line | M4B-DOC: check g still counted two switches that C1 removed as documented | Check g reads only these lines |

There is no new switch, persisted field, dependency, recovery mechanism, module or function.

## 3. Nothing superseded left behind; 3a assessment

- Obsolete documentation that describes retired mechanisms is marked superseded and not deleted, because
  historical evidence must be preserved. The living descriptions (INCREMENTAL_MANUAL, report-switches §5,
  CODE-CONSOLIDATION §5) now match the code.
- `git grep` at `fe364f92b` confirms that production reads neither newly retired switch.
- Not changed, and reported to the Conductor: evidence scripts still export retired switches
  (`reviewer-pack/scripts/run-english.sh`, `run-find-oracle.sh`, `run-measure.sh`, `c4p4` env scripts). The
  `launcher.main` docstring names `BF_BUILD_ROOT` where the code reads `BUILDDIR`, and fixing that is a code change.

The seven fields are in `commit-message.txt`; `check-commit-fields.py` printed `ok`.

## 4. Validation (each under `run-locked.sh build`)

1. `tests/architecture/test_architecture.py` in the worktree with the edits applied: **60 passed** (`gen/arch-run.txt`,
   HEAD `0e105b8bc`). `test_graph_is_complete` still holds: 42 documented switches, more than 40.
2. Negative control `gen/nc/control.py` (`gen/nc/control.txt`). A tree whose production reads both names: with the
   M10 inventory, check g reports 2 problems, both "is retired". With the HEAD inventory it reports none, which is
   the M4B-DOC gap.
3. Generator runs: `gen/graph-fe364f92b.txt` (exit 0; `report()` printed no runtime SCC and no PROBLEM line) and
   `gen/metrics-run.txt` (exit 0).

## 5. Independent review

The patch is documentation only, with no change to architecture, persistence, concurrency or recovery. An
independent review is not required by the skill. The checklist asks for an auditor check of the reconciled docs
commit.

## 7. Report

- Production lines added / removed: 0 / 0.
- Cycle change: none. The report records that no runtime SCC remains.
- New switches: none. 2 retired names are now listed as retired.
- Test coverage change: none.
- Remaining limitations: no test pins the two new names, because the test file belongs to the parallel lane.
  Suggested: a `test_g_the_c1_switches_are_retired` like the `test_g_the_c5c_*` tests.
