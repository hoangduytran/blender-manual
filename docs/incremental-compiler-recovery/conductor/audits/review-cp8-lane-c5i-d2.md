# Independent re-review: C5i-d, round 2 (fix for B1)

Verdict: **ACCEPT**. B1 is resolved. One should-fix remains: S1 is a coverage gap that already existed before this patch, so it can land as a follow-up. There is also one non-blocking note.

## Scope
- Patch `S/cp8/deferred/c5i-d2/patch.patch`, sha256 2abe6190789a9161da02f8aeb1254bab601f77c19451a15a508a41ade3ada830 (verified). Mirror: `R/tests/project_files/deferred/c5i-d2/`.
- Base a074575c4bb9f9ac001183114cb6b59b1224cbf9 (D-1, local). `git apply --check` is clean.
- Changes: `tools/translations/po_delta.py` (2 reads moved to `Catalog.get`, plus 2 comments) and `tests/translations/test_po_io.py` (+2 tests).

## Method
- Detached worktree of my own at a074575c4 with the patch applied.
- Lock `MODE=build`, never `measure`.
- Tests: `pytest tests/translations/test_po_io.py` → **14 passed**. `pytest tests/translations -k 'po_delta or po_io or incremental_compiler or catalogue_capture'` → **62 passed**, 19 subtests.
- Static checks: pyflakes, then `pycodestyle --max-line-length=120`.
- Mutations: my own mutations of `po_delta.py`, restored after each run and checked with `cmp`. I also ran two scratch probes, not committed: `aba_probe.py` and `disjoint_probe.py`.

## Mutation results
| Mutant | Result |
|---|---|
| **M1**: message clause → `False`, baseline clause kept | **Killed**: 1 failed, `test_a_stale_change_is_refused_when_its_generation_bytes_come_back` |
| M1b: baseline clause removed, message clause kept | **Survives**: 14 passed (see S1) |
| M1c: whole stale check off | Killed (2 failed: both stale tests) |
| M2: `accept` `get` without context | Killed (3 failed) |
| M2b: `accept` `get` with the wrong context (`"Operator"`) | Killed (5 failed) |
| M3: `_inspect_record` `get` without context | Killed (4 failed) |
| M4: write through `__setitem__` | Killed (5 failed) |

The new A→B→A test does what B1 asked:
- It accepts B, then accepts `state.inspect(original)`, so `Delta.source` is the `original` object.
- It asserts `state.source is stale.baseline`, which proves the baseline clause is blind in this case.
- It then requires a "stale" refusal and an unchanged `'Cộng'`.

The author's `controls.txt` agrees with my runs (M1: 1 failed; no context: 3 failed).

## Other checks
- **E302:** fixed. pycodestyle reports no E30x on either file. The only remaining report is `test_po_io.py:57` E501 (122 > 120). That line is not touched by the patch: it is already 122 characters at a074575c4.
- pyflakes: clean on both files.
- **Comments:**
  - `po_delta.py` before l.235: `_key_for` is "Babel's own key (no public equivalent), for `duplicates` and `Change.key`; same §15 exception". Correct.
  - The comment at the `_messages` write now gives both reasons I verified:
    - `__setitem__` merges into the old message and keeps the old msgstr (M4: 5 failed);
    - `delete` then `__setitem__` moves the entry to the end.
  - Both comments are accurate against the installed Babel source (`catalog.py` l.904–948, l.1023–1031).
- Equivalence of the two `get` reads: unchanged from round 1 (`get` = `_messages.get(_key_for(id, ctx))`; `Change` is built only at `po_delta.py`, after a signature match on id and context).

## Findings
| ID | Class | Where | Finding / failure scenario |
|---|---|---|---|
| C5id2-S1 | **should-fix** (non-blocking; this gap already existed before C5i-d, and the clause is unchanged by it) | `tools/translations/po_delta.py` `accept`, clause `self.source is not delta.baseline`; `tests/translations/test_po_io.py` | No test kills M1b. In `test_a_change_inspected_before_a_newer_accepted_generation_is_refused` the message clause also refuses the second change, because it edits the same record. Two edits to *different* records, inspected against one generation, are refused only by the baseline clause. `disjoint_probe.py` inspects d1 (Brush) and d2 (Plain) against A, then accepts d1, then accepts d2. With the patch, d2 is refused. Under M1b, d2 is **accepted**: `state.source` becomes d2's bytes, which lack the first save, while the catalogue still holds it (`'Một'`). **Failure scenario:** trusted bytes and the trusted catalogue silently diverge, and the next `inspect` diffs against the wrong baseline. **Fix:** add a disjoint-record stale test (the probe body is enough), then re-run M1b and confirm it is killed. |
| C5id2-N1 | non-blocking | `test_po_io.py` first stale test, docstring; `commit-message.txt` ("refused by the baseline check") | It is true at runtime that the baseline check refuses first (`or` short-circuits). But the test does not *pin* that check (M1b survives), and the wording suggests it does. Either reword it as "refused (the baseline check fires first; the message check would also refuse)", or let the S1 test be the one that pins the baseline clause. |

## B1 status
Resolved by this patch (`test_a_stale_change_is_refused_when_its_generation_bytes_come_back`; M1 is killed).
