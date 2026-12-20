# C3f net reduction (f75f32827 → C3f phase 2 worktree)

Method: C5a `code_categories.py` + C4p-4 `c4p_accounting.py` (unchanged, from the repository) run on a
disposable git repository `$S/cp8/c3f/phase2/acct/repo` holding two commits: the `git archive` of
f75f32827 and the worktree's tracked files (the patch). Raw output: `acct/accounting.txt`,
`acct/out/{summary.json,files-base.csv,files-c3f.csv,accounting.json}`. Dependencies and SCCs:
`acct/deps.py` → `acct/deps.json` (production import edges among `tools/**` and
`build_files/extensions/**`, lazy imports included; Tarjan SCC).

## 1. Production lines (code_categories, production group)

| physical | executable | declaration | headers | documentation | blank |
|---:|---:|---:|---:|---:|---:|
| **-118** | **-85** | -13 | -7 | +8 | -21 |

`git diff --stat` over `tools/` and `build_files/`: 13 files, +112 / -230 (-118).
Documentation +8: new/rewritten docstrings (`confirm`, `_bounded`, `parsed_once`, module docstrings
of `mihr_multi_occurrences` and `mihr_paragraph_group`).

## 2. AST statements (production; C4p-3 rule)

**-77**.

## 3. Declarations

Removed (12): `ENV_MIHR_MARKERS`, `MAX_MIHR_DOCUMENTS_MARKERS`, `mihr_document_limit`, `_markers`,
`_eligible`, `_native_positions`, `native_occurrences`, `_PARAGRAPH` (regex), `render_paragraph`,
`is_plain_paragraph`, `PARAGRAPH_PARENTS`, `_plain_parent` (8 functions, 4 constants). Parameters removed: `inline` of `translated_paragraph` and `parsed_once`.
Added (1): `_bounded` (the unchanged bounding loop of `marker_occurrences`, extracted so its bounds and
the eviction rule are unit-tested; no new behaviour). Net: -11 names, -2 parameters.
`MAX_MIHR_DOCUMENTS` changed 12 → 64 (the one limit).

## 4. Switches

`BF_LIVEHTML_MIHR_MARKERS`: retired (4 direct production reads + 1 indirect via `mihr_document_limit`,
6 call sites of that helper, all gone). **-1 switch.** One new read of an existing switch:
`prewarmed_sphinx` now gates `warm()` on `BF_LIVEHTML_MIHR` instead of the retired switch (so MIHR is
not enabled, nor its cost paid, where it was off). Production `os.environ` reads of MIHR switches: -4 +1.

## 5. Dependencies and SCC edges (official: `tests/architecture/test_architecture.py` run as a script)

Before: the C3f worktree's checker run on the f75f32827 tree (`acct/arch-report-base.txt`); after: on the
worktree (`acct/arch-report-c3f.txt`).

| | f75f32827 | C3f |
|---|---:|---:|
| modules | 129 | 129 |
| runtime module edges | 431 | **430** |
| top-level edges | 326 | **325** |
| runtime SCCs | (2) (14) (4) | (2) (14) (4) |

The removed edge is `mihr_multi_occurrences → common.constants` (the switch read). No SCC changes: the
(14) component still holds `mihr_multi_proof` and `mihr_multi_render` through edges C3f does not touch.
After the rebase onto C5b the SCCs should read (2) (14), as the auditor expects from C5b.
Standard-library imports dropped: `re`, `os` (mihr_multi_occurrences), `os` (mihr_multi_proof).
Third-party dependencies unchanged.

The same base report lists 41 `PROBLEM Retired symbol …` lines (the new RETIRED_SYMBOLS entries applied
to f75f32827: every former table and switch site); the C3f report has none. That is an independent check
that no paragraph-table implementation remains.

(`acct/deps.py`, my own graph script, gave 125 modules, 423 → 422 edges and SCC sizes 2, 11, 4. It
under-resolves imports compared with the official graph — it skips relative imports and resolves only
`module` / `module.name` forms — so its SCC figure is dropped. Its one edge difference agrees with the
official one.)

## 6. Tests and test duplication

- Test lines (test_suite + test_harness, physical): **-196**.
- Collected: 1,514 → 1,423 (**-91**): -79 paragraph-table parametrisations, -15 `MarkersReconciliationTests`
  (exact duplicates once the base class runs markers), -2 table-only tests, +5 new tests
  (coverage-map.md reconciles every id).
- Duplication removed: the locator parametrisation of two modules (each test ran twice) and one
  duplicate subclass. `tests/conductor/eligibility_inventory.py` (287 lines, table-era inventory) retired;
  its two helpers still used were moved to their only users (`marker_workloads.load_catalogue`,
  `reduced_workloads.parses_as_plain_text`).
- Docs: +12 net lines (switch inventory retirement line and status notes).
