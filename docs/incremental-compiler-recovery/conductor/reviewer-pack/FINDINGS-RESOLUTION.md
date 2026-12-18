# Resolution of the independent standards audit of `11d69a198`

**Baseline.** The independent audit of 2026-12-18
(`audits/standards-audit-2026-12-18.md` in the project files) is the
authoritative review of the committed state at `11d69a198`. The owner
accepted it as the baseline for later reviews. This file does not grade the
code again. For each finding it records what changed, which test now guards
it, and the commit that resolves it. "Resolving commit" is the commit that
adds this file (LEDGER P47); its SHA is reported in the project thread and
recorded in `../LEDGER.md`.

**What this is.** It is the implementer's account. It is not an independent
review. The independent audit should verify each row against the source.
A finding counts as resolved only once the code changed. A finding that is
only recorded as technical debt stays **Open**.

**Scope.** The audit covered `0bc846605` to `11d69a198`. This correction also
includes per-document fallback increment 2, which the audit did not see. It
sits behind `BF_LIVEHTML_MIHR_PARTITION` (off by default) and has unit tests
(`tests/translations/test_mihr_partition.py`). It has **not** been qualified on
the Reduced Manual yet, because no page in the workload was refused (see
"Open"). It needs its own independent review.

**Commit `14c6cff4a`.** The owner pushed this commit at 11:37 UTC, while the
correction was in progress. It contains part of the correction's test changes
(renamed helpers, the partition tests) without the matching `tools/` changes,
so the tests at `14c6cff4a` do not pass against its own tools. The resolving
commit completes them.

## Findings and corrections

| Audit finding | Correction | Guarding test | Status |
|---|---|---|---|
| **Rule 2(a)**: two Git command builders (`environment_git.py:132`, `mihr_repository.py:104`) | One builder, `git_commands.run_git` (moved to its own module at the owner's request, P48). It runs with a sanitized environment and `GIT_CONFIG`, always has a timeout, and raises on failure. `EnvironmentGit._git`, `MihrRepository._git`, `MihrRepository.initialize` and the legacy migration's ref listing all call it. TD-3 is closed | All Git-backed tests: `test_environment_git*.py`, `test_mihr_repository.py`, `test_mihr_multidoc_native.py`, `test_mihr_authoritative_faults.py` | Resolved |
| **Rule 2(b)**: lock-file safety written twice | `private_git.owned_lock` (O_NOFOLLOW, regular file, owner, no group or other bits, `timed_flock`) is used by both `MihrRepository.locked`/`maintenance` and `EnvironmentGit._locked` | `test_environment_git.py` (unsafe lock and link cases), `test_mihr_repository.py` | Resolved |
| **Rule 2(c)**: the language check written twice | `mihr_repository.valid_language` is the only check. `EnvironmentGit.__init__` and every `MihrRepository` method call it (`MihrRepository._language` was removed) | `test_mihr_repository.py::test_paths_must_stay_inside_the_checkout` (`'VI'` refused) | Resolved |
| **Rule 2(d)**: the build key recomputed | `EnvironmentGit` calls `build_key()`. Both keys use `private_git.short_key` | `test_mihr_repository.py`, `test_source_snapshots.py::test_live_snapshots_qualify_published_refs_by_build` | Resolved |
| **Rule 2(e)**: parent validation in both constructors | `EnvironmentGit` opens `MihrRepository` first, and the repository validates the parent against the checkout. `EnvironmentGit` checks only the build root, which is its own concern | `test_environment_git.py` (parent inside the checkout or the build root refused) | Resolved |
| **Rule 2(f)**: `count-objects -v` parsed three times | One `_objects()` parser. `_loose()` and `compact` use it | `test_mihr_repository.py::test_compaction_packs_every_language` | Resolved |
| **Rule 2(g)**: two timeouts, 90 s and 120 s | One `private_git.GIT_TIMEOUT_SECONDS` (120 s). The compaction test imports it from there | `test_environment_git_compaction.py` | Resolved |
| **Rule 10**: two owners of object-store maintenance; `retain` ran `repack -a -d` and deleted the multi-pack index written by `MihrRepository.compact` | `MihrRepository` is the only component that packs, merges, indexes or deletes objects: `compact`, `merge_small_packs`, `refresh_pack_index`, `remove_stale_temporaries` and `collect_unreachable`. `EnvironmentGit.retain`, `compact` and `maintain` keep only their policy (which pins to keep, and the thresholds), retire their own refs, then delegate. `collect_unreachable` writes the multi-pack index with the new pack, so the index is never deleted and never names removed packs. Design: `../MIHR-REPOSITORY.md` §9.2 | `test_environment_git_retention.py` (`multi-pack-index verify` after retention; SIGKILL before and after the owner's repack); `test_mihr_multidoc_native.py::test_interrupted_materialization_and_pack_maintenance_leave_pin_recoverable[maintenance]` (interrupts the owner's index write) | Resolved. Whether this lowers the startup retention cost has **not been measured** yet |
| **Rule 1**: `reconcile_generation` at 213 lines | Split into named steps: `_declined`, `classify_documents`, `_plan`, `_staging_directory`, `_one_device`, `_prepare_documents`, `_refuse_find_scope`, `_decline_refused`, `_begin_partition`, `_publish_to_serving`, `_stage_index`, `_stage_environment`, `_publish_files`, `_bounded_pool`, `_publish_generation`, `_mirror_environment`, `_mark_completed` and `_report_timings`. `reconcile_generation` is now 50 code lines. It only orders these steps, but it is still above the ~40-line guide | The whole suite (365 tests), including every multi-document, authoritative and fault-injection test | Resolved for the split. The length is above the guide, and that is stated here, not hidden |
| **Rule 14**: work wasted when fallback cannot apply | `partition_possible()` is decided before any page is bound or prepared. Without it, the first unbound or stale page declines the generation (`classify_documents` returns `None`), and the first page that MIHR cannot render raises at once (`_prepare_documents`). That is the behaviour before `11d69a198` | `test_mihr_multidoc_native.py::test_mixed_generation_stages_without_publishing_before_native_fallback` (no partition line, so no classification continues); `test_mihr_partition.py::test_partition_switch_off_keeps_whole_native` | Resolved |
| **Rule 6 / disagreement 5**: `RuntimeError` reduced to a string, then re-raised as a new `RuntimeError` | The original exception is kept (`_Prepared.failures`) and re-raised as the same object, with its type and traceback. A Find-scope refusal has no exception and raises `RuntimeError(REFUSED_FIND_SCOPE)` as before | `test_mihr_partition.py::test_a_declined_refusal_raises_the_original_exception` (same object, and the traceback contains the raising frame) | Resolved |
| **Rule 15**: comment "same outcome as before" overstated | Removed. The behaviour is now the same as before (see rule 14), and the docstrings of `partition_possible`, `classify_documents` and `_prepare_documents` describe it | As rule 14 | Resolved |
| **Rule 3(a)**: dead `_locked(create=)` | Removed, together with the `bootstrap` argument | Suite | Resolved |
| **Rule 3(b)**: `_migrate_legacy` is a compatibility shim with no recorded approval | Owner decision (2026-12-18 11:30 UTC): keep it as a documented transitional mechanism. The decision, why it exists and the removal condition are in `../MIHR-REPOSITORY.md` §9.1, the constants' comment and the method docstring. Remove the method, `LEGACY_HEAD`, `LEGACY_PIN` and their tests together once no supported installation has a `<build dir>/<lang>.git` store and the owner approves | `test_environment_git_retention.py` (migration, and an interrupted migration) | Resolved by the owner's approval. The removal is pending its condition |
| **Rule 4 / disagreement 7**: magic values `[:16]`, `{16}`, `'pin-'`, `0o077`, `0o600` | `KEY_LENGTH`, `KEY`, `short_key`, `PRIVATE_BITS` and `PRIVATE_FILE_MODE` are in `private_git.py`. `PIN` is in `environment_git.py`. No literal remains in the three Git modules | Suite | Resolved |
| **Rule 5**: missing type hints in dc56019's `source_snapshots.py` and on `reconcile_generation`; shared helpers with private names and no docstrings | `source_paths`, `catalogue_path`, `LiveSnapshots.__init__` (config, repository, log), `begin` and `published` have hints, with the config type under `TYPE_CHECKING`. `reconcile_generation`, `classify_documents`, `NativeIndexUpdate.exclude`, `MultiDocumentProof.restrict` and `acknowledge_partition` have hints. The shared helpers are public and documented: `canonical_json`, `file_identity`, `fsync_path`, `owned_directory`, `create_owned_parents`, `sanitized_git_env`, `short_key`, `owned_lock`, `run_git` | `pyflakes` clean on the changed files; `data/standards-scan-after.txt` | Resolved for the code in the audit's scope. Older modules this work only touched still lack hints. They are listed under "Open" |
| **Rule 16**: `thread.join()` without a timeout; no `LiveSnapshots` concurrency test | `join(timeout=THREAD_TIMEOUT_SECONDS)` plus `assert not thread.is_alive()`. New test `test_live_snapshots_record_languages_concurrently_with_saves_and_compaction`: two sessions record vi and fr at the same time while catalogues change and compaction runs. It checks that every published snapshot is the last one captured, there are no errors or failure lines, and `fsck` is clean | `tests/translations/test_mihr_repository.py`, `tests/livehtml/test_source_snapshots.py` | Resolved |
| **Rule 19**: `write_text` without `encoding=` | `encoding='utf-8'` in `test_mihr_repository.py` and `test_source_snapshots.py` | — | Resolved for those files |
| **Rule 17 / disagreement 8**: sleeps | `maintenance_interrupt.py` now waits on the process (`process.wait(timeout=…)`) instead of polling, and `KILL_POLL_SECONDS` is gone | `maintenance-interrupt.json` of the live10 soak | Partly resolved. See "Open" |
| **Rule 11**: components build their own `MihrRepository` | Not changed. `LiveSnapshots` accepts a repository, but the watcher does not pass one. `EnvironmentGit` always opens its own handle. A handle holds only paths, and every lock is a file lock, so this is not a correctness problem. It still breaks the composition-root rule | — | **Open** (TD-5) |
| **Disagreement 6 / rule 13**: the report said sessions run 3 had no lock wait of 10 ms or more | That was false. `data/sessions3/repository-sessions.json` records `.mihr.init.lock` exclusive at 30.9 ms (session 1-first) and `.mihr.lock` shared at 12.4 ms (session 3). Corrected in `STANDARDS-COMPLIANCE.md` (errata) | — | Resolved (report) |
| **Disagreements 1–4**: the report's scope skipped dc56019; rule 9, D3 and rule 2 overstated | Corrected in `STANDARDS-COMPLIANCE.md` (errata). This file now covers every implementation commit from `0bc846605` | — | Resolved (report) |
| **Benchmarks**: four warm-up rounds stated; the restore rounds not mentioned; live3b's empty retention-kill file | `BENCHMARKS.md`: six warm-up rows (four concurrent, two single: 9100 and 9101); the single-language n = 4 includes the restore rounds 30 and 31; the retention-kill check holds for live7, live8 and live9 only, not live3b | — | Resolved (report) |

## Found while correcting

| Finding | Correction | Guarding check | Status |
|---|---|---|---|
| `11d69a198` broke `tests/conductor/oracle_check.py`: `soak.py --native` reads `opts.native`, and the oracle builds its own options without it (`AttributeError`) | `oracle_check.py` sets `native=False` (the oracle compares MIHR with a conventional build) | live10 oracles, below | Resolved |

## Qualification of the corrections (Reduced Manual, measured)

- **Tests:** `pytest -n 6` over `tests/translations`, `tests/livehtml` and
  `tests/conductor`: 365 passed.
- **live10 soak** (`data/live10/`): 30 rounds, concurrent vi 482 / 547 ms and fr
  471 / 547 ms (median / P95), 0 native saves. That is within run-to-run noise
  of live9 (461 / 539, 462 / 564). Pages were identical across the restart
  apart from process ids. Native rollback with Git disabled: no targets out of
  date, pins and guards cleared. Retention killed at 20, 50, 80 and 95 % of
  its run recovered the exact pinned environment for vi and fr, now through the
  repository's own `collect_unreachable`. Both catalogue checksums were
  unchanged.
- **Oracles** (final code, `BF_LIVEHTML_MIHR_MARKERS=1`): bound and marker
  workloads `"ok": true`, 4 MIHR saves each. Page HTML and doctrees were
  byte-identical to a conventional build. A first rerun without the marker
  switch reported `ok` with 0 MIHR saves, so it proved nothing. It is kept as
  `oracle-*.no-marker-env` in the evidence folder and is not counted.
- **Not measured:** whether the single maintenance owner lowers startup
  retention cost. live10's retention (1.3 s, 31 pins) is not comparable with
  live9's (1.9 s, 62 pins, seeded history).

## Independent verification of `058b81649` and follow-up (P48)

The verification (`audits/standards-audit-verification-058b81649.md`) found
17 resolved, 3 partly resolved and 1 open (TD-5), plus four new issues.

| Verification item | Correction (P48) | Guarding test | Status |
|---|---|---|---|
| New 1: `reconcile_generation` returned `True`, `False` or the truthy string `'partial'` | `Reconciliation` enum (`DECLINED`, `PUBLISHED`, `PARTIAL`). The prewarmed child and the test worker compare members with `is` | `test_mihr_multidoc_native.py` (worker exits 84 / 75 / 0 by member), `test_mihr_partition.py` | Resolved |
| New 2: `run_git` named the work-tree path as the failed command | `run_git(..., work_tree=...)` takes the work tree as a parameter, and `args[0]` must be the subcommand (a leading option raises `ValueError`). The legacy fetch passes `protocol.file.allow` through `config=` | `test_mihr_repository.py::test_git_failures_name_the_subcommand` | Resolved |
| New 3: refusals mutated through a shared dict alias | `_prepare_documents` copies the classification's refusals into `_Prepared.refused`, and only that field is extended. `reconcile_generation` reads `prepared.refused` | Suite | Resolved |
| Rule 4 remainder: `0o700`, `0o022` | `PRIVATE_DIRECTORY_MODE`, `OTHERS_WRITE_BITS` (`private_git.py`) | Suite | Resolved |
| 3b: the owner's approval of the legacy migration could not be seen | The approval is quoted with its message id in `../MIHR-REPOSITORY.md` §9.1 | — | Resolved by citation. The verifier asked Hoang to confirm |
| New 4: increment 2 unreviewed (failure paths after `native_begin`) | Not changed here. It stays off by default and gets its own independent review once qualified | — | **Open** |
| Owner request: a separate file for Git commands | `tools/translations/git_commands.py` holds `run_git`, `sanitized_git_env`, `GIT_CONFIG` and `GIT_TIMEOUT_SECONDS`. `MihrRepository` and `EnvironmentGit` both use it, and `private_git.py` no longer builds Git commands | All Git-backed tests | Resolved |

## Open (not passed)

| Item | Why it is still open | Plan |
|---|---|---|
| TD-5: composition root (rule 11) | Passing one repository from the watcher and the prewarmed child to `LiveSnapshots` and `EnvironmentGit` touches `watcher.py` (TD-1) and the child protocol | Do it with the TD-1 decomposition, so that `watcher.py` gets no new responsibility |
| Sleeps (rule 17) | `test_environment_git_compaction.py:75` polls for Git's temporary pack file so that it can kill Git mid-write. No event exists for that file. `repository_sessions.py:121, 130` poll an external server's HTTP readiness and a quiet period in its log, each bounded by a deadline | Keep, with the reason recorded. They wait on another process's state, not on time |
| Function length (rule 1) | `reconcile_generation` 50, `acknowledge_multi_locked` 46, `run_sphinx` 56 (both predate P42), `EnvironmentGit._commit` 41 | `reconcile_generation`: it only orders named steps. The older two: comprehensive standards audit |
| Hints and docstrings in older modules this work only touched | `environment_authority.py` (11 functions), `mihr_multi_proof.py` (8 methods), `render_acknowledgement.run_sphinx` and `write_ticket`, `NativeIndexUpdate.add` and `stage`, and the CP-2 scripts `git_growth.py`, `git_policy.py` (also three `subprocess` calls without a timeout) and `mihr_fixture.py`. All predate P42 | Comprehensive standards audit. The scan output is in `data/standards-scan-after.txt` |
| TD-1, TD-2, TD-4 | Repository-wide (`watcher.py`, `build_config.py`, the `regex` and `debug_log` rules from the other project, the sandbox runner) | Comprehensive standards audit, as the owner directed |
| Per-document fallback increment 2 | Qualified for correctness on a lane with a page that is really refused (`interface/undo_redo`, 24 of 24 rounds partitioned, both oracles `"ok": true`; `BENCHMARKS.md`). Reruns (partition3) settled the P95 question (partition faster at median and P95 in both runs) and the oracle now compares Find (identical records) and counts partitioned rounds. Still open: a serving process that restarts after the eligible pages are on disk but before `native_commit` serves a mixed old/new generation from disk until native Sphinx finishes. The whole-native path has the same exposure while native writes, but here it opens earlier. Partition never runs in the Git-authoritative mode (`partition_possible`) | A test for the restart window or a fix that keeps the eligible pages out of the served directory until `native_commit`. Stays off by default until then |
| Find index on disk after an authoritative session | Holds older text than the served view (live13; served Find itself matches the conventional build). Restart behaviour against the lagging file not checked | CP6 (Find is in scope there): check restart and either keep the file current or document it as non-authoritative |
| Private cross-module names (owner rule, 11:30 UTC) | Imports of private names that predate this work and that this work extends: `mihr_multi_render.py` imports `_baseline_current`, `_index_terms`, `_pickle_doctree`, `_replace_leaves` (`mihr_authoritative`), `_versions` (`mihr_multi_proof`), `_previous_version`, `_version` (`mihr_reconciliation`), `_build_context` (`repeatable_builder`); `incremental_compiler.py` calls `compiler._read_cache`, `_partial_cache_inputs`, `_index_messages_by_id`, `_msgstr_of`, `_existing_shard_slugs`, `_build_msgid_to_docs`, `_is_effective_translation`, `_msgid_of` (`smart_mo_compile`) | Give each a documented public name in its owning module when that module is next changed; all of them by the comprehensive standards audit. New code adds none |
| `DeferredCache.persist` | 44 code lines and no hints after P49 added the copy decision | Split the projection install from the copy decision; comprehensive standards audit at the latest |
| Review of 91f0cd727: PO rule gaps (`po_shortcuts` non-atomic in-place write, `reduced_workloads` own parser, direct `dump_po` onto final files, P54 wording) | Atomic writes; `load_po` in `reduced_workloads` (identical output); P54 corrected | `test_po_shortcuts.py`, `test_po_io.py` | P56 |
| Review of 91f0cd727: no duplicate-entry test; no `render_settled` unit test | Added | `test_po_io.py::test_a_duplicate_identity_is_detected_where_load_po_merges_it_silently`, `test_render_settled.py` | P56 |
| Restart killed after the Git guard but before a pin: watcher exited ("Missing or invalid durable MIHR document state proof") | Fresh native environment renders without requesting the MIHR proof | `test_a_guard_without_a_pin_renders_pending_pages_from_a_fresh_environment` (fails without the fix) | P55 |
| Review of 94ff5ff9c: pin kind implicit; pending set and source revision not bound | Explicit `kind`; partial pins record `pending` and `sources`; validated in `receipt_pin` and `prepare_native` | `test_mihr_partial_pins.py` | P57 |
| Review of 94ff5ff9c: no pin between generations, so a kill or a second save in the partial window rebuilt the language (24–29 s) | Completed pin kept beside the partial pin; recovery falls back to it | `test_mihr_partial_pins.py` (second save, damaged, stale, kill before commit); run 7: 8.4–12.5 s, 0 rebuilds | P57 |
| Review of 94ff5ff9c: six scenarios untested | Unit tests for each, plus the live kill check | `test_mihr_partial_pins.py` | P57 |
| Review of 94ff5ff9c: per-save counts not reported | `soak.py` `work` field and summary | run 7 `summary.json` | P57 |
| Review of 91f0cd727: no negative control for the restart gate | Run without the gate: still consistent, so the check does not demonstrate the gate (recorded, not claimed) | `test_render_settled.py` | P57 |
| Review of 015cc5d1f: completed-pin recovery left the eligible pages from the abandoned partial environment | Those documents are made pending again and rendered natively from the completed environment | `test_mihr_partial_pins.py` (compares with a clean native build; 4 fail without the fix); run 8 | P58 |
| Review of 015cc5d1f: repeated-restart assertion passed on either check | Both checked | `test_restarting_twice_from_one_partial_pin…` | P58 |
| Review of 015cc5d1f / owner 17:19: no negative control where rendering cannot complete | Three fault kinds, gate on and off: startup stops before the gate in both lanes; the gate is unreachable from the renderer side in that lane (recorded as the result, not as a demonstration; corrected in P59: reachable with MIHR off) | `data/restart-gate`, `test_render_settled.py` | P58 |
| Review of 015cc5d1f / owner 17:19: seven measurements not separate | Store, Sphinx pickle and render-lock instrumentation; run 9 table | `BENCHMARKS.md` P58 | P58 |
| Review of 6fb3e49aa: the clean-native comparison would pass without the fix | Assert `y` is read and written again (environment record newer than the completed one, page rewritten); ablation: 3 of 4 cases fail without the fix | `test_mihr_partial_pins.py` | P59 |
| Review of 6fb3e49aa: gate reachable with MIHR off | Run 5 with MIHR off at restart: gate on refuses to serve, gate off serves pending pages | `data/restart-gate/run5` | P59 |
| Review of 6fb3e49aa: run 9 n = 14 included warm-ups | Restated with n = 10 | `BENCHMARKS.md` P58 | P59 |
