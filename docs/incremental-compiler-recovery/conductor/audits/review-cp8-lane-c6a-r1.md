# Independent review: C6-a (remove redundant module-level `sys.path` inserts, 11 test modules)

Verdict: **ACCEPT** (no blocking findings; three non-blocking notes)

## Scope
- Patch `tests/project_files/deferred/c6a/patch.patch`, sha256 c36fd2cb31484f2437d476fd7af3c686ecc787b97a75a3a061eec5f6d55babdc (verified). 11 files, 22 deletions, tests only.
- Base: origin tip b93a55a18893e8374f1773d9879402911561238f. `git apply --check` is clean on it.

## Method (run by the reviewer in its own detached worktrees under `S/cp8/review-lane/`)
- Read the whole patch and each patched file. Read `tests/conftest.py` and `pytest.ini`.
- `pyflakes` on the 11 patched files.
- G-L6 (a): `python -m pytest --collect-only -q -p no:cacheprovider tests` in a worktree at b93a55a18, and the same with the patch applied.
- G-L6 (b): `python -m pytest -q -p no:cacheprovider <file>` for each of the 11 files, one at a time, from the repository root. Also one file from `tests/resources/` as the working directory.
- G-L6 (c): grepped each patched file for `sys`, `subprocess`, `-c`, `PYTHONPATH`, `executable` and `__main__`.
- Control: `--noconftest` on a patched file, and on the same file at base.
- Importers: `git grep` at b93a55a18 for `import`/`from` of the 11 module names anywhere in the repository, and for the names in `tests/conductor` and the root `manual_*.py`.
- `python -m unittest <file>` on 2 patched unittest-style files, at base and after the patch.
- Lock: the file `S/cp8/suite.lock.d/owner` was absent at every run, so there was no `measure` holder.

## Gate G-L6 results
| Check | Result |
|---|---|
| (a) The full collect-only node-ID list, before and after | Identical: 1698 = 1698. `diff` shows only the timing line ("collected in 2.53s" vs "2.24s"). |
| (b) Each file runs on its own | All 11 pass: test_client_config 23, test_repeatable_serving 2, test_client_configuration_publication 20, test_managed_command 15, test_prepared_tree 20, test_sphinx_static_assets 21 (+16 subtests), test_common_scratch 36, test_catalogue_capture 17, test_durability 32, test_mihr_rst_index 7, test_old_compiler_pickles 3. Also `cd tests/resources && pytest test_managed_command.py`: 15 passed. |
| (c) Child-process inserts kept | Yes. Every insert that serves a child is untouched: `test_common_scratch.py` `_OWNER` code string (`sys.path.insert(0, sys.argv[1])`, l.26) with argv `str(ROOT / 'tools')` (l.39), and the second `-c` script (l.291, `tools` at l.312); `test_durability.py` `_KILLED_WRITE` (l.236) with argv `str(ROOT / 'tools')` (l.247); `test_sphinx_static_assets.py` child `PYTHONPATH=…/tools` (l.142–143). The names these need (`sys`, `ROOT`) are kept in those files. |
| Run as `__main__` | None of the 11 files has a `__main__` block (grep: no match). |

## Other confirmations
- `tests/conftest.py:17` `_PATHS = [<root>/tools, <root>/build_files/extensions]` is inserted at the front of `sys.path` at import time (l.20–22) and exported in `PYTHONPATH` (l.24–26). pytest loads it for any run under `rootdir` (`pytest.ini`, `testpaths = tests`), including a single file.
- Control: with the patch and `--noconftest`, `test_mihr_rst_index.py` fails at collection with `ModuleNotFoundError: No module named 'translations'`. At base the same command passes, 7 tests. So the import path now comes from conftest alone, and conftest is load-bearing.
- No module outside pytest imports any of the 11 modules: no `import`/`from` match anywhere in the repository. The matches in `docs/.../cp8-analysis/**/mutants*.py` and `mutate*.py` are path strings handed to pytest, not imports. `tests/conductor` and the root `manual_*.py` have no reference.
- pyflakes is clean on the patched files, except for `tests/resources/test_prepared_tree.py:43` "local variable 'a' is assigned to but never used". That warning already exists at base (l.45), so it is not caused by the patch.
- Removed with the inserts, and confirmed unused afterwards: `import sys` (7 files), `Path` (`test_mihr_rst_index.py`), `_ROOT` (`test_repeatable_serving.py`) and `ROOT` (`test_old_compiler_pickles.py`).

## Findings
| ID | Class | Where | Finding / failure scenario |
|---|---|---|---|
| C6a-N1 | non-blocking (note) | `tests/resources/test_managed_command.py`, `test_prepared_tree.py`, `test_sphinx_static_assets.py`, `tests/translations/test_old_compiler_pickles.py` (unittest.TestCase modules) | `python -m unittest tests/translations/test_old_compiler_pickles.py` passes at base (OK) but errors after the patch (`FAILED (errors=1)`, import error), and the same holds for `test_managed_command.py`. The scenario is a developer who runs a TestCase module with plain unittest and gets an import error. This is acceptable, because the supported runner is pytest: `tools/INCREMENTAL_MANUAL.md:146-151` and `docs/incremental-compiler-recovery/consolidation.md:19` record that the `unittest discover` patterns are retired. The note is only so that the commit message can say "pytest-only". |
| C6a-N2 | non-blocking (cosmetic) | `tests/translations/test_mihr_rst_index.py:2-8`, `tests/resources/test_client_configuration_publication.py:25-26`, `tests/translations/test_catalogue_capture.py:9-10`, and the other files | The removal leaves runs of 2 blank lines inside the import block. It also leaves `# noqa: E402` comments that now suppress nothing, because no statement precedes the imports any more, and `# type: ignore[import-not-found]` comments that C6-g makes unnecessary. None of this has a functional effect. Tidy it when these files are next touched (C6-b). |
| C6a-N3 | non-blocking (note) | `tests/project_files/deferred/c6a/architecture-review.md` | The record gives full-suite node IDs as "1694 = 1694" on c1c7ef8c3. On the b93a55a18 base the count is 1698 = 1698 (C5e-2 added tests). This is consistent, but the commit-time evidence should quote the base it was actually applied to. |

## Code-retirement assessment
- Introduced: nothing.
- Removed: 11 duplicate path setups, owned by `tests/conftest.py`.
- Remains, and why: the inserts inside child `-c` code and argv. Child processes do not load conftest, so they need them.
- Coverage preserved: yes, the collected node IDs are identical.
- No experimental code.
