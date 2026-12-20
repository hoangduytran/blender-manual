# C5 logging L2: architecture review (written before the code)

> **Rebased 2026-12-20 onto origin HEAD dd3d91a77 (C5 L4).** One conflict, in `smart_mo_compile.py`'s imports:
> L4 removed `write_po_atomic`, and L2 added the process_logging import. The resolution keeps both changes. The
> RETIRED floor of 35 and L4's entries are untouched. The design is unchanged.
>
> **Review fixes (2026-12-20, review-logl2.md R1–R4, N1–N4), written before the code:** see the addendum
> "Review fixes" at the end.
>
> **Rebased 2026-12-20 onto origin HEAD 3472d419e.** That commit only adds the evidence tool
> `tests/conductor/legacy_view_quarantine.py`, so the patch applied with no conflict. The design is unchanged.
>
> **Rebased again 2026-12-20 onto 943da929a (C5 L3/L3b).** Worktree: `$S/cp8/logimpl/wt3`.
> - The only conflict was the import block of `prewarmed_sphinx.py`: L3's `from common.scratch import ...` against L2's
>   `from common.process_logging import ...`. Both imports are kept, in alphabetical order.
> - L3/L3b add no stdlib logger and no logging configuration. `common.scratch` sits inside the `common` namespace
>   that is already listed. Check i passes unchanged.
> - The watcher, serving, english_edits, mihr_repository, environment_git and resources changes of L3/L3b do not
>   overlap L2. L2 does not touch those files.
>
> **Rebased 2026-12-20 onto 7e5fcab7f (C3f).** Worktree: `$S/cp8/logimpl/wt2`.
> - The only conflict was the `CEILINGS` line of `test_architecture.py`, resolved as C3f's `PRIVATE_BASELINE: 22`
>   plus L2's two logging entries. The RETIRED floor of 28 is untouched.
> - The `prewarmed_sphinx.py`, `constants.py` and `watcher.py` changes of C3f do not overlap L2's hunks. L2 does not
>   touch `watcher.py`.
> - The design below is unchanged, apart from fix 1 (see the addendum at the end).

Base: 4a17fe984 (current HEAD; the L1 worktree was already there, so no rebase was needed).
Worktree: $S/cp8/logimpl/wt (detached).
L1 was dropped (Conductor 2026-12-20, option a). This is the first logging increment.

## Erratum carried from L1 (D3 is false)
`tools/common/utils.py` `timing`/`format_duration`/`_log`/`LogMethod` are live:
- `build_files/extensions/shared_assets.py:74` imports them (since f70b5aee2);
- `@timing` on the `_images` copy/link phase at `:310`; `format_duration` at `:328,:499,:522`.

Their `@timing start:`/`@timing done:` lines are a LOG-3 contract, asserted by
`tests/assets/test_shared_assets.py:125-127`. They stay. The erratum was added at the top of
`tests/project_files/c5-logging/proposal.md` (git-ignored) and of its scratch copy.

## Problem
1. No process configures logging. In particular, records from `sphinx.util.logging` adapters used outside Sphinx
   propagate to an unconfigured root (D1). One owner must configure logging:
   - once per process entry point, never at import time;
   - every record carries a timestamp, severity, process and logger name;
   - INFO by default, DEBUG under BF_VERBOSE;
   - it never touches the `sphinx` namespace.
2. Code that runs inside Sphinx must keep `sphinx.util.logging`, so that `-W` failure and source locations keep
   working (LR-1). Nothing enforces this today.
3. BF_VERBOSE has two existing meanings, neither documented in code nor tested. They must be documented and tested
   before BF_VERBOSE is reused.
4. D4: `tests/test_sphinx_logging_multiprocessing.py` tests Sphinx and stdlib only. It may be retired only together
   with a test that gives project-level coverage of spawned-worker output.

How we know it works:
- `tests/test_logging_setup.py` passes. It covers:
  - format and level;
  - an idempotent second call;
  - BF_VERBOSE giving DEBUG;
  - a Manual extension's located warning failing `-W` once, in Sphinx's format, while root is configured;
  - a WARNING from the project's spawned search pool worker reaching the parent's stderr in the process format.
- The new architecture check i passes, and its negative controls fail on planted violations.
- The full suite gives collected = passed + skipped, with D4's 3 tests gone.

## Existing implementation(s) found
Searched tools/, build_files/, manual/conf.py, tests/conductor and the reviewer-pack scripts for `basicConfig`,
`dictConfig`, `fileConfig`, `addHandler`, `logging.root` and `setLevel`.
- `translations/update_po.py:264` and `translations/po_shortcuts.py:249`: `basicConfig` in the `__main__` block of
  two developer CLIs.
- The 2026-06 `tools/debug_log.py` stack was retired in 1a0b50593. It must not come back.

No owner exists.

## Authoritative owner
New module `tools/common/process_logging.py`, function `configure_process_logging()`. The owner approved the module
name (03:06).
- Layer: `common`. It imports only stdlib and `common.build_config`, which is the single resolver of BF_VERBOSE
  (`TranslationOptions.from_environment(...).verbose`).
- No parameter. The CLI `--verbose` of smart_mo_compile does not drive logging today. That module logs nothing, so a
  parameter would be speculative.

## Callers / new imports / direction
Every call site is an entry function:
- `launcher.main`. It also hosts `livehtml.watcher.run_live`.
- `serve_docs.main`.
- `translations.smart_mo_compile.main`.
- `search.index_builder._main`.
- The `__main__` block of `translations.prewarmed_sphinx`, before any Sphinx object exists.
- Spawned workers, whose process entry is a project function:
  - `search.index_searcher.get_pool`: `multiprocessing.Pool(n, initializer=configure_process_logging)`;
  - `search.resident_index._regex_worker`: its first statement.

Direction: entry modules import `common.process_logging`, which imports `common.build_config`. Every edge points
down. `common` imports nothing above it, and there is no new cycle: process_logging is a leaf apart from build_config.

Recorded exceptions, retiring in C5 L3:
- the `basicConfig` of `update_po` and `po_shortcuts`;
- `po_shortcuts`'s CLI output is all `debug_log` → DEBUG. Switching it to INFO now would silence the CLI. L3 retires
  its shim, promotes its report lines, and then replaces both `basicConfig` calls.

## Persisted format change
None. No log file is written; the owner's addendum forbids one.

## Concurrency / recovery
- `logging.basicConfig` takes the module lock and does nothing if root already has handlers. So a second call
  (fork child, in-process re-entry, pytest's capture handlers) is a no-op.
- Fork:
  - stdlib re-initialises handler locks after a fork;
  - the forked MIHR children keep `traceback.print_exc` + `os._exit` (unchanged);
  - no thread is started.
- Output goes to the inherited fd 2, line-sized, as today. Children inherit fds, and structured results still use the
  socketpair (LOG-4, unchanged).
- Sphinx: `sphinx.util.logging.setup` sets `propagate=False` on `sphinx`, so root handlers never see Sphinx's
  records.

## Sphinx-ownership decision (LR-1)
The modules that run inside Sphinx are the runtime import closure of `conf`, including the extensions it loads:
72 of 129 modules.
- `search.index_builder` (imported by `ext.search_index_builder:67`) and `search.index_loader` are in it.
- `search.po_watcher`, `serve_docs` and `translations.po_shortcuts` are not.
- Rule: no module of that closure obtains a stdlib logger (`logging.getLogger` from stdlib, or
  `from logging import getLogger`). They use `sphinx.util.logging.getLogger`.
- Dual-use modules (index_builder, index_loader, smart_mo_compile, index_searcher):
  - the Sphinx logger is the one owner;
  - outside Sphinx its records propagate (no `sphinx.util.logging.setup` ran) to the root configured by
    process_logging;
  - so one implementation serves both, with no second logger.
  - **Corrected by review R1** (see the addendum "Review fixes"): as first written, the `sphinx.<module>` records
    stayed at the root's WARNING, so their INFO/DEBUG were never shown. The owner now also sets `sphinx.<ns>`.
- Today the closure has no stdlib logger, so the check passes on HEAD and guards L3. L3 must keep index_builder and
  index_loader on the Sphinx logger.

## BF_VERBOSE: the two existing meanings (verified before reuse)
| Reading | Where | Unset | `1` | `0` |
|---|---|---|---|---|
| Compiler | `TranslationOptions.verbose` (build_config.py:716); `smart_mo_argv` adds `--verbose` (build_commands.py:156) | off | on | off |
| Sphinx | `MultiLanguageBuildConfig.verbose` (:982); `sphinx_build_argv`/`autobuild_argv` add `-v` unless `-q` (build_commands.py:206,255) | on | on | off |

Logging reuses the **compiler** reading: unset → INFO, `1` → DEBUG, `0` → INFO. Tests pin all three readings.

## New switch
None.

## New concepts and why each is necessary
- `common/process_logging.py`, `configure_process_logging`, `LOG_FORMAT`:
  - the owner-approved single configuration owner;
  - no existing module configures logging;
  - `build_config` is the alternative, but it is ~1,300 lines and its scope is the build record.
- Architecture check i (`logging_violations`):
  - `LOGGING_OWNER`, `LOGGING_ENTRY_POINTS`, `LOGGING_CONFIG_EXCEPTIONS`;
  - it extends the existing checker (code-retirement §4a: reuse it, no new framework). Its entries follow the
    existing `Entry` + `CEILINGS` pattern.
- `tests/test_logging_setup.py`: the owner function's tests. It is the replacement coverage required for D4.

## Tests
Existing:
- none for configuration;
- D4, 3 tests of the Sphinx and stdlib libraries;
- `test_build_config.py:366` asserts only the Sphinx default.

To add:
- `tests/test_logging_setup.py`: format and level, idempotence, BF_VERBOSE → DEBUG, the `-W` located warning, and
  the spawned pool worker;
- `tests/build_config/test_build_config.py`: BF_VERBOSE's two readings × {unset, 1, 0} and their argv effects;
- `tests/architecture/test_architecture.py`: check i and its negative controls.

Negative controls, recorded in negative-controls.txt:
- remove the call from `serve_docs.main` → check i fails (stale entry);
- plant a call at module level, or in a non-entry function → fails;
- plant `basicConfig` → fails;
- plant a stdlib `logging.getLogger` in an extension or index_builder → fails;
- drop the pool initializer → the spawned-worker test fails on format;
- drop `location=` in repeatable_builder → the `-W` test fails;
- ~~make process_logging touch the `sphinx` logger (`propagate=True`) → the `-W` test fails on duplication~~
  **Dropped (review R4d):** this control cannot fail. `sphinx.util.logging.setup` sets `propagate=False` on
  `sphinx` whenever a Sphinx application starts, so a `propagate=True` set earlier is undone before any Sphinx
  record is emitted (the reviewer's B6 survived). Replaced by NC16: raising the whole `sphinx` tree, instead of
  the `sphinx.<ns>` twins, prints Sphinx's own INFO, and the dual-use test fails;
- swap BF_VERBOSE readings → the build_config tests fail.

D4 retirement: −3 tests. The D4 finding (it protects no Manual integration behaviour) is in pre-commit-review.md.

## Addendum: fix 1 (Conductor ruling after the first hand-back, before the code change)
Problem: with root at INFO, a third-party library's INFO records become visible. Qualification measured 26
`watchfiles.main` records per soak run.

Decision:
- The root logger stays at WARNING, the stdlib default for every library. Its handler has no level, so it passes
  everything.
- The owner names the project's logger namespaces once, in `PROJECT_LOGGER_NAMESPACES`, and sets them to INFO, or
  DEBUG under BF_VERBOSE.
- The list is derived and enforced: check i requires it to equal the top-level names of the entry points' runtime
  import closure, minus the Sphinx-side `ext`/`conf`, plus `__main__` (the entry script, whose stdlib logger is named
  `__main__`).
- Setting a level or handler on any stdlib logger outside the owner is configuration, so it fails check i.
- A guard (`root.handlers` → return) keeps a second call from changing levels.

Not covered: Sphinx adapters used outside Sphinx (`sphinx.search.index_builder`, …) still inherit WARNING from the
root. Today they emit only DEBUG through the shims. L3 decides their visibility when it retires the shims.


## Addendum: review fixes (independent review `review-logl2.md`, Conductor ruling, before the code change)
**R1, the dual-use modules (Conductor decision under the owner's 03:06 conditions).**
- Check i keeps its rule: modules in the conf closure use the Sphinx logger.
- `configure_process_logging` gives `sphinx.<ns>` the project level (INFO, or DEBUG under BF_VERBOSE) for each
  namespace in `PROJECT_LOGGER_NAMESPACES`, beside `<ns>` itself (`_set_project_level`).
  - Every other `sphinx.*` logger stays at the root's WARNING.
  - No switch and no handler is added. sphinx-build never calls the owner, so there Sphinx's configuration alone
    governs.
- **Propagation.**
  - In a project process with no Sphinx application, `sphinx` keeps `propagate=True` (the stdlib default), so
    `sphinx.<ns>` records reach the owner's root handler in `LOG_FORMAT`.
  - Once a Sphinx application starts in the process (the prewarmed renderer, the static-asset worker),
    `sphinx.util.logging.setup` sets `sphinx` to DEBUG with `propagate=False` and installs its own handlers. The
    records then go only to Sphinx's handlers, filtered by Sphinx's verbosity after the project level.
  - Setting a level on a child logger does not conflict with this: Sphinx changes only the `sphinx` logger itself
    and its handlers.
- **Known gate (wording corrected, V3).** In a configured process without BF_VERBOSE, the project level (INFO) drops
  a dual-use module's Sphinx VERBOSE records under `-v` and its DEBUG records under `-vv`. This is the 03:06 rule,
  "INFO normal, DEBUG under BF_VERBOSE", and a test case pins the `-vv` part. No configured process runs Sphinx
  with `-v` today: in-process applications use verbosity 0, and the sphinx-build subprocesses are not configured.
- **Tests:**
  - the real `smart_mo_compile.main` and `index_builder._main` entries, with and without BF_VERBOSE;
  - six cases of Sphinx verbosity governing inside Sphinx, both under sphinx-build and in a configured process.
- **Negative controls:** NC15 (the twin not set) and NC16 (the whole `sphinx` tree raised).

**R2, coverage of check i.**
- Configuration is now:
  - `basicConfig`, `dictConfig`, `fileConfig` and `logging.disable`, called through `logging` or `logging.config`
    or imported by name;
  - `setLevel`, `addHandler` or `removeHandler` on `logging.root`, on any stdlib `getLogger(...)` call (imported
    by name too), or on a plain name assigned one in the same module.
- Undetectable statically, and recorded in the checker's docstring:
  - a logger reached through an attribute, a parameter, a container or a return value;
  - `getattr` or `importlib` access to `logging`;
  - direct edits of `Logger.manager`, handler lists or `propagate`.
- The commit message now says "detects" and names these limits.
- `check_prints` (in `.cursor/`): I prepared the patch and tested it on a copy. The Conductor applied it at 07:45
  under the owner's 03:11 approval (V2).

**R3, the entry points.**
- `resources.sphinx_static_assets::main` configures, in both modes, and in `--worker` before any Sphinx object.
- `resources.prepared_tree::main` configures: it is a project CLI in the `resources` namespace.
- `translations.report_translation_progress`, `reduced_manual.fixture` and the upstream `check_source`,
  `utils_ide` and `utils_maintenance` CLIs are recorded in `LOGGING_MAIN_EXEMPTIONS`, each with a reason. They
  obtain no logger; "configure it if it ever logs".
- New completeness rule: every module under `tools/` with a `__main__` block is in `LOGGING_ENTRY_POINTS`,
  `LOGGING_CONFIG_EXCEPTIONS` or `LOGGING_MAIN_EXEMPTIONS`. A stale exemption fails too.
- `multiprocessing.Process(target=...)` targets are not discovered; `_regex_worker` is recorded by hand.

**N1, N2, N3 and N4.**
- **N1:** each entry calls `configure_process_logging()` as its first statement (the last `__main__` block when
  there are two, since the first only bootstraps `sys.path`).
- **N2:** `get_pool` may only pass it as `initializer=`; a call there fails.
- **N3:** `use_debug_level()` in the owner. `smart_mo_compile.main` calls it after parsing when `--verbose` or the
  snapshot's `translation.verbose` is set, because those already mean DEBUG.
- **N4:**
  - The guard marks the handler it installs. A second call, or a call in a forked child, is a no-op.
  - A foreign root handler gets no second handler, but the project levels are still set.
  - This changes behaviour under a test runner: an in-process call of an entry point now sets the project levels
    in the runner's process. The full suite shows whether that matters.

**Recorded as known:**
- **N5:** language and generation are message arguments by convention. Each migration increment must show them.
- **N6:** `prewarmed_sphinx` hosts Sphinx in-process but is not "Sphinx side": its document diagnostics, when
  added, should use the Sphinx logger. `__mp_main__` is not a namespace.
- **N7:** run check_prints with absolute paths.
- **N8:** the 4 WARNs belong to lifecycle L3, not to L2.

**R4c.** `sphinx_side_modules` and `project_logger_namespaces` now share one `_closure(graph, roots)`.

**Dependencies.** 9 entry modules → `common.process_logging` → `common.build_config`. All are downward. Runtime
edges go from 436 to 446, and the SCCs are unchanged.
