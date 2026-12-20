# Independent review: C5i-d (`po_delta` reads through Babel's public `Catalog.get`)

Verdict: **ACCEPT WITH FIXES**.
- The production change is correct: it is exactly equivalent for every key shape.
- One **blocking** test-evidence finding (B1). The new test, and the recorded negative controls, do not exercise the clause this patch changes. Removing that clause leaves all tests green. Fix the test before commit (pre-commit-review §4.3).

## Scope
- Patch `tests/project_files/deferred/c5i-d/patch.patch`, sha256 71b8b9467076964d3eb6d718c1485ffdf1d52a72671b82eb8d9d484a2f1981bb (verified). It changes `tools/translations/po_delta.py` (+6/−2) and `tests/translations/test_po_io.py` (+17).
- Base: b93a55a18893e8374f1773d9879402911561238f. `git apply --check` is clean.

## Method
- Read the installed Babel source: `/Volumes/1TB_BK/hoangduytran/Dev/pyenv_3140/lib/python3.14/site-packages/babel/messages/catalog.py`, Babel `2.18.0+blender.3`. I read `get` (l.1015–1021), `_key_for` (l.1196–1212), `__setitem__` (l.904–948), `__iter__` (l.872–885) and the `obsolete` store (l.578).
- Read `po_delta.py` in full: `CatalogueWithDuplicates`, `CatalogueState.load`, `inspect`, `_inspect_record`, `_parse_record`, `accept`.
- Ran a direct probe on the test fixture. For 13 key shapes it checks that `get(id, ctx) is _messages.get(_key_for(id, ctx))`: context; no context; plural tuple id; plural singular id; list id; obsolete `Gone.`; header `''`; `('Add', None)`; `('Add', '')`.
- Ran tests: `pytest tests/translations/test_po_io.py` → 13 passed. `pytest tests/translations -k 'po_delta or po_io or incremental_compiler'` → 44 passed, 19 subtests.
- Ran my own mutations in my own worktree: M1–M5 below, plus an ABA probe. After each, I restored the file and confirmed it with `cmp`.
- pyflakes is clean on both files. pycodestyle E30: see N1.
- The lock owner file was absent.

## Equivalence (against the installed Babel source)
`Catalog.get(id, context)` is literally `return self._messages.get(self._key_for(id, context))`. `CatalogueWithDuplicates` overrides neither `get` nor `_key_for`, only `__setitem__`.
- **`_inspect_record` (l.234–235):** the old code was `_messages.get(key)` with `key = _key_for(previous.id, previous.context)`. The new code is `get(previous.id, previous.context)`. These are identical by definition.
- **`accept` (l.269–271):** the old code was `_messages.get(change.key)`. The new code is `get(change.before.id, change.before.context)`. They are equal because `Change` is built only in `_inspect_record` (l.242; there is no other constructor in `tools/` or `tests/`). There `before` is `accepted`, and `_signature(previous) == _signature(accepted)` has already required `accepted.id == previous.id` and `accepted.context == previous.context`. So `_key_for(before.id, before.context) == change.key`.
- Key shapes:
  - Context: the key is `(msgid, ctx)`.
  - No context: the key is `msgid`.
  - A context of `''` gives `(msgid, '')`. This is distinct from `None`, and the same on both paths.
  - Plural: the tuple or list id becomes `id[0]` inside `_key_for` on both paths.
  - Obsolete: the entry lives in `catalog.obsolete`, never in `_messages`, so both paths return `None`. `_parse_record` also rejects obsolete records.
  - Header: `msgid ""` is special-cased in `__setitem__` (mime headers) and never stored in `_messages`, so `get('')` is `None` on both paths. `_parse_record` also filters `message.id` falsy.
- The probe gives True for all 13 shapes. `get('Gone.')` is None and `get('')` is None.

## The remaining `_messages` write (l.279) and its comment
- **Correct to keep it.**
  - M4 (replace it with `self.catalog[id] = after`) fails 4 tests. Babel's `__setitem__` on an existing key merges locations, comments and flags, and **does not replace `string`** (l.928–937). In this subclass it would also add the key to `duplicates`.
  - M5 (public `delete` then `__setitem__`) passes all 13 tests, but moves the entry to the end of `_messages`. That changes catalogue iteration order, which `__iter__` (l.884) and every consumer that iterates the catalogue see.
  - So a direct table write is the only order-preserving replacement Babel offers.
- The comment is accurate but understated (N2).
- The `§15` reference is right. The recorded exception (`architecture-technique-guidelines.md:183`) covers `po_delta`'s strict parser and its catalogue.

## PO I/O
Unchanged by this patch. Complete catalogue I/O stays with `sphinx_intl.catalog.load_po/dump_po`, and `test_po_io.py` checks that it agrees with them. `po_delta` still uses `PoFileParser` and `read_po` for bounded and strict parsing, under the recorded 2026-12-18 exception. The patch adds no new reader or writer.

## Negative controls (run by the reviewer)
| Mutation | Result |
|---|---|
| M1: `accept` message clause → `False` (keep the baseline clause) | **13 passed: not detected** |
| M2: `accept` `get` without context | 2 failed (the contextual edit, and the new test) |
| M3: `_inspect_record` `get` without context | 3 failed |
| M4: write through `__setitem__` | 4 failed |
| M5: `delete` + `__setitem__` | 13 passed. It is order-only, see above. |
| ABA probe (scratch script, not committed): accept A→B, then accept B→A *with the same bytes object A*, then accept a stale delta inspected against A | Patched code: refused ("stale candidate…"). **Under M1: the stale delta is accepted and the catalogue silently becomes "Hai".** |

## Findings
| ID | Class | Where | Finding / failure scenario |
|---|---|---|---|
| C5id-B1 | **blocking** (test evidence, §4.3) | `tests/translations/test_po_io.py:110-126`, `test_a_change_inspected_before_a_newer_accepted_generation_is_refused`; `deferred/c5i-d/negative-controls.md` | The docstring says the second change is refused because "its `before` is no longer the trusted message". In that test, however, `accept(first)` sets `state.source = first.source`. The `is_stale` expression at `po_delta.py:269` (`self.source is not delta.baseline or …`) is therefore already True on its first operand, so it short-circuits, and **the `Catalog.get` clause this patch changes is never evaluated.** M1 removes exactly that clause and leaves all tests green. The recorded NC3 removes *both* clauses, and NC2 removes the *baseline* clause, so neither shows the changed line is guarded. The clause matters only when the baseline identity recurs: the ABA probe above shows that without it a stale delta overwrites a newer accepted translation. **Failure scenario:** a later refactor drops or mis-keys the message clause (for example with the wrong context in `get`, the original C5i-d risk), and no test fails. **Fix:** make the new test (or add one) reach the message clause. Accept A→B, then B→A through the same `bytes` object (`back = state.inspect(A)`, `state.accept(back)`), then assert that `accept(second)` raises "stale" and that `get('Add', context='Brush').string` is unchanged. Re-run M1 and confirm the test fails. Then either correct the current test's docstring or keep it as the baseline-clause test. |
| C5id-N1 | non-blocking | `tests/translations/test_po_io.py:127` | E302: only 1 blank line before `def test_detecting_a_change_never_writes_the_working_catalogue`. |
| C5id-N2 | non-blocking | `tools/translations/po_delta.py:276-278` (the new comment) | The comment says `__setitem__` "would merge … instead of replacing". Suggest: "…would merge locations, flags and comments and **keep the old msgstr**. `delete` and `__setitem__` would move the entry to the end and change catalogue order." Those are the two facts that make the table write necessary (M4, M5). |
| C5id-N3 | non-blocking (pre-existing) | `tools/translations/po_delta.py:234` | `self.catalog._key_for(...)` is still a private Babel call. It is needed for the `duplicates` set and `Change.key`, and Babel has no public equivalent. It is covered by the same §15 exception. It could share the comment, so that a reader knows it is intended. |

## Code-retirement assessment
- Superseded: 2 private reads, now public `get`.
- Remains, and why: the private write (no order-preserving public API) and `_key_for` (N3).
- Coverage: +1 test. B1 must be fixed so that the changed clause has a negative control.
- No experimental code.
