# Independent review — CP8 C5b (configure() retired, SCC-4 removed)

Scope:    uncommitted C5b on f75f32827 (8 files of `cp8/c5b/files.txt`, `cp8/c5b/patch.patch`, 666 lines);
          applied in disposable detached worktrees `$S/cp8/c5b-review/{wt,base,mut}` (base = f75f32827 unpatched).
          Patched files byte-identical to the main checkout (cmp).
Reviewer: independent lane; read-only on the main checkout.

Verdict:  **accept after fixes** — no blocking finding. The core change is correct and the cycle is gone;
          five should-fix items (two `derive()` contract gaps, two call-site coverage gaps, one stale docstring)
          and one should-fix robustness item for check h.

## Method

- Read `.cursor/rules/*.mdc`, skills `independent-review`, `pre-commit-review` (§3a), `code-retirement`.
- Read the patch and, at base and after: `launcher._parse/resolve`, `MultiLanguageBuildConfig.from_inputs/
  from_environment/_inputs/snapshot/from_json/derive/_from_stored_inputs/child_environment`, `run_native`,
  `prepare_actual`, `worker`, `main`, `run_managed`, `run_live`, `normalize_languages`, `language_codes`.
- Consumers beyond static search: `ENV_BUILD_CONFIG`/`from_json` readers, `manual/conf.py`
  (`sphinx_config_for_this_process`), `build_files/extensions`, Makefile/make.bat/shell, `tests/manual_read_audit/
  sitecustomize.py` (profiles `prepare_actual` by name only, no signature dependence), `tools/INCREMENTAL_MANUAL.md`.
- Own probes (scripts in `$S/cp8/c5b-review/scripts/`): `probe_real.py` (oracle equivalence),
  `probe_derive.py` (derive contract), `probe_h.py` (check h plants), `cmp_private.py` (module_reads refactor),
  `mutants.py` (12 own mutants, `$S/cp8/c5b-review/mutants.txt`).
- Measured report: `python3 tests/architecture/test_architecture.py` in base and wt
  (`$S/cp8/c5b-review/report-{before,after}.txt`).
- Full suite in wt: `/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3 -m pytest -q -n 4 -p no:cacheprovider -rf -rs`
  from the root, no path arguments.

## Results per question

### 1. Equivalence — holds
`probe_real.py`: synthetic repo (locale de/fr/vi), `launcher.PROJECT_ROOT` patched; for callers resolved as
`build --langs`, `liveall --langs`, `livehtml --lang`, `html --lang`, `resources`, `build --online --jobs 2 --port 9999
--no-open --serve-opts`, and codes `[en]` / `[en, de]`, compared
`caller.derive(build_root=scratch, languages=codes, live=False, no_intersphinx=True)` against the base oracle
`resolve(build --langs codes --build-root scratch --local)`:
- whole snapshot equal in every case except the caller with CLI `--jobs/--port/--no-open/--serve-opts`;
- with `inputs.server`, `inputs.jobs` and the runtime projection/fingerprint excluded: equal in **every** case;
- `sphinx_values` equal in every case; repeated with `BF_JOBS=5 BF_CHECK_REPEATABLE=0 BF_PILLING_REPEATABLE=1
  BF_LIVEHTML_ENVIRONMENT_GIT=1 BF_LIVE=1 BF_NO_INTERSPHINX=0`: same result.

Known limitation (server/jobs) is harmless: `server` and `jobs` appear only in `_inputs`, `runtime_projection`
and `describe` of `build_config.py`; their readers (`serve_docs`, `launcher`, `build_commands.sphinx_build_argv/
autobuild argv`, `watcher` serve opts) are never on the worker path. The worker builds a Sphinx application
directly (`worker()`, `parallel=1`), `conf.py` reads only `sphinx_values` (module docstring: "Only the
``sphinx_values()`` boundary feeds Sphinx, and it carries nothing from the runtime …"). `write_snapshots` writes
client documents only into existing output dirs; the scratch has none at that point.
`BF_LIVE`/`live`: the oracle forced `live=False` (`build` ∉ LIVE_COMMANDS overrides `ENV_LIVE`); derive and
`main()` pass `live=False`; `smart_mo_compile:424` (the only `.live` reader near the worker) sees False either way.
`main()`: `from_environment(os.environ, repo, languages=codes, build_root=managed_root(repo), live=False,
no_intersphinx=True)` equals the oracle (launcher's server replace with no CLI options is the environment server).

### 2. derive()
- Reads no CLI/environment: with `os.environ` changed (`BF_JOBS`, `BF_LANGUAGES`, `BF_TEST_MODE`,
  `BF_NO_INTERSPHINX`) and `detect_available_languages`/`_po_stat` patched to raise, `derive(...)` succeeds with the
  caller's values (`test_mode` is always passed, so `project_layout` does not read the environment).
- `derive()` with no overrides == self (record and snapshot); `from_json` round trip equal;
  `_from_stored_inputs` is the old `from_json` body verbatim with `project_root` a parameter.
- Gaps: S1, S2 below.

### 3. Wrong-repository rule
Before: only inside `configure()`, i.e. in `run_native` (only on a cache miss) and in `prepare_actual` when
`values is None` (`main` only). `run_managed`/`run_live` had no caller copy (diff confirms). Now
`prepare_actual`'s first statement after `Path(repo).resolve()`: stronger (also on cache hits). Old comparison
`launcher.PROJECT_ROOT.resolve() != repo` vs new `config.project_root != repo`: identical for both callers
(`repo = launcher.PROJECT_ROOT.resolve()`, `config.project_root` resolved in `from_inputs`). No coverage lost;
my mutant R4 (refusal moved to just before the runner) is killed. `run_native` itself no longer refuses a foreign
config (N3).

### 4. Architecture
- Measured: base `431 edges, SCCs [2,14,4], private uses 29 (24)`; after `429, [2,14], 28 (23)`; 0 PROBLEM lines
  in both; no new edge, no SCC change other than SCC-4 removed.
- Ceilings equal actual sizes (5/25/3/23; others unchanged); RETIRED_SYMBOLS 15 = floor 15.
- `module_reads` is a pure refactor: `private_uses` old vs new, on both the base and the patched tree, and crossed
  (old function on new graph and vice versa): identical lists (29/29, 28/28).
- Check h `module::name`: `probe_h.py` on the real tree + plants — caught: `from resources import
  sphinx_static_assets as s; s.configure()`, `from resources import sphinx_static_assets; …configure`,
  `from … import configure as cfg`, owner `configure = None`, owner parameter `configure=`, owner `globals()["configure"]`;
  not flagged (correct): `def configure()` elsewhere, `logging.config` attribute `configure`. Missed:
  `importlib.import_module("resources.sphinx_static_assets").configure` (N4). Own mutants R10/R11 killed.

### 5. Code-retirement assessment
- Introduced: `MultiLanguageBuildConfig.derive`, `_from_stored_inputs`, `WRONG_REPOSITORY`, `config` parameter of
  `prepare_actual`/`run_native`, qualified RETIRED_SYMBOLS key, `module_reads`, `_retired_by_module`.
- Superseded/removed: `configure()`, `values=` parameter and its fallback, `common.launcher_command` import in
  `sphinx_static_assets`, function-level `session` import, `_ROOT`, `_COMPOSITION`, 4 baselines, 5 cycle edges,
  3 unused test imports (`install_audit`, `ACTUAL_GENERATED`, `ACTUAL_MANIFEST`; pyflakes base 4 warnings → 0).
- Leftovers: none in code (pyflakes clean on all 8 files; no `configure`/`values=` mention left in tools,
  build_files, Makefile, make.bat, INCREMENTAL_MANUAL). Stale docstring S5. Historical docs mentioning SCC-4/C10
  (`cp8-analysis/…`, `c5a/STATUS.md`) are records, correctly untouched.
- Dynamic consumers: none (no `getattr`/importlib of `configure`; sitecustomize hooks `prepare_actual` by name).
- Duplication: N6.

### 6. Tests
- Full suite (wt): **1521 passed, 2 skipped**, 37 subtests passed, 294.8 s; **1523 collected**
  (`$S/cp8/c5b-review/full.txt`, `collect.txt`). Matches the implementer's numbers. Skips: integration matrix
  (env-gated) and the MIHR re-wrap case, both pre-existing.
  An earlier run (`full-run0-tainted.txt`, same counts) is discarded: I briefly ran `git stash` in the worktree
  while it ran. The stash was popped at once; `git stash list` is empty and the main checkout was not touched.
- Own mutants (`$S/cp8/c5b-review/mutants.txt`, disposable worktree `mut`, restored):
  KILLED R3 (managed passes a flipped-intersphinx derive), R4, R5 (derive overrides ignored), R8 (run_native keeps
  caller languages), R10, R11, R12 (main live=True).
  **SURVIVED** R1 (run_managed passes `None` as config), R2 (run_live passes `None`), R6 (`_from_stored_inputs` drops
  the TEST_MODE default; pre-existing from `from_json`), R7 (derive re-stats PO files; not observable by the worker),
  R9 (prepare_actual keys every language with English's Sphinx values).

### 7. Commit message
Accurate. Seven §3a fields present. Figures verified: production +63/−37 (build_config +22, sphinx_static_assets
+5, managed_command 0, watcher −1), whole +284/−76, edges 431→429, SCCs [2,14,4]→[2,14], ceilings, floor 14→15,
"three unused test imports". Once fixes land, update it to mention them; it should also say that the worker snapshot
carries the caller's `server`/`jobs` (runtime-only, not read by the worker).

## Findings

| id | sev | where | problem | evidence |
|---|---|---|---|---|
| S1 | should-fix | `common/build_config.py: MultiLanguageBuildConfig.derive` | The "languages outside" guard only checks a non-empty override. `derive(languages=None)` (or `[]`) expands to **every available language**, and those the caller did not build get `po_stat=None` even though their PO exists. This breaks the documented guarantee. It cannot happen in production today (`codes` always holds `en`). | `probe_derive.py`: caller `[en,vi,fr]`, `derive(languages=None)` → `('en','de','fr','vi')`, `de` po_stat `None`. Fix: treat None/empty as the caller's languages, or refuse it, or check the normalized result against `self.language_codes`. |
| S2 | should-fix | same | The docstring says the overrides are keyword arguments of `from_inputs`, but they are merged into the stored (JSON) form. `derive(server=ServerConfig(...))`, `translation=TranslationOptions(...)` and `shared_assets=SharedAssetsConfig(...)` all raise `TypeError`. | `probe_derive.py`: three TypeErrors. Fix: document the overrides as plain stored-form values, and refuse (with a clear error) the keys that are not, such as `_po_stats` and `_available_languages`. |
| S3 | should-fix | `resources/managed_command.py: run_managed`, `livehtml/watcher.py: run_live` (`prepare`) | No test checks that the callers pass *their* resolved configuration. Passing `None` survives `tests/resources`, `tests/livehtml` and `test_environment_git_startup` (240 passed). In production it would crash on `None.project_root`. | Mutants R1, R2 survived. Fix: make the fake `prepare` in `test_managed_command`/`test_client_configuration_publication` assert `config is` the caller's, and add the same check for `run_live`'s `prepare`. |
| S4 | should-fix | `resources/sphinx_static_assets.py: prepare_actual` (`values=…`) | The per-language Sphinx-values map, now computed only here, is untested. Keying every language from English's values survives. The gap is old, but this line now belongs to C5b, and a wrong key means a stale cache reuse for a translated language. | Mutant R9 survived (132 passed). Fix: test that changing one language's Sphinx value re-generates that language only. |
| S5 | should-fix | `common/build_config.py: from_inputs` docstring | "The only constructor path besides ``from_json``" is now false (`derive`). This is obsolete documentation under §3a. | Line 874. |
| S6 | should-fix | `tests/architecture/test_architecture.py: retired_list_violations` / `_retired_by_module` | A qualified key whose owner module no longer exists (renamed or moved) stops enforcing without any error, so `configure` could return under the new module path. | Code reading. Fix: fail when a qualified owner is not a module of the graph (for example in `retired_symbol_violations`), with a negative control. |
| N1 | note | `run_native` | The worker snapshot carries the caller's `server`/`jobs`. Proven harmless (§1); the only difference is the runtime fingerprint. | `probe_real.py` |
| N2 | note | `run_live` `prepare` closure | It is called repeatedly in a live session. `derive` reuses the PO stats and available languages from session start, where `configure()` re-resolved them on each call. Only the translation projection and the available-language list differ, and the worker reads neither. | Mutant R7 survived as expected. |
| N3 | note | `run_native` | The dropped `build_root == scratch` and `language_codes == codes` checks now hold by construction (R8 killed). `run_native` no longer refuses a foreign-checkout config by itself; only `prepare_actual` calls it, and tests. | — |
| N4 | note | check h | `importlib.import_module("resources.sphinx_static_assets").configure` is not detected (a dynamic receiver). Acceptable. | `probe_h.py` |
| N5 | note | `sphinx_static_assets.main` | The config (locale scan, PO stat) is now resolved before `session(repo)` is taken, where before it was inside. These are reads only, so harmless. | — |
| N6 | note | `run_native`, `main` | The `build --local` policy (`live=False, no_intersphinx=True`) is spelled out in two places. A small named constant would keep them in step. | — |
| N7 | note | `_from_stored_inputs` | Nothing covers the `TEST_MODE` default; old gap carried over from `from_json`. | Mutant R6 survived. |

Earlier findings (auditor R42-1, R42-2): R42-1 (single owner of the wrong-repository refusal) is resolved in C5b and
covered by `test_a_configuration_of_another_checkout_is_refused_before_anything_happens` (R4 killed). R42-2 (the
builder is the caller's) is resolved, with `test_a_caller_configuration_of_another_builder_is_refused`.

No conflicting instruction or architectural blocker found.

---

# Addendum — verification of the fixes at 197a202a7

Method: disposable detached worktree `$S/cp8/c5b-review/v2` at 197a202a7 (now removed). I read
`git diff f75f32827 197a202a7` (9 files, +409/−80), re-ran my probes (`probe_derive.py`, `probe_real.py`), the
measured architecture report and pyflakes on every changed file, and ran my surviving mutants plus six new ones
(`mutants2.py`, results in `$S/cp8/c5b-review/mutants-197a202a7.txt`; the tree was restored, with 0 modified files).
I did not run the full suite; the conductor runs the exact-commit suite.

| finding | fix at 197a202a7 | verified by | status |
|---|---|---|---|
| S1 | `derive` refuses `languages` that are empty, `None` or not a subset of the record's languages ("non-empty subset") | probe: `languages=None` → BuildConfigError. Test covers `['en','vi','fr']`, `None`, `[]`, `()`. Mutant V6 (empty-languages refusal off) killed | resolved |
| S2 | `_NOT_DERIVABLE` (option records and captures) and unknown names are refused; the docstring now says "plain stored-input values" | probe: `server`, `translation`, `shared_assets` → BuildConfigError; `jobs`, `builder` accepted. V1 (filter off) killed (7 failures) | resolved |
| S3 | the managed fakes assert `received is config`. `run_live` is checked by an AST test of its `prepare_actual` call (argument `config`, never rebound), with its own negative control | R1 killed (`test_client_configuration_publication`); R2 killed (`LiveResourcePreparationTests`) | resolved (see N8) |
| S4 | `test_each_language_is_keyed_by_its_own_sphinx_values` | R9 killed | resolved |
| S5 | the `from_inputs` docstring names all three paths into it | read | resolved |
| S6 | `retired_owner_violations` fails when a qualified owner is missing from the graph. It is wired into `all_violations` and into the per-check `retired_symbols` test, and has a negative control (moved owner → 1 problem; real tree → none) | V5 (guard never fires) killed. 0 PROBLEM lines on the real tree | resolved (see N9) |
| N6 | `BUILD_LOCAL = MappingProxyType({LIVE: False, NO_INTERSPHINX: True})`, used by both `run_native` and `main` | V2 (live True) and V3 (online) killed. `probe_real.py` passes 12/12 (equal with server/jobs/runtime left out; `sphinx_values` always equal) | resolved |
| N7 | `test_stored_inputs_without_test_mode_stay_production_whatever_the_environment` | R6 killed | resolved |
| R7 | — | survives, as expected (N2: the worker reads no PO statistics) | accepted |

`BUILD_LOCAL` is sound. Its keys are `ConfigInput` StrEnum members, so `**BUILD_LOCAL` passes the keywords `live` and
`no_intersphinx`, and `derive` accepts both as plain inputs. It is a read-only mapping. Both consumers spread the same
object, and the docstrings of `run_native` and `main` refer to it.

The qualified check-h owner guard is sound. It looks up the owner in `graph.modules`, the same names
`_RETIRED_IN_MODULE` uses, so a rename or move fails. Unqualified keys are not affected.

Measured after: 429 edges, SCCs [2, 14], private uses 28 (23 names), 0 PROBLEM lines, unchanged from the patch.
pyflakes is clean on all 9 files. The commit message has the seven §3a fields and states the server/jobs limitation.
`cp8/c5b/live-start/SUMMARY.md` (R44-1, one real cold liveall start) shows:
- the session configuration is resolved once;
- `prepare_actual` received that same object;
- each worker read byte-for-byte `session.derive(build_root=scratch, languages, **BUILD_LOCAL)`.

New notes (no action required):
- **N8:** the `run_live` check is a source (AST) check, not a behavioural one. This matches the existing
  `startup_publication_order` style, and the cold-start evidence (R44-1) covers the behaviour.
- **N9:** mutant V4, which removes the owner guard from `all_violations` only, survives. The guard still fails
  through the per-check `retired_symbols` test, and `all_violations` wiring is untested for every check, so this is
  not specific to C5b.

**Final verdict: accept.** All six should-fix findings and notes N6/N7 are resolved and checked by mutants. R7 is the
only expected survivor. No blocking or should-fix findings remain.
