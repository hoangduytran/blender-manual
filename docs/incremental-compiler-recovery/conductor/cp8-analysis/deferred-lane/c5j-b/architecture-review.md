# Architecture review: CP8 C5j PRIVATE_BASELINE justifications (round 2, base 246b59f82)

- Scope: test-only and documentation. tests/architecture/test_architecture.py (PRIVATE_BASELINE region and two
  tests in ArchitectureTests), docs/.../cp8-closure/C5J-PRIVATE-API-EXCEPTIONS.md §7. No production file.
- M4-b crossing: none of its files (watcher, launcher, build_config, serving, search coordinator, DeferredCache in
  incremental_compiler.py). test_architecture.py is shared by every increment; this one edits only the
  PRIVATE_BASELINE region and adds two methods, so a M4-b edit of RETIRED_SYMBOLS or CEILINGS does not overlap.
- Owner conditions (13:25): 1 recorded with justification, owner and consumers; 2 "accepted, not permanent";
  3 enforced by PRIVATE_BASELINE_DECIDED; 6 reassessed after M3 (all uses remain); 8 no wrapper, alias or
  abstraction (only Entry values change). Group A (4, 5) waits for M4-b.
- No persisted format, lock, recovery or durability path changes.
- Round 2 (review C5jb-S1/S2/N1): wording only. `_MIHR_PRIVATE` becomes an accepted exception owned by
  `ext.repeatable_builder` with its production consumer; check c's failure message names the responsibility move;
  consumer lists say "production consumers" and the header points to C5J §4 for test and patch users;
  `_index_messages_by_id`'s consumer is the warm start (`IncrementalCompiler.prime`). C5J §8 records the rules
  conflict with `.cursor/rules/architecture.mdc` principle 6 (not edited). The key set (21) is unchanged.
