# Independent delta review: C5j-b round 2

Verdict: **ACCEPT**.
- S1, S2 and N1 from round 1 are resolved.
- The change is wording only: still 21 keys, and the decided set and `CEILINGS` are unchanged.
- The patch applies to, and passes on, both 246b59f82 and 83f75d06f.
- Three non-blocking notes (r2-N1 to r2-N3).

## Scope
- Patch `S/cp8/deferred/c5j-b2/patch.patch`, sha256 35e95560fa6e3b645a9a113d5f51df82273e0b96a05c262b1687fb2870804a78 (verified).
- It replaces round 1 entirely: `tests/architecture/test_architecture.py` (+~90) and C5J §7 and §8 (+35).
- Records: `deferred/c5j-b2/`.

## Bases
| Base | `git apply --check` | `test_architecture.py` | pyflakes / `diff --check` | `PRIVATE_BASELINE` / DECIDED / ceiling |
|---|---|---|---|---|
| 246b59f824513b7e7cc60d7081150c7b80717cb5 | clean | **59 passed** | clean / clean | 21 / 21 / 21, keys equal the decided set |
| 83f75d06fa6e0b33da355e05d2401790cd7536a9 (C5i-h) | clean | **59 passed** | clean / clean | 21 / 21 / 21, keys equal the decided set |

The lock was `build`, never `measure`.

## Round-1 findings
- **S1, resolved.**
  - `_MIHR_PRIVATE` is now `Entry('ext.repeatable_builder', 'C5', _ACCEPTED + 'the extraction context of REPEAT records, owned by the repeatable builder and reused so the check compares like with like; production consumers: translations.mihr_authoritative (mihr_authoritative.py:318-323, the REPEAT check)')`. That is an accepted exception with its owner and consumer, and it no longer asks for a public name.
  - Check c's message (`private_violations`) now reads: "…move the responsibility to its owner module; neither a rename nor a PRIVATE_BASELINE entry is a fix". No "give it a public" text remains in the file (grep count 0).
  - The second test (renamed `test_private_exceptions_are_accepted_with_their_consumers`) now covers every entry except `_FORWARDER`, **including `_MIHR_PRIVATE`**.
- **S2, resolved.**
  - Every compiler, MIHR and search-reader entry now says "production consumers:", and the test requires that exact label.
  - `_index_messages_by_id` now reads "(warm start, IncrementalCompiler.prime)". That matches `incremental_compiler.py:225`, inside `prime`, re-checked.
  - The header comment and C5J §7 say that test and string-patch users are listed in C5J §4 and are checked before any retirement.
- **N1, resolved.** C5J §8, "Rules conflict to confirm", records that `architecture.mdc` principle 6 (and `architecture-technique-guidelines.md:201-208`) conflicts with the 13:25 decision. It states that the 13:25 decision governs until the owner amends the rule, proposes the amendment, and leaves `.cursor/` unedited.
- **Wording only.**
  - The `PRIVATE_BASELINE_DECIDED` block is byte-identical to round 1. `awk`-extracting it from both patches and diffing gives an empty diff.
  - The `'PRIVATE_BASELINE': 21` ceiling line is not touched; the only `CEILINGS` hits in the diff are comments.
  - No production file changed.

## Controls (my runs, restored afterwards, checked with `cmp`)
Selection: `-k 'private or collection_grows or entries or accepted'`. Unmutated: 6 passed.

| Mutant | Result |
|---|---|
| **MIHR reason reverted** to the round-0 entry (`Entry(_MIHR, …, 'give it a public name')`) | killed: `test_private_exceptions_are_accepted_with_their_consumers` |
| MIHR "accepted" mark removed | killed (same test) |
| MIHR "production consumers:" removed | killed (same test) |
| MIHR owner set back to `_MIHR` | killed (same test) |
| Compiler label "production consumers" → "consumers" | killed (same test) |
| Real swap at the same count (`_hash_sub_catalog` → `_hash_catalog`, in the code and in the baseline) | killed: `test_private_baseline_admits_no_key_beyond_the_owner_decision` alone |
| Real growth (a planted `compiler._write_cache` use, its entry, ceiling 22) | killed: the decided-set test alone |
| Check c message reverted to "give it a public, documented name" | **survives**: see r2-N1 |

The author's `controls.txt` (N1–N4) agrees with these results.

## Owner-proxy ruling
`docs/incremental-compiler-recovery/conductor/audits/owner-proxy-answers.md` was absent at my first look. It appeared at 15:37 and is untracked in R. I then read it.
- **Q-A (S1), approved.** It asks for three things: reword `_MIHR_PRIVATE` as an accepted, existing exception naming its consumer; reword check c's message; state that the fix is to move the responsibility, and that neither a rename nor a baseline entry is a fix. It requires wording only, with no growth. **The patch matches it exactly.**
- **Q-B (N1), approved as proposed.** It asks to record the conflict with principle 6 and the suggested amendment, to leave `.cursor` unedited, and states that 13:25 governs until the owner confirms. **C5J §8 matches it.**

## Findings
| ID | Class | Where | Finding |
|---|---|---|---|
| r2-N1 | non-blocking | `test_architecture.py` `private_violations` message | No test pins the new guidance text. Reverting it to "give it a public, documented name" passes every test. The text is advisory and only shown on failure, so this is acceptable. A one-line assertion on a planted violation (`'neither a rename nor a PRIVATE_BASELINE entry' in message`) would stop the old advice coming back. |
| r2-N2 | non-blocking (traceability) | `docs/.../audits/owner-proxy-answers.md` | The file exists but is **untracked**. Commit it with this increment or before it, so that the citations in the entry comment and in C5J §7 and §8 resolve in the repository. |
| r2-N3 | cosmetic | C5J §7, the "No growth" bullet | It still says "A second test requires every Group B/C and search entry…". The test now covers every non-forwarder entry, MIHR included, and requires "production consumers". Update the sentence. |

## C5i-c record, round 2 (`deferred/c5i-c/ln1-analysis.md`)
- **N1, resolved.** The raw-string consumers are listed: `test_watcher.py:443,446,462,465` and `test_catalogue_capture.py:29,40,68,78`. I checked `:29` (`after['reads'] … after['reused']`). The follow-up to move them to members is recorded, gated on M4-b for `test_watcher.py`.
- **N2, resolved.** The decision is now stated to rest on [G-FAMILY] and [G-MEMBER], with LN-1 only "consistent".
- Small residual: the record still calls `counts()` "the public `counts()` result" and does not say that **no production code reads it**. I re-checked: `git grep 'counts()'` in `tools/` and `build_files/` finds only its definition. It is optional to add; the decision is unaffected.
