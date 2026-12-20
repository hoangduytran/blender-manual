# Independent re-review: RC-6 review fixes (RC6r)

Verdict: **ACCEPT**. F-1, F-2 and F-4 are resolved and the defaults are unchanged. I tried to escape the guards: every escape through a path, a `..` or a symbolic link is refused. There are two non-blocking residual notes (RC6r-N1, RC6r-N2), and both can only be reached by an operator.

## Scope
- Patch `S/cp8/deferred/RC6r/patch.patch`, sha256 915900fe2f28f3aa8accc9e10864877af9902303374223cb923bc783b187e33e (verified).
- Base dc05e2a07c9786d39bc9759fe80c3ec4ef1d9fa2. `git diff --name-only 18e50140a dc05e2a07` lists only paths under `docs/` and `tests/project_files/`, so the two bases have the same code. `git apply --check` is clean.
- The patch is the RC-6 change plus the review fixes. It touches `tests/build_config/test_incremental_matrix.py` (+105/−19 together with the next file) and `docs/.../cp8-analysis/report-switches.md` (+9).
- Earlier review: `R/tests/project_files/c5-rc6/review-rc6.md`.

## Method
I worked in a detached worktree of my own. The lock owner file was absent. **I did not run the matrix, against R or anywhere else.** I ran only:
- Collect and skip paths with all three variables unset: `pytest -rs` gives **9 passed and 1 skipped**. The skip is at `:155` and gives the reason "…set BLENDER_MANUAL_BUILD_TESTS=1".
- The default-path comparison against the base expressions, computed from the real file location:
  - `REPO_ROOT = parents[2]`;
  - `PROBE_RST = REPO_ROOT/manual/render/color_management/system_configuration.rst`.
- My own escape attempts against `_matrix_paths`, in a scratch directory under `S/cp8/review-lane/`. The directory was moved to `S/trash/` afterwards.
- My own guard mutants (G1–G4), with the test file restored afterwards and checked with `cmp`.
- pyflakes and `git diff --check`: both clean.

## F-1: the probe guards
`_matrix_paths(os.environ)` is the matrix test's first statement (`:157`), so it runs before any `make`. It does three things:
- it refuses a probe whose root is unset or empty;
- it resolves both the root and the probe;
- it refuses a probe that equals the root or is not `is_relative_to(root)`.

The real-build skip is a decorator on the matrix test only, so the guard tests are always collected and always run.

| Escape attempt (root = a scratch clone) | Result |
|---|---|
| Absolute path outside the root | refused |
| `../outside/victim.rst` | refused |
| `a/b/../../../outside/victim.rst` | refused |
| File symbolic link inside the root pointing outside it | refused |
| Directory symbolic link pointing outside the root | refused |
| Dangling symbolic link pointing outside the root | refused |
| `.`, `./`, `dlink/..` (the root itself) | refused |
| `../clone2/x.rst` (a sibling folder whose name shares the root's prefix) | refused, because `is_relative_to` compares path components, not text |
| `../CLONE/x.rst` (case variant on APFS) | refused; this errs on the safe side |
| `~/x.rst` | accepted as a literal `~` folder inside the root. Harmless. |
| Probe without a root, or with an empty root | refused, through the unit tests |
| **Hard link** inside the root to a file outside it | **accepted**. See RC6r-N1. |
| A relative or whitespace root such as `.` or `' '` | **accepted**, resolved against the working directory. See RC6r-N2. |

Guard mutants (my runs, unit tests only):

| Mutant | Result |
|---|---|
| G1: no root requirement | 2 failed |
| G2a: containment check only, no check for the root itself | 4 failed |
| G2b: root-equality check only | 1 failed |
| G3: the probe is not resolved | 3 failed |
| G4: empty root treated as set | 3 failed |

## F-2: the controls
I read `controls/controls.txt` and `controls/mutate.py`.
- **R3** keeps the derived assertion and edits a *different real page*, `tests/manual/addons/index.rst`. It fails at `:190` (the mutant's own line; `:188` in the patched file): `'addons/scene_gltf2.html' in ['404.html', 'addons/index.html', 'genindex.html', 'index.html', 'search.html']`. This shows the derived `_probe_page()` tells the edited page apart from another real page. **Resolved.**
- Every control now records its failing assertion and line:
  - R1 at `:184`, "exactly one source…";
  - R2 at `:188`, `addons/index.htmlx`;
  - G1 and G2 list their parametrised cases.
- Both clone checksums (`scene_gltf2.rst` 5a50ba21…, `index.rst` d16a6b6d…) are the same before and after. Restoration was checked with `cmp`.

## F-4: the docstring
The example is now `tests/manual/addons/scene_gltf2.rst`, the probe that was actually run. The docstring also describes the guards. **Resolved.**

## Defaults: unchanged
With every variable unset:
- `_matrix_paths({})` returns a root equal to the base `REPO_ROOT` and a probe equal to the base `PROBE_RST` (both True).
- `_probe_page` gives `render/color_management/system_configuration.html`, the old literal.
- An empty `ROOT` and an empty `PROBE` give the same result as unset.
- Every run-1 to run-4 assertion and bound is textually unchanged, except the run-3 page, which is now derived and equal by default.
- `report-switches.md` lists the three variables as test-only. I re-checked by grep that nothing under `tools/` or `build_files/` reads them.

## Findings
| ID | Class | Where | Finding / failure scenario |
|---|---|---|---|
| RC6r-N1 | non-blocking (note) | `tests/build_config/test_incremental_matrix.py` `_matrix_paths` | `resolve()` cannot see hard links. If the clone were built with hard links to R's files (`cp -al`, or `rsync --link-dest`), a probe inside the clone shares its inode with R's original RST. Run 3's `write_bytes` would then modify R's file for the length of a build, or for good if the process is killed before `finally`. I checked this in scratch: writing `clone/hard.rst` changed `outside/victim.rst`. The recorded clone is a fresh copy, so the risk exists only if the clone is made the wrong way. **Optional remedy:** refuse `probe.stat().st_nlink > 1` before any build. |
| RC6r-N2 | non-blocking (note) | same | `ROOT_VAR` may name this checkout itself, or a relative path such as `.` that resolves against the pytest working directory, and the guard accepts it. Then "a probe with its own root" edits R. This is no worse than the opted-in default, which also edits R's own probe, and it needs both `BLENDER_MANUAL_BUILD_TESTS=1` and an explicit root. **Optional remedy:** require an absolute `ROOT_VAR`, and refuse `root == DEFAULT_ROOT` whenever `PROBE_VAR` is set. |
| RC6r-N3 | note | `_matrix_paths` | A probe that does not exist inside the root passes the guard, and the test then fails at `probe.read_bytes()` after runs 1–2. That wastes time but is harmless. There is also a check-then-use window, where a link could be swapped after the check. Both are operator-only and are recorded for completeness. |

## Earlier findings (review-rc6.md)
| ID | Status |
|---|---|
| F-1 | Resolved |
| F-2 | Resolved |
| F-3 | Note; the skip line is now `:155`, and nothing reads it |
| F-4 | Resolved |
