# Independent review: CP8 RC-6 (the opt-in integration matrix on a disposable Reduced Manual clone)

**Verdict: ACCEPT.** I found no blocking finding. One non-blocking robustness fix is recommended (F-1).

## Scope

| Item | Value |
|---|---|
| Patch | `S/cp8/c5l/RC6/patch-5259d3ba1.patch` |
| Patch sha256 | 9eb5baddfcc4ad7a22369db46550a962145cede13eba05a6f255b9afef1fa0b4 (verified; byte-identical to `R/tests/project_files/c5-rc6/patch-5259d3ba1.patch`) |
| Files changed | `tests/build_config/test_incremental_matrix.py` (+20/−3) and `docs/.../cp8-analysis/report-switches.md` (+9) |
| Base | 5259d3ba1 |
| Records read | `R/tests/project_files/c5-rc6/`: `pre-commit-review.md`, `commit-message.txt`, `matrix.txt`, `run-matrix.sh`, `controls/` |

## Method

- **Worktree:** I used my own detached worktree, `S/cp8/review-c5d/rc6`, with the patch applied through
  `git apply --index`.
- **Not run:** I did **not** run the matrix itself, neither against R nor against any clone. I ran only:
  - module import;
  - collection and the skip path;
  - the default-path derivation;
  - a repository-wide `git grep`.

## Results

### The defaults are unchanged

With `BLENDER_MANUAL_MATRIX_ROOT`, `BLENDER_MANUAL_MATRIX_PROBE` and `BLENDER_MANUAL_BUILD_TESTS` all unset:

- **`REPO_ROOT`:** equals `Path(__file__).resolve().parents[2]`, the base value. The extra `.resolve()` acts on a path
  that is already resolved.
- **`PROBE_RST`:** equals the base literal `manual/render/color_management/system_configuration.rst`, and the file
  exists.
- **`_probe_page()`:** returns `render/color_management/system_configuration.html`, which equals the old literal.
  The nearest folder holding `conf.py` is `manual/`.
- **Assertions:** every assertion of runs 1–4 is textually unchanged except the run-3 page, which is now derived. The
  bounds (≤ 3 and ≤ 6), the log fragments and `FULL_REREAD` are untouched.
- **Skip path:** collection skips with the same reason. With the two new variables set to nonsense
  (`ROOT=/nonexistent`) and no opt-in, the module still imports and skips, so setting them has no side effect.

### The two new variables are test-only

- **Readers:** `git grep -nE "BLENDER_MANUAL_(MATRIX_ROOT|MATRIX_PROBE|BUILD_TESTS)|MATRIX_ROOT|MATRIX_PROBE"` finds
  `tests/build_config/test_incremental_matrix.py`, `report-switches.md` and historical docs and logs. Outside `tests/`
  and the docs, the only hit is `tools/INCREMENTAL_MANUAL.md:168`, which is prose naming the existing opt-in.
- **No code reads them:** nothing under `tools/` or `build_files/`, the Makefile or `conf.py` reads either new
  variable.
- **`report-switches.md`:** lists both as test-only, outside the `BF_*` count. That is correct.

### The negative controls are sound, with one weakness (F-2)

- **R1:** with no edit before run 3, the test fails at `_targets_line(1)`. This is a real discriminating control.
- **R2:** the expected page is replaced by a page name that does not exist (`"addons/index.html" + "x"`). It fails,
  but it would fail for any name not rendered. It does not show that the **derived** `_probe_page()` separates the
  edited page from another real page (F-2).
- **Restoration:** the test file was restored (the record's `cmp` says yes). The probe checksum
  `5a50ba21…b6ae` is the same before the run, after the run and after the controls.
- **What the controls record:** each control records only "1 failed". The assertion that failed is not captured.

### The owner's conditions

| Condition | Status |
|---|---|
| Behavioural assertions preserved | Yes. The only change is literal → derived, and the derived value is equal by default. |
| Coverage differences documented | Yes, in `pre-commit-review.md`: 56 against ~2295 documents; `FULL_REREAD` is vacuous on the reduced set; different probe page; no timing claim. |
| Never presented as Full Manual qualification | Yes, in the test docstring, the record and the commit message. |
| No original RST or PO modified | Yes, by the design and the evidence: only the clone's probe was edited and it was restored byte for byte. The test gives no protection against misuse, though (F-1). |

## Findings

### F-1 · non-blocking (should-fix) · `tests/build_config/test_incremental_matrix.py:55` (`PROBE_RST`)

**Problem.** `PROBE_RST = REPO_ROOT / os.environ.get(PROBE_VAR, …)` does not keep the probe inside `REPO_ROOT`.

**Failure scenarios.**

- **An absolute probe path:** `Path` joining discards `REPO_ROOT`. Run 3 then writes `PROBE_COMMENT` into that file
  and restores it in the `finally` block.
  - If the file is an original RST in R, it is modified for the length of a build.
  - If the process is killed between the write and the `finally`, the original stays modified. That breaks the
    owner condition "no original RST modified".
- **A `../` probe path:** it can escape the root in the same way.
- **`PROBE` set but `ROOT` left unset:** the test edits `R/tests/manual/...`, which is the Reduced Manual master in
  R, and runs `make` in R. That is an unauthorized Full Manual build, which then fails on `targets for 1`.

All of these are operator errors, but a two-line guard removes them.

**Remedy.** Fail before any build:

- assert `PROBE_RST.resolve().is_relative_to(REPO_ROOT)`; and
- either require `ROOT_VAR` whenever `PROBE_VAR` is set, or refuse a probe outside the root.

Also treat an empty `PROBE_VAR` the same way as an empty `ROOT_VAR`. The code uses `or` for `ROOT_VAR` and a default
for `PROBE_VAR`. An empty probe path makes `PROBE_RST == REPO_ROOT`, which fails harmlessly with `IsADirectoryError`.

### F-2 · non-blocking (should-fix the control) · `R/tests/project_files/c5-rc6/controls/controls.zsh` (R2)

**Problem.** R2 swaps the derived expectation for a name that cannot exist, so the control would kill even a broken
`_probe_page()`.

**Failure scenario.** `_probe_page()` regresses to return a page that every run 3 rewrites anyway, such as
`index.html`, `genindex.html` or `search.html`. The `in rewritten` assertion then holds whatever page was edited,
and R2 still "kills".

**Remedy.** Add a control that keeps the derived assertion but edits a **different** real page from the one
`PROBE_VAR` names. Record the failing assertion line for each control, not only "1 failed".

### F-3 · non-blocking (note) · skip location

**Problem.** The skip line moves from `test_incremental_matrix.py:118` to `:135`. Historical full-suite logs under
`docs/.../cp8-analysis/**` show `:118`.

**Assessment.** No tool in `tests/` or `tools/` matches that line number; I grepped `tests/conductor`. This only
matters to someone comparing logs by eye.

### F-4 · non-blocking (note) · reach of the evidence

- **Docstring:** its example probe `tests/manual/addons/index.rst` differs from the probe actually run,
  `tests/manual/addons/scene_gltf2.rst`. Both are valid.
- **Strength of the bounds:** on 56 documents, the run-3 bound (≤ 6 rewritten pages) still discriminates, but less
  strongly than on 2295 documents.
- **Status of the evidence:** this is a property of the Reduced Manual and is already listed among the coverage
  differences. It is Reduced Manual evidence only, as the record states.

## Earlier findings

- **Auditor RC6-1 (§3a fields in the commit message):** resolved; they are present in `commit-message.txt`.
- **Auditor RC6-2 (test-only variables recorded):** resolved; they are present in `report-switches.md`, and I
  verified them by grep.
