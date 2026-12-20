# Independent review: C5J-A2-N1 (completeness check for the profiler-target scan)

- Patch: `S/cp8/deferred/c5j-a2-n1/patch.patch`. sha256 1b3a50a8…3477 verified. Base d97a5c820.
- Test-only. My worktree was `S/cp8/review-lane/b3-n1`, now removed.
- Controls ran 21:23 through a single `run-locked.sh build`; output in `b3-controls.out`, section 3. Record: `batch3.out`.

## Verdict: ACCEPT

**What it adds.** `test_every_project_file_the_profiler_names_is_read` collects every place a profiler names a project `.py` file, and requires each one to have been read by the target scan. A "place" is either:
- a `<variable>.endswith(...)` test, or
- a table whose values start with a suffix.

**Evidence:**
- Focused: 7 passed. The record's architecture run: 67 passed.
- Record NC1: an inline file test inside an `or` now fails.
- Record NC2: a table that is never looked up now fails.
- My N1-a: my r2 P4 shape, `function == "_scan_rst_gone" and ("/x/" in filename or filename.endswith("/search/section_map.py"))`, now **fails** the completeness test. In r2 it passed silently, so the r2 N1 gap is closed.
- The `_is_project` guard (`len(parts) > 1`) removes a crash on a suffix with no slash.

## Residual blind spots (non-blocking; for the record)

- **R1:** a file test on an *attribute*, such as `code.co_filename.endswith(...)` inside an `or`, is not a "site", because only `ast.Name` receivers count. My N1-b: 2 passed, silently.
- **R2:** a file named by equality (`filename == "/tools/search/section_map.py"`) rather than `endswith`. My N1-c: 2 passed, silently.

Neither shape appears in either profiler today. If wanted, extend `_project_file_sites` to any `.endswith` receiver and to `==`/`in` comparisons against a project path.
