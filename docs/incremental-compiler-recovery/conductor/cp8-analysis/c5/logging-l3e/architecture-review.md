# C5 logging L3e: architecture review (written before the code)

- **Scope:** `tools/serve_docs.py` retires its `debug_log` shim; the startup banner, the port and bind failures and
  the search failures become visible at the right levels. This is the owner's 03:06 rule "Restore the suppressed
  server startup, port-binding and failure messages", and the plan's L3e row (`../architecture-review.md` §L3e).
- **Base, and why it is stacked.** The base is d8c2bdacb, which contains L3c-1 (917e6a947), plus the accepted L3c
  patch as revised after its review (`l3c-base.patch`, sha256 `bc72eb2d…`, staged in the worktree index). The L3e
  patch is the unstaged diff on top of it.
  - L3c and L3e both edit the `RETIRED_SYMBOLS` block and its floor in `tests/architecture/test_architecture.py`.
    Built side by side, they would conflict on the floor line.
  - Stacked, L3e can retire `debug_log` globally, as the plan says: after L3c, `serve_docs` holds the last shim.
  - If L3c changes again before it is committed, L3e is re-applied onto it and re-validated.
- **Worktrees:** `$S/cp8/logimpl/l3e` (work) and `l3enc` (negative controls), both d8c2bdacb + L3c.

## Inventory on d8c2bdacb (L3c-1 included), checked against the auditor's R65 (no shim call lost)
`grep -c 'debug_log(' tools/serve_docs.py` gives 24: 1 definition (`:84`) and **23 calls**. The L3 plan said
"24 calls"; that count included the definition. `_logger` is the Sphinx adapter (`:66`, `:81`). L3c-1's own two
records (`:1484` WARNING "Reload marker kept", `:1497` INFO "Removed … stale reload marker(s)") already use `_logger`.

| Line | Message | Today | L3e level | Why |
|---|---|---|---|---|
| 95 | PO search engine not available: %s (import time) | DEBUG | WARNING, logged in `main` after configuration | search is off for the whole run; at import there is no handler yet, so the record would reach only `lastResort` |
| 1132 | api/search query=%r … per request | DEBUG | DEBUG | per-request detail |
| 1182 | api/search error: %s | DEBUG | ERROR, `exc_info` | a failed search request, sent to the client as an error |
| 1377 | Terminated pid %s | DEBUG | INFO | a stop/restart action the user asked for |
| 1523 | \nShutting down. | DEBUG | INFO, without the `\n` | lifecycle |
| 1644 | No state file found at %s; using current defaults. | DEBUG | DEBUG | the plan's "state-file fallback" |
| 1665 | serve_docs: %s (BuildConfigError) | DEBUG | ERROR | exits with `CONFIGURATION_ERROR` |
| 1687, 1695 | Port %s still in use; aborting. | DEBUG | ERROR | exits with `FAILURE` |
| 1690 | Killed. Exiting. (unless `--quiet`) | DEBUG | INFO | lifecycle |
| 1698 | Port %s is already in use. Use --kill or --restart. | DEBUG | ERROR | exits with `FAILURE` |
| 1704 | No process listening on %s:%s (unless `--quiet`) | DEBUG | INFO | lifecycle |
| 1717 | No build/%s/ found; falling back to build/html/ … | DEBUG | INFO | served, with a hint |
| 1726 | Missing build output for: %s — run 'make build' first. | DEBUG | WARNING | those languages 404 |
| 1746 | Cannot bind to %s:%s — %s | DEBUG | ERROR | exits with `FAILURE` |
| 1748 | Thread pool: %d workers (cpu_count - 2) | DEBUG | INFO | banner |
| 1803 | MultiPOWatcher started (…) | DEBUG | INFO | banner |
| 1806 | Stage 6: PO watcher disabled; live coordinator owns events | DEBUG | INFO | banner |
| 1809 | \nServing Blender manual at %s | DEBUG | INFO, without the `\n` | banner |
| 1811 | the per-language URL lines | DEBUG | INFO | banner |
| 1813 | Search: … | DEBUG | INFO | banner |
| 1814 | Live-reload on: … | DEBUG | INFO | banner |
| 1815 | Press Ctrl-C to stop.\n | DEBUG | INFO, without the `\n` | banner |

That is 23 calls in, 23 logger calls out. The `--quiet` gates are kept as they are.

**The leading and trailing `\n`.** Inside a `LOG_FORMAT` record, a leading newline leaves the prefix alone on its
own line, and a trailing one leaves an empty line (the L3c review's cosmetic note). They are dropped. No reader
parses these texts: a grep of `tools`, `tests`, `build_files`, the Makefile and `make.bat` finds none. The only hits
are plan documents and earlier qualification evidence. `launcher.py:473` prints its own "Press Ctrl-C to stop." and
is not touched.

## Logger
- `serve_docs` is not on the Sphinx side: check i's `sphinx_side_modules` excludes it, and the architecture test
  asserts that at `:1674`. By LR-1 it takes `logging.getLogger(__name__)`. That is `__main__` when run as a script,
  or `serve_docs` when imported; both are in `PROJECT_LOGGER_NAMESPACES`, so INFO is shown by default and DEBUG
  under BF_VERBOSE.
- The logger name in the output changes from `sphinx.__main__` to `__main__`. L3c-1's two reload-marker records
  change name with it. Only qualification evidence quotes that name; no test or tool parses it.
  `tests/search/test_reload_marker_lifecycle.py` replaces `serve_docs._logger` with its own logger, so it is
  unaffected.
- `serve_docs::main` is already a `LOGGING_ENTRY_POINTS` entry, and it calls `configure_process_logging()` first.
- The `sphinx.util.logging` import goes. That removes one `serve_docs → sphinx` edge, if no other import of `sphinx`
  remains in the module; the report will show it.

## Retirement
- The `debug_log` definition is deleted.
- `RETIRED_SYMBOLS` gains a **global** `debug_log` entry: after L3c and L3e, no production module defines one. The
  owner said "Do not copy debug_log from find-replace", so the name is retired everywhere, not per module. The
  four qualified L3c entries stay: the floor only rises (auditor R37-1). The floor goes from 51 to 52.
- check_prints: the 24 serve_docs errors (1 wrapper and 23 calls) should go, leaving the 4 `index_builder` prints
  (N5, L3f/L7).

## Behaviour
- **Logging only.** No exit code, no control flow and no `--quiet` gate changes; the counter-order lesson of L3d
  applies. The one structural change: the import-time search failure is kept in `_SEARCH_IMPORT_ERROR` and logged
  in `main` after configuration, instead of at import with no handler. When search is available this is a no-op.
- **Volume.** On each server start, with BF_VERBOSE unset, the banner prints about 6 + N INFO lines, where N is
  the number of languages. That is under the plan's estimate of 8 for the Reduced Manual's 2 languages. Nothing new
  is printed per request or per save: the per-request query line stays DEBUG.
- **The `api/search` error** now carries the traceback (`exc_info`), as an ERROR record. The client still gets the
  same error event.

## Tests (new `tests/search/test_serve_docs_logging.py`)
- **A subprocess on a temporary build root** (`--build-config` from a fixture build configuration, port 0 not
  allowed by the configuration, so a free port is chosen by the test):
  - the INFO banner appears in `LOG_FORMAT` on `__main__`, and stdout stays empty;
  - with the port held by a test socket and neither `--kill` nor `--restart`: one ERROR "Port … is already in use",
    and a nonzero exit.
  The subprocess runs without conftest's `PYTHONPATH`, as `make` runs it (the L3c S1 lesson).
- **In-process:** an `api/search` failure gives one ERROR record with `exc_info`, and the client error event is
  unchanged.
- **Check h** covers the global retirement, through the existing retired-symbol tests.
- **Negative controls:** the banner at DEBUG; the port error at DEBUG; `exc_info` dropped from `api/search error`;
  the shim restored (check h); the floor lowered; the stdlib logger replaced by the Sphinx adapter (if a test can
  see the name).

## Risks
- **E-R1:** a subprocess server test is slow or flaky. Mitigation: a short timeout, a free port, kill in `finally`,
  and no search index, so the prewarm threads only log INFO "not found".
- **E-R2:** L3c changes again. Then L3e is re-applied and re-validated, as above.
- **E-R3:** more banner lines in the soak logs. Qualification measures the count, and with no per-request or
  per-save lines, the save latency should not change.
