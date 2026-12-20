# CP8 RC-6: the opt-in integration matrix on a disposable Reduced Manual clone (owner approval 2026-12-20 13:07)

- **Base:** a0e684815. Worktree `$S/cp8/c5l/RC6/wt`.
- **Patch:** `patch-a0e684815.patch`, sha256 14f83d57821c959e5f7ddee7a309dd6349e0c8de2a0dd40e2ea5f4ca5a0c360f. One file, `tests/build_config/test_incremental_matrix.py`, +20/−3.
- **Change:** two optional test variables.
  - `BLENDER_MANUAL_MATRIX_ROOT` defaults to this checkout. `BLENDER_MANUAL_MATRIX_PROBE` is relative to the
    root and defaults to the Full Manual probe.
  - The run-3 edited page is derived from the probe: its path below the nearest folder holding `conf.py`. The
    derived default equals the old literal `render/color_management/system_configuration.html`, which was checked.
  - All assertions are unchanged. This is not a production switch: only the opt-in test reads them.

## Run (`matrix.txt`, under `run-locked.sh build`)

- **Clone:** `$S/cp8/c5l/RC6/rm`, a fresh copy of the Reduced Manual fixture (without its build folder).
  - Synced from `RC6/wt`. `fixture.py verify`: ok. `production_commit` a0e684815. No Git HEAD of its own: the
    clone is a fixture tree, not a repository.
- **Probe:** `tests/manual/addons/scene_gltf2.rst`, sha256 5a50ba21f625d198b9b2d542d539164976cd862a2999822d955ab8a7f654b6ae
  before the run, after the run and after the controls.
- **Result:** run1 fresh 2 s, run2 identical 1 s, run3 one edit 1 s, run4 `BF_CHECK_REPEATABLE=0` 1 s. **1 passed.**
  - Output: 56 doctrees and 59 HTML pages (56 + 404, genindex, search) in the test's own build root.
- No original RST or PO file was touched, in the repository or the Reduced Manual master. Only the disposable
  clone's probe was edited, and it was restored byte for byte.

## Coverage differences from the Full Manual matrix

- Scale: 56 documents instead of about 2295. Run 1 takes seconds instead of 4–5 minutes, so no timing claim is
  made.
- `FULL_REREAD = "2295 added"` can never match on the reduced set, so that check is vacuous here. A full re-read is
  still caught by `READING_SOURCES`.
- The probe is an add-on page, not the colour-management page. The bounds (≤ 3 and ≤ 6 rewritten pages) are the
  same.
- English only, as in the original test.
- **This is Reduced Manual evidence. It is not Full Manual qualification.**

## Negative controls (`controls/controls.zsh`, `controls/controls.txt`)

| Control | Result |
|---|---|
| R1 run 3 makes no edit | killed (1 failed) |
| R2 wrong edited page expected | killed (1 failed) |

The test file was restored (`cmp`), and the probe checksum was unchanged.

## §3a seven fields

1. **Introduced:** two optional test variables and `_probe_page()`.
2. **Superseded:** the literal edited-page path.
3. **Removed:** that literal.
4. **Remains:** the Full Manual defaults.
5. **Temporary code:** none.
6. **Coverage:** preserved. The defaults behave identically; the full suite still skips this test without the
   opt-in.
7. **Duplication:** none.

## Auditor round 87 (RC6-1, RC6-2) and rebase

- **RC6-1:** the seven §3a fields are now in `commit-message.txt`.
- **RC6-2:** `docs/.../cp8-analysis/report-switches.md` lists `BLENDER_MANUAL_BUILD_TESTS`,
  `BLENDER_MANUAL_MATRIX_ROOT` and `BLENDER_MANUAL_MATRIX_PROBE` as test-only, not counted as switches. Check g
  counts only `BF_*` names, so M4's count is unaffected either way.
  - Grep `git grep -nE "BLENDER_MANUAL_(MATRIX_ROOT|MATRIX_PROBE|BUILD_TESTS)" -- tools build_files Makefile conf.py manual/conf.py`
    finds only `tools/INCREMENTAL_MANUAL.md` (prose: how to run the matrix). No code reads them. `git grep -l` of the two new
    names finds only `tests/build_config/test_incremental_matrix.py` (and the inventory).
- **Rebase:** the worktree moved to 5259d3ba1, which does not touch either file. The patch is now
  `patch-5259d3ba1.patch`, sha256 9eb5baddfcc4ad7a22369db46550a962145cede13eba05a6f255b9afef1fa0b4. It has 2 files: the test
  (+20/−3) and the inventory (+9).

## Review round (review-rc6.md) and rebase onto 18e50140a (C5d)

- **Base:** 18e50140af365faea2dae58f8bf8f84671080290 (C5d; pushed as dc05e2a07, same code). Worktree
  `S/cp8/deferred/RC6r/wt`. The RC-6 patch (9eb5badd…) applied cleanly; the fixes are on top.
- **F-1:** `_matrix_paths(os.environ)` is the test's first statement, before any build. It raises when
  `BLENDER_MANUAL_MATRIX_PROBE` is set without `BLENDER_MANUAL_MATRIX_ROOT` (empty counts as unset), and when the
  probe does not resolve strictly inside the root (`probe.resolve().is_relative_to(root.resolve())` and not the
  root itself). No module-level path is left; `_run_make(root, ...)` and `_probe_page(probe)` take explicit
  paths. The real-build skip is a decorator on the matrix test, so 9 guard tests always run (defaults; a probe
  inside its root; two without-root cases; five escapes: `../`, `manual/../../`, absolute, a symlink out, `.`).
  report-switches.md says the probe needs the root and must resolve inside it.
- **F-4:** the docstring example is `tests/manual/addons/scene_gltf2.rst`, the probe actually run.
- **F-3:** the skip line moves again (now `:155`); no tool reads it.

### Clone runs (`controls/controls.txt`, under `run-locked.sh build`, 14:47-14:48)

- Clone `S/cp8/c5l/RC6/rm` (fixture production_commit a0e684815; never R). Probe `tests/manual/addons/scene_gltf2.rst`
  5a50ba21…b6ae and the R3 page `tests/manual/addons/index.rst` d16a6b6d…2d3f: identical before and after.

| Control | Result | Failing assertion |
|---|---|---|
| P positive | 10 passed (matrix + 9 guards) | none |
| R1 run 3 makes no edit | 1 failed | `:184` "[run3] exactly one source must be outdated after one edit" |
| R2 nonexistent expected page | 1 failed | `:188` "[run3] edited page not rewritten" (`addons/index.htmlx`) |
| R3 a different real page edited (`addons/index.rst`), derived expectation kept (F-2) | 1 failed | `:190` "[run3] edited page not rewritten": `addons/scene_gltf2.html` absent from `['404.html', 'addons/index.html', 'genindex.html', 'index.html', 'search.html']` |
| G1 no root requirement | 2 failed | both `test_a_probe_without_its_own_root_is_refused` cases |
| G2 no containment check | 5 failed | all five `test_a_probe_outside_its_root_is_refused` cases |

The test file was restored (`cmp`) and is byte-identical to the file the controls ran (`controls/original.py`).
The report-switches.md row was reworded after the run (documentation only).

- G-L: the run waited for the C5d suite lock (owner 48059 `suite`) and ran under `build`.
- pyflakes clean; `git diff --check` clean. Collection: 1750 -> 1759 (+9 guard tests; the matrix test still skips
  without the opt-in).
- §3a: commit-message.txt.
