# C5 logging L3c: architecture note (written before the code)

This note extends `../architecture-review.md` §L3c with what I read on the new base.

- **Base:** d717ac292 (origin: L3a 8383c8cb3, C5k 9a9ce9345, L3c-1 917e6a947). Worktree `$S/cp8/logimpl/l3c`.
- **Files:** none in common with L3c-1 (`serve_docs.py`, durability) or C5k (`launcher.py`, `build_config.py`).
  serve_docs stays for L3e, which the auditor's R65 requires to be built on L3c-1.
- **L3b:** independent (tests only), and in review on 7d5993e13. L3c touches `test_architecture.py` in other hunks
  (check i collections, RETIRED_SYMBOLS).

## Inventory on d717ac292 (debug_log calls per module)
| Module | Side (check i closure) | Logger now | Calls | Shim |
|---|---|---|---|---|
| search.index_builder | Sphinx side | `sphinx.search.index_builder` | 10 | :33 |
| search.index_loader | Sphinx side | `sphinx.search.index_loader` | 2 | :35 |
| search.po_watcher | not Sphinx side (serve_docs) | `sphinx.search.po_watcher` | 17 | :90 |
| translations.po_shortcuts | not Sphinx side (CLI) | `sphinx.translations.po_shortcuts` | 9 | :60 |
| translations.update_po | not Sphinx side (CLI, `make update_po`) | stdlib `__name__` | 0 (direct `_logger`) | none |

## Rules applied (owner 03:06, LR-1, L3a S1 ruling)
- **Which logger.** Sphinx-side modules keep the Sphinx adapter; the others take `logging.getLogger(__name__)`.
- **Which level.** Routine progress stays DEBUG. A failure the user must see gets a visible level:
  - **Sphinx-side modules: never WARNING or ERROR for a condition that is no defect of a build**, by the same
    reasoning as S1, because `-W` would fail the build. The only Sphinx-side ERRORs are in `index_builder._main`,
    which is the CLI process and never inside Sphinx.
  - **Not Sphinx side:** WARNING or ERROR as fits, with `exc_info` where an exception is caught (03:06, complete
    exception information).
- **No new configuration.** The CLIs call `configure_process_logging()` as their first statement: INFO by default,
  DEBUG under BF_VERBOSE.

## Changes, call by call
**index_builder** (Sphinx side; the shim is removed, and `debug_log(` becomes `_logger.debug(`):
- `build_index`'s 8 progress lines stay DEBUG.
- `_main`: `PO file not found` and `RST root not found` become `_logger.error` (both exit 1).
  - They are silent today: D1's family, since `_main` configures first (L2) but logs at DEBUG.
  - `_main` is the `make search-index` CLI process, not inside Sphinx.

**index_loader** (Sphinx side):
- `prewarm` "pre-warmed" stays DEBUG.
- "Search index not found for lang=%s (run make search-index)" becomes **INFO**.
  - Search is unavailable for that language, and the user should see that by default.
  - INFO, not WARNING, by the S1 reasoning: the module is Sphinx side, though `prewarm` is called only from
    serve_docs today.

**po_watcher** (not Sphinx side):
- `_get_logger` becomes `logging.getLogger(__name__)`, so the records move from `sphinx.search.po_watcher` to
  `search.po_watcher`. Both namespaces are at the project level.
- `snapshot load failed for %s: %s` becomes **WARNING with `exc_info`**. The diff then falls back to a full HTML
  rebuild, and today the exception is swallowed silently.
- `cannot resolve the build configuration: %s` becomes **WARNING with `exc_info`**. Index and HTML rebuilds are
  skipped for that language.
- Everything else stays DEBUG: tracking, rebuild queued, the changed-file lists, hot-swapped, the HTML rebuild
  started or skipped, PO missing, and no configuration, which follows the WARNING above.

**po_shortcuts** (CLI; `python3 tools/translations/po_shortcuts.py <lang>`):
- The `__main__` block's first statement becomes `configure_process_logging()`, replacing
  `basicConfig(level=DEBUG, format='%(message)s')`.
- `_get_logger` becomes `logging.getLogger(__name__)`: `__main__` as a script, `translations.po_shortcuts` when
  imported.
- Levels:
  - the data-file errors (cannot read, cannot decode, invalid table), the missing language folder and the usage line
    become **ERROR**;
  - the report lines ("Loaded …", "Compiled …", "… shortcut change(s) …") become **INFO**;
  - "Scanning %s" per file stays DEBUG.
- **Visible change.** Before, the output was bare `%(message)s` at DEBUG. Now it is `LOG_FORMAT` on stderr, the
  per-file scan lines show only under BF_VERBOSE, and the usage line has a record prefix.

**update_po** (CLI, upstream `make update_po`):
- `basicConfig(level=DEBUG, format=file:func:line …)` becomes `configure_process_logging()` as the first statement of
  `__main__`.
- It needs the same tools-path bootstrap that po_shortcuts has, because it imported nothing from `common` before.
  The bootstrap is placed before `import logging`'s user.
- The comment about stdlib versus Sphinx loggers is updated: the format now comes from the owner.
- `_logger.debug(">>> %s")` runs only under `VERBOSE=False`, a module constant, so it is dead today; unchanged.
- **Visible change:** the format becomes `LOG_FORMAT`. The commit-instruction lines ("cd locale", "git add -A",
  "git commit …") stay INFO records. They were already prefixed (`update_po.py:main:253 INFO: `), so they are no
  less copyable than before.
  - **Possible follow-up (not done):** print those 4 lines bare as CLI output. That changes a channel, so it is left
    to the Conductor.

**Check i (`tests/architecture/test_architecture.py`):**
- `LOGGING_CONFIG_EXCEPTIONS` becomes empty, and its ceiling goes from 2 to 0. `_CLI_BASIC_CONFIG` is deleted.
- `LOGGING_ENTRY_POINTS` gains `translations.update_po::<main>` and `translations.po_shortcuts::<main>`, and its
  ceiling goes from 9 to 11.
- **RETIRED_SYMBOLS** gains `search.index_builder::debug_log`, `search.index_loader::debug_log`,
  `search.po_watcher::debug_log` and `translations.po_shortcuts::debug_log`, module-scoped because `debug_log` is
  generic. The floor goes from 47 to 51.
- serve_docs's `debug_log` is retired in L3e, on L3c-1.
- `PROJECT_LOGGER_NAMESPACES`: the entry points' closure gains nothing new; `translations` and `__main__` are
  already named. The namespace check confirms it.

## Tests (each with a negative control)
1. **po_shortcuts CLI, in a subprocess** with a temporary `locale/<lang>` tree and table. `PO_DIR` and `TABLE_FILE`
   are module constants, so the run goes through `runpy` with patched constants, or through the real CLI on a temp
   copy; I choose the cheaper, faithful option when I write it.
   - It asserts the INFO report lines in `LOG_FORMAT`, the "Scanning" lines only under `BF_VERBOSE=1`, and the usage
     error at ERROR with exit 2.
   - NC: report lines back to DEBUG; `basicConfig` restored (check i fails).
2. **update_po.** `main()` needs sphinx-intl and Git. The test runs the `__main__` block with `main` replaced in a
   subprocess, and asserts that the root handler is the owned one and that `translations`/`__main__` are at INFO.
   - NC: the configure call removed (check i fails; the test fails).
3. **index_builder `_main` with a missing PO**, in a subprocess: one ERROR record and exit 1. NC: level DEBUG.
4. **po_watcher**:
   - `_load_po_snapshot` on an unparseable file gives one WARNING record with `exc_info` on `search.po_watcher`
     (caplog);
   - `_config_for` with a failing configuration gives a WARNING with `exc_info`.
   - NC: no `exc_info`; DEBUG; the Sphinx adapter kept (record name `sphinx.search.po_watcher`).
5. **index_loader `prewarm`** with no index gives an INFO record. NC: WARNING (fails on the level assertion) and
   DEBUG.
6. **Check i:**
   - a `debug_log` defined again in any of the 4 modules fails (check h, retired);
   - a `basicConfig` reintroduced in po_shortcuts fails (no exception left);
   - the ceilings are pinned.

## Risks
- **Parsers:** a grep over `tests/`, `tests/conductor/` and `tools/` for the changed message texts must show none
  outside the new tests. It is recorded in the pre-commit review.
- **Volume:** in serve_docs/liveall runs with BF_VERBOSE unset, only the two new po_watcher WARNINGs (failure-only)
  and the index_loader INFO (once per language without an index) can appear. Nothing per save.
- **Spawned workers:** none here; update_po uses `subprocess.Popen` only.

## Addendum, before the rebased code: base a57f6de0c, and L3b review N3 and N4 folded in
The Conductor's instruction: L3b was accepted (`../L3b/review-logl3b.md`) and committed locally as a57f6de0c, on top
of C5h-0. L3c rebases onto it and folds in two review notes.
- **Rebase.** `git apply --3way` of the d717ac292 patch (`patch-d717ac292.patch`) applied cleanly. L3b's check-i hunks
  and L3c's touch different lines of `test_architecture.py`.
- **N4, a private name imported by the tests.** `common.process_logging` gains a public helper,
  `is_process_handler(handler)`, which recognises the root handler that `configure_process_logging` installed.
  - `configure_process_logging` uses it itself.
  - `tests/logging_isolation.py` and `tests/test_logging_isolation.py` use it instead of `_OWNED`.
  - The L3c `update_po` probe uses it too.
  - `_OWNED` stays private.
  - The helper is not configuration, so check i's entry-point rules do not cover it. The name check covers only
    `configure_process_logging` and `use_debug_level`.
- **N3, the root-level restore was untested.** I keep the restore, because the owner sets the root to WARNING when it
  installs its handler. `test_an_entry_point_configuration_and_a_sphinx_setup_are_undone` now also changes the root
  level, and asserts the change before the restore and the original after it.
  - NC15: the root-level restore removed → the test fails.
  - NC16: `is_process_handler` recognises nothing → the isolation test fails, and so does
    `test_logging_setup::test_a_second_call_changes_nothing` (two handlers).
- **Not done here.** N1, N2 and N5 go to the lifecycle lane's R66-1 architecture-check work, as the Conductor said.
