# CP8 C5 logging L3d (3ab8088e4): every failed LiveHTML batch logs its traceback

Every failed batch now goes through one report path, both in the foreground and from background search maintenance. That path:

- counts the failure;
- prints the unchanged contract line, "STAGE6 failed batch";
- logs an ERROR record that carries the original exception. This happens in every mode: the `BF_LIVEHTML_MIHR_SYNC_FIND` gate on the traceback has been removed.

Related changes:

- After-batch upkeep failures are now a WARNING record with a traceback, replacing a stdout line that nothing read.
- `SearchMaintenance.step` returns exception objects.
- The counter order is the same as the base: count, then abandon, then report. This includes the case where `abandon` raises.
- The watcher runs only in the launcher process, so it uses a stdlib logger.

**Records**

- `architecture-review.md`, `pre-commit-review.md`, `commit-message.txt`, `files.txt`
- `negative-controls.txt`: 8 of 8 fail as required
- `full.txt`, plus the architecture and `check_prints` reports
- Independent review: `../../../audits/review-cp8-logging-l3d.md`, accepted with no should-fix items. Two of its notes are carried forward: N1 belongs with the check-i gaps, and N3 is that a publication returning False blocks a language without any report.
- `3ab8088e4-exact.txt`: the exact-commit suite, run at a 5-minute load of 10.23 at its start. 1630 passed, 2 skipped, 1632 collected (1627 + 5).

This closes auditor item D2.
