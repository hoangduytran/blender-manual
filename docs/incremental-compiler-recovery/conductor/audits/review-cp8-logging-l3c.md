# Independent review: C5 logging L3c (CLI and search shims to the logging owner, plus L3b's N3 and N4)

- **Reviewed:** `L3/L3c/patch.patch` on a57f6de0c (10 files, +267/−117). The master copy and the mirror are identical.
  d8c2bdacb adds only documentation on top of a57f6de0c.
- **Worktrees** (removed after the review):
  - `$S/cp8/l3c-review/wt`: a57f6de0c with the patch applied, used for the suite and the reports;
  - `$S/cp8/l3c-review/base`: a57f6de0c, used for the base reports, then patched for the mutants.
  `git stash` was not used.
- **Reviewer:** an independent subagent. It read the code before the records.

## Verdict: accept. There are 2 should-fix items (S1, S2), neither blocking, and 5 notes.

## 1. Levels in the Sphinx-side modules (focus 1)
**No WARNING record remains in `index_builder` or `index_loader`.** A `grep` for `_logger.(warning|error|exception)`
finds only the two `_main` ERRORs in `index_builder`.

- **`index_builder`:**
  - The ERRORs run only in the CLI process (`launcher` → `commands.index_builder_argv`, a subprocess), before
    `sys.exit(1)`. `build_index`, the code Sphinx reaches through `search_index_builder`, logs only at DEBUG.
  - Nothing here can fail `-W`.
- **`index_loader`:**
  - `prewarm` is called only from `serve_docs` (a thread, line 1781). It is not called in a Sphinx build.
  - Its INFO is visible there, because `serve_docs::main` calls `configure_process_logging()` and `sphinx.search`
    is a project twin at INFO.
  - INFO cannot fail `-W` even if the module is imported Sphinx-side. NC10 protects this.
- **WARNINGs that should be INFO:** none. The two WARNINGs are in `po_watcher`, which is not on the Sphinx side and
  uses a stdlib logger. NC8 protects this.

## 2. Configuration (focus 2)
- **Both CLIs' `__main__` blocks** call `configure_process_logging()` as their first statement. Neither calls
  `basicConfig` any more.
  - NC1 and NC5 kill the regressions.
  - My mutants also kill the ordering regressions:
    - R9: `po_shortcuts` with no configuration call;
    - R11: `update_po` configuring after `main()`.
- **`update_po` bootstrap**, probed by `runpy` with `PYTHONPATH` unset and `run_name` not `__main__`:
  - The import installs no handler and leaves the root level at WARNING.
  - It does not import `sphinx`.
  - Its only side effects:
    - `tools/` is added to `sys.path` (the same form as `po_shortcuts`);
    - `common.process_logging` is imported, with `common.build_config`, `constants`, `durability` and `utils`.
  - Import cost: about 15 ms (`-X importtime`).
  - There is no second configuration path.
- **Ceilings:**
  - `LOGGING_CONFIG_EXCEPTIONS` 2→0 matches the now-empty dict, and `_CLI_BASIC_CONFIG` is deleted.
  - `LOGGING_ENTRY_POINTS` 9→11 matches the two added `<main>` entries.
  - `RETIRED_SYMBOLS_FLOOR` 47→51 matches the four module-scoped `debug_log` entries. They are qualified, so
    `serve_docs`'s own shim (L3e) is not caught early.
  - NC13 and NC14 kill the shrink and the re-add.

## 3. Visible behaviour (focus 3)
- **`update_po` commit-instruction lines are not a user contract.**
  - Nothing reads them: a grep of `tools`, `tests`, `build_files`, the Makefile, `make.bat` and the docs finds no
    reader. The docs say "make update_po" and never quote the output.
  - They already carried a prefix (`update_po.py:main:257 INFO: `). A `LOG_FORMAT` prefix is no change in kind.
  - Acceptable. Cosmetic: the first record still starts with a `\n` inside the message, so the prefix sits alone on
    its own line. If anyone touches it later, drop the `\n`.
- **`po_watcher` "cannot resolve the build configuration": see S2.**
  - The production path rarely reaches it: `serve_docs` always passes `build_config` to `MultiPOWatcher`.
  - Where it is reached, it fires more than once per save.
- **`index_builder` CLI ERRORs:**
  - These are an improvement: a silent `exit 1` became a stated cause.
  - `launcher.cmd_search_index` runs it as a subprocess and does not parse its stderr.
  - Acceptable.

## 4. Lost output (focus 4)
- **Shim calls, counted on the parsed AST, not by `grep`.** Every base `debug_log(fmt, *args)` call is matched to a
  `_logger.<level>(fmt, *args)` call in L3c with an identical format string and arguments:

| Module | Calls (base → L3c) | Lost | L3c levels |
|---|---|---|---|
| `index_builder` | 10 → 10 | 0 | debug 8, error 2 |
| `index_loader` | 2 → 2 | 0 | debug 1, info 1 |
| `po_watcher` | 17 → 17 | 0 | debug 15, warning 2 |
| `po_shortcuts` | 9 → 9 | 0 | info 3, error 5, debug 1 |

  - The total is 38 → 38. The definitions go 4 → 0.
  - Outside `serve_docs.py`, `grep -rn debug_log tools` finds 42 lines on the base and 0 on L3c.
  - `serve_docs` keeps 1 definition and 24 calls (L3e).
- **No message is dropped.** Every message is at the same level as before or higher, except the "Scanning" line and
  the routine `po_watcher` lines. Those stay DEBUG, which is what they were: the shims logged everything at DEBUG.
- **No parser depends on the old text.** Every changed message was grepped. The only hits are the new test file and
  the emitting modules.

## 5. The N4 helper and the N3 test (focus 5)
- **`is_process_handler` is the right owner API.**
  - The owner uses it itself in `configure_process_logging`, so the idempotence check and the tests' isolation
    agree on one predicate.
  - The tests no longer import the private `_OWNED`.
  - The alternatives were a test-only helper reading `_OWNED`, or exporting the marker. Both would leak the
    marker's spelling.
  - Nit (N1): it returns `getattr(...)`, not `bool(...)`. Any truthy marker passes the `-> bool` annotation's
    intent, so this is harmless.
- **N3 is real.**
  - NC15 (`root.setLevel(saved['root_level'])` deleted) now fails `test_an_entry_point_configuration_and_a_sphinx_setup_are_undone`.
    This is the mutation my L3b review called R12, which survived then.
  - NC16 and my R4 (`is_process_handler` returning True for every handler) both fail. R4 fails 2 tests in the
    isolation and setup tests, so the predicate is pinned in both directions.

## 6. Tests (focus 6)
**The `po_shortcuts` CLI test never touches the checkout's `locale/`:**
- It runs the copied script under `tmp_path/tools/translations`.
- `PO_DIR` and `TABLE_FILE` derive from the copy's `__file__`.
- The copy's bootstrap puts `tmp_path/tools` before the checkout's `tools` (which conftest's `PYTHONPATH` adds), so
  the copied `common` is the one imported.
- Verified directly: I set a marker file, ran the 8 tests, and found no file newer than the marker in the worktree
  or under the main checkout's `locale/`. The worktree has no `locale/` at all.

**Negative controls**, rerun from the author's script against `$S/cp8/l3c-review/base` (= a57f6de0c + the patch):
- **NC1–NC16:** all 16 fail as recorded.
- **My mutants:**

| # | Mutation | Result |
|---|---|---|
| R1 | `index_builder` "RST root not found" at DEBUG | **survives** (N2) |
| R2 | `po_shortcuts` "cannot decode data file" at DEBUG | **survives** (N2) |
| R3 | `update_po` `sys.path.insert` bootstrap removed | **survives** (S1) |
| R4 | `is_process_handler` returns True | killed (2) |
| R5 | `po_watcher` snapshot failure at ERROR | killed |
| R6 | `po_watcher` configuration failure without `exc_info` | killed |
| R7 | `index_loader` "pre-warmed" at INFO | survives (N3) |
| R8 | `update_po` "cd locale" at DEBUG | survives (N3) |
| R9 | `po_shortcuts` with no configuration call | killed (3) |
| R10 | `po_shortcuts` per-file change line at DEBUG | killed (2) |
| R11 | `update_po` configures after `main()` | killed |

- Every mutation was reverted by copying the file back from `wt`. The tree was clean against the index afterwards.
- Output: `$S/cp8/l3c-review/mutants.txt`. It is removed with the worktree directory; the results are recorded here.

### S1 (should-fix): the `update_po` bootstrap is untested, because conftest's `PYTHONPATH` hides it
- **R3 survives.**
  - `tests/conftest.py` puts `tools/` on `PYTHONPATH`, and `_env()` copies `os.environ`. The `update_po` subprocess
    therefore finds `common` without the bootstrap.
  - The real `make update_po` (`python3 ./tools/translations/update_po.py`) has no such `PYTHONPATH`.
  - With the bootstrap removed and `PYTHONPATH` unset, importing the script fails with
    `ModuleNotFoundError: No module named 'common'`.
- **Fix:** have `_env()` drop `PYTHONPATH`, at least for the `update_po` test and ideally for every CLI test here,
  as `make` runs them.
  - The `po_shortcuts` copy already brings its own `tools/common`, so it would still pass.
  - Then R3 is killed.

### S2 (should-fix, or record as accepted): the configuration WARNING repeats, with a traceback, more than once per save
- **The probe** (`_config_for` as `_poll` calls it, then `_rebuild_html(cfg=None)` as the HTML thread does) gives two
  identical WARNINGs, each with `exc_info`, followed by the DEBUG skip line, for one change.
- **Why it repeats:**
  - `_config_for` does not cache a failure.
  - `_rebuild_html` resolves again whenever it receives `cfg=None`, and it does so without `build_config`.
- **When it is reachable:**
  - `MultiPOWatcher` under `serve_docs` always has `build_config`, so the env-resolution path is reached only when
    `for_language(lang)` fails, that is, for a language added after startup.
  - It is then reached through `_rebuild_html`'s second call. That call drops `build_config`; this is pre-existing.
  - It is also reached by a standalone `POWatcher`. No construction of one remains in `tools/` or `tests/`.
- **Assessment:** this is not noise in the normal path. Where it happens, one save prints two tracebacks for an
  expected, message-carrying configuration error.
- **Recommendation:** either
  - log `_BuildConfigError` without `exc_info` (the message is the diagnosis), and only when the error text changes
    for that `project_root` (once per state change); or
  - record it as accepted, with the reachability above.
  - Keep `exc_info` on the snapshot failure, which catches a bare `Exception`.
- Its scope belongs to L3d (watcher exception information) if not done here.

## 7. Full suite, `check_prints`, architecture report (focus 7)
- **Full suite** in `wt`, with the exact command from the repo root (`$S/cp8/l3c-review/full-l3c.txt`, complete
  output):

| | Value |
|---|---|
| Start | 08:47:18, load 3.60 / **9.85** / 12.66 (I waited for the 5-minute average to drop below 10) |
| End | 08:51:56, load 9.70 / 10.40 / 12.18 |
| Result | **1619 passed, 2 skipped, 48 subtests passed, rc 0**, in 277.6 s |
| Collected | **1621**, as expected (the base collects 1613; +8 is the new file) |

  The skips are the known two: the integration matrix (env-gated) and the `mihr` re-wrap case.
- **Architecture report** (`python tests/architecture/test_architecture.py`, rc 0 on both):
  - 131 modules;
  - runtime edges 449 → 451, top-level 347 → 349;
  - no PROBLEM line;
  - outside the edge counts, the only difference is `update_po`'s line numbers.
  - This matches `arch-report-l3c2.txt`.
- **`check_prints`** (absolute paths):
  - `--all` over `wt/tools` and `wt/build_files` gives 24 ERROR / 93 WARN / 171 legitimate, matching the record.
  - The six changed production files go from 46 errors on the base to 4. The 42 removed are the 4 wrappers and the
    38 calls.
  - The 4 that remain are pre-existing `print()` calls in `index_builder`: `UNCHANGED_INDEX_MESSAGE` ×2 and
    "SEARCH inputs …" ×2, at lines 427–465. They are outside L3c's scope (N5).

## 8. Notes (non-blocking)
- **N1:** `is_process_handler` could `return bool(getattr(handler, _OWNED, False))` to honour its annotation.
- **N2:** two of the six new failure levels are not pinned by any test:
  - `index_builder`'s "RST root not found" (R1);
  - `po_shortcuts`' JSON-decode and IO branches (R2).
  - These are cheap to add alongside the existing missing-PO and missing-table cases. Alternatively, say in the
    record that one branch per module is the protected example.
- **N3:** the levels of routine success lines are unpinned. This is acceptable: they are a choice, not a contract.
  - R7: `index_loader` "pre-warmed" DEBUG.
  - R8: `update_po`'s four commit-instruction INFO lines. Visible output that a developer copies; if it is meant to
    stay visible by default, one assertion on "cd locale" at INFO would pin it.
- **N4:** `po_shortcuts` reports "Language folder not found" at ERROR, then exits 0 (pre-existing; the test codifies
  rc 0). An ERROR with a success status is inconsistent for a CLI. Consider exit 1 in a later change; it is not this
  patch's concern.
- **N5:** `index_builder` still has 4 `print()` calls in a Sphinx-side module, which `check_prints` flags. If any of
  them is a parsed line, it needs `# stdout-contract`; otherwise it should become a logger call. This belongs to a
  later L3 step; record which.

## 9. Records
- `pre-commit-review.md`'s claims hold:
  - the shim counts;
  - the levels;
  - 16/16 negative controls;
  - 1621 collected;
  - the architecture and `check_prints` deltas.
- §4.3 states the repeat of the configuration WARNING, but says "each PO change". It is up to twice per change (S2),
  so §4.3 should say so whichever way S2 is resolved.

---

## Verification of fixes

**Verdict: accept. S1, S2, N1 and N2 are fixed. One correction to the author's correction remains open: V1, on the
records only.**

### Setup
- The new patch matches the mirror. Its SHA-256 is `bc72eb2ddbc490dbac88a2032674d2ec5a195b310c1332c2143f697456e437c6`.
- The patch went onto e3a681813 with `git apply --3way` in a fresh worktree, `$S/cp8/l3c-review/v2`. All 10 files
  applied cleanly.
- R66-1 (990e5614a) touches only `tests/architecture/test_architecture.py`.

### The fixes
- **S1 (fixed).** `_env()` now drops `PYTHONPATH` (and `BF_VERBOSE`), so each CLI runs as `make` runs it. My R3 mutant
  (the `update_po` `sys.path.insert` removed) is now killed.
- **S2 (fixed).** A `_BuildConfigError` is logged without `exc_info`. It is logged only when its text differs from
  `_CONFIG_FAILURES[project_root]`. The memo entry is popped on success.
  - The snapshot failure (a bare `Exception`) keeps its traceback.
  - The new test checks four failing calls with two distinct texts. It expects exactly two WARNINGs, both with
    `exc_info is None`.
- **N1 (fixed).** `is_process_handler` now returns `bool(...)`.
- **N2 (fixed).** The index_builder test now covers "RST root not found". The po_shortcuts test now covers an
  undecodable table. My R1 and R2 mutants are killed.

### `_CONFIG_FAILURES`: bounds, project roots and test leaks
- **Bounds.** The memo holds one string per distinct `project_root`. `serve_docs` has a single root, so it holds at
  most one entry. It cannot grow without bound.
- **No leak between roots.** The memo is keyed by root, and a failure under one root never suppresses another.
- **Tests.** Only `tests/test_logging_cli_and_search.py` reaches the real `_config_for`, and it monkeypatches
  `_CONFIG_FAILURES` to `{}`. `tests/search/test_po_watcher.py` stubs `_config_for` out.
  - L3b's fixture does not reset the dict, but nothing in today's suite can leak through it.
  - The latent risk: a future test that resolves a fixed root, with the same error text, in the same xdist worker
    would have its WARNING suppressed. The sibling cache `_RESOLVED` already has the same property.
  - Recommendation: no change now. Any future test of `_config_for` should monkeypatch both dicts, as this one does.
- **Clearing on success is unobservable (note).** After a success, `_RESOLVED[project_root]` short-circuits every
  later call, so `from_environment` never runs again for that root. The `pop` is hygiene only.
  - That is why my R12 mutant (the pop deleted) survives. It is harmless.
- **No lock (note).** The poll thread and the HTML thread can call `_config_for` concurrently. The dict accesses are
  unlocked, so a race can at worst log the same text twice. No state is corrupted.
  - This is acceptable for a diagnostic, and `_RESOLVED` is unlocked in the same way.

### Mutants rerun on v2
The reference copies are the patched files. Every mutation was reverted, and no unstaged diff was left.

| # | Mutation | Result |
|---|---|---|
| R1 | RST root at DEBUG | **killed** (was survived) |
| R2 | undecodable table at DEBUG | **killed** (was survived) |
| R3 | `update_po` bootstrap removed | **killed** (was survived) |
| R4 | `is_process_handler` returns True | killed |
| R5 | snapshot failure at ERROR | killed |
| R6 | configuration failure with `exc_info` again | killed |
| R7 | `index_loader` "pre-warmed" at INFO | survives (N3, accepted) |
| R8 | `update_po` "cd locale" at DEBUG | survives (N3, accepted) |
| R9 | `po_shortcuts` with no configure call | killed |
| R10 | `po_shortcuts` per-file change line at DEBUG | killed |
| R11 | `update_po` configures after `main()` | killed |
| R12 (new) | memo not cleared on success | survives (unobservable; see above) |
| R13 (new) | dedupe removed, every failure logged | killed |
| R14 (new) | dedupe ignores the text (once ever per root) | killed |

### V1: the `check_prints` correction is itself an artifact of the working directory
- **The author's claim.** The 24 remaining errors are all in `serve_docs`, and the `index_builder` prints are WARNs.
- **What check_prints actually does.**
  - It resolves `repo_root` from its own location, which is the main checkout.
  - It classifies a file by its path relative to `repo_root` or to the **current directory**
    (`check_prints.py` lines 360–363).
  - When run with absolute worktree paths from a directory outside the worktree, every worktree file falls back to
    an absolute path. `SPHINX_SIDE_MODULES` (`tools/search/index_builder.py`) and the Sphinx-import map then never
    match.
  - So `index_builder`'s `print()` calls are reported as legitimate CLI output (`INFO`), not as WARNs.
  - In that mode the count is 24 / 93 / 171: the author's figure, and mine in the first pass.
- **Run from the worktree root** (cwd = v2), the classification is correct:
  - e3a681813 unpatched: 70 ERROR / 85 WARN / 172 legitimate.
  - With the patch: **28 ERROR / 85 WARN / 172 legitimate**.
  - The difference is exactly the 42 shim lines, in `index_builder` (11), `index_loader` (3), `po_watcher` (18) and
    `po_shortcuts` (10). Nothing is added.
  - The 28 that remain: 24 in `serve_docs` (L3e), plus the 4 `print()` calls in `index_builder` (lines 427, 446, 463,
    465), which are ERRORs in a Sphinx-side module.
- **Conclusion.** My N5 stands. My first-pass "46 → 4" also came from a run whose cwd was the worktree. Its `--all`
  line did not, which is why the two disagreed.
- **Action (records only; not blocking).**
  - Record the check_prints figures from the worktree root: 70 → 28 on e3a681813.
  - Assign the 4 `index_builder` prints to a later L3 step: mark each `# stdout-contract` if it is parsed, or turn
    it into a logger call.
  - Noted for whoever owns `.cursor`, not changed by me: check_prints' classification silently depends on cwd.

### Full suite (v2)
- **Command.** The standard command, from the worktree root, with the complete output in
  `$S/cp8/l3c-review/full-v2.txt`.
- **Load.**
  - At the start, 09:12:59: 6.40 / **9.73** / 10.87.
  - At the end, 09:19:30: 71.77 / 51.84 / 29.80. Other lanes' runs began during it; it started inside the limit.
- **Result.** **1619 passed, 2 skipped, 48 subtests passed, rc 0**, in 390.9 s. **1621 collected**, as expected
  (R66-1 adds no tests). The skips are the usual two.
