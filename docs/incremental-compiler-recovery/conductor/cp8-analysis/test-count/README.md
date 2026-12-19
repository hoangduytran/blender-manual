# Test-count difference: 1,446 (parallel) against 1,496 (serial) at 4f1512040 (owner 21:52)

## Cause
The runs used different selections; parallel execution itself omitted nothing.

- **Conductor's qualification command.** It named nine directories (`tests/translations tests/livehtml tests/conductor tests/build_config tests/incremental tests/search tests/repeatable tests/resources tests/architecture`) and runs with `-n 4`. It collects 1,448 tests: 1,446 passed and 2 skipped (collected-nine-dirs-4f1512040.txt).
- **Reviewer's command.** It was a bare `pytest -q` (serial), which uses `pytest.ini` `testpaths = tests` and collects 1,498 tests (collected-testpaths-4f1512040.txt).
- **The 50 missing tests.** Every node ID in the nine-directory set is in the full set. The full set adds 50 node IDs, 4 of them with subtests, which accounts for 28 against 32 subtests:

| Module | Tests |
|---|---|
| tests/assets/test_shared_assets.py | 31 |
| tests/test_manual_warm_benchmark.py | 13 |
| tests/test_common_utils.py | 3 |
| tests/test_sphinx_logging_multiprocessing.py | 3 |

## Parallel execution omits nothing
The full tree run in parallel at e17494ad5 (`pytest -q -n 4 -p no:cacheprovider -rf -rs`) gives 1,496 passed, 2 skipped and 32 subtests, which is 1,498 executed. That equals the 1,498 collected and the reviewer's serial count (full-tree-parallel-e17494ad5.txt). The 2 skips are the opt-in integration matrix and one documented conditional skip.

## Commits qualified with the narrower command
The 50 tests were run afterwards on every commit qualified today, 3a760471a through 4f1512040 (19 commits), and all passed (omitted/summary.txt). The counts are 49 before 4cd6dfeaf and 50 from it onwards, because C5a-b added a common.utils test. Commits qualified before 3a760471a were not rerun.

## Corrected permanent qualification command
```
$PY -m pytest -q -n 4 -p no:cacheprovider -rf -rs
```
Run from the repository root, with no path arguments, so that `pytest.ini` `testpaths` defines the selection. A qualification record must state the collected count and match it against executed plus skipped.
