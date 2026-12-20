# C5 logging L3b: architecture note (written before the code)

This note extends `../architecture-review.md` §L3b with what was measured before implementing it.

- **Base:** 06bb78140, in its own worktree `$S/cp8/logimpl/l3b`. It is independent of L3a, which is under review;
  `l3wt` is untouched.
- **Scope:** tests only. No file under `tools/`, `build_files/` or `conf.py` changes.

## V4: logging state that one test leaves for the next
**What is left behind, measured on 06bb78140.**
- After a test that runs a Sphinx application in-process (for example
  `test_mihr_paragraph_parents.py::test_translated_text_comes_from_sphinx_parse_and_smartquotes`), the `sphinx`
  logger keeps:
  - level DEBUG and `propagate=False`;
  - `NewLineStreamHandler`, `StreamHandler` and `WarningStreamHandler` (bound to that application and its streams);
  - two pytest `LogCaptureHandler`s.
- After a test that calls `configure_process_logging()` in-process, the project namespaces and their `sphinx.<ns>`
  twins keep INFO or DEBUG, and the root keeps the owned handler and WARNING.
- The L3a failure (`../L3a/full-run0-failed.txt`) is one consequence: a later test's `sphinx.*` record went through
  a finished application's `WarningLogRecordTranslator`.

**Design.**
- A small test helper, `tests/logging_isolation.py`, provides:
  - `snapshot()`: for `sphinx`, each `PROJECT_LOGGER_NAMESPACES` logger and each `sphinx.<ns>` twin, it records the
    level, `propagate`, `disabled`, handlers and filters; and it records the root level and the owned root handlers;
  - `restore(saved)`: it puts those back, and removes only the root handlers marked by
    `common.process_logging` that the test added.
- pytest's own root handlers are never touched; pytest adds and removes them per phase.
- `tests/conftest.py` gains an autouse fixture, `_isolated_logging_state`, that snapshots before each test and
  restores after it. It sits beside the existing `_isolated_sphinx_translations`, the same kind of test isolation.
- **Not restored:** state that belongs to a still-living object, such as a module-scoped Sphinx application. Its
  handlers were installed before the function fixture's snapshot, so they are kept.

**Tests.**
- Unit tests of the helper: a configured process followed by a simulated `sphinx.util.logging.setup` (real handler,
  level, `propagate` and filter changes) is fully restored; and a foreign root handler is kept.
- A guard test: the autouse fixture is active (the test's `request.fixturenames` include it).

**Negative controls.**
- No handler restore: a unit test fails.
- No `sphinx` logger in the snapshot: a unit test fails.
- Owned root handler not removed: a unit test fails.
- Fixture not autouse: the guard test fails.
- Fixture removed, with L3a's original `getMessage()` assertion and the Sphinx test before it in one process: the
  scratch test fails again. With the fixture, it passes. This is shown on an L3a+L3b combined tree, as evidence only;
  `l3wt` is not touched.

## V5: "permanent while it obtains no logger"
- Check i gains a rule: any module covered by a `LOGGING_MAIN_EXEMPTIONS` key (`module == key` or
  `module.startswith(key + '.')`) obtains no logger. A logger is obtained by:
  - a stdlib `getLogger` call (through `logging`, an alias, or `from logging import getLogger`);
  - a Sphinx `getLogger` call (`from sphinx.util.logging import getLogger [as x]`; `from sphinx.util import logging
    [as x]` followed by `x.getLogger`; `import sphinx.util.logging [as x]`).
- `_LoggingNames` gains `sphinx_modules` and `sphinx_get_logger` (the import forms) and `obtains_logger(func)`.
- Today: no module under the 5 exemption keys imports `logging` (grep), so the rule passes on 06bb78140.
- The problem text: `Logger obtained in <module::scope>, lines [...]: <key> is exempt from configuring logging only
  while it obtains no logger; record its entry point in LOGGING_ENTRY_POINTS instead`.
- **Negative control:** a planted stdlib logger in `tools/utils_maintenance/<new>.py` (the reviewer's M16 form), a
  planted Sphinx logger in `tools/check_source/<new>.py` and a planted `from sphinx.util import logging` alias in
  `reduced_manual.fixture` give 3 problems. A planted stdlib logger in a non-exempt `__main__` that is a recorded
  entry point gives none.
- **Ceilings:** none change. No entry is added or removed.
