# CP8 C5 logging L3e: serve_docs startup, port and search failures are visible; the last `debug_log` shim is retired

Commit bd856ea9839fe972fd12e872c0f76afaee3c4e9b, on top of e980f5a5c.

## Changes
- The startup, bind, port-in-use, configuration and search-unavailable messages are logged through the project logger at their correct levels. The resume warning is a WARNING.
- `debug_log` is retired. RETIRED floor: 54 → 55.
- F2's bind test (`tests/search/test_serve_docs_bind_failure.py`) is replaced by L3e's own test, which also asserts:
  - the ERROR record;
  - no traceback (review V3-1).
  - The NC18 control restores the pre-F2 constructor order and shows that L3e's test still guards the F2 fix.
- The `main_run` fixture stubs out the pid lookup and refuses to signal by default (review V-1), so no test can signal a real process.

## Evidence
- **Exact-commit run** (`exact-commit-suite.txt`): run-suite.sh, 0 uncommitted paths.
  - 1672 collected = 1670 passed + 2 skipped, exit 0.
  - That is the parent's 1663, plus 10, minus F2's 1.
- **check_prints**, with the R78-2 header (root, HEAD, uncommitted count, checker sha256):
  - base e980f5a5c: 28 / 83 / 172;
  - after L3e: 4 / 83 / 172.
  - Checker invoked through `check_prints_record.zsh`.
- **Negative controls:** 20 of 20 fail (`negative-controls.txt`, `nc_l3e.zsh`).
- **Review:** `../../../audits/review-cp8-logging-l3e.md`, three rounds; the final verdict is accept.
- `full*.txt` are the author's runs on earlier bases; the exact-commit run supersedes them.
