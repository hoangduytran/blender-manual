# C5 logging L2: pre-commit review (on origin HEAD dd3d91a77; fix 1 and the review fixes R1–R4, N1–N4)

```
Base:          dd3d91a77 (origin HEAD; C5 L4). Earlier bases: 4a17fe984, 7e5fcab7f, 943da929a, 3472d419e (earlier-bases/).
Patch:         patch.patch, 16 files, +905 / −216 (files.txt).
Architecture:  architecture-review.md, written before the code; the review-fixes addendum is at its end.
Review:        review-logl2.md (independent; ACCEPT AFTER FIXES). This record answers R1–R4 and N1–N8.
Logging L1:    dropped. D3 is false (erratum recorded in the proposal).
```

## 1. Complete diff read
`git diff dd3d91a77 --numstat`:

| File | + / − | What |
|---|---|---|
| tools/common/process_logging.py | A, 85 lines | Owner: `LOG_FORMAT`, `PROJECT_LOGGER_NAMESPACES`, `configure_process_logging`, `use_debug_level`, `_set_project_level`, handler mark |
| tools/launcher.py, serve_docs.py, search/index_builder.py, translations/prewarmed_sphinx.py, resources/sphinx_static_assets.py, resources/prepared_tree.py | +2 each | The import, and the call as the first statement |
| tools/translations/smart_mo_compile.py | +4 | The import; the first-statement call; `use_debug_level()` when `--verbose` (N3) |
| tools/search/index_searcher.py | +3 −1 | `Pool(n, initializer=configure_process_logging)` |
| tools/search/resident_index.py | +4 −1 | The first statement of `_regex_worker` |
| tools/common/constants.py | +4 | A comment on BF_VERBOSE's two readings |
| docs/…/report-switches.md | +12 | The BF_VERBOSE readings table |
| tests/architecture/test_architecture.py | +464 −4 | Check i, and 9 tests (see §4) |
| tests/build_config/test_build_config.py | +22 | BF_VERBOSE readings (6 cases) |
| tests/test_logging_setup.py | A, 295 lines | 22 test cases |
| tests/test_sphinx_logging_multiprocessing.py | D, 210 lines | D4 retired |

Production (tools/): +112 / −2. Nothing is changed under `.cursor/`, `manual/…/defaults.rst`, `tests/po_copies`,
`tests/po_db` or `build-managed/`.

**Rebase on dd3d91a77.** One conflict, in the `smart_mo_compile.py` imports: L4 removed
`from common.po_catalog import write_po_atomic`, and L2 added the process_logging import beside it. The resolution
keeps L4's removal and L2's import. L4's `RETIRED_SYMBOLS_FLOOR = 35` and its RETIRED entries are untouched.

## 2. Inventory of additions
| Item | Why necessary | Why an existing one cannot serve |
|---|---|---|
| Module `common.process_logging` | The owner-approved single configuration owner (03:06, LR-2) | No module configures logging. `build_config` is the build record, not process setup |
| `configure_process_logging()` | Installs one marked stderr handler on the root (WARNING) and sets the project levels, once per process | — |
| `_set_project_level()` | Sets each project namespace and its `sphinx.<ns>` twin (R1) | — |
| `use_debug_level()` (N3) | The compiler's `--verbose` and its snapshot `translation.verbose` already mean DEBUG (owner 03:06) | Without it, a `--build-config` snapshot run could not reach DEBUG |
| `LOG_FORMAT` | Timestamp, severity, process and logger on every record | — |
| `PROJECT_LOGGER_NAMESPACES` | Project INFO is visible, while third-party INFO stays at WARNING | Check i derives the list from the entry points' import closure, so it cannot drift |
| 9 entry-point calls | Each process configures itself. A spawned child inherits no handler (tested) | — |
| Check i helpers: `_LoggingNames`, `_closure`, `_first_statement`, `_entry_body`, `_calls_configure`, `logging_sites`, `entry_point_violations`, `main_modules`, `main_module_violations`, `namespace_violations`, `logging_violations` | The rules of check i (§3a) | They extend the existing checker and reuse `build_graph`, `Entry`, `CEILINGS` and `_stale` |
| `LOGGING_ENTRY_POINTS` (9), `LOGGING_MAIN_EXEMPTIONS` (5), `LOGGING_CONFIG_EXCEPTIONS` (2, retiring in C5) | Recorded sites, pinned by `CEILINGS` | — |

- Switch: none (BF_VERBOSE is reused).
- Persisted field: none. Log file: none. Recovery mechanism: none.
- Dependencies: 9 entry modules → `common.process_logging` → `common.build_config`. All point downward.
- Architecture report, base vs L2 on dd3d91a77 (`arch-report-*.txt`): 130 → 131 modules, 436 → 446 runtime edges
  (+10: 9 entry modules → the owner, the owner → `build_config`). The SCCs are unchanged (2 and 14), and no PROBLEM
  line appears.

## 3. Nothing superseded left behind
- D4 is removed. Its only project-relevant behaviour, that a spawned child does not inherit the parent's handlers,
  is covered on the project's real search Pool (NC1).
- The two copies of the closure walk (review R4c) are now one `_closure(graph, roots)`.
- The CLI `basicConfig` calls of `update_po` and `po_shortcuts` remain recorded exceptions, retiring in logging L3.
- The 5 `debug_log` shims stay until logging L3.
- pyflakes is clean. No debugging statements, no commented-out code, and no line over 120 characters.

### 3a. Code-retirement audit
```
Introduced:        common.process_logging: configure_process_logging, use_debug_level, _set_project_level,
                   LOG_FORMAT, PROJECT_LOGGER_NAMESPACES (with their sphinx.<ns> twins); 9 entry-point calls
                   (launcher, serve_docs, smart_mo_compile, index_builder, prewarmed __main__, search Pool
                   initializer, _regex_worker, sphinx_static_assets incl. --worker, prepared_tree);
                   check i (configuration forms, entry points first-statement, initializer-only, __main__
                   completeness, namespaces, Sphinx-side stdlib loggers) with LOGGING_ENTRY_POINTS,
                   LOGGING_MAIN_EXEMPTIONS, LOGGING_CONFIG_EXCEPTIONS; tests/test_logging_setup.py; BF_VERBOSE
                   readings in constants.py, report-switches.md and test_build_config.py.
Superseded:        tests/test_sphinx_logging_multiprocessing.py (D4: tests Sphinx and stdlib only).
Removed:           tests/test_sphinx_logging_multiprocessing.py (3 tests, 210 lines).
Remains, and why (deferred to logging L3 unless stated):
                   - the update_po and po_shortcuts CLI basicConfig (LOGGING_CONFIG_EXCEPTIONS, retirement C5);
                   - the 5 debug_log shims, and the serve_docs startup/bind/failure messages they hide;
                   - common.scratch discard_abandoned_scratch's two stderr prints: they move to the Sphinx-namespace
                     logger (R1 dual-use; common.scratch is in the conf closure via prepared_tree). L3c's
                     theme-static part depends on it (Conductor, after L4);
                   - smart_mo_compile's "shard diff empty" print (L4-1): it moves to the logger in the
                     smart_mo_compile logging increment;
                   - common.utils timing/format_duration/_log/LogMethod: live in ext.shared_assets, and their
                     "@timing" lines are a LOG-3 contract (D3 erratum), not deferred.
Temporary or experimental code remaining:  none. The two exceptions are recorded debt with retirement C5.
Permanent behavioural coverage preserved:  yes. D4's spawn behaviour runs through the project's real search Pool.
                   Sphinx integration: the -W located-warning test, and the 6-case Sphinx-verbosity test.
Unnecessary complexity or duplication:  none left. The duplicated closure walk was extracted (R4c).
```

### D4 finding
The independent review confirmed it (review §5): the test imports only stdlib and `sphinx.util.logging`, uses a
`_FakeSphinxApp`, and protects no Manual integration behaviour.

## 4. Validation (on dd3d91a77)
1. **Full suite** (`full.txt`): 1553 passed + 2 skipped = 1555 collected, so collected = passed + skipped. The
   2 skips are the known ones: the opt-in integration matrix and the re-wrap case.
2. **Reconciliation.** Base dd3d91a77 collects 1521 (`base-collect.txt`).

   | File | Base | L2 |
   |---|---|---|
   | tests/test_logging_setup.py | 0 | 22 |
   | tests/architecture/test_architecture.py | 39 | 48 |
   | tests/build_config/test_build_config.py | 69 | 75 |
   | D4 | 3 | removed |

   1521 + 22 + 9 + 6 − 3 = 1555.
3. **Focused run** (`focused.txt`): the logging, architecture, build_config and shared_assets tests. pyflakes is
   clean, no added line is over 120 characters, and the patch adds no find-replace, `FileHandler`, `signal` or
   `unraisablehook`.
4. **Negative controls** (`negative-controls.txt`, on nc5 = dd3d91a77 + patch): NC1–NC23, with NC7b and NC13b, 25 in
   all, and each fails as required.
   - New since the review: NC15 and NC16 (R1), NC17 (N4), NC18 (N3), NC19 and NC20 (R3), NC21 and NC22 (R2,
     planted in production modules) and NC23 (N1).
   - Check i also has 7 in-test negative controls:
     - the configuration and entry-point sites;
     - the namespaces;
     - an entry point that stops configuring;
     - a Sphinx-side stdlib logger;
     - the indirect forms M1–M6 plus `fileConfig` through `logging.config`;
     - an unrecorded `__main__` module and a stale exemption;
     - a late configure call and a called initializer.
5. **Architecture report** (`arch-report-l2.txt`, `arch-report-base.txt`): no PROBLEM line, and the SCCs are
   unchanged.
6. **`check_prints`**, run with absolute paths against the worktrees (N7):
   - Base and L2 give 66 errors, 95 warnings and 171 legitimate prints on dd3d91a77 (172 on 3472d419e). The findings are identical apart from line
     numbers, so L2 adds no ERROR and no WARN.
   - The reviewer counted 70/87/173 with its own invocation; the base-vs-L2 identity is what matters.
   - The 4 L3-lifecycle WARNs of N8 are not L2's.

## 4b. Fix 1 (earlier ruling, still in force)
- The root stays at WARNING, and the project namespaces are at INFO, or DEBUG under BF_VERBOSE.
- Third-party INFO and DEBUG are hidden, while their WARNING and ERROR are kept (owner 04:01). The test is kept, with
  NC12 and NC13.

## 4c. Review fixes (review-logl2.md)
- **R1 (Conductor decision).**
  - The `sphinx.<ns>` twins get the project level, and every other `sphinx.*` logger stays at WARNING.
  - The real `smart_mo_compile.main` and `index_builder._main` print a dual-use INFO record, and DEBUG under
    BF_VERBOSE (4 cases).
  - Under sphinx-build, Sphinx's `-q`, default and `-vv` decide what is shown (3 cases).
  - In a configured process that hosts Sphinx, Sphinx's `-q` still hides records, and the project level gates
    first (3 cases).
  - **Side effect (V3, corrected wording).** In a configured process without BF_VERBOSE, the project level (INFO)
    drops a dual-use module's Sphinx VERBOSE records under `-v`, and its DEBUG records under `-vv`.
    - With BF_VERBOSE, Sphinx's verbosity alone decides.
    - No configured process runs Sphinx with `-v` or `-vv` today: the prewarmed renderers and the static-asset
      worker use verbosity 0, which hides VERBOSE and DEBUG anyway.
    - The sphinx-build subprocesses that get `-v` from BF_VERBOSE's Sphinx reading are not configured.
    - No project module calls `.verbose()`.
  - The records never reach the root handler once Sphinx is set up.
  - No conflict with Sphinx's propagation handling was found: `sphinx.util.logging.setup` changes only the `sphinx`
    logger and its handlers.
- **R2.**
  - Check i now detects:
    - config functions imported by name (M1, M2);
    - a logger held in a plain name (M3, M4);
    - `getLogger` imported (M5);
    - `logging.disable` (M6);
    - `logging.config.fileConfig`.
  - Undetectable forms are listed in the checker's docstring and in the commit message, which says "detects", not
    "enforces".
- **R2, `check_prints` (`.cursor/skills/translation-workflow/check_prints.py`): applied (V2).**
  - I prepared `check_prints-R2/check_prints-R2.patch` (105 lines) and did not edit `.cursor` myself.
  - The Conductor applied it at 07:45 under the owner's 03:11 approval. The reviewer verified that the `.cursor`
    checker is byte-identical to the original with the patch applied.
  - It catches the same forms as check i: 7 of 7 forms in the planted file, where the original caught 1. The
    reviewer's M1–M6 give 6 ERRORs.
  - It adds no finding on the base or L2 trees: 66/95/171 on both at dd3d91a77 in my invocation, and 70/87/172 on
    both in the reviewer's.
  - `.cursor` stays private and is not part of the commit.
- **R3.**
  - `sphinx_static_assets.main` (both modes) and `prepared_tree.main` configure.
  - `report_translation_progress`, `reduced_manual.fixture` and the upstream `check_source`, `utils_ide` and
    `utils_maintenance` CLIs are recorded exemptions.
  - The completeness rule has a negative control.
- **R4.** This record is rewritten with current figures. The commit message is corrected. In `qualification.md`, the
  duplicate "Traced rows" section is removed and the bench label is fixed. The impossible Sphinx-propagation
  control is dropped, with the reason recorded in the architecture review.
- **N1, N2, N3 and N4:** fixed, each with a negative control (NC23, the in-test control, NC18 and NC17).
- **N5–N8:** recorded as known in the architecture review.

## 4d. Verification of the fixes (review-logl2.md, "Verification of fixes")
- R1–R4 and N1–N4 are verified as fixed. The verdict is to accept after V1 and V2; no code change is required.
- **V1 (BF_VERBOSE output):** rerun and recorded. See §6 and `qualification.md` "V1".
- **V2 (check_prints applied):** see §4c.
- **V3 (side-effect wording):** corrected in §4c, §7 and the architecture review.
- **V4, for logging L3 (recorded note).** The N4 guard sets the project and `sphinx.<ns>` levels whenever an entry
  point is called in-process. Under pytest, such tests leave those levels set in their xdist worker for the rest
  of the session (`tests/resources/test_managed_command.py:259` runs `launcher.main`). Nothing is affected today:
  no test uses `caplog` or `assertLogs`. Before any test asserts in-process DEBUG or VERBOSE output, L3 adds an
  autouse fixture that restores the levels, or isolates those tests.
- **V5, for logging L3 (recorded note).** `LOGGING_MAIN_EXEMPTIONS` retire "while it obtains no logger", but check i
  does not check that condition (the reviewer's M16 passes), and the package-prefix exemptions also cover future
  modules. L3 either checks the condition (no stdlib logger and no Sphinx adapter in an exempted module) or
  rewords the retirement.

## 5. Independent review
- Done: `review-logl2.md`, ACCEPT AFTER FIXES, with no blocking finding. The fixes are listed in §4c.
- A second look by the reviewer at R1 and R2 is advisable, since they changed code.

## 6. Qualification
See `qualification.md` (indicative: shared machine).
- **Default level.** The soak rows ran on 943da929a with L2 before the review fixes, and show 0 process-format
  records. With BF_VERBOSE unset, the fixes add no record on the save path, so those rows were not rerun.
- **BF_VERBOSE=1 (V1).** Rerun on current code (dd3d91a77), same hour, ABAB, base-verbose against l2-verbose, two
  pairs.
  - R1 makes the `debug_log` shim lines of serve_docs and index_builder visible as `DEBUG sphinx.__main__` records:
    - serve_docs: about 8 lines per server start (thread pool, URLs, live-reload notice);
    - index_builder: 8 lines per rebuild (read, scan, build, write, done);
    - real use also gets one line per search request, which the soak does not send.
  - 65 to 72 records per run: +3 % to +5 % watcher-log lines, +1.5 % to +2.7 % bytes.
  - Ack medians: L2 minus base was +10 to +20 ms. That is at the edge of the run-to-run spread, so it is not
    resolvable as overhead.
  - Every row: rc=0, catalogues OK, native rollback OK, Git-disabled phase clean, and no new `/tmp/manual-view-*`.
- **Microbenchmark**, rerun after the fixes (`bench-micro.txt`):

| Call | Cost |
|---|---|
| Disabled debug | 66 ns |
| Sphinx adapter | 313 ns |
| Enabled INFO record | 4.96 µs |
| `print` contract line | 718 ns |

## 7. Report
```
Production lines added / removed:  +112 / −2 (tools/: process_logging 85, 9 entry calls, use_debug_level call,
                                   constants comment 4)
New modules / classes / functions: 1 module; 3 functions and 2 constants in it (production); check-i helpers (tests)
New internal dependencies:         9 entry modules -> common.process_logging -> common.build_config (downward)
Cycle change:                      2 SCCs (2, 14) before and after, same members
New configuration switches:        none (BF_VERBOSE compiler reading reused, documented, tested)
Superseded implementations retired: D4 library test; duplicated closure walk in check i
Test coverage change:              +37 cases (22 logging_setup, 9 architecture, 6 build_config), −3 (D4)
Validation:                        full suite 1553 passed + 2 skipped = 1555 collected (base dd3d91a77 1521); 25/25 negative controls fail as required
Independent review:                review-logl2.md: ACCEPT AFTER FIXES; fixes R1–R4, N1–N4 applied (§4c)
Remaining limitations:             serve_docs startup/bind/failure messages still DEBUG shims (L3); CLI basicConfig
                                   exceptions until L3; check i cannot see loggers through attributes, parameters,
                                   containers or return values; check i exemptions' "while it obtains no logger" is
                                   not checked (V5, L3); in-process entry calls leave log levels set in a pytest
                                   worker (V4, L3);
                                   language and generation are message arguments by convention (N5); a configured
                                   process without BF_VERBOSE drops dual-use VERBOSE (-v) and DEBUG (-vv) records; no
                                   configured process runs Sphinx with -v today (V3)
```
