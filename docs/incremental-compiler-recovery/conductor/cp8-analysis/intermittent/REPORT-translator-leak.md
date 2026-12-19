# Intermittent test failures: investigation (CP8, for C6)

The investigation used the detached worktree `scratchpad/wt-flaky` at `b29ef0076`, with Python 3.14.0, Sphinx 9.1.0, pytest 9.1.1 and xdist 3.8.0.
No production or test code was changed. Probes and draft fixes live under `cp8/intermittent/probe/` and `cp8/intermittent/draft/`, and are loaded with `-p`.
All paths below are relative to `/private/tmp/claude-501/s/796286061145/scratchpad/`.

## 1. Evidence

| Failure | What was kept | Status |
| --- | --- | --- |
| Step 1, ~05:00, full suite `-n 6`, "1 failed" | No log. `step1-suite.log` (05:23) is the later **passing** run (952 passed). No other `*.log`/`*.txt` under the scratchpad has a failure from that run (searched for `1 failed` and `FAILED tests/`). The only other hits are older and unrelated: `wt.out` (Dec 18, multidoc_native) and `evidence/regression-d43b97570.log` (Dec 16). | Unidentified. The test name was never recorded. |
| C2, ~06:50, working-tree full run, `test_repeatable_generated_titles::test_a_todo_title_is_the_same_english_occurrence_in_every_language` | Only the name (`cp8/c2-notes.md:212-215`). No traceback. | **Reproduced deterministically; cause found (§2).** |

**Captured failure** (`cp8/intermittent/repro-pair-fr-first.log`, with `-rf --tb=long`):

```
>       assert vi_todo[0].msgstr == "Todo [Việc cần làm]"
E       AssertionError: assert 'À faire' == 'Todo [Việc cần làm]'
tests/repeatable/test_repeatable_generated_titles.py:23: AssertionError
```

The **vi** assertion is the one that fails, not the fr one that the C2 review (§7) predicted. Section 2 explains why.

## 2. Cause (proven): Sphinx's process-wide translator chain

1. `sphinx/locale/__init__.py:115-143` (Sphinx 9.1.0) works as follows:
   - `init()` takes the existing `translators[('general','sphinx')]`.
   - For each catalogue it finds for the *new* language, it calls `translator.add_fallback(trans)` (line 133).
   - It stores the same object back (line 143).
   - It never replaces or clears the translator. Each in-process `Sphinx()` calls it from `_init_i18n` (`sphinx/application.py:380`).
2. As a result, after any in-process build with `language='fr'`, every later build in that process has fr in the chain of the `('general','sphinx')` translator. The probe records the chain growing to `[fr_FR, fr, vi, vi, fr_FR, fr]` (`cp8/intermittent/probe-pair/main.jsonl`).
3. `sphinx/ext/todo.py:61` creates the todo title with `_('Todo')`. Sphinx's own **vi** catalogue has no "Todo" entry, so the lookup falls through the chain to fr and returns "À faire". The project's vi `messages.po` maps "Todo" → "Todo [Việc cần làm]". That mapping applies only when the title text *is* "Todo", so it never applies.
4. `build_files/extensions/repeatable_extract.py:523-559` (`_GENERATED_TITLES`, `_shown_text`) records the text shown, "À faire", as the vi msgstr. The assertion at `test_repeatable_generated_titles.py:23` then fails.
5. **The polluter** is `tests/translations/test_mihr_paragraph_parents.py:92-101`, `test_translated_text_comes_from_sphinx_parse_and_smartquotes`. Its helper `_translated()` (lines 70-80) runs an in-process `Sphinx()` with `language='fr'`.
   - The full-suite probe (§3) flags it as the **only** test that leaves a "Todo"-translating catalogue in the worker.
   - `test_managed_sphinx_ui` (the review's candidate) does **not** pollute. It passes its own `initialize` callback and never calls `sphinx.locale.init`. The ordered run passes 2/2 (`repro-pair-managed-ui-first.log`, `repro-pair-managed-ui-file-first.log`, with `-rA --tb=long`), and the probe records no translator after it.
6. **Execution condition.** The test fails when the polluter ran **earlier in the same xdist worker**.
   - Both tests have existed since 2026-12-17 and 2026-12-19 03:38 respectively, so both were present at Step 1 and at C2.
   - `tests/translations` comes before `tests/repeatable` in the command line, so the polluter, when it shares a worker with the target, usually runs before it.
   - With `-n 6 --dist load`, whether the two land on the same worker depends on scheduling and timing: worker speed, other load on the machine, and changes in test durations. That makes the failure look random.
   - Running `tests/repeatable` alone (the 12 × 89 passes in `flaky-repeat.log`) can **never** fail, because the polluter is not collected.
7. Within the test itself, the vi build comes before the fr build. The test passes only because vi lacks "Todo", so the fr build's fallback answers. It is order-sensitive in its own body too.

**Not a production defect** as far as the code shows. No production path builds two languages in one process: a grep of `tools/` and `build_files/extensions/` for `config.language =` or language overrides finds none. `tools/translations/prewarmed_sphinx.py:461-468` already drops managed translators deliberately in each per-language worker.

## 3. Reproduction

| Run | Condition | Result |
| --- | --- | --- |
| Pair, polluter first, `-p no:xdist` | `…paragraph_parents…smartquotes` then the target | **7/7 fail**. Logs: `repro-pair-fr-first.log`, `repro-pair-without-fixture-{1,2,3}.log`, plus 3 runs not logged |
| Pair, target first | Order reversed | 1/1 pass |
| Pair, `test_managed_sphinx_ui` first | The review's hypothesis | 2/2 pass |
| full1 `-n 6` (`full1-n6-probe.log`) | Normal | Pass. Polluter on gw0 at position 95, target on gw1 |
| full2 `-n 6` | Normal | Pass. Polluter on gw0 at position 95, target on gw2 |
| full3 `-n 8` | Normal | Pass. Polluter on gw3, target on gw7 |
| full4 `-n 8` | Reversed order | Pass. Polluter on gw0, target on gw3 (target ran first) |
| full5 `-n 6` | Shuffled, seed 1 | Pass. Polluter on gw3, target on gw2 |
| full6 `-n 6` | Shuffled, seed 2 | Pass. Polluter on gw3, target on gw5 |
| full7 `-n 6` | Under CPU load (4 × `yes`, killed by PID afterwards) and another agent's `-n 4` suite | Pass. Polluter on gw0 at position 95, target on gw2 |
| full8, serial (`-p no:xdist`, `full8-serial.log`) | Normal order, one process | **Fail: 1 failed, 932 passed**, the same assertion. The polluter ran at position 342 and the target at 837, and the probe predicted "FAIL". **A serial run of this command fails every time.** |

**Reproduction rate.**
- Every `-n 6` run in the command's normal order put the polluter at gw0, position 95. The initial xdist batch is stable.
- The target's worker varies (gw1, gw2, gw2).
- So with `-n 6`, a full run fails roughly when the target also lands on gw0. Estimate: about 1 run in 6. The 0/7 seen here is consistent with that. So is the history of 2 failures (Step 1 and C2) among roughly 10–15 full runs of the day.
- The probe predicted every outcome correctly ("pass" in all 7 runs).
- Repeated passes are not evidence of a fix. The failure depends on scheduling, not on the code under test.

The full-suite rows use the probe plugin `cp8/intermittent/probe/flakeprobe.py`. The plugin is not project code. After every test, it records per worker the answer for `('general','sphinx')` "Todo", the translator chain and any `os.environ` change. `cp8/intermittent/analyze.py` prints, for each run, the polluter's worker and position, the target's worker and position, and whether the target started with a polluted translator. A full run fails exactly when that prediction is "FAIL".

## 4. Other concurrency and timing dependencies checked

Ranked by risk. None was observed to fail.

1. **Port reservation race** (low). `tests/search/test_serving_generation.py:511-513` binds port 0, closes the socket, then gives the port to a subprocess `serve_docs.py`. Another xdist worker or process can take the port in between. Fix: pass the listening socket, or retry on `EADDRINUSE`.
2. **Fixed `/tmp` parent** (very low). `test_serving_generation.py:522`, `test_mihr_multidoc_native.py:429` and `test_mihr_partition.py:50` use `TemporaryDirectory(dir='/tmp')`. The names are unique (mkdtemp), so the only effect is that `/tmp` cleanup or a full `/tmp` affects them.
3. **`_UNRESOLVED_MEMO`** (`tools/translations/compiler_receipt.py:133, 233-270`). It is keyed by `(language, cache_dir)`, and an entry is reused only when the rows are the *same object* (`is`) and the file identity is unchanged.
   - Each test's `cache_dir` is a unique `tmp_path`, so tests cannot share entries.
   - `durability.replace_file` creates a new inode, so an identity collision would need the same inode, size and mtime_ns. No risk seen.
4. **`@cache` and `lru_cache`.**
   - `resources/prepared_tree.py:151` (`native_stemmers`) depends only on the installed Sphinx.
   - `common/build_config.py:536` (`_cached_layout`) is keyed by root and mode. It could go stale if a test rewrites one root's project settings in the same process. Each test uses its own root, so no case was seen.
5. **Environment variables.** The probe saw **no** `os.environ` change surviving any test in any worker (0 across all full runs). Monkeypatch restores what it changes. `tests/conftest.py` sets `PYTHONPATH` once at import, identically in every worker.
6. **Docutils and Sphinx registries.** The "node class … already registered" warnings are process-wide registrations that repeat across in-process builds. They are benign here.
7. **Repository writes.** `git status --porcelain --ignored` was the same before and after the full runs (`gitstatus-before.txt`, `gitstatus-after1.txt`).

**Step 1.** The failure cannot be attributed to a test with certainty because no output exists. The mechanism above was present at Step 1 and fits a one-in-several-runs failure that never repeats under a narrower selection. It is the leading explanation, but it is unproven for Step 1.

## 5. Proposed fix (not applied)

Two parts. Part (a) alone fixes the test. Part (b) protects every other in-process Sphinx test from the same class of leak.

**(a) Reset at the build helper.** This is required, because the test itself builds vi and then fr in one test. In `tests/repeatable/test_repeatable_sphinx_build.py`, add as the first statement of `_app()` (line 113):

```python
    from sphinx import locale
    locale.translators.clear()  # Sphinx keeps one translator per process; a build of another language only appends a fallback
```

Simulated by `cp8/intermittent/draft/helper_reset.py`.

**(b) Autouse fixture in `tests/conftest.py`.** It clears `sphinx.locale.translators`, and the `gettext._translations` entries under the pytest base temp, before and after each test. This is the same idea as `prewarmed_sphinx.py:461-468`. Draft: `cp8/intermittent/draft/sphinx_i18n_isolation.py`.

**Deterministic test**, which fails before the fix: `cp8/intermittent/draft/test_generated_titles_after_other_language.py`, proposed for `tests/repeatable/test_repeatable_generated_titles.py`. It builds a tiny `language='fr'` project in-process, then runs the existing todo test body.

| Configuration | Result |
| --- | --- |
| No fix | **3/3 fail** (`regression-test-without-fixture-*.log`): `'À faire' == 'Todo [Việc cần làm]'` |
| Fixture (b) only | 3/3 fail (`regression-test-with-fixture-*.log`): a per-test fixture cannot clear state polluted *inside* the test, which is why (a) is needed |
| Helper reset (a) | **3/3 pass** (`regression-test-with-helper-reset-*.log`) |
| Original ordered pair, fixture (b) | 3/3 pass (`repro-pair-with-fixture-*.log`); removing it brings back 3/3 fail (`repro-pair-without-fixture-*.log`) |
| `tests/repeatable` and `tests/translations`, `-n 6`, (a) and (b) | 611 passed, 1 skipped (`drafts-repeatable-translations.log`): no test depends on the persisted translator |

Optional hardening in the test: also assert the vi and fr titles are independent of build order, by building fr first and then vi in a second `tmp_path`.

## 6. Notes

- In this environment, `sleep` is a shell alias for `sudo pmset sleepnow`. It failed for lack of a password and had no effect. Scripts should use `/bin/sleep`.
- During the batch, another agent's full suite (`pytest -n 4`, pid 8655) was running at the same time. This added CPU load to all batch runs.

- Full-suite runs used: 8 (7 with xdist, 1 serial). No benchmarks were run. The worktree is unchanged (`gitstatus-after-batch.txt`, and a check after the serial run).
- The C2 review (§7) is right about the mechanism but wrong about the polluter (`test_managed_sphinx_ui`) and about which assertion fails (fr). The vi assertion fails, and the polluter is `test_mihr_paragraph_parents`.
