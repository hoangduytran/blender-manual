# Independent review r2: CP8 C5j Group A (c5j-a2 r2)

- Patch: `S/cp8/deferred/c5j-a2/patch.patch`. sha256 ee91744e…26ce verified. Base 0e105b8bc. It applies cleanly in my worktree `S/cp8/review-lane/c5ja2`.
- Lock: reading and static analysis only, as the coordinator instructed: AST walks and an import of `test_architecture` for the counts. I ran no tests. Runtime evidence is the record's `controls-r2.txt` (`run-locked.sh build`, 16:53).

## Verdict: ACCEPT

r1 S1, S2 and N1 are resolved. The production part is unchanged from r1, and my r1 consumer search and equivalence check still hold.

### S1 (inline targets) — resolved
- `_targets` now reads both the tables and the inline tests:
  - a lone `If` comparison;
  - an `and` that holds one name comparison and one `filename.endswith`;
  - comparisons made through a variable assigned from `co_qualname` or `co_name` (`name`, `function`).
- The digest names that apply to any file (read audit `:219`) are resolved against every project file. `EXTERNAL_DIGESTS` records the three non-project names (`digest`, `file_digest`, `_file_checksum_inner`), and a separate test checks that they exist.
- My own AST sweep: I listed every name comparison in both profilers and diffed it against the test's targets. Phase profiler: 25 targets. Read audit: 24 targets. The only comparisons not collected name files outside the repository:
  - phase `:85` `Path.read_bytes` and `PathBase.read_bytes`;
  - read audit `:193`–`:203` (sphinx_intl and sphinx) and `:211` (PIL).
  No project target is missed.
- Record control L4 (`_validate_resource` renamed): now reported as "not defined there" (1 failed). In r1 it passed silently.

### S2 (name semantics) — resolved
- The kind is read from the profiler itself:
  - `_BOUNDARIES.get(name)` with `name = code.co_qualname` gives `co_qualname`;
  - `function in detailed_phases` with `function = code.co_name` gives `co_name`.
- `test_each_profiler_is_read_with_its_own_name_semantics` pins this: every phase target is `co_qualname`, and the read audit's targets are a mixture.
- Record control S2 (`_write_cache` moved into `class _Host`, AST-valid): fails both in the parametrised resolution test ("`_write_cache (co_qualname, line 38 …)`: not defined there") and in the negative-control test.
- The negative-control test also shows `run` as `co_qualname` in `prewarmed_sphinx.py` is reported. That file has only `PrewarmedRenderer.run` and other methods, which is exactly my r1 L5 false pass.

### New suffix resolution for `tools/` packages
- `_is_project` also accepts a suffix whose first component is a directory under `tools/`, for example `/search/section_map.py`. `_file` maps that suffix to `ROOT/tools/<suffix>`.
- This is the correct reading of read audit `:205` (`/search/section_map.py`), which r1 skipped.

### N1 — resolved
The decided-set line was re-wrapped. pycodestyle E501 on `test_architecture.py` now reports only lines 464, 471, 2312 and 2438, all over-long at the base already. `test_profile_patch_targets.py` is clean.

### Arithmetic (patched tree, unchanged from r1)
`PRIVATE_BASELINE` 18 = decided 18 = ceiling 18. `RETIRED_SYMBOLS` 104 = floor 104.

### Record runs (`controls-r2.txt`)
- Focused: 139 passed and 21 subtests passed. Collection: 1801.
- NC1 (forwarder redefined): `test_h` fails.
- NC2 (forwarder back and called from `incremental_compiler`): `test_c` and `test_h` fail.
- NC3 (a table entry names a missing function): fails.
- L4 and S2: fail, as described above.
- Files restored and checked with cmp.

## Notes (non-blocking)

- **N1 (completeness):** a project target in a shape the walker does not recognise is skipped silently, with no "unrecognised comparison" failure. Two examples:
  - an `endswith` nested in an `or` (the phase profiler's `:86` shape);
  - two name comparisons in one `and`.
  Suggested fix: assert that every name comparison in the profilers is either a collected target or names only non-project suffixes. My sweep above is that assertion, done by hand.
- **N2 (`tools/` package collision):** an external suffix whose first component happens to match a `tools/` directory (`common`, `git`, `search`, `resources`; GitPython's package, for example, is named `git`) would be resolved inside `tools/`. It would then fail as "no such file". The failure is loud, not silent, so the risk is a false alarm.
- **N3:** `_file` calls `importlib.util.find_spec` on external dotted names, which imports their parent packages (for example `sphinx.builders`) into the architecture test process. The cost is small.
- **N4:** `test_the_external_digest_names_exist_where_recorded` depends on Sphinx's private `_file_checksum_inner`. It will fail when Sphinx is upgraded and the name changes. That is intended ("drop it here").
- **N5:** a mixed-file inline test, for example `image_size`/`get_image_size` (read audit `:207`), passes when *any* listed file defines the name. That matches the profiler's own `endswith(tuple)` semantics.

## Controls (run 20:27 through `run-locked.sh build`; output in `S/cp8/review-lane/stack-controls.out`)

The worktree had 0e105b8bc + c5j-a2 r2 + c5i-g applied. Every file was restored, checked with cmp; the files outside the patch are clean under `git diff`.

The run is a corrected re-run. In my first run (20:22), the restore function keyed its backups by file *basename*. The two profilers are both named `sitecustomize.py`, so after the first control the phase profiler was overwritten with the read audit's copy, which invalidated that run. I fixed the script, restored the file from git, discarded the first output (moved to `S/trash/stack-controls-run1.out`) and re-ran everything. Only my own worktree was affected.

| # | Control | Result |
|---|---|---|
| baseline | profile targets + architecture | 65 passed |
| P1a (record NC3) | a table entry names a missing function | phase profiler fails: `_hash_shard_layout_gone (co_qualname …): not defined there` |
| P1b (record L4) | `_validate_resource` renamed | read audit fails: `_validate_resource (co_name, line 214 …)` |
| P1c (record S2) | `_write_cache` becomes a method of `_Host` | phase profiler fails (`_write_cache (co_qualname, line 38 …)`), and so does the negative-control test |
| P2 | the top-level `_write_cache` renamed, plus a nested `_outer.<locals>._write_cache` | the same two failures. A nested function no longer satisfies a qualified target. |
| P3 | `image_size` renamed in `image_geometry.py` | read audit fails: `image_size (co_name, line 207, …image_geometry.py, /sphinx/util/images.py)`. The mixed-file inline test is resolved. |
| P4 (N1) | read audit `:205` rewritten as `function == "_scan_rst_gone" and ("/x/" in filename or filename.endswith(…))` | `test_every_target…` **passes**, so the unrecognised shape is skipped silently. Only `test_each_profiler_is_read_with_its_own_name_semantics` fails, and only because `_scan_rst` happens to be in its hand-kept list. |

## Final verdict: ACCEPT

S1, S2 and N1 from r1 are resolved, and P1–P3 confirm it. N1 of this r2 review is confirmed by P4: the resolution walker skips unrecognised shapes without failing, and the hand-kept list catches only the names it lists. The suggested completeness assertion stays a **non-blocking** follow-up.
