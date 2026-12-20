# Independent review: CP8 C5 logging L2 (process_logging owner, fix 1)

```
Scope:    uncommitted L2 = tests/project_files/c5-logging/L2/patch.patch (14 files, +568/−216) on 3472d419e
Verdict:  ACCEPT AFTER FIXES. No blocking finding. Four should-fix items (R1–R4) must be resolved or explicitly
          recorded before the Conductor commits.
Reviewer: independent lane (cp8 logl2-review), 2026-12-20 06:15–06:40
```

## Method
- **Worktrees.** Disposable detached worktrees of 3472d419e:
  - `$S/cp8/logl2-review/wt`, with `git apply --index patch.patch`. Its `--name-status` equals `files.txt`.
  - `$S/cp8/logl2-review/base`, unpatched, for comparison.
- **What I read.** The full patch, then the owner's 03:06 and 04:01 addenda (and the 02:46, 03:11 and 03:35 notes)
  in §Q of `CONDUCTOR-RESUME-PROGRAM.md`. Also: `.cursor/skills/independent-review`, `pre-commit-review` §2/§3/§3a,
  and development-guidelines SKILL.md "Debugging & Logging" (§402). Then L2's `architecture-review.md`,
  `pre-commit-review.md`, `commit-message.txt`, `qualification.md` and `negative-controls.txt`.
- **What I ran.** Everything below I ran myself; none of the author's scripts was used as proof.
  - The full suite.
  - The architecture report, base and L2.
  - `check_prints.py`, base and L2. Absolute paths are needed (see N7).
  - pyflakes on the changed files.
  - 15 static mutants against check i and 6 behavioural mutants against `tests/test_logging_setup.py`.
  - A probe of a dual-use logger.
  - A microbenchmark.
- **Where the outputs are.** All under `$S/cp8/logl2-review/`:
  - `full-run.txt`;
  - `arch-report-{l2,base}.txt` and `check_prints-{wt,base}.txt`;
  - in `mut/`: `mutants_check_i.py`/`.out`, `behavioural.out` and `dual_use_probe.py`/`.out`.

## Results of the requested checks

### 7. Full suite (`pytest -q -n 4 -p no:cacheprovider -rf -rs`, repo root, no path arguments)
**1515 passed, 2 skipped. 1517 collected**, as expected, in 237.79 s.
- The 2 skips are the known ones: the opt-in integration matrix and the re-wrap case.
- pyflakes is clean on every changed `.py` file.
- The patch adds no `NFIND_REPLACE`, find-replace, `FileHandler`/rotation, `signal` or `unraisablehook`.

**Architecture report.** `python tests/architecture/test_architecture.py`:

| | Base 3472d419e | L2 |
|---|---|---|
| Modules | 130 | 131 |
| Runtime edges | 436 | 444 |
| SCCs | 2 and 14 | the same members |
| PROBLEM lines | 0 | 0 |

- The edges add +8 (7 entry modules → `common.process_logging`, which → `common.build_config`), all downward.
- The only other change in the report is a line-number shift in `smart_mo_compile::_main_shard`.
- The pre-commit record still quotes 429 → 437, which are the numbers of an earlier base (R4).

### 4. `check_prints` (`.cursor/skills/translation-workflow/check_prints.py`)

| Tree | Errors | Warnings | Legitimate |
|---|---|---|---|
| base 3472d419e | 70 | 87 | 173 |
| L2 | 70 | 87 | 173 |

- The findings are identical apart from line numbers, so **L2 adds no ERROR and no WARN**.
- The brief's base figure of 83 warnings predates C5 lifecycle L3. `git blame` attributes the 4 extra WARNs to
  `d988da15c`: `common/scratch.py:225,230`, `environment_git.py:843` and `mihr_repository.py:579`. They are not
  L2's (N8).

### 2. Configuration timing
- **Exactly once per entry point.** Six of the 7 recorded entries call it once, as their first statement:
  launcher, serve_docs, smart_mo_compile, index_builder, the prewarmed `__main__` block and `_regex_worker`. The
  seventh, `get_pool`, passes it as the Pool initializer.
  - None of these entry functions is called in-process by another; `grep` finds no `smart_mo_compile.main(`, etc.
  - The `basicConfig`-style guard (`root.handlers` → return) makes any repeat a no-op, so handlers are never
    duplicated. `test_a_second_call_changes_nothing` pins this, and my B3 mutant kills it.
- **Imports.** `test_importing_the_entry_modules_configures_nothing` pins that importing the entry modules
  configures nothing. Static detection has gaps (R2).
- **Spawn.**
  - The search Pool initializer and `_regex_worker` (`get_context('spawn')`) configure each worker.
  - The spawned-pool test runs on the real `index_searcher.get_pool`. My B1 mutant (no initializer) kills it.
- **Fork.**
  - The prewarmed `os.fork` children (`prewarmed_sphinx.py:387, 652, 954`) inherit the handler and levels.
  - The guard makes a call in them a no-op.
- **Subprocess.**
  - The prewarmed renderer and English renderer (`__main__` block), smart_mo_compile, index_builder (via
    `po_watcher` / `index_builder_argv`) and serve_docs (including its `os.execv` restart) all configure.
  - **Exception:** the production child `python -m resources.sphinx_static_assets --worker` is not configured, and
    it is not recorded either (R3).
- **BF_VERBOSE inheritance.** Children get `dict(env)`, `config.child_environment()` or the spawn-inherited
  `os.environ`, and none removes BF_VERBOSE. `TranslationOptions.from_environment` uses `_flag`, which cannot
  raise, so a malformed value cannot crash an entry point or loop a Pool initializer.
  - Caveat N3: the compiler's `--verbose` flag and the persisted snapshot field do not drive the log level.

### 3. Stdout contracts
- The patch removes or changes no `print`. The only production `-` lines are `multiprocessing.Pool(n)` and a
  docstring line.
- **Consumers checked:**
  - `tests/conductor/soak.py:176`, `partition_interrupt.py:174`, `repository_sessions.py`, `override_lifecycle.py`
    and `bench_txn.py` merge stderr into stdout.
  - Their parsers are line-anchored: `^MIHR …`, `^STAGE6 …`, `COMPLETED_PIN_LINE`, `PROFILE` prefixes and Sphinx's
    `^reading sources`.
  - `sphinx_static_assets` greps its worker's stderr for `IO_FAILURE_MARKERS`.
- A new `LOG_FORMAT` record is one whole line on fd 2, and it contains none of these prefixes or markers.
- The qualification (`runs3`) shows no record in the process format in any row, so no contract line was moved or
  interleaved.

### 5. D4 retirement; build_config +6; architecture +6
- **D4 is justified.**
  - At base, `tests/test_sphinx_logging_multiprocessing.py` imports only stdlib and `sphinx.util.logging`.
  - Its 3 tests use `_FakeSphinxApp`.
  - `git grep` over tools/, build_files/, conf.py and tests/conductor finds no `QueueHandler`, `QueueListener` or
    `sphinx.util.logging.setup(` call.
  - Its one project-relevant behaviour is that a spawned child does not inherit handlers. It now lives in
    `test_a_spawned_search_pool_worker_…`, which runs on the project Pool and is killed by B1.
  - I confirm the owner's 03:06 retirement condition: the test protects no Manual integration behaviour.
- **build_config +6.** One `test_bf_verbose_…` with 6 parameters: unset, blank, 1, yes, 0 and off, each with its
  argv effects. This is the LR-3 verification the owner required before BF_VERBOSE could be reused. It is not
  redundant: the earlier `:366` asserted only the Sphinx default.
- **Architecture +6:** `test_i_logging`, the Sphinx-side sanity test and 4 negative controls. The commit message
  says 3 (R4).
- **No behavioural coverage is lost.**

### 8. The seven §3a fields
Partly inaccurate (R4):
- **Introduced:** the pre-commit §3a omits `PROJECT_LOGGER_NAMESPACES`; the commit message has it.
- **Remains, and why:** omits the unconfigured static-asset worker (R3) and the dual-use INFO/DEBUG gap (R1).
- **Unnecessary complexity or duplication:** "none" is not accurate. Two copies of the same closure walk exist
  (R4c).

Superseded, Removed, Temporary and Permanent coverage are accurate.

## The owner's conditions, condition by condition

| # | Condition | L2 status | Evidence |
|---|---|---|---|
| 1 | stdlib only; no debug_log copy; no $NFIND_REPLACE | Met | Patch grep; the only `debug_log` text is the exception's reason string |
| 2 | One owner, configured once per entry point, never at import | Met at runtime. Static enforcement has holes | R2 (M1–M6), R3, N1 |
| 3 | Native Sphinx logging kept; one decision for dual-use modules | Sphinx kept. The dual-use decision conflicts with condition 4 | -W test (both cases pass); **R1** |
| 4 | INFO normal; BF_VERBOSE → DEBUG only; two meanings documented; no new switch | Met for stdlib loggers. **Not achievable for Sphinx-side entry modules** | R1 probe; constants.py, report-switches.md and test_build_config pin both readings |
| 5 | Timestamp, severity, process and logger; language and generation where applicable | Format met. Language and generation are by convention only | B4 kills the format test; N5 |
| 6 | Restore server startup, bind and failure messages | **Not in L2.** The record says so and defers it to logging L3 | serve_docs `debug_log` calls are unchanged |
| 7 | Complete exception info; no duplicate stdout/stderr | Not touched by L2 (deferred) | — |
| 8 | Machine-readable stdout contracts kept | Met | §3 above |
| 9 | No application.log, no custom rotation | Met | `basicConfig` stream handler only |
| 10 | Third-party WARNING/ERROR kept, INFO/DEBUG hidden | Met for libraries that propagate to root | Third-party test; B2 kills it |
| 11 | Nothing suppressed to hide the SocketIO exception | Met | No signal, unraisablehook or filter change; F1 is a proposal only |
| 12 | Coverage: Sphinx integration, subprocess output, concurrent languages, recovery | Sphinx and spawn: unit tests. Concurrent languages: soak rows only. Recovery: unchanged | `test_logging_setup.py`; `qualification.md` |
| 13 | Micro and end-to-end measured separately | Met (indicative) | My micro: 65 ns disabled stdlib debug, 307 ns Sphinx adapter, 5.0 µs enabled INFO (load 7–11), which agrees with `bench-micro.txt` |

The patch does not claim conditions 6 and 7. It does claim 3/4 in a form that R1 contradicts.

## Findings

### Blocking
None.

### Should-fix

**R1 · `tools/common/process_logging.py::configure_process_logging` with check i `sphinx_side_modules`. The
dual-use logging decision makes INFO and DEBUG impossible in two entry processes and two worker types.**
- **The conflict.**
  - Check i forbids a stdlib logger in the runtime closure of `conf`.
  - That closure contains the entry modules `translations.smart_mo_compile` and `search.index_builder`, and the
    worker modules `search.index_searcher` and `search.resident_index` (all `True` in `sphinx_side_modules`).
  - Those modules must therefore log through `sphinx.util.logging.getLogger`, whose records are named `sphinx.<ns>`.
  - Fix 1 leaves `sphinx` at the root's WARNING. So in the compiler process, the index-builder process and the
    search workers, project INFO is never shown, and BF_VERBOSE gives no DEBUG.
- **Probe** (`mut/dual_use_probe.out`): after `configure_process_logging()`:
  - a Sphinx-adapter `info` or `debug` on `translations.smart_mo_compile` prints nothing, unset or with
    `BF_VERBOSE=1`;
  - only its WARNING prints;
  - the stdlib logger of the same name prints INFO, and DEBUG under BF_VERBOSE.
- **What the records say.**
  - The addendum of `architecture-review.md` records this ("Not covered … L3 decides").
  - But the body ("outside Sphinx its records propagate … so one implementation serves both") and the owner
    module's docstring ("Outside Sphinx, the records of a Sphinx logger propagate to the root logger configured
    here") still present it as working.
  - The commit message and pre-commit §7 "Remaining limitations" omit it.
- **Fix, either of:**
  1. Record the limitation in the docstring, the commit message, §3a "Remains" and §7, with "logging L3 decides
     before migrating any Sphinx-side message" as the retirement condition.
  2. Have the owner also set `sphinx.<ns>` for the project namespaces. This must be qualified inside the prewarmed
     and launcher in-process Sphinx, where `sphinx.util.logging.setup` owns the `sphinx` tree.
- **Owner decision.** This is a dual-use ownership decision under the 03:06 addendum, so the owner should see it
  before logging L3 touches `index_builder` (15 of the 70 check_prints errors).

**R2 · `tests/architecture/test_architecture.py::logging_sites`. Check i misses common configuration forms; the
commit message says check i "enforces" configuration only in the owner and never at import.**
- These reviewer mutants, each planted at import time in `tools/common/planted_lib.py`, all pass check i
  (`mut/mutants_check_i.out`):
  - M1 `from logging import basicConfig; basicConfig()`;
  - M2 `from logging.config import dictConfig; dictConfig(...)`;
  - M3 `_l = logging.getLogger(__name__); _l.setLevel(DEBUG)`, which is the most common real pattern;
  - M4 `_l = logging.getLogger(); _l.addHandler(...)`;
  - M5 `from logging import getLogger; getLogger().setLevel(10)`;
  - M6 `logging.disable(INFO)`.
- `check_prints.py` also misses M1–M4 (0 findings).
- **Cause.**
  - `is_config` requires an `ast.Attribute` call.
  - `_is_stdlib_logger` requires the receiver to be literally `logging.getLogger(...)` or `logging.root`.
- **Fix.** Also count:
  - Name calls bound by `from logging(.config) import basicConfig|dictConfig|fileConfig`;
  - `setLevel`, `addHandler` and `removeHandler` on names assigned from a stdlib `getLogger` call;
  - `logging.disable`.

  Add at least M1 and M3 as negative controls. Otherwise, list these forms under "Not detectable here (review)" and
  drop "enforces" from the commit message.

**R3 · `tools/resources/sphinx_static_assets.py::main`/`worker`. A production process entry point is neither
configured nor recorded, and check i cannot notice.**
- `livehtml.watcher:1426` and `resources.managed_command` (through `prepare_actual`) run
  `python -m resources.sphinx_static_assets --worker` (`:412`).
- It is a separate interpreter that hosts Sphinx. It is not in `LOGGING_ENTRY_POINTS`, and nothing records it as
  exempt.
- The commit message says "It runs first at each process entry point" and names 7. Other `__main__` modules are
  likewise unlisted and unexplained: `resources.prepared_tree`, `translations.report_translation_progress` and
  `reduced_manual.fixture`.
- Check i only checks that listed entries still configure. It has no completeness rule.
- **Fix:**
  - configure the static worker (as the prewarmed renderer does, before any Sphinx object), or record it as a
    Sphinx-owned process with a reason;
  - add a completeness rule: every `__main__` block, `-m` worker or `Process(target=…)` outside the developer-CLI
    directories is either in `LOGGING_ENTRY_POINTS` or in a recorded exemption with an owner and a reason.

**R4 · `pre-commit-review.md`, `commit-message.txt` and `qualification.md`. The records are inaccurate or stale.**

a. **Stale numbers in the pre-commit body.** The top block supersedes them, but they remain:

| Record | Says | Actual |
|---|---|---|
| §2 `process_logging` | 42 lines | 55 |
| §2 `test_architecture` | +208 −4, "5 tests" | +275 −4, 6 |
| §2 `test_logging_setup` | 163 | 183 |
| §7 production | +63/−2 | +76/−2 (tools/) |
| §7 tests | "+19 tests" | +22 (10+6+6) −3 |
| §2 edges | 429→437 | 436→444 |

   Also stale:
   - §4.3 (1559/1561) and §4b ("full.txt predates fix 1"); `full.txt` is now current;
   - §5 ("INFO at the root of the launcher and prewarmed processes"), contradicted by fix 1.

b. **Commit message.**
   - It says "3 negative controls"; check i has 4.
   - The `check i` paragraph overstates enforcement (R2) and entry-point coverage (R3).

c. **§3a "Unnecessary complexity or duplication: none".**
   - `sphinx_side_modules` (`test_architecture.py:1221-1230`) and `project_logger_namespaces` (`:1265-1274`) carry
     the same closure walk over `graph.pairs()`. Extract one `_closure(graph, roots)`.
   - §3a "Remains" lacks R1 and R3.

d. **Qualification records.**
   - `qualification.md` repeats the whole "Traced rows" section twice.
   - `bench-micro.txt` labels the disabled-debug row "(INFO root)", although after fix 1 the root is WARNING, and
     it was measured on wt2 (7e5fcab7f).
   - The architecture review promised a negative control ("process_logging touches the sphinx logger →
     duplication"). It is not in `negative-controls.txt`, and it could not fail: `sphinx.util.logging.setup` resets
     `propagate`, as my B6 showed (2 passed). Drop the promise or replace the control.

### Notes
- **N1 · "First thing" is not enforced** (`logging_violations`). M7 moves smart_mo_compile's call after
  `_parse_args()` and passes check i. The commit message and the stale-entry message say "first". Either check that
  the call is the first statement, or say "at" rather than "first".
- **N2 · Check i accepts a reference as well as a call.** `get_pool` is a library function recorded as an entry
  point because it holds the initializer reference. M15 adds a direct `configure_process_logging()` call in
  `get_pool` (library code configuring the parent), and check i passes. This is low risk; consider recording the
  entry as `initializer=` only.
- **N3 · Two "verbose" readings in the compiler.**
  - The log level reads the environment, while smart_mo_compile's `--verbose` (CLI, or `--build-config` snapshot
    `translation.verbose`) does not move it.
  - This is harmless today because the module logs nothing. Once logging L3 adds DEBUG there, decide whether
    `--verbose` should also raise the level.
- **N4 · The guard returns on *any* root handler.** If a third-party import ever adds a root handler before the
  entry point runs, the project namespace levels are silently never set, and project INFO is hidden. None does
  today; a test runner relies on this behaviour.
- **N5 · Language and generation are not in `LOG_FORMAT`.** They are left to message arguments by convention, with
  no test. This is acceptable for L2, which adds no call sites, but each later migration increment must show them.
- **N6 · LR-1 boundary.** `translations.prewarmed_sphinx` hosts Sphinx in-process but is not "Sphinx side" (M14: a
  stdlib logger there passes). Its document-level diagnostics would bypass `-W` and locations. Also,
  `__mp_main__` (the re-imported main script in spawned workers) is not a project namespace.
- **N7 · `check_prints.py` usage hazard.** It derives `repo_root` from its own `__file__` (the main checkout's
  `.cursor`), and it resolves relative scope paths there first. Run from a worktree with default arguments, it
  silently scans the main checkout. Pass absolute paths, as done here.
- **N8 · Not L2.** C5 lifecycle L3 (`d988da15c`) added 4 check_prints WARNs: stderr prints in `common/scratch.py`,
  and `print` in `environment_git.py` and `mihr_repository.py`. They are for the Conductor's logging inventory.

## Mutants run by the reviewer
- **Check i** (`mut/mutants_check_i.out`). Caught: M8, M10, M12, M13. Missed: M1–M7, M9, M11, M14, M15. The misses
  are covered under R2, N1, N2 and N6; M9 and M11 are contrived (a dangling reference, `logging.Logger(...)`).
- **Behavioural**, on `tests/test_logging_setup.py` (`mut/behavioural.out`):

| Mutant | Result |
|---|---|
| B1 Pool without initializer | killed |
| B2 root at INFO | killed |
| B3 no guard | killed |
| B4 format without process | killed |
| B5 Sphinx reading of BF_VERBOSE | killed |
| B6 `sphinx.propagate=True` in the owner | survived: not a defect, see R4d |

## Earlier findings
None are recorded against L2. The SocketIO `_sock` investigation (owner 04:01 §4) is outside L2:
- the repro and its control are in `socketio/`;
- the F1 proposal awaits the owner;
- nothing is suppressed.

## Verdict
**ACCEPT AFTER FIXES.**
- **Must be done before commit:**
  - **R1:** record the limitation (fix option 1), or implement and qualify option 2;
  - **R2:** extend check i with negative controls, or record the undetectable forms and soften the commit message;
  - **R3:** configure or record the static-asset worker and the other unlisted `__main__` modules (the
    completeness rule is recommended);
  - **R4:** correct the records and the §3a fields.
- **No re-run is needed** if only records change. If R1 option 2, R2 or R3 change code: rerun the focused suites,
  the full suite (expect 1517 plus any added controls) and check i's negative controls.
- **Owner:** R1 needs the owner's dual-use decision before logging L3 migrates any Sphinx-side module.

---

# Verification of fixes (2026-12-20, 06:40–06:55)

```
Scope:    L2 rebased onto dd3d91a77 (C5 L4): $S/cp8/logimpl/L2v/patch.patch (16 files, +905/−216). The mirror's
          patch.patch is byte-identical, and the applied --name-status equals files.txt.
Verdict:  ACCEPT AFTER ONE RECORD/QUALIFICATION FIX (V1). R1–R4 and N1–N4 are verified as fixed. Nothing is
          blocking in the code.
```

## Method
- **Worktrees.** Fresh disposable detached worktrees of dd3d91a77: `$S/cp8/logl2-review/v2` (patched, with
  `git apply --index`) and `v2base` (unpatched).
- **What I re-ran.**
  - All my earlier planted forms and mutants, plus new ones (M16–M20, B7–B11).
  - An R1 probe under sphinx-build (`build_main` in an unconfigured process) and in a configured process.
  - The updated `.cursor` `check_prints.py`.
  - The full suite, the architecture report and pyflakes.
- **Where the outputs are.** All under `$S/cp8/logl2-review/`:
  - in `mut/`: `mutants_v2.out`, `behavioural_v2.out`, `r1_probe.out` (with `r1_probe.py`, `r1proj/`) and
    `index_builder_verbose.out`;
  - `full-run-v2.txt`, `arch-report-{v2,v2base}.txt` and `check_prints-{v2,v2base}.txt`.

## Results
- **Full suite** (your exact command, repo root): **1553 passed, 2 skipped; 1555 collected**, as expected (292 s).
  The 2 skips are the known ones. pyflakes is clean on every changed file.
- **Architecture report:**

| | Base dd3d91a77 | L2 |
|---|---|---|
| Modules | 130 | 131 |
| Runtime edges | 436 | 446 |
| SCCs | 2 and 14 | the same members |
| PROBLEM lines | 0 | 0 |

  - The +10 edges are the 9 entry modules → `process_logging`, plus `process_logging` → `build_config`, all
    downward.
  - `tools/` changes by +112/−2, which matches §7.
- **check_prints.**
  - The `.cursor` checker is byte-identical to `check_prints.py.copy` with
    `L2/check_prints-R2/check_prints-R2.patch` applied. This confirms the coordinator's statement that it was
    applied under the owner's 03:11 approval.
  - It now finds all six planted forms M1–M6 (6 ERROR).
  - Base and L2 are identical apart from line numbers: 70 errors, 87 warnings and 172 legitimate prints each. L2
    adds no ERROR or WARN.
  - The author's 66/95/171 comes from a different invocation; what matters is that base and L2 agree.

## Earlier findings
| Id | Status | Evidence |
|---|---|---|
| R1 | **Resolved**, with V1 below | `_set_project_level` sets each `sphinx.<ns>` to the project level. Dual-use probe: a Sphinx-adapter INFO is now printed; DEBUG is printed under BF_VERBOSE=1. B7 (twin removed) is killed by 6 tests, and B11 (twin always at DEBUG) by 3 |
| R2 | **Resolved** | M1–M6 are now caught by check i (`mutants_v2.out`). The `.cursor` check_prints catches all six. The undetectable forms (M11 `logging.Logger(...)`) are listed in the docstring, and the commit message says "detects" |
| R3 | **Resolved** | `sphinx_static_assets.main` (both modes, before any Sphinx object) and `prepared_tree.main` now configure. The completeness rule catches an unrecorded `__main__` module (M17), and stale entries are caught too (M18) |
| R4 | **Resolved**, apart from V1 and V3 | The §7 numbers match. The commit message says "7 negative controls". `qualification.md` has a single "Traced rows" section. The bench label is fixed |
| N1 | Resolved | M7 (configure after `_parse_args`) is caught: "does not call … as its first statement" |
| N2 | Resolved | M15 (direct call in `get_pool`) and M20 (`initializer=configure_process_logging()`) are caught |
| N3 | Resolved | smart_mo_compile `--verbose` → `use_debug_level()`; B10 is killed. M19 (`use_debug_level` in library code) is caught, though the message names `configure_process_logging` (cosmetic) |
| N4 | Resolved (see judgement) | The owned-handler mark: B3 (no guard), B8 (old `root.handlers` guard) and B9 (handler added beside a foreign one) are each killed |
| N5–N8 | Recorded as known | M11 and M14 are still missed, as documented |

Behavioural mutants:
- B1, B2, B4 and B5 are killed again (1, 6, 12 and 5 failing tests).
- B6 (`sphinx.propagate=True` in the owner) still survives, as expected. Sphinx's `setup` resets it, and the author
  dropped that control.

## Points to judge

**1. R1 under sphinx-build compared with a configured process** (`r1_probe.out`). The probe is an extension logging
through `sphinx.util.logging.getLogger('translations.probe')` at DEBUG, VERBOSE, INFO and WARNING. A tick means the
record is shown.

| Process | BF_VERBOSE | `-q` | default | `-v` | `-vv` |
|---|---|---|---|---|---|
| sphinx-build (unconfigured) | unset or 1 | W | I W | V I W | D V I W |
| configured, hosting Sphinx | unset | W | I W | **I W** | **I W** |
| configured, hosting Sphinx | 1 | W | I W | V I W | D V I W |

- Under sphinx-build, Sphinx alone decides: unchanged.
- `-W` fails (rc 1) both unconfigured and configured. Each warning is printed once, in Sphinx's format, with no
  duplicate through the root handler.
- **The side effect is larger than reported.** In a configured process without BF_VERBOSE, the project level (INFO)
  drops the Sphinx **VERBOSE** records under `-v` as well as DEBUG under `-vv`.
- **Does it match the owner's 03:06 rule?** It does, in practice:
  - The rule keeps native Sphinx logging for warnings, source locations and failure semantics, and all three are
    intact.
  - Every in-process Sphinx application in a configured process uses verbosity 0: the prewarmed renderers
    (`prewarmed_sphinx.py:612, 928`) and the static worker (`sphinx_static_assets.py:336`). At 0, Sphinx would
    hide VERBOSE and DEBUG anyway.
  - No project module calls `.verbose()`.
  - The sphinx-build subprocesses, where BF_VERBOSE's Sphinx reading adds `-v`, are not configured.
- **Note V3:** correct the wording "DEBUG is dropped under -vv" to "VERBOSE and DEBUG are dropped under -v/-vv
  without BF_VERBOSE", in the process_logging docstring and in §4c.

**2. N4's guard change.**
- The new rule: the owner's marked handler means "already configured". A foreign root handler gets no second
  handler, but the project levels are still set.
- This is correct for real processes: forked children are no-ops, and a library that configured logging at import
  is no longer silently left at WARNING.
- **Changed in-process behaviour under pytest:** any test that calls an entry point in-process now sets the
  project's and `sphinx.<ns>` levels in that xdist worker for the rest of the session. Examples:
  - `tests/resources/test_managed_command.py:259` (`launcher.main`);
  - `tests/test_logging_setup.py:209` (`index_builder._main`).
- **Is anything affected today?** No test uses `caplog` or `assertLogs`, and the R1 verbosity cases run in
  subprocesses, so today nothing is order-dependent and the suite passes.
- **Note V4:** this is a latent hazard. Add an autouse fixture that restores the levels, or isolate the tests
  that call entry points in-process, before any future test asserts DEBUG or VERBOSE output in-process.

**3. The completeness rule's exemptions.**
- **Justified:**
  - the upstream `check_source`, `utils_ide` and `utils_maintenance` CLIs;
  - `report_translation_progress` (stdout report);
  - `reduced_manual.fixture` (test tool; `reduced_manual` is not a project namespace).
- **Note V5: the condition is not checked.** Each exemption is "permanent while it obtains no logger", but nothing
  checks that. M16 plants a `__main__` CLI under `tools/utils_maintenance/` that obtains and uses a stdlib logger,
  and it passes check i. The directory-prefix exemptions also cover every future module in those packages. Either
  check the condition (the exempted module has no stdlib logger and no Sphinx adapter), or reword the retirement.
- `multiprocessing.Process` targets are still recorded by hand, as documented.

**4. The qualification gap: yes, rerun the BF_VERBOSE row (V1).**
- `qualification.md` says the fixes "add no record on the save path" and that no row produced a process-format
  record. That holds with BF_VERBOSE unset: the shims log at DEBUG, and I found no Sphinx-adapter INFO call in
  tools/.
- It is **false under BF_VERBOSE=1.** R1 raises `sphinx.__main__` to DEBUG. That is the logger the `debug_log`
  shims of serve_docs and index_builder use when they run as scripts. `sphinx.search.*` (index_loader, po_watcher)
  rises too.
- **Evidence** (`mut/index_builder_verbose.out`), running `index_builder.py` with a missing PO:
  - base, BF_VERBOSE unset or 1: no output;
  - L2, unset: no output;
  - L2, BF_VERBOSE=1: `… DEBUG MainProcess[…] sphinx.__main__: PO file not found: …`.
- **What follows from this.** Under BF_VERBOSE the soak now gets the serve_docs startup and port lines, a
  `api/search query=%r …` line per search request, and index_builder's "Reading PO / Building records / Writing
  index" lines on each PO save. They go into the merged log streams. The consumers' anchored parsers are
  unaffected.
- This is arguably what the owner asked for (BF_VERBOSE → DEBUG; a partial restore of the server messages, under
  BF_VERBOSE only). But it is an unrecorded, unqualified production behaviour change.

## Remaining findings
- **V1 · should-fix, before commit.** Rerun the `l2-verbose` row (with `base-verbose` as its same-hour control) on
  dd3d91a77 + this patch. Record the new records and their effect on save latency. Correct `qualification.md` §top,
  §6 of the pre-commit record and the commit message: under BF_VERBOSE the shim DEBUG lines of serve_docs,
  index_builder, index_loader and po_watcher become visible.
  - The default-level rows need no rerun. No path emits a Sphinx-adapter INFO today, and the new static-worker and
    prepared_tree calls add a handler only to processes whose Sphinx applications install their own.
- **V2 · should-fix, records only.** `README.md` and pre-commit §4c say the check_prints R2 extension is "prepared
  but NOT applied to `.cursor`". It is now applied (verified byte-identical), so update both.
- **V3 · note.** R1's side-effect wording: VERBOSE under `-v` is dropped too.
- **V4 · note.** Levels leak across tests that call entry points in-process.
- **V5 · note.** The exemption condition "while it obtains no logger" is not checked (M16).

## Verdict
**ACCEPT AFTER FIXES:** V1 (rerun the BF_VERBOSE row and correct the records) and V2 (records). No code change is
required. The notes may be handled in logging L3.
