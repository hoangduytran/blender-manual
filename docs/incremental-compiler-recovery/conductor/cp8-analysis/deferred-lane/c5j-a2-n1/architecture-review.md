# Architecture review: C5J-A2-N1 (base d97a5c820) — test-only

- DEFERRED-MAINTENANCE C5J-A2-N1: `test_profile_patch_targets` silently skips a project target written in a shape
  it does not recognise (for example `endswith` inside an `or`). Add a completeness check.
- Change (tests/architecture/test_profile_patch_targets.py only):
  - `_scan` records the position of every table and every `filename.endswith(...)` test it reads targets from.
  - `_project_file_sites` lists every place a profiler names a project `.py` file to match a running function's
    file: an `endswith` test on a variable, and a dict whose values start with such a suffix. Tests on a computed
    value (`str(arg).endswith(...)` over a launched command's arguments) match commands, not functions, and are
    excluded by shape.
  - New test `test_every_project_file_the_profiler_names_is_read` (both profilers): every site must have been read.
  - `_is_project` no longer indexes past a one-part suffix (`'.rst'`).
- No production change, no profiler change. Reading only public `ast`.
