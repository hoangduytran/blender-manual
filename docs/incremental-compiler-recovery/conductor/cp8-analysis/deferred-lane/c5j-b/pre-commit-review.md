# Pre-commit review: CP8 C5j PRIVATE_BASELINE justifications, round 2 (base 246b59f82)

- Base 246b59f824513b7e7cc60d7081150c7b80717cb5. Worktree S/cp8/deferred/c5j-b2/wt (detached). Round 1 patch
  (94654db0…, review deferred/c5j-b/review.md: ACCEPT WITH FIXES) applied cleanly; fixes on top.
- S1 (owner-proxy answer): `_MIHR_PRIVATE` reason -> accepted, existing exception; owner `ext.repeatable_builder`;
  production consumer `translations.mihr_authoritative` (mihr_authoritative.py:318-323). Check c's message ->
  "move the responsibility to its owner module; neither a rename nor a PRIVATE_BASELINE entry is a fix". The
  acceptance test now covers every entry except the retiring forwarders (the MIHR skip is gone).
- S2: `_index_messages_by_id` -> "warm start, IncrementalCompiler.prime"; every list says "production consumers";
  the header comment points to C5J §4 for test and string-patch users.
- N1: C5J §8 records the conflict with `.cursor/rules/architecture.mdc` principle 6 and the suggested amendment;
  the 13:25 decision governs until the owner confirms. `.cursor/` not edited.
- Baseline unchanged: 21 keys; CEILINGS 21; PRIVATE_BASELINE_DECIDED unchanged.
- Controls (controls.txt): N1 swap at the same count -> 2 failed; N2 `_SEARCH` not accepted -> 1 failed; N3
  compiler entries without production consumers -> 1 failed; N4 MIHR entry back to "give it a public name" -> 1
  failed. Restored, cmp checked.
- G-L: owner `42828 build` at 15:29:23 (not measure).
- tests/architecture 59 passed; pyflakes clean. Collection 1818 -> 1820.
- Commit-fields gate (R92-1): gate.txt.
