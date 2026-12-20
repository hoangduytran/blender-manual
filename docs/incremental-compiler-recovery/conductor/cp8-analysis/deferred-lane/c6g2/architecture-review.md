# C6-g: a permanent Pyright configuration. Architecture review (before code)

Base origin b93a55a18. The 14:16 C6 list: "a permanent Pyright configuration and the existing type errors". The
pre-commit gate (§4.4) says "pyright where configured".
Lock check: the owner file was absent (no lock) at the pyright run (7.3 s, load 9.0).
Problem: no Pyright configuration exists (pyproject.toml has only autopep8; no pyrightconfig.json). Without
  one, Pyright cannot resolve the project's `tools/` and `build_files/extensions` imports (every `common.*` import
  is reportMissingImports), so "pyright where configured" never applied, and 13 test imports carry
  `# pyright: ignore`. Done when one checked-in configuration resolves the project's import roots and a baseline
  of the existing errors is recorded.
Existing implementation(s) found: none in the tree. The import roots match tests/conftest.py `_PATHS` (tools,
  build_files/extensions), plus tests/ for the flat test helpers (mihr_fixture, logging_isolation).
Authoritative owner: pyrightconfig.json at the repository root. It is a separate file, so the upstream
  pyproject.toml (Blender's autopep8 settings) stays untouched.
Settings: include tools, build_files/extensions, tests, manual/conf.py. Exclude caches, dot-folders
  and tools/git/sha1_to_rev.py (see the addendum) (a large data file, as autopep8 excludes
  it). pythonVersion 3.14 (the project interpreter). typeCheckingMode "basic". reportMissingModuleSource off
  (stub-only packages).
Persisted formats / concurrency / switches: none. New concepts: one tool configuration file.
Baseline (baseline.md): 278 files, 1,249 errors in basic mode, mostly reportAttributeAccessIssue 566,
  ArgumentType 216 and OptionalMemberAccess 213. 671 are in tests/translations. With the config, one import
  is unresolved (tests/translations/test_po_shortcuts.py: `po_shortcuts`, a sibling resolved by pytest's
  rootdir insertion). Fixing errors is per module and follows each module's crossing, outside this increment.
  The config makes the 13 `# pyright: ignore` import comments in test_language_renders.py and
  test_live_session_ownership.py unnecessary. Those files are crossed by M2/M3/C5f, so the comments are removed
  when those land (C6-b).
Findings from the baseline (production, not type noise):
  - tools/check_source/check_images.py:91 `for fn in sort(img_files_set)`: `sort` is undefined, so a NameError
    whenever case-colliding image names exist. This is an upstream Blender maintenance script, identical to
    origin/main, not on the build path. Reported to the Conductor, not fixed here.
  - manual/conf.py `tags` is undefined: a false positive (Sphinx injects `tags` into conf.py's namespace).
Tests: none (configuration). Negative control: without the config, `common.*` imports are unresolved
  (reportMissingImports); with it they resolve (pyright-control.txt).

## Addendum (review C6g-S1, N2; base a074575c4)

The folder excludes tests/po_db, tests/po_copies and tests/**/data are dropped: Pyright reads only .py/.pyi, so
they skipped no data, only three Python scripts (tests/po_db/export_po_db.py and two fixture generate.py
scripts), which are now checked. The exclude list is `**/__pycache__`, `**/.*` (restores Pyright's default for
dot-folders, which an explicit exclude replaces) and tools/git/sha1_to_rev.py (a 463 KB data literal, which
autopep8 also excludes).
