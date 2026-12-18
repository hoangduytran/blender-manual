# Standards compliance: single MIHR repository (P44, P45) and the correction commit

The owner's coding standards live in a private, git-ignored `.cursor/skills/`
folder, so a reviewer on GitHub cannot read them. This report lists each rule
that applies to Python changes, in a short paraphrase, and checks it against:

- `37f40a4ae`: P44, environment histories in the single private repository;
- `d10f1e2a0`: P45, qualification across sessions; lock only when needed;
- the correction commit that adds this pack. It fixes the deviations that
  P44 and P45 introduced or touched; the line numbers below are from that commit.

Rule sources: `development-guidelines/SKILL.md` (coding, testing, error
handling, imports), `development-guidelines/architecture-technique-guidelines.md`
(approved by the owner on 2026-12-18), and the conductor's permanent rules in
`../RESUME.md`.

**Result:** 15 rules pass, 3 of them only after the correction commit; 5 rules
show deviations. Three of those are repository-wide, one is a process deviation,
and one predates P44. None is hidden.

**How the check was made:** an AST scan of every changed Python file for function length (code lines
only), public functions without type hints or docstrings, inline imports,
broad `except`, `subprocess` calls without `timeout` or `check`, `import re`
and `print`. Then each finding was read by hand. The scan output before and
after the correction is in `data/standards-scan.txt`.

## Rules that pass

| # | Rule (paraphrased) | Result | Evidence |
|---|---|---|---|
| 1 | Commit only with the owner's approval; pushing needs its own approval | Pass | The owner's standing instruction for this programme: commit, push and verify each qualified increment (RESUME.md, "Permanent rules"). Nothing is merged; no other branch is pushed |
| 2 | One function solves one problem; around 40 code lines, ask whether a second problem has started | Pass after correction | Before: `maintenance_interrupt.main` was 63 code lines (parse, choose pin, interrupt, judge). Now it is split into `protected_pin` (`tests/conductor/maintenance_interrupt.py:130`), `interrupt_language` (:149), `passed` (:179) and `main` (:188). `repository_sessions.main` was split the same way (`run_sessions`, `tests/conductor/repository_sessions.py:229`). `EnvironmentGit._commit` (`tools/translations/environment_git.py:281`) is 41 code lines. It predates P44 and is one ordered write sequence, so it stays whole as the rule allows |
| 3 | Type hints and docstrings on public functions | Pass after correction | Added to every public `EnvironmentGit` method (`environment_git.py:322`–`574`), `MihrRepository.locked`/`maintenance` (`mihr_repository.py:131`, `:159`), `timed_flock` (`private_git.py:72`), `report_partition` (`mihr_multi_render.py:36`) and every function of both conductor scripts. Most gaps in `environment_git.py` predate P44; they are fixed too |
| 4 | No magic values: name them as constants | Pass after correction | `maintain(minimum_packs=128)` became `MAINTAIN_PACKS` (`environment_git.py:41`). Others were already named: `GIT_TIMEOUT_SECONDS`, `SMALL_PACK_BYTES` (:39), `LOCK_WAIT_REPORT_MS` (`private_git.py:19`) and `COMMAND_TIMEOUT_SECONDS` (`maintenance_interrupt.py:46`) |
| 5 | No broad `except` that hides errors | Pass | Only narrow handlers: `environment_git.py:155` and `:329` (they re-raise unless the caller asked for repair, and repair preserves the damaged repository first), `:81` `FileNotFoundError`, `private_git.py:46` `FileExistsError` |
| 6 | Imports at the top; no undocumented inline imports | Pass | The scan finds no inline import in the P44/P45 files. The type import for `report_partition` is at the top (`mihr_multi_render.py`) |
| 7 | `subprocess` with an argument list, a timeout and an explicit `check` | Pass after correction | `environment_git.py:138`, `:186`; `mihr_repository.py:114`, `:174`. The correction added timeouts to `maintenance_interrupt.py:66`, `:82`, `:120`. The two long-lived `Popen` calls (`maintenance_interrupt.py:109`, `repository_sessions.py:107`) have their own deadlines and a `cleanup()` that stops only their own process group |
| 8 | Classes that lock document their synchronization strategy | Pass after correction | `mihr_repository.py:79`. `environment_git.py:97` was corrected: P45 changed the locking (exclusive only after a shared-lock check finds work; small-pack merges beside writers), and the docstring still described P44 |
| 9 | No dead code; nothing kept as commented-out code | Pass | P44 removed the per-language `HEAD` constant and the per-store paths. `LEGACY_HEAD` and `LEGACY_PIN` (`environment_git.py:26`–`27`) are still used by the migration (`_migrate_legacy`, :172), so they are not aliases |
| 10 | Tests run in parallel safely and use `tmp_path` | Pass | `pytest -n 6` over `tests/translations` and `tests/livehtml`: 354 passed. The new tests write only below `tmp_path` |
| 11 | Tests use production constants, not copies | Pass after correction | The compaction tests import `GIT_TIMEOUT_SECONDS` and `SMALL_PACK_BYTES`. The migration test's literal `refs/heads/environment` was replaced by `LEGACY_HEAD` and `LEGACY_PIN` (`tests/translations/test_environment_git_retention.py:11`, `:164`) |
| 12 | Architecture: no new responsibility in `watcher.py` or `build_config.py` | Pass | `git diff --stat 37f40a4ae~1 d10f1e2a0 -- tools/livehtml/watcher.py tools/common/build_config.py` is empty. The responsibilities are new, single-purpose modules: `MihrRepository` (repository and locks), `EnvironmentGit` (environment history), `private_git.py` (shared plumbing) |
| 13 | Concurrency: immutable snapshots, compare-and-swap refs, bounded lock holding | Pass | Refs move with `update-ref <new> <old>`. Retention, compaction and maintenance check for work under the shared lock and take the exclusive lock only when there is work (P45). Sessions run 3 and soak run live8: no lock wait of 10 ms or more |
| 14 | Private MIHR history never reaches upstream Git | Pass | The repository must be outside the checkout (`mihr_repository.py:95` refuses a parent inside it). Nothing pushes it; the remote branch holds only source, tests and docs |
| 15 | Original PO and RST files unchanged; no SQLite | Pass | `shasum -c` of both catalogues reports OK after every run (`data/*/po-final.txt`). No database was added |

## Deviations

| # | Rule (paraphrased) | Status | Detail and plan |
|---|---|---|---|
| D1 | Tests run only through the sandbox runner `ctl/run_tests.sh`, never in the production checkout | Deviation (process) | This repository has no `ctl/run_tests.sh`; the rule comes from the owner's other project. Unit tests ran with `pytest` in the integrated checkout, all output under `tmp_path`. Live runs used the disposable Reduced Manual copy. Recorded as TD-4 for the standards audit: a sandbox runner for this repository |
| D2 | An independent tester writes the acceptance tests from the requirements | Deviation (process) | One agent wrote both the code and its tests. The external review is the independent check. The sessions qualification (`tests/conductor/repository_sessions.py`) states its 13 expectations from the owner's requirements, not from the code |
| D3 | Duplicate functionality is forbidden | Deviation, recorded as TD-3 | `EnvironmentGit._git` (`environment_git.py:129`) and `MihrRepository._git` (`mihr_repository.py:104`) both build Git command lines with overlapping `-c` settings. P44 moved the other shared plumbing to `private_git.py`. One command builder is planned for the standards audit |
| D4 | Use the `regex` module, never `re`; log with `debug_log()`, not `print()` | Deviation (repository-wide) | These rules also come from the owner's other project. Here, 0 of the modules under `tools/` import `regex` and 29 import `re`. `regex` is not a dependency, and there is no `debug_log`. LiveHTML logs to standard output, and the soak and sessions tools parse those lines (for example `MIHR repository lock wait`). Changing three files alone would mix two conventions. Recorded as TD-4 for the standards audit |
| D5 | No `time.sleep()` in tests | Deviation, predates P44 | `tests/translations/test_environment_git_compaction.py:74` waits 0.5 ms while it polls for a Git child process to kill. It came in with `bf7fe6266` (2026-12-17). Planned for the standards audit: wait on the process instead |

## Not checked

- PySide/Qt, PO-editor, database and DOM rules: no such code changed.
- Black and Pylint formatting: no configuration for them exists in this repository. `pyflakes` is clean on the changed files.
