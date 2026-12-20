# Independent review: C6-c (new index `tests/conductor/README.md`)

Verdict: **ACCEPT WITH FIXES**. There is no blocking finding. One should-fix (C6c-S1) corrects a factual omission and should land with the file.

## Scope
- Patch `tests/project_files/deferred/c6c/patch.patch`, sha256 3088550ff55ff90ba3f0e0847f2040aaf97ae0e6e6e9d43f4cae1dac06a16d7b (verified). It adds one file and is documentation only.
- Base: b93a55a18893e8374f1773d9879402911561238f. `git apply --check` is clean. Actual apply prints a warning: "1 line adds whitespace errors" (a blank line at EOF).

## Method
- Applied the patch in a detached worktree of my own.
- Listed every tracked file under `tests/` that pytest does not collect (`git ls-files`).
- Recomputed each row with my own script:
  - physical lines: `len(bytes.splitlines())`;
  - purpose: `ast.get_docstring` first line, and line 2 of each `.sh` file;
  - LEDGER rows: table rows in `docs/incremental-compiler-recovery/conductor/LEDGER.md` that name the file;
  - rp-scripts: the number of files under `docs/incremental-compiler-recovery/conductor/reviewer-pack/scripts/` that contain the file name.
- Grepped the collected `test_*.py` modules for imports of harnesses.
- Compared the stated rules with `.cursor/skills/code-retirement/SKILL.md` §3–4a and with `team_work_collaboration` §16.1, as quoted in that skill.

## Fact check
| Claim | Result |
|---|---|
| 36 harnesses | Confirmed. `tests/conductor/` holds 29 non-`test_` files (27 `.py`, 2 `.sh`). The `tests/` root holds 7 harnesses: `benchmark_environment_git.py` and 6 `manual_*.py`. The root's other `.py` files (`conftest.py`, `logging_isolation.py`, `mihr_fixture.py`) are pytest support, correctly left out. |
| Line counts, total 8391 | All 36 match exactly; the total is 8391. |
| Purpose column | All 34 Python rows equal the docstring's first line. The 2 `.sh` rows equal line 2 of the file. |
| LEDGER column | All 36 match the LEDGER at b93a55a18. Examples: `oracle_check.py` → P20, P22, P23, P28; `partition_interrupt.py` → P119, P52, P56; `soak.py` → P156, P57; `bench_txn.py` → L-OPS-4. Every dash has 0 hits. |
| rp-scripts column | All 36 match: oracle_check 12, partition_interrupt 4, english_edit 1, maintenance_interrupt 1, soak 1, soak_sampler 1, and 0 for the rest. |
| Guarding pytest modules | The 4 named files exist and are collected. The list is incomplete: see S1. |
| "not collected by pytest (only `test_*.py`)" | True. `pytest.ini` sets no `python_files`, so the default `test_*.py` / `*_test.py` applies, and no harness matches either pattern. |

## Rules check
- "Do not move, rename or change their output format", and "a dash is **never** a reason to delete a harness". Both agree with §16.1 ("a zero caller count is not deletion evidence"), with code-retirement §4a ("Never delete … unique evidence"), and with the retain table ("Reusable qualification and performance tooling", "Unique diagnostic and benchmark evidence"). The README does not forbid retirement through the `code-retirement` skill, so it does not conflict with that skill's "Retire: temporary probes" row. N2 suggests saying so explicitly.

## Findings
| ID | Class | Where | Finding / failure scenario |
|---|---|---|---|
| C6c-S1 | **should-fix** (non-blocking, factual) | `tests/conductor/README.md`, last paragraph ("Pytest modules that guard harnesses"), and the `marker_probe.py` / `manual_warm_benchmark.py` rows | Collected pytest modules also import harnesses, and the index does not say so. `tests/translations/test_mihr_markers.py:103-104` puts `tests/conductor` on `sys.path` and does `import marker_probe`. `tests/livehtml/test_watcher.py:1003` imports `manual_warm_benchmark.watcher_failures`. `tests/translations/test_prewarmed_sphinx.py:268` imports `manual_warm_benchmark`. Contracts are also cited by comment: `tests/translations/test_environment_git_startup.py:33` (soak.py:431) and `tests/translations/test_search_invalidation_native.py:64` (manual_acceptance_metrics). In the index, `marker_probe.py` shows "—" / "—" and is titled "CP-3 investigation". **Failure scenario:** a later retirement pass reads the table, classes `marker_probe.py` as a temporary probe (code-retirement §4 "Retire: temporary probes"), and removes it, which breaks a collected regression test. The opening sentence "they are not regression coverage" is also only half true for these files: collected tests execute their code. **Fix:** add these 3 importing test modules (and optionally the 2 comment contracts) to the last paragraph, or add a "pytest users" column. |
| C6c-N1 | non-blocking | `tests/conductor/README.md:66` (patch line 66) | Trailing blank line at EOF: `git apply` reports a whitespace error. Drop it. |
| C6c-N2 | non-blocking | `tests/conductor/README.md:5-6` | Suggest one sentence: "Retirement, when justified, goes through the `code-retirement` skill; this index does not by itself forbid it." This keeps "do not move or rename" from being read as a ban on the retirement process for the CP-3 investigation probes (`marker_probe`, `marker_scan`, `parser_ranges`). |
| C6c-N3 | non-blocking | row `conductor/upgrade_rollback_rehearsal.sh` | The purpose is cut mid-sentence ("…from one revision"), because the comment continues on line 3. Suggest the whole sentence: "…from one revision to another and rolling it back". |
| C6c-N4 | non-blocking (scope note) | intro | Other non-collected scripts under `tests/` are out of the index and the scope does not say so: `tests/manual_phase_profile/sitecustomize.py`, `tests/manual_read_audit/sitecustomize.py` (measurement injectors), `tests/po_db/export_po_db.py`, and `tests/translations/data/*/generate.py` (fixture generators). Say that the index covers `tests/conductor/` and the `tests/` root only, or list them. |

## Code-retirement assessment
- Introduced: one documentation file.
- No code, test or harness changed.
- No experimental content.
