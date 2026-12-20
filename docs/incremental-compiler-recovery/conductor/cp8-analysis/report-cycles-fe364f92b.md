# CP8: import graph and cycles at fe364f92b (after C5 and M4)

Read-only. CP8 M10 (C5z), 2026-12-20. Source: a detached worktree of `0e105b8bc`. Its code is `fe364f92b`, because
the later commit changes documentation only. There are 131 modules. The tools are the committed generator
`reviewer-pack/scripts/dependency-graph.py` and `tests/architecture/test_architecture.py` `report()`. Both use the
walker of the permanent architecture check, so the measurement and the check cannot drift apart. Both ran under
`run-locked.sh build`. The raw output is `cycles-fe364f92b.txt`.

This report supersedes `report-cycles-ab537aa5.md` as the current graph. That file is kept unchanged as the history of
how the cycles arose and how each was assigned (C3, C5).

## 1. Headline

| Measure | ab537aa55 (`report-cycles-ab537aa5.md`) | **fe364f92b** |
|---|---|---|
| Modules | 130 | 131 |
| Import records (per imported name) | 1,303: 1,031 top-level, 258 function-level, 10 dynamic, 3 TYPE_CHECKING, 1 computed | 1,278: 1,072 top-level, 192 function-level, 10 dynamic, 3 type-only, 1 computed |
| Module edges (runtime / top-level only) | 444 / 319 | 454 / 358 |
| **SCCs, runtime graph** | **2: 21 modules and 4 modules** | **none** |
| SCCs, top-level graph | none | none |
| Elementary cycles | 197 + 5 | **0** |
| Two-module cycles | 6 | 0 |
| Feedback edges assigned (`ALLOWED_FEEDBACK_EDGES`) | 12 (2 for C3, 10 for C5) | **0** (ceiling 0) |
| Edges frozen inside cycles (`CYCLE_EDGES`) | 70 (at 810c897f) | **0** (ceiling 0) |
| Layering exceptions (`LAYER_BASELINE`) | 5 (at 810c897f) | **0** (ceiling 0) |
| Private cross-module name uses | 42 (C2 notes) | 25 sites, 21 entries, 19 distinct names (`PRIVATE_BASELINE` ceiling 21) |
| Architecture problems reported by `report()` | — | none |

The function-level import count fell by 66. Every function-level import that used to hold a cycle together is gone,
because no runtime cycle remains. The rest are lazy imports of heavy or optional dependencies, not hidden cycles
(architecture principle 4; check a fails on any cycle).

## 2. How the cycles were removed

| Step | Commit (LEDGER) | Effect |
|---|---|---|
| C3c/C3d/C3e: single-document MIHR lane retired | `7e705b562` (P118) | feedback edges A1, A2 (`mihr_reconciliation` ↔ `mihr_authoritative`, `mihr_multi_proof`); groups 21 + 4 → 3 + 14 + 4 |
| C4b/C4h: edit-pin rules to `environment_authority`, pin constants to `compiler_keys` | P120, P124 | C2, C3; the 3-module group becomes 2 modules |
| C5b: no CLI re-resolution inside resources | `197a202a7` (P132) | the 4-module SCC (`launcher`, `watcher`, `managed_command`, `sphinx_static_assets`): [2, 14, 4] → [2, 14] |
| C5e-1: `record_page_writes` moved into `document_removals`; the MIHR durable-render constant moved to `mihr_reconciliation` | `7bc5d4d18` (P153) | the 14-module runtime SCC: [2, 14] → [2] |
| C5e-2: control protocol owned by `common.serving_control` | `11de7ad55` (P160) | C7; `LAYER_BASELINE` 3 → 0 |
| C5d: pending-state model moved into `compiler_receipt`, receipt fields into `ReceiptField` | `18e50140a` (P165) | the last runtime 2-SCC (`compiler_receipt` ↔ `pending_invalidations`), C1; `CYCLE_EDGES` 0, `ALLOWED_FEEDBACK_EDGES` 0 |
| M4 (C5c + C5g2) | `ef521cb22` (P169), `fe364f92b` (P173) | no cycle change. The warm-native writer and the background Find are retired, and with them `livehtml.maintenance` |

The intermediate SCC records are kept in `c5/*/scc-after.txt`.

## 3. Private cross-module names

There are 21 entries (19 distinct name strings; the generator labels them "distinct names"). They are the accepted exceptions in `PRIVATE_BASELINE`
(`tests/architecture/test_architecture.py`, check c):

- 15 entries (14 C5J rows; `_read_cache` is used from two places), `incremental_compiler` → `smart_mo_compile`, and the search reader
  `search.index_builder` → `smart_mo_compile._read_cache`. These are the C5j exceptions: 3 Group A forwarders,
  whose retirement after M4-b is deferred as C5J-A, and 11 accepted Group B and C names. Their single list, with
  owner, consumers, decision and hazards, is `../cp8-closure/C5J-PRIVATE-API-EXCEPTIONS.md`. It is not repeated
  here.
- 6 entries outside C5j (5 names; `_strip_tones` has two consumers): `search.index_builder._strip_tones` (used by `search_index_builder` and
  `resident_index`), `search.index_builder._PRECOMPOSED`, `search.section_map._scan_rst`,
  `search.index_loader._n_workers` and `ext.repeatable_builder._build_context` (used by `mihr_authoritative`).
  Each has its own `PRIVATE_BASELINE` entry, with owner, retirement condition and reason. That catalogue is their
  record.

## 4. Reproduce

```
git worktree add --detach <wt> fe364f92b
python3 -I <wt>/tests/architecture/test_architecture.py <wt>
python3 -I <wt>/docs/incremental-compiler-recovery/conductor/reviewer-pack/scripts/dependency-graph.py <wt>
```
