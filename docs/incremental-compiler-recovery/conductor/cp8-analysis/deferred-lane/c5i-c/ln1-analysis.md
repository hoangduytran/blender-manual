# C5i-c: LN-1 analysis (read-only), base fe6558890 (origin after M3); round 2 (review N1, N2)

Item (collision table): `translations/catalogue_capture.py` `CaptureCount`, "single-file enum -> constants; check
persistence". Clauses as in c5i-abef/ln1-analysis.md:
- [G-FAMILY] `coding_efficiency.md`, "Group Cohesive String Constant Families Into a Domain Enum".
- [G-MEMBER] `coding_efficiency.md`, "Enum Members Are the Constants": the member is the canonical constant.
- [G-EXC] `development-discipline.mdc`, "Excessive enums | No enum for unrelated constants".
- [LN-1] An enum that defines a closed set used for validation, dispatch or a persisted spelling stays an enum.

- M4-b crossing: none for the module (catalogue_capture.py is not among watcher, launcher, build_config, serving,
  the search coordinator or incremental_compiler.py). C5d did not touch it (`git log a074575c4..fe6558890 --
  tools/translations/catalogue_capture.py` is empty).

| Symbol | Use | Persistence |
|---|---|---|
| `CaptureCount` {READS='reads', REUSED='reused'} (`catalogue_capture.py:71`) | The keys of the public `counts()` result: `_COUNTS` is keyed by the members (:122, :155, :167) and `counts()` returns `{member.value: n}` (:172-174). Consumers by member: `tests/livehtml/test_language_renders.py:247,259,349,351`, `tests/translations/test_mihr_english.py:554,556`. Consumers by raw string until the C5i-c follow-up, which moves them to the members: `tests/livehtml/test_watcher.py:406,409,425,428` (after M4-b; `counts()['reads']`) and `tests/translations/test_catalogue_capture.py:29,40,68,78` (`'reads'`, `'reused'`). The plain spellings are then pinned once, by `test_the_counts_keep_their_public_spellings` | Not persisted: no writer, log line, receipt or JSON carries `counts()` (grep of tools/, build_files/, tests/) |

**Decision: keep the enum, no change.**
- [G-FAMILY]: `'reads'` and `'reused'` are one cohesive family, the key set of one result, and that guideline asks
  for exactly this domain enum. Two module constants would split the family.
- [G-MEMBER]: the members are the canonical constants of those keys. The raw-string consumers above are the
  deviation, not the enum. Replacing the enum with constants would not remove them either.
- [G-EXC] does not apply: the constants are related. LN-1 is consistent (a closed key set of an interface), but the
  decision rests on [G-FAMILY] and [G-MEMBER].

Follow-up note (not in this item): the raw-string reads in `test_catalogue_capture.py` and `test_watcher.py` could
read `CaptureCount.READS` / `.REUSED` ([G-MEMBER]). `test_watcher.py` is an M4-b file, so this waits for M4-b and
would join C6-b or C5i-i.

Result: no code increment for C5i-c. This record is the LN-1 evidence. No patch.
