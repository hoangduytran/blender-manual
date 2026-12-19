# Independent review — CP8 C2d (REPEAT catalogue date bound to the revision; Sphinx translator isolation in tests)

```
Scope:   uncommitted diff against HEAD ad07ba8aa, C2d parts only:
         build_files/extensions/repeatable_builder.py (time/datetime imports, on_env_updated REVISION_TIME,
           on_build_finished → _write_artifacts(revision_time)); _write_text_atomic/remove_stale excluded
         build_files/extensions/repeatable_extract.py (build_catalog creation_date)
         tools/common/constants.py (RepeatableEnv.REVISION_TIME)
         tests/conftest.py (autouse _isolated_sphinx_translations)
         tests/repeatable/test_repeatable_sphinx_build.py (_app translator reset; same-bytes test)
         tests/repeatable/test_repeatable_generated_titles.py (new regression test)
Method:  read the diff and the surrounding code (on_env_updated, po_rewrite_reason, exported_revision,
         on_build_finished, _BuildState docstring), every reader/writer of RepeatableEnv.* in tools/,
         build_files/, tests/; prewarmed_sphinx._child translator handling; Sphinx 9.1 sphinx/locale and
         sphinx/testing/util.py; Babel 2.18 header handling; find-replace scripts/repeat_untranslated_tool.py;
         REPEAT-JSON.md §2 and Step 5; REPORT-translator-leak.md.
         Scratch copy (git ls-files -co --exclude-standard of tools/ build_files/ tests/ pytest.ini, without
         tests/po_copies) at scratchpad/cp8/c2d-review, committed locally as a baseline; the repo was not touched.
         Python /Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3, Sphinx 9.1.0, Babel 2.18.0.
```

## Runs (all in the scratch copy)

| Run | Result |
|---|---|
| Baseline: `test_repeatable_sphinx_build.py test_repeatable_generated_titles.py test_repeatable_revision.py tests/translations/test_mihr_paragraph_parents.py` | 38 passed |
| NC1: `build_catalog(..., creation_date=None)` passed to `Catalog` | `test_a_catalogue_written_again_later_has_the_same_bytes` **fails** (byte 393 differs: the minute of POT-Creation-Date). Deterministic: the test shifts Babel's clock by +3 min, so it does not depend on crossing a minute boundary |
| NC2: `locale.translators.clear()` removed from `_app` (conftest fixture kept) | `test_a_todo_title_does_not_depend_on_an_earlier_build_language` **fails** (`'À faire' == 'Todo [Việc cần làm]'`); the original order (paragraph_parents → generated_titles) still passes, through the fixture |
| NC3 as briefed: conftest fixture removed, `_app` reset kept, `test_mihr_paragraph_parents.py test_repeatable_generated_titles.py` serial | **passes (7 passed)** — the briefed expectation "must fail" does not hold; see S3 |
| NC3b: fixture removed **and** `_app` reset removed | original pair **fails** (2 failures, same assertion) |
| Persistence probe (`scratchpad/cp8/c2d-probe/probe_persist.py`): build; delete only `repeatable_revision_time` from the pickle (a pre-C2d env); rebuild ×2; delete the PO; rebuild | 2nd build: new token, time set, PO rewritten, reason `PoRewrite.STALE`, `RecordChange.NONE`; 3rd build: token, time and PO inode kept; 4th build (PO deleted): regenerated **byte-identical** (`MISSING`). Header `POT-Creation-Date: 2026-12-19 08:17+0000`; Babel `read_po` gives `creation_date 2026-12-19 08:17:00+00:00` |

## Findings

| id | severity | file:function | problem | evidence |
|---|---|---|---|---|
| S1 | should-fix | tests/repeatable/test_repeatable_revision.py (missing test) | The new upgrade path — token present, `repeatable_revision_time` absent — has no test. `test_an_environment_from_before_revisions_gets_one_and_keeps_it` deletes the token only, which already took the `not has_revision` branch before C2d. Removing the `and ... REVISION_TIME ... is not None` clause from `on_env_updated` would pass every test (the PO would then keep Babel's write time and the same-bytes guarantee would silently not apply to every environment built before C2d — i.e. all existing ones). | Code read; my probe exercises the path manually and it works. Fix: parametrize that test over "no token" / "no time" (and both), assert one rewrite with reason STALE, then kept; and assert the header's POT-Creation-Date equals `datetime.fromtimestamp(env.repeatable_revision_time, utc)` to the minute |
| S2 | should-fix | docs/incremental-compiler-recovery/conductor/REPEAT-JSON.md §2 and Step 5 | The design record does not mention the new pickled attribute, the one-time upgrade rule for environments with a token but no time, or that `POT-Creation-Date` of the PO export (a documented compatibility contract, §2) is now the revision time in UTC. Step 5 still lists only `repeatable_revision`. | `git status` shows REPEAT-JSON.md unchanged; grep finds no `revision_time` in docs |
| S3 | should-fix | tests/conftest.py:_reset_sphinx_translations (docstring) and the C2d evidence | (a) Docstring says "Same idea as prewarmed_sphinx.py applies before each render". It is not the same: `prewarmed_sphinx._child` deliberately **keeps** `('general','sphinx')` and drops only the managed catalogues of the general namespace; the fixture clears all translators. The closer precedent is Sphinx's own `sphinx/testing/util.py` cleanup (`sphinx.locale.translators.clear()`). (b) The fixture has no independent negative control: with `_app` resetting, the original failing order passes with or without the fixture (NC3). It is defence-in-depth for the ~20 test files that run in-process `Sphinx()` outside `_app`, not the fix for the observed failure. Say so in the evidence, so the CP8 record does not claim NC3 as briefed. | NC3 / NC3b runs above; prewarmed_sphinx.py:459-468; sphinx/testing/util.py:265 |
| N1 | note | repeatable_builder.on_env_updated — persistence | Compatible. A plain float in `env.__dict__`; Sphinx pickles it; HEAD code would ignore it if it read a newer pickle. Token and time are set together in memory before Sphinx pickles at env-updated, so every crash point leaves either both old or both new. A crash after the pickle and before the PO write regenerates with the **stored** time, which is exactly what makes the regeneration byte-identical. `po_rewrite_reason` is unchanged: the upgrade bumps the token, the PO no longer names it → STALE → one rewrite; `records_changed` stays False. No other reader of `repeatable_revision` exists (grep of tools/, build_files/, tests/); MIHR JSON writes depend on re-read documents, not on the token; `environment_git` carries the whole pickle. Side effect: the first build of each existing environment after C2d changes the env (root doc re-listed, MIHR env commit) once per language. | Code read; probe |
| N2 | note | repeatable_extract.build_catalog / _write_artifacts — header semantics | Using the revision time as POT-Creation-Date is sound: it is the time the catalogue's content (the records) came into being, which is what the field means for a template, and it makes the derived file a pure function of the environment. A rolled-back environment now regenerates the earlier catalogue byte-for-byte (not tested; could be added to `test_a_rolled_back_environment_regenerates_the_catalogue` cheaply). `PO-Revision-Date` stays Babel's placeholder. Callers that pass no date (three tests, `test_repeatable_json` which nulls dates itself) keep the old behaviour. | Code read |
| N3 | note | timezone/format | Old catalogues: Babel `datetime.now(LOCALTZ)`; new: UTC (`+0000`). The format (`yyyy-MM-dd HH:mmZ`) is unchanged; only the offset spelling can differ, and only on a host not in UTC. This host's `date +%z` is `+0000`, and existing build-tree `repeatable.po` headers already read `+0000`, so no byte change here. Babel parses both (probe). find-replace's REPEAT tool (`repeat_untranslated_tool.py`) loads the PO with Babel, ignores header dates and writes its own header through `po_header_policy`; `test_vi_po_loads_with_sphinx_intl` passes. No consumer impact. | probe; grep of find-replace |
| N4 | note | tests/conftest.py — safety | Safe for every test: a missing translator makes `_TranslationProxy.__str__` return the English message and `get_translator` return `NullTranslations`; Sphinx re-inits on each `Sphinx()`. The only wider-scoped Sphinx fixture (`test_mihr_rst_edit.py` `project`, module scope) is English, so clearing between its tests changes nothing. It cannot hide a production leak: it acts only between tests, so a test that builds two languages in one body (as the new regression test does) still sees the leak — NC2 proves it. Production builds one language per process (report §2, re-checked: no language override in tools/ or build_files/), and `prewarmed_sphinx` already drops managed translators per render. Touching `gettext._translations` is acceptable in tests: production code (prewarmed_sphinx) relies on the same private cache, the key layout `(class, abspath)` has been stable for many Python versions, and only paths under the session's basetemp are dropped. | sphinx/locale/__init__.py:32-37,172; code read |
| N5 | note | tests/repeatable/test_repeatable_generated_titles.py | The new test calls the other test function as a helper. It works, but a failure is reported under the new name with the other test's assertion; a shared private helper would read better. The French project builds into a subdirectory of its own srcdir (`earlier/out`); harmless here. | code read |

## Earlier findings

None open for C2d in the material I was given. The translator-leak report's proposals (a) and (b) are both implemented; its deterministic regression test is adopted.

## Verdict

**Accept after fixes** — no blocking finding. S1 (test for the token-without-time upgrade path) and S2 (design record) should land with C2d; S3 is a wording and evidence correction.
