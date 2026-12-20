# C6-c: harness index (documentation). Architecture review (before writing)

Bases: first drafted on c1c7ef8c3; round 2 (c6c2) on a074575c4; landed as aa30ccb49 on f48393fb6. This wording follow-up (c6c3, review C6c2-N5 and C6c-N3) is on 18e50140a. Deferred lane C6 (06:02: "separate tests, benchmarks, fault scripts … evidence; test metrics
separate from uncollected scripts"). report-tests-diagnostics §8: do not move the harnesses; add an index.
Problem: the measurement and fault-injection harnesses under tests/conductor/ and the root manual_*/benchmark_*
  scripts are not collected by pytest, but sit beside the tests with no statement of what they are, what cites them,
  or that they must not be moved. Done when one index lists each one with its purpose, size and citations, and
  states the rules.
Existing implementation(s) found: tests/README-warm-benchmark.md (how to run the Full Manual benchmark; not an
  inventory); report-tests-diagnostics.md (analysis at b78a2c8f8, scratch, outdated). No index exists in the tree.
Authoritative owner: the new tests/conductor/README.md, beside the harnesses. It is generated once from module
  docstrings, the LEDGER and reviewer-pack scripts, then edited by hand.
Callers / imports / persisted formats / concurrency / switches: none (documentation). pytest does not collect *.md.
  test_architecture.py names tests/conductor files only in a fixture (:1847); there is no directory inventory to update.
New concepts: one documentation file.
Tests: none needed. Crossing: none (a new file; M5 may later change conductor harnesses, and then this index is
  refreshed).
Lock check: no CPU-heavy step (one generation script using git grep).
