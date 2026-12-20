# CP8 C5e-1: the 14-module runtime cycle is broken, and process ids are parsed in one place

Commit 7bc5d4d187a6adf6fac178d1b44b60f530eca8d8, whose parent is 3e24a2ed1.

## What changed
- **The cycle.** `record_page_writes` moves into `document_removals`, and the MIHR durable-render constant now comes from `mihr_reconciliation`. This removes the 14-module runtime strongly connected component: the runtime SCC sizes go from [2, 14] to [2].
- **Process-id parsing.** `common.scratch.parse_process_id` is now the only place a pid read from a name, marker or lsof list is parsed. Before this change there were four separate parses: the scratch sweep, the serve_docs reload marker (`_reload_listener`), the lsof list (`_find_pids`), and the old `_process_id`. This closes the review findings PE-1 F-2 and R71-1, and S1 of this review.
- **Retired symbols.** Two names are retired. The RETIRED floor goes from 51 to 53.

## Files in this folder
- `architecture-review.md`, `pre-commit-review.md`, `commit-message.txt` (the seven §3a fields), `files.txt`
- `controls.py`, `negative-controls.txt`: the author's mutants
- `arch-base.py`, `arch-after.txt`: the architecture report before and after
- `full.txt`, `full-load.txt`: the author's runs on earlier bases, kept for reference only
- `exact-commit-suite.txt`: the run of record, through `run-suite.sh`. HEAD was 7bc5d4d18, with 0 uncommitted paths. 1655 collected: 1653 passed, 2 skipped, exit 0. The 5-minute load average was 6.51 at the start.
- `c5e1-parent-perfile.txt`, `c5e1-perfile.txt`: test counts per file, used to reconcile the total against the parent's 1641. The difference is +14:
  - test_common_scratch: +12
  - test_document_removals: +1
  - test_reload_marker_lifecycle: +1, a test that runs its marker cases as subtests
- The independent review is `../../../audits/review-cp8-c5e1.md`. Its verdict was "accept after S1". The S1 fix was checked by its negative controls NC1 and NC2. The Conductor checked the diff.
