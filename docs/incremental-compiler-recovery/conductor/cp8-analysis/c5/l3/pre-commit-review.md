# CP8 C5 L3 (L3a): abandoned temporary state, one rule: pre-commit review

Base: c60669244 (L1 0eede759c, L2 4a17fe984 and their records committed). The architecture review,
`architecture-review.md`, was written before the code; the two decisions made while implementing are marked
in it: the new module `common.scratch`, and the creator retry in place of an owner-file rename.

## Files (explicit paths, `files.txt`)

Production:
- `tools/common/scratch.py` (new)
- `tools/livehtml/serving.py`
- `tools/livehtml/watcher.py`: **C3f file**, 15 lines in `run_live` only
- `tools/translations/prewarmed_sphinx.py`
- `tools/translations/mihr_repository.py`: **C3f file** (`mihr_*`)
- `tools/translations/environment_git.py`

Tests:
- `tests/test_common_scratch.py` (new, 11 functions, 12 tests)
- `tests/translations/test_environment_git_abandoned.py` (new, 7 tests)
- `tests/livehtml/test_live_session_ownership.py` (new, 2 tests; owner 04:01): a real `run_live` (validation, managed root, session lock, control folder, `run_child` = the real `launcher.run`) starts a real child that proves it holds the owner lock; negative control: the same child through `launcher.run` without the session descriptors holds nothing, and a check that a non-holding descriptor is reported as not holding. **Written during the quiet window; not yet run** (lint clean). Run it, and redo the full-tree run (expected 1566 collected), when the window ends.
- `tests/translations/test_environment_git_retention.py`: L1 tests migrated (R49-1)
- `tests/architecture/test_architecture.py`: **C3f file**. Two `LOCKS` entries move from `livehtml.serving` to
  `common.scratch`. The RETIRED lists are unchanged, because no retired symbol name was ever imported elsewhere.

Docs:
- `docs/incremental-compiler-recovery/conductor/MIHR-REPOSITORY.md` §9.2.

LEDGER is left to the Conductor.

## §2 justification: new module `tools/common/scratch.py`

**Responsibility.** Temporary state that a killed process leaves behind. A process may remove such state only
after proving two things:
- ownership: the item is ours;
- liveness: its creator is no longer running.

**Why it is necessary.** The owner's rule ("never by age or name alone") needs one liveness mechanism shared by
every owner whose temporaries outlive its locks. Two such owners exist now:
- Find native snapshots;
- the synchronized serving control socket (`/tmp/manual-view-*`, the leak).

L3b adds `.prewarmed-environment-*` (translations) and `.actual-static-*` (resources). The same rule also needs
one process probe, used by English edit stages and MIHR index copies.

**Why no existing owner can hold it:**
- `livehtml.serving`, the current holder of the flock code, is a `livehtml` module. `translations` and
  `resources` must not import it (layering §2: `translations` never imports `livehtml`). It would also have
  made the watcher depend on serving internals for a non-serving folder.
- `common.durability` is documented as "the one place where written data is forced to storage". Folder
  ownership and process liveness are a different concept, and the module has no lock or process code. Putting
  them there would make it a mixed-concept module.
- `translations.private_git` (`owned_lock`, `owned_directory`) is in `translations`, so `resources` and `common`
  could not use it.
- `resources.prepared_tree.lock` is the managed-root lock. It creates its file on open, which would "prove"
  ownership of a folder with no owner file, and it raises on contention.
- `prewarmed_sphinx._stage_owner_alive` is private to one renderer module.

**What moved, so nothing is duplicated:**
- serving's `NativeSnapshot` owner flock and `_cleanup_abandoned_snapshots`' flock probe;
- `_is_private_to_user` and `NATIVE_SNAPSHOT_OWNER`;
- `_stage_owner_alive`'s probe.

**Size.** 185 lines, standard library only, no import above `common`.

## §2 addition inventory

| Kind | Item | Why | Why not existing |
|---|---|---|---|
| Module | `common.scratch` | above | above |
| Class | `OwnedScratch` | owner-locked temporary folder, descriptor passable to children | moved from `NativeSnapshot` (which now uses it) |
| Function | `discard_abandoned_scratch` | the sweep | moved from `_cleanup_abandoned_snapshots` (now: managed-root check + call) |
| Function | `process_exists` | PID liveness | moved from `_stage_owner_alive` (now: name parse + call) |
| Constant | `SCRATCH_OWNER` (`.serving-owner`, unchanged name) | owner file | existing name kept so earlier `.find-native-*` leftovers stay recognised |
| Method | `MihrRepository._ref_locks` | walk for `refs/**.lock` | `_loose_refs` skips lock files by design |
| Constant | `_INDEX_COPY_NAME` | parse the creator PID | — |
| Method | `EnvironmentGit._language_refs`, `_pack_edge_folders`, `_discard_abandoned` | staging refs and pack-edge folders | `_language_refs` replaces `_pins` (one listing serves pins and staging); the static `_refs` lists the whole repository |
| Constants | `STAGING`, `ENVIRONMENT_PACK_PREFIX` | writer and remover share one name | were literals in `_commit` |
| Enum member | `RetentionMetric.ABANDONED_REMOVED` | report | — |
| Persisted | index copy name `.<lang>.<pid>-<random>.idx` | liveness | temporary; only the returned path is read |
| Internal deps | serving, watcher, prewarmed_sphinx, mihr_repository → `common.scratch` | downward | — |
| Switch | none | | |

## Architecture report (SCC check; `python3 tests/architecture/test_architecture.py`)

| | Modules | Runtime module edges | Top-level edges | Runtime SCCs | Private cross-module uses |
|---|---|---|---|---|---|
| Before (`arch/before.txt`, HEAD c60669244 worktree) | 129 | 429 | 325 | 2 (sizes 2 and 14) | 28 |
| After (`arch/after.txt`, working tree) | 130 | 433 | 329 | 2 (same members) | 28 |

The four new edges all point down to `common.scratch`:
- `livehtml.serving`;
- `livehtml.watcher`;
- `translations.prewarmed_sphinx`;
- `translations.mihr_repository`.

The edge `livehtml.serving` → `common.scratch` does not enter its SCC, because `common.scratch` imports only the
standard library. The only other report difference is the two lock sites, which moved to `common.scratch`.

## §3a code-retirement assessment

```
Introduced:   common.scratch (OwnedScratch, discard_abandoned_scratch, process_exists, SCRATCH_OWNER); the
              repository home sweeper extended (refs/**.lock and packed-refs.lock by the age rule, index copies
              by creator PID, .mihr-init-* stages); retain removes staging-* refs and .environment-pack-*
              folders under the exclusive lock and runs the sweeper first; the control-socket folder is an
              OwnedScratch whose owner descriptor goes to every child that may use the socket (run_child's
              children, the HTTP server, the prewarmed translation renderers), and every run_live start sweeps
              abandoned ones; 19 new permanent tests.
Superseded:   serving's own owner flock and abandoned-snapshot probe; _stage_owner_alive's os.kill probe;
              TemporaryDirectory for the control socket; and (R49-1) MihrRepository.pack_refs's own removal of an
              old packed-refs.lock (0eede759c): pack_refs now only skips while any packed-refs.lock is present,
              and only stale_temporaries removes one, under the same exclusive-lock and GIT_TIMEOUT_SECONDS rule.
              The removal now runs in the sweeper, not unconditionally in pack_refs.
Removed:      NATIVE_SNAPSHOT_OWNER, serving._is_private_to_user, serving's TemporaryDirectory/fcntl use,
              the flock body of _cleanup_abandoned_snapshots, pack_refs's lstat/age/unlink block, _pins
              (replaced by _language_refs), the 'staging-' and '.environment-pack-' literals; two LOCKS entries
              moved.
Remains, and why: _cleanup_abandoned_snapshots (the managed-root check, then the shared sweep; not a pure
              forwarder); _stage_owner_alive (name parse + process_exists); legacy leftovers that carry no
              ownership proof (/tmp/manual-view-* folders without an owner file: 3 remain after the
              owner-approved quarantine moved 142; index copies named before L3) are left by design.
Temporary or experimental code remaining: none.
Permanent behavioural coverage preserved: yes. The L1 packed-refs.lock tests were migrated, not removed (old
              lock removed by retain, young lock kept, pack_refs skips while one is present).
              test_serving_generation's killed-snapshot test passes unchanged.
Unnecessary complexity or duplication: none found. One liveness mechanism and one process probe, each used
              by two or more owners.
```

## §4 validation

- **Static:** pyflakes clean on the nine changed Python files.
- **Focused before the R49-1 migration:** livehtml, search, architecture, scratch, environment_git*, mihr*,
  durability: 775 passed, 1 skipped. After the migration: retention 22 passed, abandoned 7 passed, scratch 12
  passed.
- **Negative controls** (`negative-controls.txt`, `negative.py`) ran in the disposable detached worktree
  `$S/cp8/c5l/L3/negwt` (c60669244 + patch). Every mutant was KILLED except M4:
  - M1: no flock probe.
  - M2: no same-inode check.
  - M3: a missing owner file is treated as abandoned.
  - M4b: links followed and the privacy check skipped.
  - M5: the creator keeps a folder that was swept.
  - M6: ref locks removed without the age rule.
  - M7: index copies removed without the PID probe.
  - M8: staging refs removed under the shared lock. This one first SURVIVED: the test held the language lock,
    which blocks the mutant too. The test now uses another language's save, and M8 is KILLED.
  - M9: no staging removal.
  - M4 (lstat replaced by stat, inode check kept) SURVIVED. It is an equivalent mutant: the same-inode check
    refuses the link anyway.

  The restored tree passes 19/19.
- **Interrupted maintenance** (`maint/`): `maintenance_interrupt.py` ran on a disposable fixture
  (`maint/fixture.py`). The fixture is the L1 store (41 pins, rollback branch, receipt) plus a killed save's
  leftovers: a staging ref, a pack-edge folder, an old `HEAD.lock`, and an index copy of a dead PID.
  - Reference run: `abandoned_removed 2`, `temporary_files_removed 2`, packs 42 → 1.
  - Kills at 20 %, 50 %, 80 % and 95 %: every pin kept (41/41), fsck ok, recovered environment identical.
    Completion leaves 1 pack, no staging ref, no pack folder, no ref lock and no index copy.
  - This run found a reporting bug, now fixed: `collect_unreachable`'s `temporary_files_removed` overwrote the
    sweeper's count. The two are now summed, and a test covers it.
- **Control socket, end to end** (`qual.py`, `qual.out`, `qual2.out`, `evidence/qual.json`): disposable
  Reduced Manual clone `$S/cp8/c5l/L3/rm`, `liveall --langs en,vi,fr` with MIHR, synchronized Find, DOM and
  authoritative Git.

  | Stop | Folder after stop | Next start | Legacy folders |
  |---|---|---|---|
  | SIGINT | removed (normal unwind) | — | untouched |
  | SIGTERM to the watcher (no unwind) | kept | removed | untouched |
  | SIGKILL of the group | kept | removed | untouched |

  In every case the restarted session's own folder was removed on SIGINT.

  The first SIGTERM attempt showed the intended liveness. Renderers run in their own sessions and inherit the
  session lock and the owner descriptor, so the restart was refused ("Another integrated build/live session
  is active") until they exited. The harness now waits for the session lock.
- **Concurrent languages:**
  - `test_two_languages_starting_together_remove_each_abandoned_item_once`: separate processes, vi and fr.
  - `test_removal_waits_for_a_running_save_of_another_language`.
  - The qualification sessions ran en, vi and fr.
- **Cost** (`measure.txt`, same hour):

  | Measurement | Before | After |
  |---|---|---|
  | No-op startup retain, 64 pins, n = 15 per arm, alternated, median | 22.88 ms (p90 23.83) | 23.56 ms (p90 24.25) |
  | In-session sweeper check, `stale_temporaries`, microbenchmark, n = 200, median | 82 µs | 261 µs |

  The second figure applies per compaction call, not per save.
- **Full tree** (`full.txt`; base c60669244 + `patch.patch`, repository root, no path arguments, 03:35 UTC):
  1562 passed, 2 skipped (the two known skips), exit 0; 1564 collected. Reconciled from 1545:
  +12 (`tests/test_common_scratch.py`: 11 functions, one parametrized twice) +7
  (`tests/translations/test_environment_git_abandoned.py`) = 1564; the R49-1 migration changes assertions only.

## Added after hand-back (owner 04:01)

- `tests/livehtml/test_live_session_ownership.py`: see Files. It closes the gap named at hand-back: nothing
  permanent showed that `run_live` passes the owner descriptor to its children. Planned negative control in a
  disposable worktree: drop `socket_dir.owner` from `descriptors` in `run_live`; the session child must then
  report `inherited=False`. Not run yet (quiet window).
- Legacy leftovers: not removed. Proposal `$S/cp8/c5l/legacy-cleanup-proposal.md`.

## Rebased onto C3f (7e5fcab7f; HEAD now 91cd75731, documentation only)

- **Restore.** The Conductor's stash `5c271cd98` ("cp8-c5l-L3-L3b-before-c3f-0420") was restored with
  `git stash apply`. It applied cleanly onto 7e5fcab7f, with **no conflicts** in `watcher.py`,
  `mihr_repository.py`, `prewarmed_sphinx.py` or `test_architecture.py`.
  - The L3 hunks do not touch the lines C3f changed.
  - Nothing in L3 references `MAX_MIHR_DOCUMENTS_MARKERS` or `mihr_document_limit`.
  - The restored tree was checked to be byte-identical to the pre-stash diff (`cmp`).
  - The stash entry was then dropped, after its SHA was verified.
- **Patch.** `patch.patch` (= `patch-on-7e5fcab7f.patch`, 1279 lines) and `files.txt` (12 paths) were
  regenerated against 7e5fcab7f. The contents are unchanged from the hand-back.
- **Session-ownership test.** `tests/livehtml/test_live_session_ownership.py` (2 tests) passes.
  - Negative control OM1 (`descriptors = (descriptor,)`, so run_live omits the owner descriptor) is
    **KILLED**: 1 failed, 1 passed.
  - The mutant ran in a disposable worktree, `$S/cp8/c5l/L3b/negwt`, now removed
    (`L3b/negative-controls.txt`).
- **SCC report, L3 alone** (`full.txt`):

  |  | Modules | Runtime edges | Top-level edges | SCCs | Private uses |
  |---|---|---|---|---|---|
  | Base 7e5fcab7f | 129 | 428 | 326 | 2 (sizes 2 and 14) | 27 (22 names) |
  | After L3 | 130 | 432 | 330 | the same 2 | 27 (22 names) |

  The +1 module is `common.scratch`. The +4 edges are its four importers.
- **Full tree, L3 alone.**
  - Run from the root, with no path arguments, in the disposable worktree `$S/cp8/c5l/L3/exactwt`
    (HEAD 91cd75731 + `patch.patch`), now removed.
  - Result: **1475 passed, 2 skipped, exit 0; 1477 collected = 1456 (C3f) + 12 (scratch) + 7 (abandoned
    Git) + 2 (session ownership)**.
  - The record is in `full.txt`. It replaces the pre-C3f 1562/1564 run.
- **Leak check.** The `/tmp/manual-view-*` count did not grow during the combined run: it was 3 before
  and 3 after, these being the 3 folders the quarantine skipped.

## Independent review fixes (`review-c5l3.md`: B1, S1–S6, N3–N5) and the L3b review's B2

Done in the main checkout, then the L3 tree was rebuilt in the disposable worktree `$S/cp8/c5l/L3/wt`
(HEAD 91cd75731 + the earlier L3 patch + the fixes). `patch.patch` (1824 lines) and `files.txt` (15 paths) are
regenerated from it; the earlier ones are kept as `*-before-review-fixes.*`. HEAD + `L3/patch.patch` +
`L3b/patch.patch` reproduces every changed file of the checkout byte for byte (checked with `cmp` in a
disposable worktree, now removed); only the owner's `defaults.rst` and PO copy differ, as before.

| Item | Fix | Proof |
|---|---|---|
| B1 | `test_live_session_ownership.py` now runs the real `run_live` to the HTTP server's start (the startup path stubbed, the locks, `run_child` and the sweep real). The fake `LanguageRenders` records `descriptors`; `launcher.spawn` starts a real child with the descriptors it got. A focused test drives `LanguageRenders.prime` with fake renderer classes. | R1, R2 KILLED |
| S1 | `test_the_start_sweeps_abandoned_control_folders_only`: an abandoned owned folder goes; a held one and an owner-less one stay. | R3 KILLED |
| S2 | Every session test runs with `watcher.SERVING_SOCKET_PARENT` in the test's own folder and a test-only prefix: no test reads or sweeps the real `/tmp/manual-view-*`. | by construction |
| S3 | `discard_abandoned_scratch`, `remove_stale_temporaries` and `_discard_abandoned` catch only `OSError` from the removal itself. `FileNotFoundError` (removed meanwhile) is skipped and not counted. Any other error is reported (stderr; stdout for the two Git owners, their existing channel), the item is kept for the next start, and the start continues. Ownership and liveness refusals are unchanged. Tests: `test_a_failed_removal_is_reported_kept_and_the_sweep_goes_on`, `test_entries_removed_meanwhile_do_not_stop_the_sweep`, `test_a_failed_removal_never_fails_startup_retention`. | F5–F8 KILLED |
| S4 | `LOCK_FILE_MODE` for the owner file (`_OWNER_MODE` removed). `GROUP_OTHER_PERMISSIONS` is public in `common.scratch`, and `livehtml.serving` imports it (its copy is removed). | lint, suite |
| S5 | `collect_unreachable` no longer removes `tmp_*` packs and no longer reports a count; `retain` reports the sweeper's count only; a young temporary pack is no reason to repack. The retention test now ages the old ones and keeps a young one, also through a repack. | F4 KILLED |
| S6 | `test_a_process_of_another_user_counts_as_running` (`process_exists(1)`), `test_a_folder_of_another_user_is_left_alone` (`scratch.os.getuid` monkeypatched). | R4, R5 KILLED |
| N3 | Child wording corrected in the architecture review, this record and the commit message; the "136+" count corrected (3 remain after the quarantine). | — |
| N4 | `c5/inventory/README.md`: the evidence scripts that call `_pins` ran against code before L3, which retired `_pins` (corrected in verification V2); scripts unchanged. | — |
| N5 | `test_only_regular_files_are_git_temporaries`: an old folder `objects/pack/tmp_folder` and an old link `refs/…/link.lock` stay, and so does the link's target. A folder named `*.lock` under `refs/` was the review's example, but `os.walk` lists only files there, so it never reaches the check; the folder and link cases are the ones `S_ISREG` decides. | R9 KILLED (it SURVIVED the first form of the test) |
| L3b B2 | `run_live`: `descriptors = (descriptor,)` always, plus the owner descriptor when synchronized; `run_child` always passes them; `prime` gives them to the prewarmed renderer and to both `english_edits.start` calls; `EnglishRenderer` takes `pass_fds`. The unsynchronized HTTP server is the one exception (no `--serving-owner`, so an orphan would never exit and would block every later session). Tests: `test_every_mode_hands_the_session_lock_to_every_child`, `test_both_warm_workers_hold_the_descriptors_they_are_given`. | F1, F2, F3, F9 KILLED |

Also: `discard_abandoned_scratch` checks, under the lock, that the owner file is still the one it locked
(`_is_same_file`), besides the folder's inode.

**Mutants** (`fix/mutants.py`, `fix/mutants.txt`; disposable worktree `L3/wt`, each restored from the index,
clean at the end): the reviewer's R1, R2, R3, R4, R5, R9 and my F1–F9: **15/15 KILLED**. R10 (report not
summed) no longer applies: the sum is gone with S5.

**SCC report, L3 alone** (`full.txt`): 130 modules, **433** runtime edges, 331 top-level, the same 2 SCCs
(sizes 2 and 14), 27 private uses (22 names). The one new edge since the hand-back is `common.scratch →
common.constants` (downward, `LOCK_FILE_MODE`).

**Full tree, L3 alone** (`full.txt`; `L3/wt`, repository root, no path arguments): **1485 passed, 2 skipped,
exit 0; 1487 collected** = 1477 + 4 (scratch: S3 ×2, S6 ×2) + 2 (abandoned Git: N5, S3) + 3 (session
ownership: 5 now, 2 before) + 1 (both warm workers hold their descriptors).

### §3a, revised

```
Introduced:   common.scratch (OwnedScratch, discard_abandoned_scratch, process_exists, SCRATCH_OWNER,
              GROUP_OTHER_PERMISSIONS); the repository home sweeper extended (refs/**.lock and packed-refs.lock
              and tmp_* packs by the age rule, index copies by creator PID, .mihr-init-* stages), tolerant of
              removal errors; retain removes staging-* refs and .environment-pack-* folders under the exclusive
              lock and runs the sweeper first; the control-socket folder is an OwnedScratch, swept at every
              run_live start; the session lock goes to every working child in every mode; pass_fds on
              english_edits.start and EnglishRenderer; 32 permanent tests.
Superseded:   serving's own owner flock and abandoned-snapshot probe; _stage_owner_alive's os.kill probe;
              TemporaryDirectory for the control socket; descriptors only under synchronized Find; (R49-1)
              pack_refs's own removal of an old packed-refs.lock; (S5) collect_unreachable's removal of every
              tmp_* pack whatever its age, and a young tmp_* pack as a reason to repack.
Removed:      NATIVE_SNAPSHOT_OWNER, serving._is_private_to_user, serving.GROUP_OTHER_PERMISSIONS (moved),
              scratch._OWNER_MODE, serving's TemporaryDirectory/fcntl use, the flock body of
              _cleanup_abandoned_snapshots, pack_refs's lstat/age/unlink block, collect_unreachable's
              temporary-pack loop and its temporary_files_removed entry, retain's sum of the two counts, _pins,
              environment_git's TEMPORARY_PACKS import, the 'staging-' and '.environment-pack-' literals; two
              LOCKS entries moved.
Remains, and why: _cleanup_abandoned_snapshots (managed-root check, then the shared sweep);
              _stage_owner_alive (name parse + process_exists); legacy leftovers without ownership proof
              (3 /tmp/manual-view-* folders the quarantine skipped; index copies named before L3); the evidence
              scripts calling _pins (records of runs before L3, N4).
Temporary or experimental code remaining: none.
Permanent behavioural coverage preserved: yes; the L1 packed-refs.lock tests and the interrupted-repack test
              migrated, not removed.
Unnecessary complexity or duplication: none. One liveness mechanism, one process probe, one private-mode mask.
```
- Reduced Manual fix-round rows (L3b `fix/qual.json`): an unsynchronized watcher SIGKILLed alone left orphaned prewarmed workers that held the session lock until they exited (0.11 s); the unsynchronized HTTP server kept running without it. A synchronized watcher killed alone during the actual-static worker left a worker that held its folder's owner lock (0.47 s).

## Verification items V1, V2 (Conductor, after the fix verification)

- **V1:** `test_english_edits_start_hands_its_descriptors_to_the_english_renderer` (in
  `test_live_session_ownership.py`). Reviewer mutant R13 (`english_edits.start` drops `pass_fds`) is **KILLED**
  in `L3/wt` (1 failed, 49 passed), restored, tree clean (`fix/mutants.txt`, 16/16 killed overall).
- **V2:** the inventory README now says `_pins` was retired by L3 (not L1); the scripts ran against code before L3.
- **Patches regenerated:** `L3/patch.patch` 1838 lines, 15 paths. `L3b/patch.patch` regenerated relative to
  the new L3: byte-identical to the previous one (917 lines, 9 paths; no L3b file changed). HEAD + both
  reproduces the checkout (`cmp`, disposable worktree, removed).
- **Full tree, L3 alone** (`full.txt`): **1486 passed, 2 skipped, exit 0; 1488 collected** (+1, V1). SCC
  unchanged: 130 modules, 433 runtime edges, 331 top-level, same 2 SCCs, 27 private uses (22 names).
- Permanent L3 tests: 32.
