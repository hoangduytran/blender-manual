# Independent re-review: C6-c round 2 (`tests/conductor/README.md` with review fixes)

Verdict: **ACCEPT**. S1 is resolved. N1 and N2 are resolved. Two non-blocking notes remain open, and there is one new non-blocking wording note.

## Scope
- Patch `S/cp8/deferred/c6c2/patch.patch` (identical to `R/tests/project_files/deferred/c6c2/patch.patch`), sha256 1e8126ae56a4716af00a7f04ea3c1864692479747599eef37b2b96579b399ef0.
- Base a074575c4bb9f9ac001183114cb6b59b1224cbf9. `git apply --check` is clean.
- Documentation only: one new file. `architecture-review.md:3` still says "Base origin c1c7ef8c3", while `pre-commit-review.md` says a074575c4. That is a cosmetic difference in the records.

## Method
- Applied the patch in a detached worktree of my own.
- Recomputed every row with my own script at a074575c4:
  - physical lines, from `splitlines`;
  - the docstring's first line;
  - LEDGER table rows naming the file;
  - the count of reviewer-pack scripts naming it.
- Read every cited `file:line`.
- Grepped all collected `test_*.py` for imports of any of the 36 harness modules.
- Ran `git diff --no-index --check` and inspected the end of the file.

## Results
- **36 rows, 8391 lines**: every line count, LEDGER citation and rp-scripts count matches.
- Purpose: 2 rows differ from the docstring only by an appended bold note (`marker_probe.py`, `manual_warm_benchmark.py`). This is intended (see N5).
- **S1 resolved.** The new section lists the importers, and each cited line is correct:
  - `translations/test_mihr_markers.py:104` → `import marker_probe`;
  - `livehtml/test_watcher.py:1003` → `from manual_warm_benchmark import watcher_failures`;
  - `translations/test_prewarmed_sphinx.py:268` → `import manual_warm_benchmark as benchmark`.
- The importer list is complete. A grep of the collected tests for imports of any harness module finds only these 3 files, plus `test_manual_warm_benchmark.py`, which is already listed as a guard.
- Contract citations are correct:
  - `soak.py:431` is the line that reads the log;
  - `test_environment_git_startup.py:33` and `test_search_invalidation_native.py:64` are the comments.
- The intro now says harnesses are "on their own" not coverage, and that two are imported by collected tests. That is accurate.
- **N1 resolved:** the file ends with a single `\n`, and `--check` is clean.
- **N2 resolved:** line 8 now says that retirement goes through `code-retirement` and that the index does not forbid it.

## Findings
| ID | Class | Where | Finding / failure scenario |
|---|---|---|---|
| C6c2-N5 | non-blocking (wording) | `tests/conductor/README.md:33` and `:55` ("**…never retire.**") | "Never retire" contradicts line 8 of the same file and the `code-retirement` skill (§3–4: transfer coverage, then retire). The real constraint is the importing test. **Scenario:** a future reviewer reads "never retire" as an owner rule and keeps a superseded probe forever. **Suggest:** "Imported by a collected test: retire only together with that test (code-retirement §4)." The commit message's "marked 'never retire'" should follow the same wording. |
| C6c-N3 (open) | non-blocking | row `conductor/upgrade_rollback_rehearsal.sh`, l.48 | The purpose still stops at "…from one revision". The sentence ends on the script's line 3. |
| C6c-N4 (open) | non-blocking | intro | The scope still does not say that `tests/manual_phase_profile/sitecustomize.py`, `tests/manual_read_audit/sitecustomize.py`, `tests/po_db/export_po_db.py` and `tests/translations/data/*/generate.py` are outside the index. |

## Earlier findings
| ID | Status |
|---|---|
| C6c-S1 | Resolved in this patch |
| C6c-N1 | Resolved |
| C6c-N2 | Resolved |
| C6c-N3 | Open (non-blocking) |
| C6c-N4 | Open (non-blocking) |
