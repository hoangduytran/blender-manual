# Pre-commit review: CP8 C5i-c follow-up, r2 (base 0e105b8bc)

- Base 0e105b8bc7b432d96850fcc9f82d087753d8571d. Worktree S/cp8/deferred/c5i-c2/wt (detached).
- Files: tests/livehtml/test_watcher.py (4 lines), tests/translations/test_catalogue_capture.py (import, member
  reads, the split assertion, one new test), docs/.../deferred-lane/c5i-c/ln1-analysis.md (consumer lines).
- Architecture: the C5i-c LN-1 record covers it (CaptureCount stays; [G-FAMILY], [G-MEMBER]). No production change.
- Review r1 (ACCEPT WITH FIXES), addressed:
  - Q2/B1: `test_the_counts_keep_their_public_spellings` pins `set(counts()) == {'reads', 'reused'}` and plain
    `str` keys: the one place the public spelling is stated.
  - N2: the analysis lists the post-M4-b test_watcher lines (406, 409, 425, 428).
- Controls (controls-r2.txt, run through `run-locked.sh build`): NC1 READS spelling changed in the owner -> the
  new pin fails (r1: survived); NC2 counts() returns {} -> 7 fail; NC3 counts() returns the members -> the pin
  fails. Restored (cmp).
- Focused: test_catalogue_capture 18 passed; test_watcher 54 passed, 5 subtests; both read-once tests PASSED.
  Collection 1796 -> 1797 (the new pin).
- Process note (R95-3): every lane pytest and control now runs through `run-locked.sh build`, which queues
  behind `measure`. r1's runs predate M7's measure and held no lock.
- Commit-fields gate: gate.txt.
- r3 (reviewer note): the pin's docstring now describes a future caller instead of "probes, benchmarks". Docstring only; the r2 runs stand (no code or assertion changed).
