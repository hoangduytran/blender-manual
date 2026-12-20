# CP8 C5b architecture review (before any code change), base f75f32827

Written before implementation, per `.cursor/skills/architecture-review/SKILL.md`. Standards read:
`CLAUDE.md`, `.cursor/rules/architecture.mdc`, `.cursor/rules/development-discipline.mdc`,
`architecture-technique-guidelines.md` §2, §3, §16, §17, skills `architecture-review`, `implementation-review`,
`pre-commit-review` (§2, §3a), `code-retirement`; plan `cp8/c5/plan.md` §0, §3, C5b; programme §Q with the owner
addenda 00:02, 00:05, 01:00; LEDGER P126–P131.

## Line references re-verified at f75f32827 (plan was written at ec8ab8b61)

| Plan reference | At f75f32827 |
|---|---|
| `sphinx_static_assets.configure` | `tools/resources/sphinx_static_assets.py:82-92` (function-level `import launcher`, `launcher.PROJECT_ROOT`, `launcher._parse`, `launcher.resolve`) |
| `run_native` calls `configure(repo, scratch, codes)` | `:396-398` |
| `prepare_actual` calls `configure(repo, root, codes)` when `values is None` | `:420-442` |
| `main` | `:486-497` (calls `prepare_actual` with no values → `configure`) |
| `watcher.run_live:1668` | now `tools/livehtml/watcher.py:1418-1420` (`prepare()` closure in `run_live`, def at :1338) |
| `managed_command:63` | now `tools/resources/managed_command.py:43` (`run_managed`, `prepare_fn=prepare_actual`), call at :68-69 |
| `build_config._inputs()` | `tools/common/build_config.py:1272`; `from_json` :1343-1370; `from_inputs` :849; `from_environment` :948 |
| Architecture baselines | `test_architecture.py` :124-125 (feedback edge), :169-173 (SCC-4 `CYCLE_EDGES`, 5 entries), :193-194 (`LAYER_BASELINE`), :215-216 (`PRIVATE_BASELINE[_parse]`), :365-388 (`RETIRED_SYMBOLS`, floor 14), :391-395 (`CEILINGS`) |

## Problem

`resources.sphinx_static_assets.configure()` re-parses a launcher command line (`build --langs … --build-root …
--local`) and re-resolves the configuration through `launcher._parse`/`launcher.resolve`/`launcher.PROJECT_ROOT`.
That is cycle edge C10 (`sphinx_static_assets → launcher`), a layer violation (resources importing the entry
point), a private cross-module name (`_parse`) and the last edge holding SCC-4
(`launcher`, `livehtml.watcher`, `resources.managed_command`, `resources.sphinx_static_assets`). Configuration
is supposed to be resolved once (rule 10, guidelines §16) and passed down. Done when: `configure` is gone, the
scratch worker sees the same configuration as before (equivalence test), the measured graph has no SCC-4,
and the four baselines are removed.

## What `configure()` produced (the equivalence oracle)

`launcher.resolve(launcher._parse(['build','--langs',codes,'--build-root',root,'--local']))`, i.e.
`MultiLanguageBuildConfig.from_environment(os.environ, PROJECT_ROOT, live=False, languages=codes,
build_root=root, no_intersphinx=True, server=<environment server, no CLI change>)`, then it checked
`build_root == root`, `builder == html`, `language_codes == codes`, and refused when `launcher.PROJECT_ROOT`
was not `repo` ("Wrong launcher repository").

## Existing implementation(s) found

- Configuration resolution: `common.build_config.MultiLanguageBuildConfig` is the one owner
  (`from_environment` → `from_inputs`; `from_json` rebuilds an equal record from the stored inputs `_inputs()`).
  No second resolver needed: the derived configuration for the scratch root is the caller's resolved record
  rebuilt from its stored inputs with four inputs replaced (`build_root`, `languages`, `live=False`,
  `no_intersphinx=True`). `from_json` already contains the stored-inputs → `from_inputs` conversion
  (`_tuplify`, `available_languages`, `po_stats`, `test_mode` default); it is factored so the derivation
  reuses it instead of copying it.
- Callers already resolve the configuration: `run_managed` and `run_live` receive `config` from
  `launcher.main` → `launcher.resolve`, and both already compute `values={c: config.sphinx_values(c) …}`
  themselves (duplicate expression); `prepare_actual` computes it once instead.
- Searched for other CLI re-resolution in `tools/`, `build_files/`: `git grep "_parse(\|resolve(args\|import launcher"`
  — only `sphinx_static_assets.configure` outside the launcher.

## Authoritative owner

- Configuration: `common.build_config.MultiLanguageBuildConfig` (new public method `derive(**overrides)`,
  replacing nothing else; `from_json` keeps its behaviour).
- Static resource generation: `resources.sphinx_static_assets.prepare_actual` / `run_native` (now receive the
  resolved `config`).
- The standalone utility `sphinx_static_assets.main` (entry point) resolves its configuration once through
  `from_environment` with the same four overrides the launcher applied for `build --local`.
- Wrong-repository refusal: the callers that pair a repository with a configuration before any side effect,
  `resources.managed_command.run_managed` and `livehtml.watcher.run_live` (first action of each, before
  `publish_client_documents`/locks). `main` resolves its configuration from its own `repo`, so it cannot
  mismatch.

## Consumers of the changed symbols (static and non-static)

| Consumer | Kind | Effect |
|---|---|---|
| `livehtml.watcher.run_live` (`prepare()` closure :1418) | top import of `prepare_actual` | passes `config` instead of `values`; gains the refusal |
| `resources.managed_command.run_managed` (`prepare_fn=prepare_actual`, :68) | top import, injected callable | passes `config` instead of `values`; gains the refusal |
| `sphinx_static_assets.main` | `python -m resources.sphinx_static_assets` (documented in `tools/INCREMENTAL_MANUAL.md:133`) | resolves via `from_environment`; CLI unchanged (`--languages`, `--refresh-generated`) |
| worker subprocess | `python -m resources.sphinx_static_assets --worker …` (spawned by `run_native`) | unchanged path; reads the scratch snapshot through `BF_BUILD_CONFIG` → `manual/conf.py` → `sphinx_config_for_this_process` |
| `launcher.main` | dispatches to `run_live`/`run_managed` | unchanged |
| `tests/manual_read_audit/sitecustomize.py:151,217` | profiler matches the function NAME `prepare_actual` in that file | name and file unchanged |
| Tests: `tests/resources/test_sphinx_static_assets.py` (runner fake, `values=`), `test_managed_command.py` (fake `prepare`/config), `test_client_configuration_publication.py` (fake `prepare`), `tests/livehtml/test_live_validation.py` (fake config) | call sites | signatures/fakes updated; no assertion weakened |
| `tests/architecture/test_architecture.py` | baselines | four baselines removed, ceilings lowered, retired symbol added |
| Makefile / shell / Sphinx hooks / dynamic imports | `git grep` over `Makefile`, `make.bat`, `*.sh`, `build_files/`, `manual/conf.py`; graph `dynamic` kind | none reference `configure`, `prepare_actual` or `run_native`; no `importlib` key names them |
| Docs | `CODE-CONSOLIDATION-REPORT.md`, review/walker evidence | historical evidence, not edited |

## Callers / new imports / direction

- Removed: `resources.sphinx_static_assets → launcher` (function-level, upward, private `_parse`).
- Added: `resources.sphinx_static_assets → common.build_config.MultiLanguageBuildConfig` (already imports
  `common.build_config`; downward). No other new internal import.
- SCC count before: 3 runtime SCCs [2, 14, 4] (measured `report-before.txt`: 129 modules, 431 runtime edges).
  Expected after: 2 SCCs [2, 14]; runtime edges 430. `launcher → watcher`, `launcher → managed_command`,
  `watcher → sphinx_static_assets`, `managed_command → sphinx_static_assets` stay as ordinary downward edges.

## Persisted format change

None. The scratch snapshot (`<scratch>/build_config*.json`, inside the disposable `.actual-static-*`
TemporaryDirectory, removed by `cleanup`) keeps its schema. Its content equals HEAD for the same inputs; the
only possible difference is the caller's CLI `--port/--no-open/--serve-opts/--jobs` values carried into
`server`/`jobs` (HEAD re-read them from the environment only). Neither reaches `sphinx_values`, the only part
the worker's Sphinx reads, and the file is deleted with the scratch. Filesystem inventory (owner 01:00): no new
server-generated file type; lifecycle of the scratch unchanged.

## Concurrency / recovery impact

None. Same processes, same locks (`session`, prepared-tree lock), same scratch lifecycle. The refusal is a
pure comparison before any side effect.

## New switch

None.

## §2 addition inventory (planned)

| Addition | Why necessary | Why existing code does not cover it |
|---|---|---|
| `MultiLanguageBuildConfig.derive(**overrides)` (public method) | the scratch worker needs the caller's configuration with another `build_root` (and `live=False`, `no_intersphinx=True`, the prepared languages), without re-reading the CLI/environment | `from_inputs` needs every input spelled out (it would copy `_inputs()`); `from_json` needs a file; `dataclasses.replace` cannot re-derive the per-language paths under the new root |
| private classmethod factored out of `from_json` (stored inputs → `from_inputs`) | one conversion shared by `from_json` and `derive` | moving, not adding: avoids a second copy of the `_tuplify`/`po_stats`/`available` conversion |
| `config` parameter of `prepare_actual` (replaces `values`) and of `run_native`/runner | callers already hold the resolved configuration | — (replaces `values`, which every caller computed identically) |
| refusal in `run_managed` and `run_live` + one message constant | moved from `configure()`; refuse a configuration not resolved for this checkout before any write | the check existed only inside `configure()`, which goes |

## Retirement (skill code-retirement)

```
Surviving authoritative implementation:  common.build_config.MultiLanguageBuildConfig (from_environment once at
                                         the entry point; derive for the scratch root)
Replaced implementation(s):              resources.sphinx_static_assets.configure (CLI re-parse + re-resolve)
Compatibility / migration needed:        none (no persisted format; standalone CLI unchanged)
Qualification required:                  equivalence test vs the launcher's `build --local` resolution;
                                         full suite; architecture report without SCC-4
Tests to transfer:                       none existed for configure(); new equivalence + refusal tests
Retirement condition:                    met in this change (callers pass config)
Owner of the retirement:                 C5b (this change)
```
Retired-symbol guard: add `configure` of `resources.sphinx_static_assets` to `RETIRED_SYMBOLS`. A bare
`configure` pattern would flag any future, unrelated `configure` (logging, Sphinx APIs). The check matches
names only, so the entry is qualified by its module (`resources.sphinx_static_assets::configure`), the same
`module::name` key form RENAMES/LOCKS/GIT_EXCEPTIONS use: a definition or use inside that module, or an import
of the name from that module anywhere, fails. This extends check h's matching by one key form; no new framework.
The `_parse` re-import is already guarded by check c once `PRIVATE_BASELINE[_parse]` goes, and `import launcher`
from resources by check b once `LAYER_BASELINE` loses the entry.

## Tests

- Existing: `tests/resources/test_sphinx_static_assets.py` (preparation, cache, refusal paths, audit hook,
  worker), `test_managed_command.py`, `test_client_configuration_publication.py`, `tests/livehtml/test_live_validation.py`,
  `tests/build_config/*` (from_json round trip), architecture tests.
- To add:
  1. equivalence: the configuration `run_native` hands the worker (read back from the snapshot the worker gets
     through `BF_BUILD_CONFIG`) has the same `sphinx_values` and `snapshot()` as the HEAD oracle
     `launcher.resolve(launcher._parse(['build', '--langs', …, '--build-root', scratch, '--local']))`, for callers
     resolved as `build`, `liveall` and `build --online`; `--online` proves sensitivity (its own values differ in
     the intersphinx policy, the derived ones do not). Also `main()`'s configuration equals the oracle for the
     default managed root.
  2. caller refusal: `run_managed` and `run_live` refuse a configuration of another project root before any
     side effect (no `publish_client_documents`, no preparation, no root opened).
  3. `derive` refuses a language outside the stored inputs (their PO stats do not cover it).
- Negative controls: existing `test_b_upward_imports_and_test_code_are_found`-style plant of `import launcher`
  in a resources module on the real tree must fail the layer check (added explicitly for `sphinx_static_assets`);
  retired-symbol plant for the qualified entry; protection-off mutants (drop `no_intersphinx=True` in
  `run_native`; drop each refusal) in a disposable copy, named in the evidence.

## New concepts and why each is necessary

`derive` only (above). No new module, class, enum, protocol or switch.

## Blockers / conflicts

- None blocking. Note: `build_config.py` is on the oversized list (guidelines §11: add a module instead of
  growing it). `derive` is construction of the record, which only this owner may do (the brief requires the
  existing owner); the factoring keeps the net growth small (est. +15 lines).

## Addendum after auditor round 42 (during implementation)

- R42-1: the wrong-repository refusal has one owner, `prepare_actual` (first statement after resolving `repo`),
  not the two callers; `WRONG_REPOSITORY` stays beside it. Coverage equals f75f32827 (`configure()` ran only in
  preparation). The caller copies and their tests were removed.
- R42-2: `run_native` keeps only the HTML-builder check after `derive`.
- R42-3: growth recorded in the pre-commit record §7.
