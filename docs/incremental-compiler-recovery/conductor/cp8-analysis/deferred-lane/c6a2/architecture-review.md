# C6-a: redundant module-level tools path inserts in uncrossed test modules. Architecture review (before code)

Base origin c1c7ef8c3. Deferred lane C6 (owner 13:07/13:12; auditor LN-2). The collision table (da03d629) lists the
files as uncrossed. Lock check (G-L1..6): MODE `suite` (56384) at every collect and run, never `measure`.

Problem: `tests/conftest.py` (since CP1) puts `tools/` and `build_files/extensions/` first on `sys.path` and in
`PYTHONPATH` for every test, and pytest loads it for any test run, including one file on its own. Eleven pytest
modules still repeated `sys.path.insert(0, str(<root>/'tools'))` at module level (duplicate setup, report
D2 / RET duplicate-helpers). Done when they are removed with the same collected node ids, per file and in the
full suite, and each file still passes on its own.
Existing implementation(s) found: tests/conftest.py (the owner); tests/build_config/conftest.py and
  tests/repeatable/conftest.py (not touched).
Authoritative owner: tests/conftest.py.
Callers / new imports / direction: none added. Unused `import sys`, `from pathlib import Path`, `ROOT`/`_ROOT`
  left by the removal are removed (pyflakes).
Kept on purpose: inserts that build a child's argv or `-c` code (inside strings); test_resource_temporaries.py and
  test_gettext_identity_native.py, which run as `__main__` scripts without conftest and are imported by other
  tests as fixtures; test_native_index_entries.py, whose insert is function-local and removed again.
  The 13 other modules with a module-level insert are crossed by M2/M3/M4/M5 (collision table C6-b).
Name shadowing: tests/<pkg> and tools/<pkg> share no module name (translations, search, livehtml, resources
  checked), so the order of the test directory and tools on sys.path is not significant.
Persisted format change: none. Concurrency / recovery: none. New switch: none. New concepts: none.
Tests: LN-2 evidence: per-file collected counts before and after (collect-per-file.tsv); node ids of the 11 files
  identical (196); full-suite node ids identical (1694 = 1694); each file run alone passes (run-per-file.tsv).
  Negative control: with tools removed from conftest's _PATHS, collection fails at conftest (ModuleNotFoundError:
  common). The conftest path is load-bearing for every test, so the module inserts were redundant.
