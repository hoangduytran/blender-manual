# Independent review: C5i-c ("keep, no code"; `CaptureCount`)

Verdict: **ACCEPT the decision**, keep the enum and make no code change. The LN-1 record has two factual gaps, N1 and N2. Neither changes the conclusion.

## Scope
- Record `R/tests/project_files/deferred/c5i-c/ln1-analysis.md`.
- Base: origin 246b59f82, the same code as fe6558890. No patch.

## Checks (my own base worktree)
- `tools/translations/catalogue_capture.py:71`: `class CaptureCount(StrEnum)` with `READS='reads'` and `REUSED='reused'`. `_COUNTS` is keyed by the members (`:122`, `:155`, `:167`), and `counts()` returns `{key.value: n}` (`:172-174`). The record's line numbers are confirmed.
- Not persisted: no writer, receipt, JSON or log line in `tools/`, `build_files/` or `tests/` carries `counts()`. **No production code calls `counts()` at all**; only tests do.
- M3/M4-b crossing: `git log a074575c4..HEAD -- tools/translations/catalogue_capture.py` is empty. The file is not in the M4-b set.
- Member consumers: `tests/livehtml/test_language_renders.py:247,259,349,351` and `tests/translations/test_mihr_english.py:554,556` are confirmed.

## Assessment of the reasoning
- The enum is the single spelling owner of a closed, two-key vocabulary: the internal counter table and the keys of `counts()`. Replacing it with two module constants would keep the same names, lose the closed set, and leave `counts()` with no typed key set. That is [G-FAMILY] / [G-MEMBER], consistent with the C5i-a, -b, -e and -f decisions in `deferred/c5i-abef/ln1-analysis.md`.
- **The conclusion holds.**

## Findings
| ID | Class | Finding |
|---|---|---|
| C5ic-N1 | non-blocking (record accuracy) | The consumer list is incomplete. `tests/livehtml/test_watcher.py:443,446,462,465` and `tests/translations/test_catalogue_capture.py:40,68,78` index `counts()` with **raw strings** (`'reads'`, `'reused'`). The record's argument that "the consumers would index with raw strings" without the enum is therefore partly true already. This supports *keeping* the enum, and suggests (optionally) moving those tests to the members. It does not change the decision. |
| C5ic-N2 | non-blocking (clause precision) | LN-1 as quoted lists "validation, dispatch or a persisted spelling". `CaptureCount` is none of these: it is not persisted, and only tests read `counts()`. The record cites "LN-1 (a closed set used as an interface's keys)", which extends LN-1. The decision rests on [G-FAMILY] and [G-MEMBER]. Say so, or have the owner confirm that "interface keys" is an LN-1 category. Also note in the record that `counts()` is test-observation instrumentation, with no production reader. |
