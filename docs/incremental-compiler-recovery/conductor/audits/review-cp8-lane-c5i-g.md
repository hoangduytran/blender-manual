# Independent review: CP8 C5i-g (retire `S = EnglishStage` in `mihr_english`)

- Patch: `S/cp8/deferred/c5i-g/patch.patch`. sha256 4483665a…cf12 verified. It is stacked on c5j-a2 r2.
- Base tree: I applied 0e105b8bc + c5j-a2 r2 and ran `git write-tree`, which gives **a567dd4f**b56b952bf83669f535d6319b326954fd. That matches `base-tree.txt`. c5i-g then applies cleanly in `S/cp8/review-lane/c5ja2`.
- Lock: reading and static analysis only. I ran no tests. Runtime evidence is the record's `controls.txt` (`run-locked.sh build`, 16:53).

## Verdict: ACCEPT

### The alias is retired, and every use is spelled out
- `mihr_english.py` no longer contains `S = EnglishStage`. No `\bS\b` token remains (grep).
- The "22 uses" are 22 *lines* holding 39 occurrences of `S.X`. The patched file has 39 `EnglishStage.X` and the base had 0. So the record's "22" counts lines, not occurrences.
- Token comparison of the base and the patched file:
  - every `S` became `EnglishStage`, with the same member after it each time (TREE, PAGE, INDEX, FIND, ENVIRONMENT, PIN);
  - the `S = EnglishStage` binding is gone;
  - the only other change is a pair of wrapping parentheses around the `find = (before[EnglishStage.FIND] …)` expression, which does not change behaviour.
  - So statement order, durability order and the values used are unchanged.
- No other module used the alias. At the base there is no `from translations.mihr_english import S`, no `mihr_english.S` and no `getattr(mihr_english, 'S')` in `tools/`, `tests/` or `build_files/`.
- pyflakes and E501 are clean on `mihr_english.py`.

### The durability source pin was updated, and it still kills "page sync removed"
- `test_the_staged_page_is_synced_before_its_rename` (`test_mihr_english.py:651`) now matches the exact line `fsync_path(stage / EnglishStage.PAGE)`. It occurs exactly once, at `mihr_english.py:451`.
- Record NC2 deletes that line. `grep -c` then prints 0, and both parameters fail:
  - `[fix]` fails, at the event-order assertion or the line count;
  - `[negative-control]` fails at `len(calls) == 1`.
- The pin is a source-text match. Without this update, the pin would have found 0 lines and failed, so the update was required and is correct. Its fragility under reformatting predates this patch.

### RETIRED goes to 105
- `RETIRED_SYMBOLS` has 105 entries (computed on the patched tree), equal to `RETIRED_SYMBOLS_FLOOR` 105. That is 101 at the base, plus 3 from c5j-a2, plus 1 here.
- The new entry is the qualified `translations.mihr_english::S`. It is compiled to `re.compile('S')` in `_RETIRED_IN_MODULE['translations.mihr_english']` and applied with `fullmatch` to names (`test_architecture.py:1338`, `:1350`). It therefore catches an identifier `S` in `mihr_english`, or `S` read from `mihr_english` by another module. It does not match an "S" inside other text.
- Record NC1 (alias restored): `test_h_retired_symbols` fails.
- `PRIVATE_BASELINE` is still 18, equal to the decided set and the ceiling.

### Record runs
- Focused (the stack): 138 passed, 1 skipped (the existing re-wrap skip).
- Collection: 1801.
- Restored and checked with cmp.

## Notes (non-blocking)

- **N1:** The record says it reached a lock check at 16:01:33 and still ran `test_mihr_english` (37 tests, 9.3 s) under `measure`, during M7's row p00-A-C1-base. It discloses this and marks the row contaminated. That overlaps the window of my own breach (16:00:35–16:01:08), so M7 should consider both together for that pilot row.
- **N2:** The qualified retirement of `S` also forbids any *local* variable named `S` in `mihr_english`, for example in a comprehension. That is acceptable, but worth knowing.

## Controls (run 20:27 through `run-locked.sh build`; output in `S/cp8/review-lane/stack-controls.out`)

| # | Control | Result |
|---|---|---|
| P1a (record NC1) | `S = EnglishStage` restored after the import | `test_h_retired_symbols` fails |
| P1b (record NC2) | the page-sync line deleted (`grep -c` gives 0) | `[fix]` and `[negative-control]` both fail |
| P2 | `prewarmed_sphinx.py` gets a function-level `from translations.mihr_english import S`, with the alias absent | `test_h_retired_symbols` fails, so the reader is caught. `test_a_no_unjustified_cycles` also fails, because the probe adds a `mihr_english` edge. That second failure is incidental. |

Every file was restored, checked with cmp, and `git diff` is clean outside the patch. My first run had a restore bug, described in `review-lane-c5j-a-r2.md`; it did not affect these controls' verdicts, and they were re-run anyway.

## Final verdict: ACCEPT
