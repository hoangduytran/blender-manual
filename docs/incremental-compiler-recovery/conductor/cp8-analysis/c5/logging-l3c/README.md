# CP8 C5 logging L3c (309f32968): the search and CLI `debug_log` shims are retired

**Shims removed.** The four `debug_log` shims (38 calls) in `index_builder`, `index_loader`, `po_watcher` and `po_shortcuts` are replaced by loggers, with no message lost (checked on the AST).
- The two modules that run inside Sphinx keep Sphinx's logger.
- "Search index not found" is now INFO, so a `-W` build cannot fail on it.

**Configuration.** `update_po` and `po_shortcuts` now configure logging through `configure_process_logging()` instead of `basicConfig`.
- `LOGGING_CONFIG_EXCEPTIONS` goes from 2 to 0.
- `LOGGING_ENTRY_POINTS` goes from 9 to 11.
- `RETIRED_SYMBOLS` goes from 47 to 51.

**From the L3b review**
- N4: the public `process_logging.is_process_handler` replaces the private `_OWNED`.
- N3: the root-level restore is now tested.

**From the L3c review**
- S1: the CLI tests no longer pass `PYTHONPATH`, so they test the CLIs' own bootstrap.
- S2: a `po_watcher` configuration failure is a WARNING without a traceback, logged once per change of error text.
- N1 and N2 are fixed as well.

**`check_prints` (review V1).** Measured from the worktree root, which is the correct way to run it, errors go from 70 to 28. The author's own record shows 66 → 24 because it was measured from outside the worktree.
- 24 of the remaining 28 are in `serve_docs`, for L3e.
- 4 are the `index_builder` prints, for L3f (N5).

**Records**
- `architecture-review.md`, `pre-commit-review.md`, `commit-message.txt`, `files.txt`
- `negative-controls.txt`: 21 of 21 fail as required.
- `full*.txt`, `arch-report-*`, `check_prints-*`
- Independent review: `../../../audits/review-cp8-logging-l3c.md`, accepted; its fixes were verified.
- `309f32968-exact.txt`: the exact-commit suite, 1625 passed, 2 skipped, 1627 collected (1613 + 6 from PE-1 + 8).

**Load gate (Conductor correction).** The gate in my exact-run wrapper read field 2 of `vm.loadavg`, which is the 1-minute average, not the 5-minute one. Every exact-run file records `uptime` at its start and end, which gives the real 5-minute figures. From this commit on, the gate uses the 5-minute average.
