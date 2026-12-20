# CP8 C3f: the paragraph table and BF_LIVEHTML_MIHR_MARKERS retired (owner 01:23)

These are the measurements that `c3/plan.md` §8 refers to. The reports use the scratch paths they
were written with: `$S/cp8/c3f/phase2/...`, with
`$S = /private/tmp/claude-501/s/796286061145/scratchpad`. Bulky per-run files stay there: watcher
logs, `memory.txt`, `rounds.jsonl`, private stores and build roots.

| File | Content | Scratch name |
|---|---|---|
| `architecture-review-c3f.md` | Architecture review, with the phase-2 addendum (option B, migration, consumers) | `$S/cp8/c3f/architecture-review-c3f.md` |
| `pre-commit-record.md` | pre-commit-review §1–§5, §3a seven fields, rebase and review fixes (§R) | `phase2/pre-commit-record.md` |
| `qualification-report.md` | The 15 owner items, rows, results, latency, memory, overhead; F1 | `phase2/qualification-report.md` |
| `coverage-map.md` | Removed and added test ids mapped one by one (79 parametrisations, 2 tests, 15 duplicates) | `phase2/coverage-map.md` |
| `net-reduction.md` | Six-category accounting, before the rebase | `phase2/net-reduction.md` |
| `rebase-record.md` | First rebase, onto 70e7c3016 (wt2), architecture report, suite and reconciliation against 1,529 | `phase2/rebase/rebase-record.md` |
| `rebase-record-c60669244.md` | Rebase onto c60669244 (wt3): floor 28, architecture report, suite 1,456, post-rebase matrix subset | `phase2/rebase3/rebase-record.md` |
| `memory-isolation.md` | Launcher RSS: nine alternating runs, B/M/C | `phase2/memx/report.md` |
| `scripts/` | Matrix driver, analysers, tally, warm benchmark, memory and rollback-oracle drivers, mutants | `phase2/q/`, `phase2/memx/`, `phase2/mut/` |
| `results/` | Tally, analysis, latency, matrix and memx logs, mutant and protection-off outputs, architecture reports, retired-name grep, removed and added test ids, the full suite, the rollback oracle report | various |
| `results/quiet-window/` | Quiet-window latency (owner item 14): 3 ABAB pairs C3f vs base c60669244 (paragraph table), glossary pairs, c11 native, `warm()` bench; per-run uptime before and after; tally | `phase2/q4/` (driver `scripts/lat-q4.zsh`, analysis `scripts/lat_analyze.py`) |
