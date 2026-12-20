# Independent review: C6-g (new `pyrightconfig.json`)

Verdict: **ACCEPT WITH FIXES**. There are no blocking findings. Two should-fix findings (S1, S2) concern the excludes and the control evidence.

## Scope
- Patch `tests/project_files/deferred/c6g/patch.patch`, sha256 33c67b9a5660331df9634a3a31b0dfa1b772783bffdcea288df81588f404a522 (verified). It adds a single file, `pyrightconfig.json`.
- Base: b93a55a18893e8374f1773d9879402911561238f. `git apply --check` is clean.

## Method
- Applied the patch in a detached worktree of my own.
- Ran pyright 1.1.411 (`/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/pyright --outputjson`):
  - (i) with the patch's config;
  - (ii) with an empty config (`-p empty.json`) on the same include set (`tools build_files/extensions tests manual/conf.py`).
- Counted the `reportMissingImports` diagnostics, and the files analysed.
- Listed the tracked `.py` files that the excludes match.
- Grepped for any consumer of `pyrightconfig`.
- Read `tests/conftest.py` `_PATHS`, `pytest.ini` and `pyproject.toml`.
- The lock owner file was absent (no `measure` holder).

## Checks
| Check | Result |
|---|---|
| The roots match conftest | Yes. `extraPaths` `tools` and `build_files/extensions` = `tests/conftest.py:17` `_PATHS`. The third entry, `tests`, is not in `_PATHS`; at runtime pytest puts it on `sys.path` as the rootdir conftest's directory (prepend import mode). That is why `conftest.py` can do `import logging_isolation` and load the `mihr_fixture` plugin. So `tests` matches runtime. The commit message's "as in tests/conftest.py" is slightly loose, but the result is correct. |
| No effect on pytest, the build or upstream `pyproject.toml` | Confirmed. Nothing in the tree reads `pyrightconfig` (`git grep`, outside the evidence folders): pytest does not, and neither do Makefile, `build_files` or `tools`. `pyproject.toml` is unchanged and has no `[tool.pyright]` table, so there is no precedence conflict. |
| The excludes skip data and caches, not source | **Partly false**: see S1. |
| Control claim "3 unresolved imports → 0" | **Not reproducible as recorded**: see S2. My measurement over the whole include set: without the config, 346 `reportMissingImports` (tests 320, build_files 14, tools 7, manual 5); with the config, **1**: `tests/translations/test_po_shortcuts.py:24` `po_shortcuts`. Errors are 1249 over 278 files, which equals `baseline.md`. The config does what it is meant to do: 346 → 1. |

## Findings
| ID | Class | Where | Finding / failure scenario |
|---|---|---|---|
| C6g-S1 | **should-fix** (non-blocking) | `pyrightconfig.json` `exclude`: `tests/po_db`, `tests/po_copies`, `tests/**/data` | Pyright analyses only `.py`/`.pyi` files, so excluding folders that hold `.po` files and pickles drops no data at all. The only tracked files these patterns actually remove are **3 Python source scripts**: `tests/po_db/export_po_db.py` (a documented export tool), `tests/translations/data/compiler_pickles_94efaefa3/generate.py` and `tests/translations/data/edit_pin_receipts_5ea90b0e2/generate.py` (fixture generators). The 4th excluded file, `tools/git/sha1_to_rev.py`, is a 463 KB data literal, and excluding it is justified. Analysed files: 282 without the config, 278 with it (282 − these 4). **Failure scenario:** a type or import error in `export_po_db.py` or a generator is never reported, while the record claims only data is skipped. **Fix:** drop the 3 folder excludes, or state in the architecture review that these 3 scripts are deliberately left out and why. |
| C6g-S2 | **should-fix** (non-blocking, evidence) | `tests/project_files/deferred/c6g/pyright-control.txt`; `pre-commit-review.md:4` ("with it 0") | The control file holds only two numbers ("3" / "0"), with no command, no file set and no pyright version. Over the configured include set, the result with the config is **1**, not 0, and the architecture review itself says so (the `test_po_shortcuts` import). The "3" is reproducible only for some single file: 14 files have exactly 3 unresolved imports without the config. **Fix:** record the exact command and scope, and state the whole-project result (346 → 1, with the one known residual and why it remains). |
| C6g-N1 | non-blocking | `tests/translations/test_po_shortcuts.py:24` | The 1 residual: pytest resolves the sibling `po_shortcuts` through rootdir insertion of `tests/translations`. Leave it, or give it a `# pyright: ignore[reportMissingImports]` with a reason, so that "0 unresolved" can become a checkable invariant. |
| C6g-N2 | non-blocking | `pyrightconfig.json` `exclude` | Setting `exclude` replaces Pyright's default excludes (`**/node_modules`, `**/__pycache__`, `**/.*`). `**/__pycache__` is re-added. Dot-folders inside `tools/` or `tests/` would now be analysed. None are tracked today, so this has no effect yet. Add `"**/.*"` for safety if wanted. |
| C6g-N3 | non-blocking (production defect noted by the author, outside this increment) | `tools/check_source/check_images.py:91` | `sort(...)` is undefined, which raises a NameError on case-colliding image names. This is upstream code and the Conductor already has it. It is listed here only so that it is tracked. |

## Code-retirement assessment
- Introduced: one tool configuration file. It has a demonstrated purpose: the pre-commit gate's "pyright where configured" (§4.4) can now apply.
- No switch, persisted format, code or test changed.
