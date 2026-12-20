# CP8 C5b pre-commit review and code-retirement assessment (base f75f32827, uncommitted)

Gate: `.cursor/skills/pre-commit-review/SKILL.md` §1–§4, §7; `code-retirement`; owner addendum 00:05 (§3a).
Architecture review written first: `cp8/c5b/architecture-review-c5b.md`.
Rounds folded in: auditor R42-1..3, R44-1 (real cold live start); independent review `cp8/review-c5b.md` (accept after fixes) S1–S6, N6, N7, N4.
Files (explicit paths, `cp8/c5b/files.txt`; patch `cp8/c5b/patch.patch`):

| File | +/− (physical) |
|---|---|
| tools/common/build_config.py | +44 / −4 |
| tools/resources/sphinx_static_assets.py | +40 / −31 |
| tools/resources/managed_command.py | +2 / −2 |
| tools/livehtml/watcher.py | +1 / −2 |
| tests/architecture/test_architecture.py | +108 / −31 |
| tests/livehtml/test_watcher.py | +38 / −0 |
| tests/resources/test_sphinx_static_assets.py | +163 / −7 |
| tests/resources/test_managed_command.py | +7 / −2 |
| tests/resources/test_client_configuration_publication.py | +6 / −1 |

Production: +87 / −39 physical, net +48 (per file in §7). Category measurement (`code_categories.py`) reads
committed revisions only; run it on the exact commit. Not touched: `defaults.rst`, the PO copy, `tests/po_db`,
`build-managed/`, `.cursor`.

## §1 Diff read

Whole diff read (`patch.patch`). No debug output, no commented-out code, no development paths.

## §2 Addition inventory

| Addition | Kind | Why necessary | Why existing code cannot provide it |
|---|---|---|---|
| `MultiLanguageBuildConfig.derive(**overrides)` | public method, `common.build_config` | the scratch worker needs the caller's resolved configuration with another `build_root`, `languages`, `live=False`, `no_intersphinx=True`, without re-reading the CLI or environment | `from_inputs` would need every stored input spelled out again (a copy of `_inputs()`); `from_json` needs a file; `dataclasses.replace` cannot recompute the per-language paths under the new root |
| `derive`'s two refusals (review S1, S2) | guard | S1: `languages` None/empty would expand to every available language with `po_stat=None` for those the caller did not build; refused, as is a language outside the caller's. S2: overrides are merged into the stored (JSON) form, so option records (`server`, `translation`, `shared_assets`), captures (`available_languages`, `po_stats`) and unknown names are refused with a `BuildConfigError` instead of a `TypeError` | — |
| `_NOT_DERIVABLE` | module constant, `common.build_config` | names the stored inputs `derive` does not replace (S2) | — |
| `MultiLanguageBuildConfig._from_stored_inputs` | private classmethod (factored, not new logic) | shared by `from_json` and `derive` | the conversion existed inline in `from_json`; factoring avoids a second copy |
| `WRONG_REPOSITORY` | constant, `resources.sphinx_static_assets`, used by its owner `prepare_actual` | the refusal message of the retired `configure()` | — |
| refusal at the entry of `prepare_actual` | 2 statements | single owner (auditor R42-1): the one place where a repository and a configuration meet for preparation; raised before any read, write, scratch or worker | `configure()` held it; it goes. Coverage at least that of f75f32827 (review §3: stronger, also on cache hits) |
| `BUILD_LOCAL` (read-only mapping `live=False`, `no_intersphinx=True`) | constant, `resources.sphinx_static_assets` | review N6: the `build --local` policy in one place, used by `run_native` and `main` | was spelled out twice |
| `config` parameter of `prepare_actual` (replaces `values`) and of `run_native` / the runner | signature | callers already hold the resolved configuration | `values` was computed identically by both callers (duplicate expression removed) |
| Internal dependency `sphinx_static_assets → common.build_config.{MultiLanguageBuildConfig, ConfigInput}` | import, downward | `main` resolves once; `BUILD_LOCAL` keys | module already imported `common.build_config` |
| Removed dependency `sphinx_static_assets → launcher` (function-level, upward, private `_parse`) and `→ common.launcher_command` | — | — | — |
| Test-side: `module_reads` (factored out of `private_uses`), `_retired_by_module`, `retired_owner_violations` (S6), `_QUALIFIER`, `_RETIRED_IN_MODULE` | architecture check h | qualified retired entry `module::name` (below); S6: an entry whose module is gone fails instead of enforcing nothing | `private_uses` already resolved module aliases/dotted reads/`getattr` keys; factored so check h reuses it |
| Test-side: `resource_preparation_configs` (`test_watcher.py`) | source check | review S3: `run_live`'s preparation runs only deep in a live session; same approach as the existing `startup_publication_order` | no runnable seam reaches the `prepare` closure without a whole session |

No new module, class, enum, protocol, switch, persisted field or recovery mechanism.
Switches: none (`os.environ` is read only in `sphinx_static_assets.main`, the standalone entry point, through
`from_environment`, as `configure()` did through the launcher).

### Why the retired-symbol entry is qualified

Check h matched bare names in every production module. `configure` is a generic name (logging, Sphinx and
other library APIs); a bare entry would forbid it repository-wide, which is not what was retired. The key
`resources.sphinx_static_assets::configure` uses the `module::name` form of RENAMES/LOCKS/GIT_EXCEPTIONS. It
fails: a definition or use of the name inside that module; `from resources.sphinx_static_assets import configure`
anywhere; `alias.configure`, `resources.sphinx_static_assets.configure`, `getattr(alias, 'configure')`
elsewhere; and (S6) the entry itself when its module is no longer in the graph. Not flagged: an unrelated
`configure` elsewhere. Not detectable (documented in the check's "Not detectable here" list, review N4): a read
through a computed receiver such as `importlib.import_module("resources.sphinx_static_assets").configure`.
`RETIRED_SYMBOLS_FLOOR` 14 → 15.

## §3 / §3a Nothing superseded left behind; code-retirement audit

Inspected the change and the affected modules (`sphinx_static_assets`, `managed_command`, `watcher.run_live`,
`build_config` construction section, the test files) for every item of the 00:05 list:

- superseded implementation: `configure()` deleted; no wrapper, alias or fallback kept.
- deprecated names/switches: none left; `LauncherCommand` import (only used by `configure`) removed.
- obsolete paths: `prepare_actual(values=None)` → `configure` branch removed.
- forwarding wrappers: none added (`derive` guards and rebuilds).
- unused imports/parameters/variables: `values` parameter removed; `_ROOT`/`_COMPOSITION` removed with the
  SCC-4 baseline; three pre-existing unused imports in `test_sphinx_static_assets.py` and two duplicated local
  `SimpleNamespace` imports removed; a function-level `session` import in `main` folded into the existing
  top-level import of that module. pyflakes clean on all changed files.
- debugging, experimental harnesses, mutation code, commented-out code, hard-coded paths: none (mutant script
  in the scratchpad only).
- tests of retired implementations: none existed for `configure()`.
- duplicate fixtures: the equivalence class builds its own tiny project; no existing fixture offers a
  launcher-resolvable project root.
- obsolete documentation: `from_inputs` docstring corrected (S5: every constructor ends there; `derive` added
  to the list). Dated analysis docs (`report-cycles-ab537aa5.md` C10, `d1/scope.md`) are records, left.

Retirement summary (SKILL §3a, seven fields):

```
Introduced:        MultiLanguageBuildConfig.derive (same stored inputs with plain overrides; refuses option
                   records, captures, unknown names and an empty or foreign language list); the
                   wrong-repository refusal at the entry of prepare_actual (WRONG_REPOSITORY); BUILD_LOCAL (the
                   `build --local` policy, one place); config parameter of prepare_actual/run_native; qualified
                   RETIRED_SYMBOLS key form module::name, failing when its module is gone.
Superseded:        resources.sphinx_static_assets.configure (launcher CLI re-parse + re-resolve inside
                   resources, cycle edge C10); prepare_actual's values parameter and its configure() fallback.
Removed:           configure(); the sphinx_static_assets -> launcher import (and _parse use); the
                   common.launcher_command import; baselines ALLOWED_FEEDBACK_EDGES[sphinx_static_assets ->
                   launcher], LAYER_BASELINE[sphinx_static_assets -> launcher], PRIVATE_BASELINE[_parse], the
                   five SCC-4 CYCLE_EDGES (and _COMPOSITION/_ROOT); three unused test imports; the stale
                   "only constructor path" sentence of from_inputs.
Remains, and why:  run_native keeps only the HTML-builder check (derive sets root, languages and policies;
                   the builder is the caller's); main() resolves once via from_environment (entry point).
Temporary or experimental code remaining: none.
Permanent behavioural coverage preserved: yes; nothing tested configure() directly. New: worker-configuration
                   equivalence vs the launcher's `build --local` resolution, --local sensitivity control,
                   CLI-only options, main(), derive contract (languages, plain inputs, TEST_MODE default),
                   builder refusal, prepare_actual's wrong-repository refusal, per-language Sphinx-value keys,
                   callers pass their resolved configuration (run_managed, run_live), architecture plants
                   (qualified retired symbol, missing qualified owner, resources->launcher).
Unnecessary complexity or duplication: none; the duplicated values={...} expression of both callers and the
                   duplicated live/no_intersphinx policy are gone.
```

## §4 Validation

| Check | Result | Evidence |
|---|---|---|
| Architecture report | 129 modules, 431 → 429 runtime edges, 326 → 325 top-level; runtime SCCs [2, 14, 4] → [2, 14]; private uses 29 (24 names) → 28 (23); no PROBLEM | `report-before.txt`, `full.txt` |
| Architecture tests | 38 passed (35 at base + 3 negative controls) | `full.txt` |
| Focused (development only, SKILL §4/SK-1) | resources, livehtml, build_config, architecture, environment_git_startup: 397 passed, 1 skipped | this session |
| Protection-off mutants, disposable worktree `/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c5b/mutwt2` (detached f75f32827 + the final `patch.patch`, diff byte-identical before and after) | 17/17 killed (own M1–M10, S1, S2, S6; reviewer's R1, R2, R6, R9) | `mutants.py`, `mutants.txt` |
| pyflakes (changed files) | clean | `full.txt`, `static.txt` |
| Pyright (changed files; base worktree `…/c5b/basewt2` vs `…/c5b/mutwt2`) | production: 0 new errors; tests: 107 → 116, the 9 new all in `test_sphinx_static_assets.py`, `reportMissingImports`/unknown import symbol of its `sys.path`-inserted `tools` imports (same class as at base) | `pyright-summary.txt` |
| Full suite (qualification command, patch sha256 4a7e1735c6a01329) | 1527 passed, 2 skipped, 48 subtests; collected 1529 = passed + skipped; architecture 38 passed; pyflakes clean; report: SCCs [2, 14], 429 runtime edges, no PROBLEM | `full.txt` |
| Real cold LiveHTML start (auditor R44-1, owner 21:32 item 4): `liveall` en/vi/fr, disposable Reduced Manual copy `…/c5b/rm` (synced with the patch, cold, since moved to the trash) | ready in 26.74 s; 1 resolution in the session; `prepare_actual` once, receiving the session's configuration (fingerprint ca09a9446195 = the session's snapshot); 0 resolutions during it; each of the 3 workers read the session's configuration derived for its scratch (byte-equal to `derive(...)`; only `build_root`/`live`, and `locale_dirs` in the Sphinx values, differ); index pages 200 in all 3 languages; stop rc 0, exit 0, no traceback, no stray process | `live-start/SUMMARY.md` |

Mutants: M1 `BUILD_LOCAL` with `no_intersphinx` False; M2 `BUILD_LOCAL` with `live` True; M3 `run_native` keeps
the caller's `build_root`; M4 `prepare_actual` refusal off; M5 builder check off; M6 `derive` accepts a foreign
language; M7 `main` without `BUILD_LOCAL`; M8 `configure` defined again; M9 resources imports the launcher
again; M10 qualified matching off; S1 `derive` accepts None/empty languages; S2 `derive` accepts any override;
S6 missing qualified owner not reported; R1 `run_managed` passes None; R2 `run_live` passes None; R6 no
TEST_MODE default in `_from_stored_inputs`; R9 every language keyed from English. All killed.

## §5 Independent review

`cp8/review-c5b.md`: accept after fixes, no blocking finding. S1–S6 fixed and tested (finding → correction →
test); N4, N6, N7 acted on; N1, N2, N3, N5 are notes with no change required (N1 recorded under limitations).

## §7 Report

```
Production lines added / removed:  +87 / -39 physical, net +48:
                                     common/build_config.py          +44 / -4   net +40 (derive 31 incl. 14
                                                                                docstring lines; _NOT_DERIVABLE 5;
                                                                                _from_stored_inputs header 4;
                                                                                from_inputs docstring +1)
                                     resources/sphinx_static_assets  +40 / -31  net +9
                                     resources/managed_command.py    +2 / -2    net 0
                                     livehtml/watcher.py             +1 / -2    net -1
                                   build_config grows by 40 lines (22 at auditor round 42; +18 for the review's
                                   S1/S2 refusals and the S5 docstring). It is on the oversized list; record
                                   construction belongs to this owner. The watcher shrinks by 1.
                                   Tests: +322 / -41 (net +281). Whole C5b: +409 / -80 physical, net +329.
New modules / classes / functions: 0 / 0 / 1 public method (derive) + 1 factored private classmethod
New internal dependencies:         none new (sphinx_static_assets -> common.build_config already existed)
Cycle change:                      3 SCCs [2,14,4] -> 2 SCCs [2,14]; SCC-4 gone
New configuration switches:        none
Superseded implementations retired: sphinx_static_assets.configure
Test coverage change:              +15 test items (+16 subtests): architecture 3, sphinx_static_assets 10,
                                   test_watcher 2; existing tests strengthened (run_managed fakes assert the
                                   received configuration); 0 removed, 0 transferred
Validation:                        see §4 and full.txt
Independent review:                cp8/review-c5b.md, accept after fixes; S1-S6 fixed
Remaining limitations:             a scratch snapshot carries the caller's CLI-only server/jobs values
                                   (--port/--no-open/--serve-opts/--jobs), which configure() re-read from the
                                   environment; Sphinx values identical (tested), not read by the worker
                                   (review N1), file disposable. In a live session derive reuses the PO stats
                                   from session start (review N2; the worker reads neither).
```

## Notes for the Conductor

- Refusal placement (auditor R42-1): one owner, `prepare_actual`; caller copies and their tests removed.
- `run_native` keeps only the builder check (R42-2).
- The earlier worktrees `…/c5b/mutwt` and `…/c5b/basewt` were gone when this round started (removed outside this
  agent); new ones `…/c5b/mutwt2`, `…/c5b/basewt2` are registered and left for you to remove.
- Near miss, no effect: because `mutwt` was gone, one `cd …/mutwt && git apply -R mutwt-old.patch` ran its
  `git apply -R` in the main checkout. git apply is atomic and the old patch did not apply there, so nothing
  changed. The main-checkout diff of the C5b files was compared byte-for-byte with `patch.patch` right after
  (identical), and `defaults.rst`/the PO copy are unchanged. Later commands use `git -C <worktree>`.
