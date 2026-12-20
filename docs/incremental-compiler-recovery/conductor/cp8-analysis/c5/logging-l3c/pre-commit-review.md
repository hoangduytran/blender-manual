# C5 logging L3c: pre-commit review (on a57f6de0c, the local L3b commit on C5h-0)

- **Architecture:** `architecture-review.md` in this folder (with its addendum for the rebase and N3/N4) and
  `../architecture-review.md` §L3c, both written before the code.
- **First version:** built on d717ac292 (`patch-d717ac292.patch`). Its full suite was stopped unfinished when the
  rebase instruction arrived (`full-d717ac292-stopped.txt`); that partial run is no evidence.
- **This version:** rebased onto a57f6de0c by a clean `git apply --3way`, plus N3 and N4.
- **Revision after the independent review** (`review-logl3c.md`, accepted with S1, S2 and notes N1–N5):
  - **S1:** the CLI tests' `_env()` drops `PYTHONPATH`, as `make` runs the scripts, so `update_po`'s own tools-path
    bootstrap is what finds `common`. Mutant R3 is now killed (NC17, `ModuleNotFoundError: No module named 'common'`).
  - **S2:** "cannot resolve the build configuration" is a WARNING without a traceback, logged only when the error
    text for that project root changes (`_CONFIG_FAILURES`; cleared when a resolution succeeds). The snapshot
    failure keeps its traceback. New test plus NC18 and NC19. §4.3 is corrected.
  - **N1:** `is_process_handler` returns `bool(...)`.
  - **N2:** "RST root not found" (`index_builder`, mutant R1) and the JSON-decode error (`po_shortcuts`, mutant R2)
    are pinned by tests; NC20 and NC21. The IO branch stays unpinned: the decode branch is the protected example of
    the data-file errors.
  - **N3, N4, N5:** recorded in §7.

## 1. Complete diff read (`patch.patch`, 10 files, +299/−117)
**Retired shims and their callers.** All the shim calls are rewritten, none lost. Before, there were 38 `debug_log(`
calls and 4 shim definitions in the 4 modules (`grep -c` on a57f6de0c: 42 lines in all); after, there are 0
(`grep -rn debug_log tools` lists `serve_docs.py` only, for L3e).

**`tools/search/index_builder.py`** (Sphinx side, keeps the Sphinx adapter):
- the shim is gone;
- the 8 `build_index` progress lines stay `_logger.debug`;
- `_main`'s "PO file not found" and "RST root not found" become `_logger.error`, before `sys.exit(1)`. Both were
  silent before.

**`tools/search/index_loader.py`** (Sphinx side):
- the shim is gone;
- "pre-warmed" stays DEBUG;
- "Search index not found … (run make search-index)" becomes `_logger.info`, with a comment: INFO, not WARNING, by
  the S1 reasoning.

**`tools/search/po_watcher.py`** (not Sphinx side):
- `import logging` and `_logger = logging.getLogger(__name__)` replace the Sphinx adapter and the shim;
- "snapshot load failed" becomes `_logger.warning(…, exc_info=exc)`;
- "cannot resolve the build configuration" becomes `_logger.warning(…)` without a traceback, reported once per change
  of the error text for a project root (`_CONFIG_FAILURES`, review S2);
- the `_load_po_snapshot` docstring is updated;
- the 15 other calls stay `_logger.debug`.

**`tools/translations/po_shortcuts.py`** (CLI):
- it imports `logging` and `configure_process_logging`; `_logger = logging.getLogger(__name__)`; the shim is gone;
- `__main__` starts with `configure_process_logging()`, replacing `basicConfig(DEBUG, '%(message)s')`;
- the data-file errors, the missing language folder and the usage line become ERROR;
- "Loaded …", "Compiled …" and the per-file change line become INFO;
- "Scanning …" stays DEBUG.

**`tools/translations/update_po.py`** (CLI):
- it gains a tools-path bootstrap (the same form as po_shortcuts) and imports `configure_process_logging`;
- `__main__` starts with `configure_process_logging()`, replacing `basicConfig(DEBUG, file:func:line …)`;
- the comment on the stdlib logger is updated;
- the record format becomes `LOG_FORMAT`. The four commit-instruction lines stay INFO records; they were prefixed
  before too.
- The pre-existing unused `shlex.quote` import is left alone: it is upstream and not mine (pyflakes reports it on the
  base as well).

**`tools/common/process_logging.py`** (N4):
- `is_process_handler(handler)` is now public and returns `bool(...)` (review N1);
- `configure_process_logging` uses it.

**Tests**
- `tests/logging_isolation.py` and `tests/test_logging_isolation.py` (N4, N3):
  - they use `is_process_handler`;
  - the undo test also changes the root level and asserts that it is restored.
- `tests/test_logging_cli_and_search.py` (new, 8 tests). Its `_env()` removes `PYTHONPATH` and `BF_VERBOSE`, as
  `make` runs the CLIs (review S1):
  - **po_shortcuts:** the real CLI runs on a temporary repository-layout copy (`tools/translations`, a copied
    `tools/common`, `locale/xx`), so the checkout's `locale/` is never touched. The tests cover the INFO report in
    `LOG_FORMAT` with an empty stdout, the DEBUG scan only under `BF_VERBOSE=1`, and the usage, missing-folder,
    missing-table and undecodable-table errors (review N2).
  - **update_po:** its `__main__` block runs with `main()` replaced by a probe. It asserts the owned handler and that
    INFO shows while DEBUG does not. Without `PYTHONPATH`, it also tests the script's own bootstrap (S1).
  - **index_builder:** the CLI with a missing PO, then with a missing RST root (review N2), gives one ERROR on
    `sphinx.__main__` and exit 1 each.
  - **po_watcher:** the snapshot WARNING with `exc_info`; the configuration WARNING without a traceback, once per
    change of the error text (two identical failures, then a different one, then that again: two records).
  - **index_loader:** a missing index gives one INFO.

**`tests/architecture/test_architecture.py`**
- `LOGGING_CONFIG_EXCEPTIONS` is now `{}`, with a comment, and its ceiling goes from 2 to 0. `_CLI_BASIC_CONFIG` is
  deleted.
- `LOGGING_ENTRY_POINTS` gains `translations.update_po::<main>` and `translations.po_shortcuts::<main>`; its ceiling
  goes from 9 to 11.
- RETIRED_SYMBOLS gains the module-scoped `debug_log` for 4 modules (`_DEBUG_LOG_SHIM`); the floor goes from 47 to 51.

## 2. Inventory of additions
- **Architecture report** (`arch-report-l3cbase.txt` against `arch-report-l3c2.txt`):
  - 131 modules on both;
  - runtime edges go from 449 to 451, the two new ones being `update_po → common.process_logging` and
    `po_shortcuts → common.process_logging`;
  - the SCCs are unchanged, and there is no PROBLEM line;
  - the only other differences are `update_po`'s Git line numbers.
- **Parsers:** a grep over `tests`, `tools` and `build_files` (`*.py`) for every changed message text finds no
  reader outside the new test file and the five modules.

## 3. Nothing superseded left behind
- **check_prints** (`.cursor` checker, `--all`, absolute paths): the base gives 66 ERROR / 93 WARN / 171, and L3c
  gives 24 / 93 / 171.
  - The 42 errors removed are exactly the four modules' `debug_log` wrappers (4) and calls (38).
  - Nothing is added.
- pyflakes: clean on every changed file apart from `update_po`'s pre-existing `shlex.quote`.
- No debugging statement, no commented-out code, and no added line over 120 characters.

### 3a. Code-retirement audit
```
Introduced:        po_watcher/po_shortcuts/update_po stdlib loggers; index_builder _main ERRORs; index_loader INFO;
                   po_watcher WARNINGs with exc_info; po_shortcuts INFO/ERROR levels; configure_process_logging at
                   both CLI __main__ blocks (+2 entry points); process_logging.is_process_handler (N4);
                   tests/test_logging_cli_and_search.py (8 tests); RETIRED module-scoped debug_log x4;
                   po_watcher._CONFIG_FAILURES (report a configuration error once per change, review S2).
Superseded:        the debug_log shims of index_builder, index_loader, po_watcher, po_shortcuts; the two CLI
                   basicConfig calls; LOGGING_CONFIG_EXCEPTIONS' two entries; tests' use of the private _OWNED.
Removed:           4 shim definitions and their 38 calls (rewritten); 2 basicConfig calls; _CLI_BASIC_CONFIG; the
                   po_shortcuts/po_watcher Sphinx-adapter imports; logging_isolation's _is_owned.
Remains, and why:  serve_docs's debug_log shim and its 24 calls (L3e, built on L3c-1, auditor R65); watcher
                   exception information (L3d); LOG-2 by ruling (b) (L3f, after L3e); update_po's 4 commit-
                   instruction lines stay INFO records (printing them bare is a channel change, left to the
                   Conductor).
Temporary or experimental code remaining:  none.
                   Review N5: index_builder's 4 print() calls (UNCHANGED_INDEX_MESSAGE x2, "SEARCH inputs" x2) are
                   decided at L3f/L7: each becomes a # stdout-contract line or a logger call.
Permanent behavioural coverage preserved:  yes; added: both CLIs' process logging, the failure levels of the four
                   modules (with RST root and table decode, review N2), the update_po bootstrap without PYTHONPATH
                   (review S1), the once-per-change configuration WARNING (review S2), and the root-level restore
                   (L3b N3).
Unnecessary complexity or duplication:  none. The 4 shims were duplicates of one another.
```

## 4. Validation (on a57f6de0c)
1. **Full suite** (`full.txt`, complete output, with `uptime` before and after): **1619 passed + 2 skipped = 1621
   collected**, exit 0, after the review fixes. The fixes add assertions to existing tests and rename one, so the
   count is unchanged. The 5-minute load was 9.73 at the start and 10.01 at the end.
   - The base collects 1613 (`base-collect.txt`); the new test file adds 8.
   - The run before the review revision is kept as `full-before-review-fixes.txt`: 1619 passed + 2 skipped = 1621,
     exit 0; the 5-minute load was 7.77 at the start and 18.86 at the end.
2. **Negative controls** (`negative-controls.txt` with the complete pytest output of each, `nc_l3c2.zsh`, on l3c2nc =
   a57f6de0c + patch). All 21 fail as required, and every mutation was reverted:

| NC | Mutation | Result |
|---|---|---|
| NC1 | po_shortcuts `basicConfig` back | 3 CLI tests and check i fail |
| NC2 | report at DEBUG | fails |
| NC3 | scan at INFO | fails |
| NC4 | missing folder at DEBUG | fails |
| NC5 | update_po configure removed | the probe and check i fail |
| NC6 | index_builder missing PO at DEBUG | fails |
| NC7 | po_watcher `exc_info` dropped | fails |
| NC8 | po_watcher Sphinx adapter kept | 2 fail |
| NC9 | configuration failure at DEBUG | fails |
| NC10 | index_loader at WARNING (S1) | fails |
| NC11 | index_loader at DEBUG | fails |
| NC12 | po_watcher shim restored | check h fails |
| NC13 | retired entry dropped below the floor | check h fails |
| NC14 | stale configuration exception re-added | check i and the ceilings fail |
| NC15 | root-level restore removed (N3) | fails |
| NC16 | `is_process_handler` returns False (N4) | the isolation test and `test_a_second_call_changes_nothing` fail |
| NC17 | `update_po` bootstrap removed (review S1, mutant R3) | the probe fails: `No module named 'common'` |
| NC18 | configuration failure reported on every resolution (S2) | the once-per-change test fails |
| NC19 | configuration failure with its traceback again (S2) | the once-per-change test fails |
| NC20 | "RST root not found" at DEBUG (N2, mutant R1) | the index_builder CLI test fails |
| NC21 | "cannot decode data file" at DEBUG (N2, mutant R2) | the po_shortcuts failure test fails |

3. **Behaviour changes (visible)**
   - po_shortcuts and update_po print `LOG_FORMAT` records on stderr. Their routine detail (Scanning, `>>>`) shows
     only under BF_VERBOSE.
   - index_builder's CLI now says why it exits 1.
   - serve_docs, through po_watcher, can show two failure-only WARNINGs:
     - "snapshot load failed", with its traceback;
     - "cannot resolve the build configuration", without a traceback. A failure is not cached, so one PO change may
       resolve up to twice (`_poll`, then `_rebuild_html` with `cfg=None`), and the condition persists across saves.
       The WARNING is therefore logged only when the error text for that project root changes: once per state
       change, not once or twice per save (review S2). Under `serve_docs`, which passes `build_config`, this path is
       reached only for a language added after startup.
   - A missing search index is reported once per language at server startup, at INFO.
   - Nothing new appears per save when there is no failure.

## 5. Independent review
`review-logl3c.md` (mirror): **accept**, with S1 and S2 should-fix and notes N1–N5. All 38 shim calls were matched on
the AST, none lost. S1, S2, N1 and N2 are fixed in this revision (see the top); N3–N5 are recorded in §7.

## 6. Qualification
No Reduced Manual run. po_watcher and index_loader change only on failure paths, which the unit tests cover, and
their routine lines stay DEBUG. The CLIs are covered end to end by the subprocess tests.

## 7. Review notes recorded, not changed here
- **N3:** the levels of routine success lines are a choice, not a contract, and stay unpinned: `index_loader`
  "pre-warmed" at DEBUG (mutant R7) and `update_po`'s four commit-instruction INFO lines (mutant R8).
- **N4:** `po_shortcuts` logs "Language folder not found" at ERROR and exits 0. This is pre-existing, and the test
  records today's exit code. Changing it to exit 1 is a behaviour change, left for a later increment.
- **N5:** `index_builder`'s four `print()` calls (`UNCHANGED_INDEX_MESSAGE` ×2 and "SEARCH inputs …" ×2), in a
  Sphinx-side module, are decided at L3f/L7: each becomes either a `# stdout-contract` line or a logger call.
