# Measurement, fault-injection and evidence harnesses

This is an index only (CP8 C6). These scripts are **not collected by pytest** (only `test_*.py` files are), so
on their own they are not regression coverage; two of them are imported by collected tests (see the end of this
index), and their code runs in the suite. Count their lines as *harness* lines, separately from the pytest modules. They
produced evidence that LEDGER, CHECKPOINT, RESUME, audits and reviewer-pack scripts cite **by path**. **Do not move,
rename or change their output format.** Reproducing a cited run needs the same path and the same behaviour.
Retirement, when justified, goes through the `code-retirement` skill; this index does not by itself forbid it.

Columns:
- Lines: physical lines at the time of writing.
- Purpose: the module docstring's first sentence.
- LEDGER: entries whose row names the file.
- rp-scripts: the number of `reviewer-pack/scripts` files that call it.

A dash means no reference in those two places. Evidence outside the repository (`~/Downloads/BLENDER-*`) may still
cite it, so a dash is **never** a reason to delete a harness.

| Harness | Lines | Purpose | LEDGER | rp-scripts |
|---|---|---|---|---|
| `conductor/bench_txn.py` | 450 | Recoverable, resumable benchmark transactions for the Full Manual harness. | L-OPS-4 | — |
| `conductor/cache_inventory.py` | 102 | Inventory a managed build root, or compare two inventories, without following links. | — | — |
| `conductor/cell_table.py` | 58 | Compare timed Full Manual lanes cell by cell (median and nearest-rank P95). | — | — |
| `conductor/drift_phases.py` | 119 | Attribute acknowledgement drift in a soak to MIHR phases. | P16 | — |
| `conductor/durability_benchmark.py` | 116 | Measure the two durability policies on a real volume (owner 18:52 UTC). | — | — |
| `conductor/english_edit.py` | 356 | English RST edits under LiveHTML: the baseline before RST becomes a MIHR input (owner 16:33 UTC). | P100, P63 | 1 |
| `conductor/git_growth.py` | 140 | Measure how the environment Git store's per-save cost grows with saves. | P16 | — |
| `conductor/git_policy.py` | 91 | Simulate in-session pack maintenance policies for the environment Git store. | P16 | — |
| `conductor/lane_compare.py` | 65 | Compare Reduced Manual soak lanes (e.g. Git compaction off/on). | — | — |
| `conductor/legacy_view_quarantine.py` | 438 | One-time, reversible quarantine of legacy /tmp/manual-view-* folders (owner approval 2026-12-20 04:05). | — | — |
| `conductor/maintenance_interrupt.py` | 231 | Kill real environment-Git retention mid-repack and verify exact-SHA recovery. | P4 | 1 |
| `conductor/marker_coverage.py` | 80 | CP-3: how many translated messages each MIHR path can render live (Reduced Manual). | — | — |
| `conductor/marker_probe.py` | 244 | CP-3 investigation: can Sphinx's own HTML translator carry an internal marker? **Imported by a collected test: retire only together with that test (code-retirement §4).** | — | — |
| `conductor/marker_scan.py` | 202 | CP-3 investigation: markers across a whole translated build, through Sphinx's own pipeline. | — | — |
| `conductor/marker_workloads.py` | 104 | CP-3: soak workloads of messages the marker path can render live (Reduced Manual). | — | — |
| `conductor/oracle_check.py` | 238 | Compare MIHR's output for an edited catalogue with conventional Sphinx. | P20, P22, P23, P28 | 12 |
| `conductor/override_lifecycle.py` | 259 | Locale image/static override lifecycle on a Reduced Manual (managed build). | — | — |
| `conductor/parser_ranges.py` | 82 | CP-3 investigation: element byte ranges from generic HTML parsers, compared with Sphinx markers. | — | — |
| `conductor/partition_interrupt.py` | 313 | Kill LiveHTML at each phase of a mixed (per-document fallback) generation, restart, check what is served. | P119, P52, P56 | 4 |
| `conductor/prepare_traced_harness.py` | 99 | Copy the Full Manual benchmark harness and add trace-aware observers. | — | — |
| `conductor/reduced_workloads.py` | 147 | Select soak workloads for the Reduced Manual from its own catalogues. | — | — |
| `conductor/repository_sessions.py` | 293 | Qualify the single private MIHR repository across successive LiveHTML sessions. | P45 | — |
| `conductor/serving_trace_report.py` | 167 | Report internal publication consistency and external readiness from a serving trace. | B8 | — |
| `conductor/skew_attribution.py` | 75 | Separate serving inconsistency from observation latency in HTML/Find skew. | B8 | — |
| `conductor/soak.py` | 621 | Sustained LiveHTML soak with authoritative Git persistence (disposable root only). | P156, P57 | 1 |
| `conductor/soak.sh` | 98 | Prepare a disposable Full Manual checkout and run tests/conductor/soak.py. | — | — |
| `conductor/soak_sampler.py` | 126 | Sample resource use of a running LiveHTML soak until a stop file appears. | — | 1 |
| `conductor/upgrade_rollback_rehearsal.sh` | 77 | Rehearse upgrading an existing Full Manual managed cache from one revision to another and rolling it back, in a disposable detached checkout. | P11 | — |
| `conductor/verify_matched_evidence.py` | 120 | Independently re-derive the matched Full Manual MIHR evidence from raw cases. | — | — |
| `manual_acceptance_metrics.py` | 64 | Filesystem identity snapshots and watcher receipts for Manual acceptance. | — | — |
| `manual_livehtml_browser.py` | 146 | Verify browser-driven PO update and restoration on a disposable warm Manual. | — | — |
| `manual_livehtml_lifecycle.py` | 414 | Exercise the native watcher lifecycle in a marked, warm full Manual fixture. | L2 | — |
| `manual_removal_matrix.py` | 120 | Reference removal and physical removal checks for the warm Manual benchmark. | L2 | — |
| `manual_shared_acceptance.py` | 344 | Run measured live acceptance scenarios in a disposable Manual checkout. | R2 | — |
| `manual_warm_benchmark.py` | 1624 | Benchmark multilingual warm HTTP publication using the managed launcher. **Imported by collected tests: retire only together with those tests (code-retirement §4).** | P133, P135 | — |
| `benchmark_environment_git.py` | 168 | Compare warm full-pickle and Git persistence on a trusted Manual environment. | — | — |

Total: 36 harnesses, 8391 physical lines.

Pytest modules that guard harnesses (collected, but they test measurement tools, not the product):
`conductor/test_bench_txn.py`, `conductor/test_english_edit_sequence.py`, `conductor/test_soak_restart_pins.py`, and `test_manual_warm_benchmark.py`.

Collected pytest modules that import a harness: retiring or renaming the harness breaks them.
- `conductor/marker_probe.py`: `translations/test_mihr_markers.py:104` (`import marker_probe`).
- `manual_warm_benchmark.py`: `livehtml/test_watcher.py:1003` (`watcher_failures`) and
  `translations/test_prewarmed_sphinx.py:268`.

Collected pytest modules that cite a harness's output contract in a comment (the harness reads what they pin):
- `conductor/soak.py:431`: `translations/test_environment_git_startup.py:33`.
- `manual_acceptance_metrics.py`: `translations/test_search_invalidation_native.py:64`.
