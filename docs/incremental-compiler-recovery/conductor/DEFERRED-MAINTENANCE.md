# Deferred maintenance ledger (CP8 scope freeze, owner 13:03 and 13:07, 2026-12-20)

These items are non-blocking. They do not threaten correctness, data integrity, recovery, security or any existing acceptance requirement. Under the owner's 13:07 decision they are **not reactivated during CP8 or CP6 unless they demonstrably block an existing acceptance requirement**.

Each entry gives its source and why it is safe to defer.

## Deferred CP8 work items (owner-approved 13:07)

| Item | Scope deferred | Condition attached by the owner |
|---|---|---|
| C5f | Move `LanguageRenders` out of `watcher.py`; `run_live` aliases; `ServeOption` single definition; startup-order unit tests | PRIME_GAP must not compromise rendering eligibility, correctness or latency acceptance. This is checked at S2/S4 with the existing measurements. |
| C5g | `prewarmed_sphinx` consolidation P1–P12 | C5g2 (retire the warm-native writer and background Find) stays **mandatory** in M4. |
| C5i | Declaration overhead, single-file enums, `getattr(x, Enum.M.value)` patterns, small duplicates | Cosmetic only. |
| C5j | `incremental_compiler` ↔ `smart_mo_compile` private names | The remaining private API exceptions are **documented** (M10). Any correctness, recovery or durability defect stays mandatory. |
| C6 | Test-helper consolidation; separating benchmarks, faults and diagnostics | Permanent behavioural coverage and unique qualification evidence are preserved. |

## Deferred findings

| ID | Source | Finding | Why non-blocking |
|---|---|---|---|
| R81-3 | auditor round 81 | On a repeated signal during shutdown, log one WARNING that names the step being waited on and says SIGKILL forces it | Diagnostic only; the bound is documented |
| R81-4 | auditor round 81 | Precise type for the previous-handlers dict | Typing only |
| R82-3 | auditor round 82 | Repeated-signal cells beyond the rendering phase | Rendering is the longest phase and is covered |
| R78-1 | auditor round 78 | LOG-CHK architecture timing taken in measure mode | Indicative figure only; LG-1 covers end-to-end |
| R78-3 | auditor round 78 | `check_prints` resolves `manual/conf.py` under its own repository, not the scanned root (private `.cursor` tool) | Results are identical while both trees share conf |
| LOG-CHK N4 | L3b review N5 | `test_runs_quickly` is sensitive to machine load | Mitigated by the serialised runner; stated as a known limitation at S2 |
| F2-2 | F2 review | The `server_close` pool shutdown is untested | Predates F2 |
| C5e-2-F1 | C5e-2 control C8 | The renderer's `MAX_PROOF_BYTES` bound is untested (needs a native fixture over 256 KiB) | Predates C5e-2; the bound is unchanged |
| R84-1 | auditor 13:10 | The `.stage7-search-sections.json` name is defined twice (`heading_cache`, `warm_start`) | Same value; a duplication, not a defect |
| L3c-3 N2, N4 | L3c-3 review | One stage per operation is not pinned by a test; an override's abandoned stage is swept only on that language's next override | Harmless; no data at risk |
| C5h N4, N5 | C5h review | A missing destination's error type moved; the profile phase was renamed | No caller depends on either |
| L3g N1, N2 | L3g review | Duplicate WARNING on the exception path untested; the WARNING repeats once per retry | Bounded |
| L3e S-4..S-6 | L3e review | Recorded in the review | Non-blocking per review |
| RET-5 | C3f | The `/Volumes` default in `test_mihr_markers.py:20` should become environment-only | Test portability |
| LOG-NOTE-1 | C5e-1 review | `document_removals` still has a `print("MANAGED retired documents …")` | Already counted as WARN by check_prints; it is an output line |
| C5e-2-R2 | C5e-2 review SF2 | Known enforcement gap: the retired-module check only catches imports of a missing module, so a re-created `livehtml/fragments.py` imported by `serving` passes every check. Owner: Conductor. | Same class as C8; the move itself is verified byte-identical |
| C5e-2-N1 | C5e-2 review N1 | `serving_call`'s timeout, reply bound and limit value are untested (mutants R7, R8 and R10 survive) | Predates C5e-2; the code was moved unchanged |
| C5e-2-N3 | C5e-2 review N3 | The `common` import in `watcher.py:36` sits among the `livehtml` imports | Style only |
| UP-1 | Deferred lane, C6-g Pyright baseline | `tools/check_source/check_images.py:91` calls the undefined `sort(img_files_set)`, so it raises NameError whenever two image names differ only in case | This is Blender's upstream maintenance script, identical to main and not on any build path. Do not modify it here; report it upstream. |
| D2-N1 | D-2 review round 2 | When the settle wait times out, the pool is stopped with no log record, so the `limit=1` attack resets the shared pool silently. One WARNING in `_stop_stalled_pool` would cover both timeout paths. | The bound holds and no worker spins on. This is a diagnostic gap, not an availability gap. |
| D2-N2 | D-2 review round 2 | Closing or garbage-collecting an abandoned search blocks for up to the remaining bound | `serve_docs` always reads every batch to the end. Future callers should be aware of it. |
| D2-N3 | D-2 reviews | Under the `fork` start method, terminate joins with no timeout while holding the lock. Each timeout is logged at ERROR with a traceback, which can flood the log. | Python 3.14 uses spawn on macOS and forkserver on Linux. Rate-limiting belongs in `serve_docs`, which M2 and M4 also change. |
| M4-F9 | M4 record, D2 | The children read `BF_LIVEHTML_MIHR` directly (3 sites) instead of through `ManagedBuildOptions` | Routing it through `ManagedBuildOptions` would need `BF_MANAGED_BUILD` in about 10 MIHR test files and would switch on the managed-root check there. The protocol is unchanged. |
| M4-D3 | M4 record, D3 | `ServingState(dom=False)` becomes test-only | About 25 tests would need porting. `serving.py` is also changed by F1 and C5d. |
| M4-D4 | M4 record, D4 / plan §C5c | "Routing takes the resolved layout" | Not a switch. This is a structural refinement. |
| C5d-F1 | C5d review | With both cycle catalogues empty, three branches of `cycle_violations` (`test_architecture.py` ~865/878/882) have no live negative control | The catalogues are empty and their ceilings are 0, so any cycle fails check a outright |
| C5d-F2 | C5d review | Mutants X4, X5, X7 and X8 in `reopen_pending`/`acknowledge_pending` survive (the fragment-base drop, the final validations, the check order) | Predates C5d, and base and patch behave identically. Pure-function tests are now cheap to add |
| C5d-F3 | C5d review | The pure model reads `RenderTicket` by duck typing | Intentional: an import would point upward |
| C5d-F4 | C5d review | The K4 wording in `pre-commit-review.md` should read "equivalent for `str` inputs" | Record wording only |
| RC6-N1 | RC-6 r3 review | The probe guard cannot see hard links: a hard-linked probe inside a clone would edit the file outside. Optional fix: refuse `st_nlink > 1` | Only if the clone is made with hard links; the APFS clones used are copy-on-write |
| RC6-N2 | RC-6 r3 review | The guard accepts a relative root, or this checkout itself, as the root when a probe is set | No worse than the opted-in default |
| RC6-N3 | RC-6 r3 review | A probe that does not exist fails only after two builds; a link swap between check and write is possible | Operator-only |
| F1-R3-F2 | F1 r3 review | Stopped-step frames are cleared only on the `except Exception` path; elsewhere they live until `run_live` returns (a cycle collected by GC, no descriptors held). Optional `stopped_steps.clear()` in the outer `finally` | No observable effect |
| M4A-F3 | M4-a review | A stage alias set alone now silently starts unmanaged LiveHTML | By design; a warning would need to read a retired name, which check g forbids |
| M4B-N2 | M4-b author | After the fold, the non-compact DeferredCache projection path is reached only by tests without MIHR: a retirement candidate | Reassess after M4 |
| C5J-r2-N1 | C5j-b r2 review | No test pins the wording of check c's failure message | It is shown only on failure |
| C5J-r2-N3 | C5j-b r2 review | The "No growth" bullet in C5J §7 still describes the second test as covering only the Group B/C and search entries | Record wording |
| C5J-A | C5j lane | The three Group A forwarders are retired after M4-b; the consumer inventory is kept | `incremental_compiler.py` is an M4-b file | **Resolved: d6c8b9259 (P176).**
| C5I-H-N1 | C5i-h review | A legacy cache fixture keyed by members, generated from `b78a2c8f8~1` | Optional |
| M4B-N5 | M4-b Q2/Q5 (auditor rule) | In the native lane, a Ctrl-C that kills a running search-index child is logged at ERROR as "Search index failed"; it should be logged as a stop, at WARNING | Exit is 0 and nothing is acknowledged or published (F1 L11 case c). This predates M4-b |
| M4B-NB1 | M4-b review | No test pins `render_lock` around `build_compiled_index`, now the only path | Mutant R5 also survives on base |
| M4B-NB2 | M4-b review | Nothing pins that a non-MIHR index child that failed counts as a failure rather than as superseded | Mutant R7 also survives on base |
| M4B-NB3 | M4-b review | No test reaches the `prewarmed_sphinx._child` fallback (`return _FAILED`) | Also survives on base |
| M4B-NB5 | M4-b review | `soak.py` `Soak.stop()` should record the watcher's exit status | Harness |
| M4B-N3 | M4-b author | `write_index` could use `durability.replace_file` | Reassess |
| M4B-DOC | M4-b author | STAGE7 and GIT_COMPACT are still listed as "documented" switches | M10 docs reconciliation. **Resolved by M10:** both are on a "Retired switches" line in `cp8-analysis/report-switches.md` §5. No production code reads either one, and check g now refuses them. |
| M10-D1 | M10 review | The `tools/launcher.py:549` docstring says `BF_BUILD_ROOT`; the code reads `BUILDDIR` (`constants.py:156`) | Code change; lane |
| M10-D2 | M10 review | The `> 40` documented-switch assertion (`test_architecture.py:1754`) has a margin of 2 after M10; pin the expected set instead | Test lane |
| R103-1-G | Conductor build-lock self-deadlock (19:43–20:21 UTC; auditor R103-1, -3, -4, -5) | Re-entry guard in scratch `lock.zsh` (sha256 68bf34be…). The holder exports `CP8_LOCK_HELD`. A nested acquire exits 97 at once, but only when the marker's pid is alive and is the recorded owner; a stale or foreign marker is reported and dropped. Release unsets the marker. `test-reentry.zsh` covers 5 cases. The mirror is `tests/project_files/cp8-lock/` | DONE; pending independent review |

| C5J-A2-N1 | c5j-a2 review | `test_profile_patch_targets` silently skips a project target written in a shape it does not recognise (`endswith` inside an `or`). Add a completeness check | Test lane |
| C5J-A2-N2 | c5j-a2 review | One test depends on Sphinx's private `_file_checksum_inner`, so a Sphinx upgrade that renames it fails the test loudly | Watch on Sphinx upgrade |
| F1-R104-N1 | R104-3 re-run | After a prewarmed-worker timeout during a stop, the native fallback raises `FileNotFoundError` in `serving_call(NATIVE_BEGIN)` because the serving endpoint is gone. The batch still fails and nothing is acknowledged; log it as a stop, not as a traceback | Lane |
| C6E-N5 | c6-e r3 review | The `fresh_interpreter` + `xfail` refusal (UsageError) stops the whole collection, even when the offending test is deselected. Check it after deselection, or give only that test a collection error | Test lane |
| C5J-A2-N1-R | c5j-a2-n1 review | Two shapes still pass the completeness check silently: an attribute file test (`code.co_filename.endswith`) inside `or`, and a file named with `==`. Neither occurs today | Test lane |
| C6E-N5-R | c6e-n5 review | Under `-n 2`, a selected xfail + fresh_interpreter offender exits 3 ("no tests ran"), and the refusal text was not captured in the output | Test lane |
| MIHR-NAMING | M11 N3 hand inspection | The private Git store (`LiveSnapshots`, `MihrRepository`) logs `MIHR durable acknowledgement` / `MIHR repository …` even when MIHR compilation is off, which misleads operators reading native logs. A rename is the owner's call (13:25) | Owner |
| M7-V9-N1..N3 | M7 cleanup v9 review | N1: lsof escapes `\` in its output, so a D containing a backslash would miss cwd matches. N2: the two-scan pid rule misses a leftover that respawns in under 3 s. N3: after a timeout, the wait for a kill is unbounded for a child in an uninterruptible syscall (`-b` mitigates this). None affects M7 | M7 driver |
