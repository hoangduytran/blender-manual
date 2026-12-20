# Independent review: CP8 C5 L3 (single sweeper by ownership and liveness)

Reviewer: cp8-c5l3 independent reviewer. Date: 2026-12-20.

## Scope

- Base HEAD 91cd75731. L3 is not committed: `cp8/c5l/L3/patch.patch` (12 files, `files.txt`), applied with
  `git apply --index` to a disposable detached worktree `cp8/c5l3-review/wt`. A second disposable worktree,
  `cp8/c5l3-review/base` (91cd75731 alone), was used for the before-SCC report. Both have been removed.
- Production: `tools/common/scratch.py` (new), `livehtml/serving.py`, `livehtml/watcher.py` (`run_live`),
  `translations/prewarmed_sphinx.py`, `translations/mihr_repository.py`, `translations/environment_git.py`.
- Tests: `tests/test_common_scratch.py`, `tests/translations/test_environment_git_abandoned.py`,
  `tests/livehtml/test_live_session_ownership.py`, `tests/translations/test_environment_git_retention.py` (R49-1),
  `tests/architecture/test_architecture.py`. Docs: `MIHR-REPOSITORY.md` §9.2.

## Method

- Read: `.cursor/rules/architecture.mdc` and `development-discipline.mdc`; the `independent-review`,
  `pre-commit-review` and `code-retirement` skills; owner addenda 02:03 §3/§4, 04:01 §3 and 04:05 (§Q of
  `CONDUCTOR-RESUME-PROGRAM.md`); the full patch; the surrounding code (`EnvironmentGit._locked/_commit/retain`,
  `MihrRepository.locked/initialize/stage/copy_index/commit_snapshot/collect_unreachable/pack_refs`,
  `LiveSnapshots`, `LanguageRenders.prime`, `launcher.run/_run_render_process/spawn`, `english_edits.start`,
  `EnglishRenderer`). Then the author's records (`architecture-review.md`, `pre-commit-review.md`,
  `commit-message.txt`, `negative-controls.txt`, `qual2.out`, `measure.txt`).
- Ran (my own commands, none of the author's scripts):
  - Full suite in `wt`: `pytest -q -n 4 -p no:cacheprovider -rf -rs`, from the root with no path arguments.
    Result: **1475 passed, 2 skipped** (the two known skips), exit 0. `--collect-only`: **1477 collected**.
    Output: `cp8/c5l3-review/full.txt` (kept; the worktrees were removed, the evidence files were not).
  - Architecture report `python3 tests/architecture/test_architecture.py`, in `base` and in `wt`.
  - pyflakes on all 10 changed Python files: clean.
  - Nine reviewer mutants of my own (`cp8/c5l3-review/mutants.py`, results in `mutants.txt`), each restored
    with `git checkout`. The tree matched the index afterwards.
  - A search of the repository for retired names.
- `/tmp/manual-view-*` was only listed, never modified. After the run: the 3 empty legacy folders, plus
  `manual-view-cpkt500t`, which belongs to another agent's live `liveall` session (pid 49164 and its serve_docs
  49235, old code, no owner file). The suite's real `run_live` sweep left all four alone, as designed.

## Auditor items

| Item | Result |
|---|---|
| §2: is a new `common/` module needed? | **Accepted.** `translations.prewarmed_sphinx` and `translations.mihr_repository` need `process_exists`, and `translations` may not import `livehtml.serving`. `private_git` is `translations`. `durability` is single-concept (forcing data to storage). `prepared_tree.lock` creates its file on open, which defeats the ownership proof, and raises on contention. Moving the code out of serving leaves no duplicate mechanism. Minor duplication remains: see S4. |
| SCC check | **Verified.** Before: 129 modules, 428 runtime edges, 326 top-level. After: 130, 432, 330. Same two runtime SCCs (sizes 2 and 14, identical members). Private cross-module uses: 27 (22 names) in both. The only other report difference is the two lock sites moving from `livehtml.serving` to `common.scratch`. |
| Tests: held lock, symlink, missing owner file, inode swap | **Present and passing.** `test_a_held_lock_keeps_the_folder`, `test_links_are_never_followed_or_removed` (linked folder and linked owner file), `test_a_folder_without_an_owner_file_is_left_alone`, `test_a_folder_swapped_while_its_lock_is_probed_is_left_alone`. The author's mutants M1 to M5 back these. |
| R49-1 | **Verified.** The commit message and the §3a "Superseded" field name 0eede759c's `pack_refs` lock removal. Migrated tests: `test_a_packed_refs_lock_left_by_a_killed_process_is_removed` (`pack_refs` alone now skips and keeps the loose refs; `retain` removes the old lock with `temporary_files_removed == 1`) and `test_a_young_packed_refs_lock_skips_packing_without_failing` (`remove_stale_temporaries() == 0`, `pack_refs() == 0`, lock kept). Also `test_ref_lock_files_follow_the_age_rule`. No leftover of the removed `lstat`/age/`unlink` block in `pack_refs`. |

## Verification of the design

### 1. `OwnedScratch` and owner-file flock liveness (`common/scratch.py`)

- **Creator against sweeper.** A sweeper that locks the new owner file before its creator does removes the
  folder. The creator's blocking `flock` waits until the sweeper closes its descriptor, after `rmdir`. The
  creator's `_is_same_file` then fails (`FileNotFoundError`), so it retries with a new folder. Correct, and
  covered by `test_a_creator_that_loses_the_race_to_a_sweeper_starts_again` (author's M5).
- **Recheck and inode swap.** The sweeper `lstat`s the folder, opens the owner file with `O_NOFOLLOW|O_NONBLOCK`,
  requires `S_ISREG`, takes a nonblocking lock, re-`lstat`s the folder and compares (dev, ino). A folder swapped
  to a link after the first check fails the inode comparison. Correct.
- **Symlinks.** A link named `manual-view-*` is rejected by `lstat` + `S_ISDIR`. A linked owner file is refused
  by `O_NOFOLLOW`. In `_remove_owner_last`, linked entries are unlinked and never traversed.
- **flock, not fcntl locks.** A sweep in the same process as a live creator still sees contention, because
  `flock` is per open file description. Closing an unrelated descriptor therefore cannot drop the lock.
  Correct choice.
- **fork, exec and `pass_fds`.**
  - `os.open` descriptors are non-inheritable (PEP 446), so an exec'd child holds the lock only through
    `pass_fds`. That is what `launcher.run`, `launcher.spawn` and `PrewarmedRenderer` (`pass_fds=(worker, *pass_fds)`)
    use.
  - A `fork` without exec inherits the description, which can only keep a folder alive longer (safe direction).
  - Prewarmed translation renderers run with `start_new_session=True` but still receive `self.descriptors`
    (`watcher.py:968`), so a watcher-only SIGTERM or SIGKILL keeps the folder while they live (`qual2.out`).
  - English renderers (`prewarmed_sphinx.py:808`, started through `english_edits.start`) get no descriptor. They
    also have `ENV_SERVING_SOCKET` removed from their environment, so they never use the socket. Correct, but see
    N3 on the record's wording.
- **Can a live session's folder be swept?**
  - Not once its creator holds the lock: every sweep needs a successful nonblocking lock.
  - Before the creator locks, the retry loop guarantees the creator never keeps a swept folder.
  - I found no path that removes a held folder.
  - Theoretical exception, N2: a stale owner descriptor locked after an `rmdir`, then name reuse by `mkdtemp`
    with the same inode.
- **Can an abandoned folder survive forever?** Yes, in three bounded cases:
  - A kill between `mkdtemp` and the owner file's `O_EXCL` creation, or between the sweep's owner `unlink` and
    its `rmdir`, leaves an empty folder with no owner file, which is never swept. This is documented in
    `_remove_owner_last`. N1.
  - A descendant that holds the descriptor and never exits keeps the folder. That is correct liveness.
  - The sweep runs only at `run_live` start.
  - Also, a sweep that raises stops `run_live` (S3).

### 2. MIHR-home sweeper

- **Staging refs.** `_commit` runs only inside `self._locked()` (`bootstrap`, `commit_authoritative` and the other
  `_commit` callers at lines 550, 680 and 719 sit in `with self._locked()` blocks), and `_locked` holds the
  store-wide shared lock. Under the exclusive lock no save of any language or build runs, so every staging ref
  found is a killed save's.
  - `ref_prefix` is `refs/mihr/<build>/<lang>/` and ends in `/`, so no language prefix collides with another.
  - A staging ref never carries the only reference to published history: `_commit` publishes HEAD (and the pin)
    from `revision` before its `finally` deletes the staging ref.
  - **No pin is touched:** the deletion lists only `<prefix>staging-*` names.
  - Reviewer mutant R8 (delete every language ref) is KILLED.
- **`.environment-pack-*`.** These live in `build_dir = <home>/<build>-<key>`, which is shared by every language
  of that build in that home. They are created only inside `_commit`, so under the shared lock. Removing them
  under the exclusive lock is correct, and is covered by `test_removal_waits_for_a_running_save_of_another_language`
  (author's M8).
- **`refs/**.lock` and `packed-refs.lock`.** Removed under the exclusive lock **and** only when older than
  `GIT_TIMEOUT_SECONDS` (120 s), the L1 rule. Git forbids ref names ending in `.lock`, so a ref is never matched.
  `os.walk` does not follow links, and `S_ISREG` excludes links and folders. Reviewer mutant R9 (drop `S_ISREG`)
  SURVIVES. That is harmless for links (`unlink` removes the link only), but a folder named `*.lock` under
  `refs/` would then be `rmtree`d. N5.
- **Index copies `.<lang>.<pid>-*.idx`.**
  - The creator is `LiveSnapshots` in the watcher process (`stage`, `copy_index`), and the same process calls
    `commit_snapshot`, so the PID in the name is the PID that needs the copy. A copy of a dead PID can therefore
    belong to no live writer.
  - PID reuse only keeps a copy longer.
  - A live writer of another language or a concurrent save has a live PID, so its copy is kept.
  - Legacy names (`mkstemp` random part with no `-`) cannot match `_INDEX_COPY_NAME`, so the 186 historical
    copies the owner protected at 04:05 are not removed. `test_index_copies_of_dead_processes_are_removed_and_others_kept`
    checks a legacy name.
- **`.mihr-init-*`.** `initialize` is called only from `locked()` (under the shared or exclusive lock plus the
  init lock) and from `salvage` (exclusive). Under the exclusive lock, any stage found is a killed creation's.
  Correct.
- **Reporting fix.** `retain` now returns `temporary + collected.get(removed, 0)` for `temporary_files_removed`,
  so the sweeper's count is no longer overwritten. Reviewer mutant R10 (the pre-fix ordering) is KILLED by
  `test_ref_lock_files_follow_the_age_rule`.

## Reviewer mutants (`cp8/c5l3-review/mutants.py`; focused tests per mutant)

| Mutant | Result |
|---|---|
| R1 `LanguageRenders.prime`: `PrewarmedRenderer(..., pass_fds=())` | **SURVIVED** (tests/livehtml + test_prewarmed_sphinx: 159 passed) |
| R2 `run_live`: HTTP server `launcher.spawn` without `pass_fds=descriptors` | **SURVIVED** (tests/livehtml: 152 passed) |
| R3 `run_live`: no `discard_abandoned_scratch` at start | **SURVIVED** (tests/livehtml + test_common_scratch: 164 passed) |
| R4 `process_exists`: `PermissionError` → `False` | **SURVIVED** (26 passed) |
| R5 `_is_private_folder` without the uid check | **SURVIVED** (164 passed) |
| R6 owner file removed first | KILLED |
| R8 staging deletion takes every language ref | KILLED |
| R9 Git lock files without `S_ISREG` | SURVIVED (see N5) |
| R10 `temporary_files_removed` not summed | KILLED |

## Findings

### Blocking

**B1 · `tests/livehtml/test_live_session_ownership.py` (`_session`) and `watcher.run_live` / `LanguageRenders.prime`: the owner's 04:01 requirement is only partly covered.**

The requirement is permanent integration coverage that `run_live` passes the ownership descriptor to its
children. The test proves it only for `run_child`, that is `launcher.run`, which runs sphinx and smart-MO. The
fake `LanguageRenders` drops the `descriptors` argument it receives.

The two children that actually use the control socket get no coverage:

- the HTTP server, `launcher.spawn(argv, ..., pass_fds=descriptors)` at `watcher.py:1600`, which owns the
  socket (`--serving-socket`);
- the prewarmed translation renderers, `PrewarmedRenderer(..., pass_fds=self.descriptors)` at `watcher.py:968`,
  which connect to it (`ENV_SERVING_SOCKET`) and run in their own session.

Evidence: reviewer mutants R1 and R2 both survive the whole `tests/livehtml` suite and `test_prewarmed_sphinx`.
Without these descriptors, a watcher killed alone while the server or a renderer still runs would let the next
`run_live`, of any root or language, sweep a socket folder that is in use.

Fix:

- assert in `_session` that the `descriptors` passed to `LanguageRenders` include the owner descriptor;
- add a focused test that `LanguageRenders.prime` passes `self.descriptors` to `PrewarmedRenderer`, using a fake
  renderer class;
- cover the server spawn, for example by letting the session reach the `launcher.spawn` call with a fake
  `spawn` that runs the `_CHILD` probe;
- show each new test killed by R1 and R2 respectively.

### Should-fix

**S1 · `watcher.run_live`: the sweep at session start has no permanent test.**

This call is the actual cure for the `/tmp/manual-view-*` leak. Reviewer mutant R3 (the call removed) survives.
Today it is shown only by the `qual.py` evidence. Fix: a test that a synchronized `run_live` start removes an
abandoned owned folder (an owner file, no holder) and keeps a held one and an owner-less one. Use a test-unique
prefix (see S2).

**S2 · `tests/livehtml/test_live_session_ownership.py`: the test sweeps the real `/tmp`.**

The test runs the real `run_live`, which calls `discard_abandoned_scratch('/tmp', 'manual-view-')` on the
machine's real `/tmp`, and it also creates a real `/tmp/manual-view-*` folder. The rule spares the folders it
must spare: legacy folders have no owner file, and live sessions hold their lock. During my run it correctly
left another agent's live session folder alone. Still, a test suite should not perform production cleanup of
shared machine state, and that state is protected by standing instruction.

Fix: `monkeypatch.setattr(watcher, 'SERVING_SOCKET_PREFIX', f'manual-view-test-{uuid}-')`. The name is looked up
at call time, and a short prefix keeps the socket path within the AF_UNIX length limit.

**S3 · `common.scratch.discard_abandoned_scratch`, `MihrRepository.remove_stale_temporaries` and `EnvironmentGit._discard_abandoned`: a failed cleanup fails startup.**

An `OSError` while removing an abandoned item propagates. Examples:

- an unremovable entry;
- `ENOTEMPTY`;
- `path.lstat()` or `unlink()` in the remove loop raising `FileNotFoundError` after an outside or orphaned Git
  removed its own old lock.

In `run_live`, that aborts every later session start until someone fixes it by hand. In `retain`, it fails the
authoritative startup. The same patch keeps `pack_refs` on the opposite policy ("raises nothing: a failure here
would fail an authoritative startup").

Fix:

- in the loops, `missing_ok=True` / `ignore FileNotFoundError`;
- report and skip, rather than raise, any other removal error of an item already proven abandoned;
- add one test.

**S4 · `common/scratch.py` constants: duplicated values instead of the existing names.**

- `_GROUP_OTHER_PERMISSIONS = 0o077` duplicates `livehtml.serving.GROUP_OTHER_PERMISSIONS`, which serving still
  uses at line 674. Being private, it cannot be shared.
- `_OWNER_MODE = 0o600` duplicates `common.constants.LOCK_FILE_MODE`. An owner file is a lock file.

Fix: use `LOCK_FILE_MODE`, and give the 0o077 mask one public home (`common.constants` or `common.scratch`) that
serving imports. This is the "magic numbers" and "one name" rule.

**S5 · `MihrRepository.collect_unreachable`: a second temporary-pack remover with a different rule (pre-existing, but inside the "one sweeper" claim).**

`collect_unreachable` deletes **every** `tmp_*` pack under the exclusive lock, whatever its age. The L3 docstring
of `stale_temporaries` and `MIHR-REPOSITORY.md` §9.2 both state that a younger temporary pack may belong to a
live orphaned Git child, so this conflicts with the documented rule. In `retain`, the sweeper has already removed
the old ones, so this loop only ever removes the young ones that the rule says to keep. That leaves two removers
with contradictory rules for one family, against the owner's 02:03 §4 ("one sweeper, not several").

Fix: retire the loop (after the transfer, `remove_stale_temporaries` is the only remover) or record a justified
exception. Report `collected` without its own temporary count.

A related, pre-existing case, note only: `locked()` removes `index/<lang>.lock` under the language lock with no
age rule, which is the same orphaned-Git exposure.

**S6 · `common.scratch.process_exists` and `_is_private_folder`: two safety branches without tests.**

Reviewer mutants R4 (`PermissionError` treated as dead) and R5 (uid check removed) survive. Both guard against
deleting another user's state.

Cheap tests:

- `process_exists(1)` is `True`: launchd is root's, so the probe raises `PermissionError`;
- `monkeypatch.setattr(scratch.os, 'getuid', lambda: real + 1)` leaves a folder alone.

### Notes

- **N1 · `OwnedScratch.__init__` / `_remove_owner_last`:** an empty folder with no owner file, left by a kill in
  a microsecond window, is never swept. This is documented and bounded. If it matters, the L3b legacy proposal
  can cover it.
- **N2 · `discard_abandoned_scratch`:** the sweeper checks the folder's inode but not that the descriptor it
  locked is still `folder/.serving-owner`. The only failure needs `mkdtemp` to reuse the same random name and
  the same inode (APFS does not reuse inodes soon), so it is theoretical. A `_is_same_file(owner, folder /
  SCRATCH_OWNER)` check under the lock would make the creator and sweeper checks symmetric.
- **N3 · Records:**
  - `architecture-review.md`'s ownership table lists the "English renderer" among the descriptor receivers, and
    the commit message says the descriptor goes "to every session child". English renderers get no descriptor,
    correctly, since their socket variable is removed. Reword both to "every child that may use the socket
    (`run_child`, the HTTP server, prewarmed translation renderers)".
  - The pre-commit review still says "136+ /tmp/manual-view-*" in §3a. After the 04:20 quarantine, 3 remain.
- **N4 · Retired `EnvironmentGit._pins`:** the committed evidence tooling still calls it:
  `docs/.../cp8-analysis/c5/inventory/scripts/measure_startup.py:28,33,36` and
  `docs/.../c5/l1/evidence/measure_pack_refs.py:26,28`. As historical evidence they may stay as they are, but
  rerunning them will now fail. Record this in the retirement assessment ("Remains, and why"), or point them at
  `_language_refs(PIN)`.
- **N5 · `stale_temporaries`:** `S_ISREG` for Git lock files has no test (R9 survives). A folder named `*.lock`
  under `refs/` would be `rmtree`d without it. Low risk; a one-line test would cover it.
- **N6:** the measurements (`measure.txt`, 03:33 UTC) were taken on the pre-C3f base, c60669244. The L3 hunks do
  not touch C3f's lines, so I accept them as representative, and the record says which base was used.

## Commit message and records

- The seven §3a fields are present and accurate, apart from N3 (the "every session child" wording).
  - "21 permanent tests" checks out: 12 + 7 + 2.
  - The full-tree counts (1475 passed, 2 skipped, 1477 collected) match my run.
  - The SCC figures match.
  - R49-1 is named under Superseded.
- No remaining code from the retired implementations: `NATIVE_SNAPSHOT_OWNER`, `_is_private_to_user`, the
  serving flock body, the `pack_refs` lock-removal block and the `staging-`/`.environment-pack-` literals are
  gone from `tools/` and `tests/`. Only the evidence scripts in N4 remain.
- The patch does not touch `.cursor`, `defaults.rst` or the PO copy.

## Verdict

**Accept after fixes.**

- B1 must be fixed and re-checked: extend the session-ownership test to the server and the prewarmed renderers,
  and show it killed by R1 and R2.
- S1 to S3 should land in the same increment: the leak fix's own start-up sweep needs a permanent test, the test
  must stop sweeping the real `/tmp`, and a failed cleanup must not fail startup.
- S4 to S6 may follow, with S5 recorded if it is deferred.

The design itself is sound:

- ownership is decided by the owner file, liveness by flock, the exclusive lock or the PID;
- pins are never touched;
- legacy items are never touched;
- one mechanism replaces serving's private copy.

## Verification of fixes (round 2)

### Scope and method

- **Patch:** the new `cp8/c5l/L3/patch.patch` (1824 lines, 15 files), applied with `git apply --index` to a
  fresh detached worktree of 91cd75731 at `cp8/c5l3-review/v2`. The worktree has since been removed.
  - Compared with round 1, the patch adds `tools/livehtml/english_edits.py`, `tests/translations/test_prewarmed_sphinx.py`
    and `docs/.../c5/inventory/README.md`.
- **Full suite:** the owner's command, from the root with no path arguments. **1485 passed, 2 skipped** (the two
  known skips), exit 0. **1487 collected.** That is 1477 + 10: scratch +4, abandoned +2, session ownership +3,
  prewarmed +1. This matches the commit message's 31 permanent tests. Output: `cp8/c5l3-review/full-v2.txt`.
- **Architecture report:** 130 modules, **433** runtime edges, 331 top-level. The two runtime SCCs are unchanged
  (sizes 2 and 14, same members), and private cross-module uses stay at 27 (22 names).
  - The one new edge since round 1 is `common.scratch` → `common.constants` (`LOCK_FILE_MODE`). It stays within
    `common` and points downward, so it is acceptable. Output: `cp8/c5l3-review/arch-v2.txt`.
- **pyflakes:** clean on every changed Python file.
- **My mutants** (`cp8/c5l3-review/mutants2.py`, results in `mutants2.txt`; each one restored, and the tree
  matched the index afterwards):
  - R1, R2, R3, R4, R5 and R9 are now all **KILLED**.
  - New mutants:
    - R11 (the unsynchronized server given the session lock): KILLED.
    - R12 (EnglishRenderer's Popen drops `pass_fds`): KILLED.
    - R14 (no session lock without synchronized Find, the pre-B2 behaviour): KILLED.
    - R15 (`collect_unreachable` deletes every `tmp_*` again): KILLED.
    - R16 (repository removal errors propagate): KILLED.
    - R17 (scratch removal errors propagate): KILLED.
    - **R13 (`english_edits.start` drops `pass_fds` when it builds `EnglishRenderer`): SURVIVED.** See V1.

### Findings, one by one

| Finding | Status | Evidence |
|---|---|---|
| B1 | **Resolved** | `test_live_session_ownership` runs a real `run_live` as far as the HTTP server start. Real children prove they hold the session lock and the owner lock: `run_child`, and the server through the `spawn` hook with its `pass_fds`. `test_prime_hands_the_session_descriptors_to_every_warm_renderer` covers `prime` handing `self.descriptors` to `PrewarmedRenderer` and `english_edits.start`. `test_both_warm_workers_hold_the_descriptors_they_are_given` covers both Popen calls. R1, R2 and R12 are killed. |
| S1 | **Resolved** | `test_the_start_sweeps_abandoned_control_folders_only`: the abandoned folder is removed, while the held and owner-less folders are kept. R3 is killed. |
| S2 | **Resolved** | `_isolate_sockets` monkeypatches `SERVING_SOCKET_PARENT` to the test's own folder and uses a test-only prefix. No test reads or sweeps the real `/tmp` any more. |
| S3 | **Resolved** | Removal errors are reported and kept in `discard_abandoned_scratch`, `remove_stale_temporaries` and `_discard_abandoned`; `FileNotFoundError` is skipped. The new tests are `test_a_failed_removal_*` and `test_entries_removed_meanwhile_*`. R16 and R17 are killed. |
| S4 | **Resolved** | `LOCK_FILE_MODE` is reused. `GROUP_OTHER_PERMISSIONS` now lives only in `common.scratch` and serving imports it. The serving copy is removed. |
| S5 | **Resolved** | `collect_unreachable` no longer touches `tmp_*` and no longer reports a temporary count. `_retention_needed` no longer repacks because of a temporary pack. `remove_stale_temporaries` is now the only remover, under the age rule. The migrated retention test checks three things: old temporary packs are removed, a young one survives a full repack, and a young one alone is not work. `git repack -a -d` ignores `tmp_*` files, so leaving a young one is harmless. R15 is killed. |
| S6 | **Resolved** | `test_a_process_of_another_user_counts_as_running` and `test_a_folder_of_another_user_is_left_alone`. R4 and R5 are killed. |
| N2 | **Resolved** (a bonus fix) | The sweeper now also checks that the owner file it locked is still the one in the folder (`is_same_owner`). |
| N3 | **Resolved** | The child wording is corrected in the architecture review, the pre-commit record and the commit message, and the "136+" count is corrected to the 3 that remain. |
| N4 | **Resolved, with a wording slip** | The inventory README records that the two evidence scripts call `_pins` and no longer run against current code. It says "`_pins`, which C5 L1 retired", but L3 retires `_pins` (this patch removes it). See V2. |
| N5 | **Resolved** | `test_only_regular_files_are_git_temporaries`. R9 is killed. |
| N1, N6 | Notes, unchanged | Accepted as recorded. |

### Descriptor plumbing moved in from the L3b review (B2)

**The HTTP-server exception is correct.**

- A synchronized server is started with `--serving-owner <watcher pid>`, and `serve_docs` exits once
  `os.getppid()` no longer equals that pid (`serve_docs.py:1293`). It therefore cannot outlive the watcher for
  long, so it may hold both locks.
- An unsynchronized server has no owner argument, and a watcher killed alone (`launcher.spawn` without a new
  session) leaves it running indefinitely. If it held the session lock, every later session of that root would
  be refused until someone killed it by hand. Withholding the lock is the right trade-off.
- The cost is unchanged from before L3, when no child got descriptors without synchronized Find. An orphaned
  unsynchronized server can keep serving the root's outputs while a new session rebuilds them. It only reads,
  and has no control socket.
- R11 (giving it the lock) is killed by `test_every_mode_hands_the_session_lock_to_every_child`.

**The session lock in every mode is correct.**

- `run_child`'s children, the prewarmed translation renderers and the English edit renderers now hold the
  session lock with or without synchronized Find. A worker in its own session that outlives a killed watcher
  therefore keeps a new session out of the stages and outputs it is still writing. That is the same liveness
  rule the synchronized mode already had.
- The consequence: a hung orphaned worker blocks the root until it exits or is killed. That is the intended
  direction, never a concurrent writer. The L3b fix-round qualification row shows the orphan holding the lock
  and then releasing it.
- R14 is killed.

### Remaining

- **V1 · should-fix (small): `english_edits.start` has no test that it forwards `pass_fds` to `EnglishRenderer`.**
  Mutant R13 survives. The `prime` test replaces `english_edits.start` with a fake, and the prewarmed test calls
  `EnglishRenderer` directly, so the one forwarding line in between is never exercised. The author's F2 mutates
  the watcher's call, not this line. Fix: a test that calls `english_edits.start(..., pass_fds=(7, 9))` with
  `EnglishRenderer` monkeypatched, and asserts that it received them.
- **V2 · note:** the inventory README says `_pins` was retired by "C5 L1". It is retired by C5 L3, this patch.
  Correct the attribution.
- The commit message is accurate apart from V2. It has the seven §3a fields; "31 permanent tests", "1487" and
  the SCC figures check out; S5 is named under Superseded and Removed; and B2's server exception is stated with
  its reason.

### Final verdict

**Accept.**

- The blocking finding B1 is resolved and re-checked: R1 and R2 are killed by permanent integration tests.
- Every should-fix S1 to S6 is resolved, each with a test and a killed mutant. The B2 plumbing and its server
  exception are sound and covered.
- V1 (one forwarding line without a test) and V2 (the wording) are small. They can be fixed before the commit
  without another review round. They do not block.
