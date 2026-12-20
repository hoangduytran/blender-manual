# Independent review: C5j-b (PRIVATE_BASELINE justifications and the no-growth guard)

Verdict: **ACCEPT WITH FIXES**.
- All six owner conditions (13:25) hold, and all of my own mutants are killed.
- There are two should-fix findings: S1, the `_MIHR_PRIVATE` reason and check c's failure message, which contradict the owner's principle; and S2, the consumer lists.
- There is one note on a rule conflict, for the Conductor or the owner (N1).

## Scope
- Patch `S/cp8/deferred/c5j-b/patch.patch`, sha256 94654db033109c9b7cfb38e5a1f81d6de383406714df2b2625cf4b83e06c0402 (verified).
- Base: origin 246b59f824513b7e7cc60d7081150c7b80717cb5. It has the same code as fe6558890: `git diff --name-only` shows no file outside `docs/` and `tests/project_files/`. `git apply --check` is clean.
- Files: `tests/architecture/test_architecture.py` (+~80) and `docs/.../cp8-closure/C5J-PRIVATE-API-EXCEPTIONS.md` (+18, new §7). No production file changes.

## Method
I worked in a detached worktree of my own. The lock was `suite`, never `measure`.
- `pytest tests/architecture/test_architecture.py`: **59 passed**. pyflakes is clean and `git diff --check` is clean.
- I imported the module and listed every `PRIVATE_BASELINE` entry. 21 = 21 = `CEILINGS['PRIVATE_BASELINE']`, and the baseline keys equal `PRIVATE_BASELINE_DECIDED`.
- To check consumers, I ran `git grep -w` on each of the 14 names over `tools/`, `build_files/`, `manual/conf.py` and `tests/`. I mapped every production use to its enclosing function with `ast`.
- I wrote my own mutants with an exact single-match replace, restored the files after each one, and checked them with `cmp`. The selection was `-k 'private or collection_grows or entries or accepted'`.

## The owner's conditions
| # | Condition | Result |
|---|---|---|
| 1 | Each of the 11 Group B/C names records its justification, owning module and consumers | **Yes.** There are 9 B entries and 2 C entries. Each `Entry.owner` is `translations.smart_mo_compile`, and each reason holds the justification from §2 and `consumers: …`. I checked the consumer lists against the code (see S2): the production importer is `translations.incremental_compiler` in every case, plus `search.index_builder` for `_read_cache`. The latter is used at `:388` (import) and `:464` (`prepare`, nested in `build_compiled_index`), and it has its own entry. Every listed use exists: `incremental_compiler.py` lines `:83 :95 :216 :225 :305 :342 :346-351 :375 :397`. |
| 2 | Each is marked "accepted, not permanent" | **Yes.** All 11 B/C entries, the separate search `_read_cache` entry and the 5 `_SEARCH` entries start with `_ACCEPTED`. Group A (3 entries) is correctly not marked, because its entries say "retired by the C5j Group A step". `_MIHR_PRIVATE` is not part of C5j. |
| 3 | `PRIVATE_BASELINE` cannot grow | **Yes, enforced** (mutants below). The new test is a set difference against an explicit frozenset, so both growth and a swap at the same count fail. |
| 4 | No wrapper, alias or rename | **Yes.** No production file changed. `_compiler_internal` is a constructor local to the test file that builds `Entry` records. It is not a production wrapper. |
| 5 | The `_SEARCH` reason is reworded | **Yes.** It now reads: "a helper shared by sibling search modules, owned once (no copy); it goes when its responsibility moves, not by a rename". |
| 6 | Test hygiene | **Sound.** Both tests are pure and need no file system. Entries are skipped by identity (`is _FORWARDER`, `is _MIHR_PRIVATE`), so a new `Entry` object cannot slip through as a forwarder by matching its text. The comments name the condition and the procedure ("delete a key here when its entry goes; adding one needs the owner's decision"). |

## Mutants (my runs)
| Mutant | Result |
|---|---|
| MG: one key added that the code does not use, with `CEILINGS` raised to 22 | killed: `test_c_private_names` (stale entry) and `…admits_no_key_beyond_the_owner_decision` |
| **MG2: real growth.** A private use is planted in `incremental_compiler.py` (`compiler._write_cache`), with its entry and a ceiling of 22. Check c passes. | **killed by the decided-set test alone** |
| MS: swap at the same count, an unused key | killed by check c and by the decided-set test |
| **MS2: real swap at the same count.** In the code and in the baseline, `_hash_sub_catalog` is replaced by `_hash_catalog`. Check c and `CEILINGS` pass. | **killed by the decided-set test alone** |
| MU / MU2 / MU3: a B entry, `_SEARCH` or the search `_read_cache` entry without the "accepted" mark | killed (`…accepted_with_their_consumers`) |
| MC: a compiler entry without `consumers:` | killed |
| MO: a compiler entry with the wrong owner | killed |
| MX: a new key given the `_MIHR_PRIVATE` entry, with `DECIDED` widened in the same edit | killed by check c (stale) and `test_no_collection_grows` |
| MW: a key added to `PRIVATE_BASELINE` and to `DECIDED` together, with the ceiling raised | killed by check c (stale). If the key were a real use, it would **pass**. That is by design: widening needs a visible, reviewed edit of the decided set. See N2. |

The author's `controls.txt` (N1–N3) is consistent with these results.

## Findings
| ID | Class | Where | Finding / failure scenario |
|---|---|---|---|
| C5jb-S1 | **should-fix** (non-blocking) | `test_architecture.py`: the `_MIHR_PRIVATE` entry ("give it a public name"), and `private_violations` (its message "…: give it a public, documented name") | Both contradict the new header comment directly above them, which says renaming public only to satisfy this check is not a consolidation (LN-4), and they contradict the owner's "consolidate responsibilities, not names". **Judgement on `_MIHR_PRIVATE`:** `tools/translations/mihr_authoritative.py:318-323` imports `_build_context` from `build_files/extensions/repeatable_builder.py:183` (inside a function) so that it can call `extract_repeatable_records(tree, _build_context(app, doc))`. This is a real shared responsibility, building the extraction context for repeatable records, and its one owner is `repeatable_builder`. Whether it should be public is therefore a *responsibility* question, for example whether `extract_repeatable_records` should build its own context. A bare rename is not the answer. As written, "give it a public name" invites exactly the rename-to-satisfy that LN-4 forbids. **Failure scenario:** a later agent follows the entry text, renames `_build_context` → `build_context`, deletes the entry, and records it as a retired exception, with no change in responsibility. **Fix:** reword the reason. Either state the decision ("accepted, …: the MIHR authoritative path reuses the repeatable builder's extraction context; consumers: translations.mihr_authoritative") or name the responsibility move that would retire it. Change check c's failure message to something like "…: move the responsibility, or record an owner-approved exception". This entry is outside the C5j decision, so the change needs the owner's or the Conductor's sign-off (N1). |
| C5jb-S2 | should-fix (non-blocking, accuracy) | `test_architecture.py` `_compiler_internal` consumer strings | (a) `_index_messages_by_id` says "(warm generation)", but its only use is `IncrementalCompiler.prime` (`:225`), which primes the warm state. "(warm start)" would be accurate, as it is for `_read_cache`. (b) The lists name only production consumers. Tests and string patch targets also consume these names: `tests/manual_phase_profile/sitecustomize.py`, which patches `_index_messages_by_id` and `_build_msgid_to_docs` by string; `test_incremental_compiler_native`, `test_touch_recovery_native`, `test_gettext_identity_native`, `test_compiler_receipt_native` and `test_old_compiler_pickles`, which use `_read_cache`, `_write_shard_if_changed`, `_serialize_catalog_to_bytes` and others. C5J §4 already lists them as hazards. **Scenario:** a future retirement reads "consumers: incremental_compiler" and misses the profiler's string patch targets, the LN-3 risk. **Fix:** write "production consumers: …; test and patch users: C5J §4", or reference §4 in the header comment. |
| C5jb-N1 | note, instruction conflict to report | `.cursor/rules/architecture.mdc` principle 6, and `architecture-technique-guidelines.md:201-208` | Principle 6 says "A helper used by another module gets a documented public name in its owning module". The owner's 13:25 decision ("consolidate responsibilities, not names"; Option 1, private exceptions accepted) overrides that rule for the C5j names. The always-loaded rule file has not been updated, and it still prescribes the rename. Under CLAUDE.md item 6 this conflict has to be reported. Suggested resolution, for the owner: amend principle 6 to say "…gets a documented public interface **when the responsibility is genuinely shared**; otherwise record an owner-approved exception (C5j Option 1). Never rename only to satisfy the checker." |
| C5jb-N2 | note | `PRIVATE_BASELINE_DECIDED` | The guard lives in the same file as the baseline, so one edit can widen both (MW). That is accepted, because it is the owner-decision record and any such edit is visible in review. The comment says so. The pre-commit gate should treat any added line in `PRIVATE_BASELINE_DECIDED` as needing the owner's approval to be quoted in the commit message. |
| C5jb-N3 | note | §7 of the C5J doc | The doc says "11 B/C entries, plus the search `_read_cache` entry". The code agrees. §7 also states that the post-M3 reassessment found all 14 compiler uses live. I confirmed that independently: every name in §2 has a live use in `incremental_compiler.py`, and check c reports nothing stale. |

## Code-retirement assessment
- Introduced: test records only.
- No production change, so nothing is superseded.
- Group A is still pending, recorded with its condition (after M4-b).
