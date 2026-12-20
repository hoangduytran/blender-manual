# Independent review: CP8 C5 L3b (R1–R5 temporaries of a killed process)

```
Scope:    $S/cp8/c5l/L3b/patch.patch on 91cd75731 + $S/cp8/c5l/L3/patch.patch (L3 reviewed separately).
          tools/resources/{images,prepared_tree,sphinx_static_assets}.py, tools/translations/prewarmed_sphinx.py (R5),
          tests/resources/{test_resource_temporaries,test_prepared_tree}.py, tests/translations/test_prewarmed_sphinx.py
Method:   disposable detached worktree $S/cp8/c5l3b-review/wt (removed at the end); read the patch, the callers
          (watcher.LanguageRenders.prime, watcher.run_live, prepared_tree.prepare/_refresh_shared/lock,
          sphinx_static_assets.prepare_actual/run_native/publish, static_assets.reconcile, common.scratch) and the
          records; own probes in $S/cp8/c5l3b-review/probes/ (r3_orphan.py, r5_lock.py); own mutants M1, M2, M7;
          full suite; architecture script; pyflakes.
Standards: .cursor/rules/architecture.mdc, development-discipline.mdc; skills independent-review, pre-commit-review
          §2/§3a, code-retirement, robustness-guidelines; owner §Q 02:03 §3/§4, 04:01 §3, 04:05.
Verdict:  ACCEPT AFTER FIXES (two blocking findings, both small to fix)
```

## Blocking

**B1 · R3 · `sphinx_static_assets.prepare_actual` / `run_native` — the sweep can remove a scratch folder that a live
process is still writing.**
- `OwnedScratch`'s contract (common/scratch.py) is that every process using the folder holds the owner lock
  ("Pass `owner` … through `pass_fds` to keep the folder alive while they run"). `run_native` spawns the native
  worker with `subprocess.run(argv, …)` and no `pass_fds`, so the worker does not hold it.
- The architecture review justifies this with "the parent waits for it, and the parent's lock covers the child's
  whole life". That holds only while the parent lives. After a SIGKILL of the parent (the exact L3b scenario), the
  worker is orphaned and keeps running. The lock is free, so the next `prepare_actual` of **any** build root (the
  sweep is checkout-wide) removes the folder under it.
- Probe `probes/r3_orphan.py` uses the real `prepare_actual`, with a runner of the same call shape as `run_native`.
  The parent is SIGKILLed while its child is writing:
  `sweep removed (orphan still writing): ['.actual-static-…']`.
- Consequences:
  - `_remove_owner_last` (`shutil.rmtree` / `rmdir`, no `ignore_errors`) can raise `ENOTEMPTY` while the
    orphan creates entries. That makes the other root's preparation fail.
  - Sphinx's `makedirs` can recreate the folder **without** an owner file, which leaves a permanent ownerless
    leftover that is never removed.
  - Either way this breaks the owner rule "decides by … liveness" (02:03: "no … process using it").
- Qualification run B did not exercise this: `qual.py:kill_all` SIGKILLs every descendant, the worker included.
- **Fix:** pass `scratch.owner` to the worker (`pass_fds`). Either `run_native` receives the descriptor, or the
  runner is given the `OwnedScratch`. Add a test in which a child of the runner outlives a killed parent and the
  sweep keeps its folder, with a negative control.

**B2 · R5 · `prewarmed_sphinx.discard_abandoned_environment_stages` (docstring and design) with `watcher.run_live`
— the safety argument holds only with synchronized Find.**
- The claim in the docstring, the R5 addendum and the commit message is: "the killed watcher's own worker cannot
  still write into it: it inherits the root's session lock".
- `PrewarmedRenderer` gets `pass_fds=self.descriptors`, and `run_live` sets `descriptors = (descriptor,
  socket_dir.owner)` **only if `synchronized`**. Otherwise `descriptors = ()` (watcher.py:1404–1411).
- Managed fast mode and MIHR without `BF_LIVEHTML_MIHR_SYNC_FIND` still create prewarmed renderers
  (`LanguageRenders.prime`, watcher.py:960–968). In those modes an orphaned worker (`start_new_session=True`)
  does not hold the session lock. A new session starts, and its renderer sweeps the dead-watcher stage while the
  orphan may still be rendering into it.
- Probe `probes/r5_lock.py`:
  - `sync : lock held by the orphan worker; no new session`
  - `nonsync : new session took the lock while the orphan worker lives`
- Impact: `shutil.rmtree` can race the orphan's writes and raise in `PrewarmedRenderer.__init__`. `prime`
  catches it ("prewarmed renderer unavailable"), and that language then falls back to cold renders. The
  orphan's publication then fails. No published state is corrupted, but the stated invariant is false.
- The qualification ran only the synchronized configuration (`qual.py` FLAGS).
- **Fix (preferred):**
  - Always pass the session-lock descriptor to the prewarmed worker. The "one session per root" lock should
    cover orphans in every mode, so a new session waits for the orphan, as it already does in synchronized mode.
  - Add a non-synchronized test or qualification row.
- **Alternative:** limit the claim and the sweep to synchronized sessions.
- `watcher.py` is outside L3b's file list. This needs Conductor sequencing with L3.

## Should-fix

**S1 · `images.atomic_copy`: the in-place staging branch is now dead.**
- Every caller passes `scratch=` (`sync_shared`, `_refresh_shared`, `publish`; there are no others in
  tools/, tests/ or build_files/).
- Mutant **M1** made `scratch` required and removed `dst.parent if scratch is None`. Result: 269 passed (resources,
  assets, livehtml), so nothing exercises the branch.
- This is the R4 hazard kept available to any future caller. The architecture review made `sync_shared`'s
  `scratch` required for exactly this reason. Make `atomic_copy`'s `scratch` required too, and update its
  docstring (pre-commit §3a: unreachable branch).

**S2 · `images.discard_link_staging`: the non-directory / foreign-owner guard is untested.**
- Mutant **M2** replaced `if not S_ISDIR(...) or st_uid != getuid(): continue` with `if False:`. Result: 269
  passed.
- Without the guard, a file or symlink named `<lang>/.link-*` makes `os.listdir` raise or follow the link, and
  `prepare` then fails.
- Add a file and a symlink with the prefix to `test_link_staging_left_in_a_language_folder_is_removed_by_shape`,
  as `test_the_next_lock_holder_removes_only_staging_folders` already does for R1.

**S3 · Duplication, against "Unnecessary complexity or duplication: none".**
- `environment_stage_prefix()` and `english_stage_prefix()` are the same function with a different constant. One
  uses `_PID_SEPARATOR`, the other a literal `'-'`.
- `discard_abandoned_environment_stages` repeats `discard_stale_stages`'s skeleton: glob the prefix, real-dir
  check, `_stage_owner_alive`, rmtree, print. Both use a function-level `import shutil`.
- `discard_publications` and `discard_link_staging` repeat the scandir-prefix + lstat dir/uid scan.
- Given the owner's "one sweeper, not several", at least merge the two prefix functions and record why the sweep
  loops are separate. `_stage_owner_alive`'s default `prefix=ENGLISH_STAGE_PREFIX` should be explicit at both
  call sites.

**S4 · Records.**
- The architecture review (R3 "parent's lock covers the child's whole life"; R5 "the worker therefore inherits the
  session lock"), the docstring of `discard_abandoned_environment_stages` and the commit message state invariants
  that B1/B2 disprove. Correct them with the fixes.
- `evidence/a-cold.log` and `evidence/b-restart.log` are **0 bytes**, so runs A and B have only `qual.json`
  counts and no watcher log. Re-capture them or explain.
- The qualification rows cover the synchronized mode only, and kill all descendants in A and B. Add an
  orphan-surviving row for R3 and a non-synchronized row for R5 after the fixes.

## Notes

- **N1 · R5 pid reuse:** conservative. A reused PID (including the new watcher's own) only keeps a stage longer.
  `process_exists` treats EPERM as alive. It never removes a live one. Verified by reading.
- **N2 · R5 legacy names:**
  - A legacy `TemporaryDirectory` suffix is 8 characters from `[a-z0-9_]` with no `-`. An all-digit suffix
    (probability about (10/37)^8 ≈ 3.5e-5) is parsed as a PID above `kern.maxproc` and removed.
  - This is harmless: no pre-L3b watcher can run concurrently. The claim "legacy kept" is, however, not absolute.
- **N3 · R5 two languages:** each renderer sweeps only its language's `doctree_dir`, and stages of the current
  watcher carry its own live PID, so the vi and fr renderers of one watcher never remove each other's stages.
  The only creator of the prefix is `PrewarmedRenderer.run`. The three consumers check only the prefix.
- **N4 · R1/R2 lock placement:**
  - Verified by reading. `discard_publications` runs right after `lock(root/LOCK_FILENAME)` (exclusive) in
    `prepare` and `_refresh_shared`.
  - Every `publication_scratch` user runs under that lock: `publish` only through `after_language`, which is
    called inside `prepare`'s lock block (line 638), with `out.parent == root`.
  - Every `set_link` caller (`static_assets.reconcile`, `prepared_tree.image_links`) runs only inside `prepare`.
  - Readers take the lock shared and create none of these temporaries.
  - The checkout-wide family (R3) uses the owner-file lock rather than a root lock, which is correct apart from B1.
  - Mutant **M7** moved `discard_publications` in `prepare` before the lock, and 269 passed. The placement is
    not test-enforced. Consider a structural assertion.
- **N5 · Same device:** staging is `root/.shared-publication-*`. Targets are `root/shared/<kind>/…` and
  `root/<code>/_static/…`, both `real_dir`-checked real directories under `root`, so `os.replace` remains a
  rename. This is the same as `_refresh_shared`'s pre-existing staging.
- **N6 · Shape-only `.link-*` removal:** the shape is empty, or exactly one symlink named `link`, under the
  exclusive lock. It is sound, and the author's B5 mutant covers the content rule. Nested `.link-*` in reconciled
  folders are removed by `reconcile` (verified).
- **N7 · Out of scope:** `build_files/extensions/shared_assets._sync_shared_theme_static` publishes into
  `shared/_static` with `unlink` + `copy2` (not atomic). It is another publisher into a published folder, and it
  is not an `atomic_copy` caller. Worth an inventory row.
- **N8 · `sphinx_static_assets.cleanup(scratch)`** is a one-line forwarding function, kept as a test hook. It is
  pre-existing, and the record already mentions it.

## Verification

- **Full suite** (worktree, repository root, no path arguments, `-n 4 -p no:cacheprovider -rf -rs`):
  - **1482 passed, 2 skipped**, 48 subtests, exit 0, 207 s.
  - `--collect-only`: **1484 collected**, as expected.
  - The skips are the integration matrix (`BLENDER_MANUAL_BUILD_TESTS`) and the re-wrap index case.
  - Output: `$S/cp8/c5l3b-review/full.txt`.
- **Architecture script:**
  - 130 modules, **433** runtime edges, 331 top-level;
  - the same two runtime SCCs (sizes 2 and 14);
  - 27 private uses (22 names).
  - Identical to `scc-after.txt`.
  - The one new edge, `resources.sphinx_static_assets → common.scratch`, points downward. No cycle.
- **pyflakes** on the 6 changed files: clean.
- **Author's negative controls:** 14/14 recorded KILLED (B1–B8, B1b, R5a–d, plus L3's OM1). Not re-run. My
  mutants targeted the claims those controls do not cover:

  | Mutant | Result | Meaning |
  |---|---|---|
  | M1 | survived | dead branch, S1 |
  | M2 | survived | untested guard, S2 |
  | M7 | survived | lock placement not test-enforced, N4 |

  The tree was restored after each mutant and checked with `cmp`.
- **The seven §3a fields** are present in both `pre-commit-review.md` and `commit-message.txt`.
  - "Unnecessary complexity or duplication: none" is contested by S3.
  - "Removed: sync_shared's in-tree staging (impossible now)" is true for `sync_shared` only. See S1.
- **R4 is otherwise correct:** every publisher (`sync_shared`, `_refresh_shared`, `publish`) now stages outside
  the published folder, and `sync_shared`'s required `scratch=` is passed by its only production caller and by
  the updated test.

## Earlier findings

None carried into this increment. The L3 review runs in parallel. B2's fix touches `watcher.py`, which is an L3
file, so sequence it with the L3 review.

---

## Verification of fixes (second round)

```
Scope:   $S/cp8/c5l/L3/patch.patch (new) then $S/cp8/c5l/L3b/patch.patch (917 lines, relative to L3), on 91cd75731,
         in a fresh disposable worktree $S/cp8/c5l3b-review/v2 (removed at the end).
Method:  read the production and test diff; re-ran my probes (R3 corrected, see below) and R5; re-ran mutants
         M1, M2 and M7, plus two of my own for the two blocking fixes; ran the architecture script, pyflakes and
         the full suite; read pre-commit-review.md, the architecture-review addendum, commit-message.txt,
         fix/mutants.txt, fix/qual.out and fix/evidence/.
Verdict: ACCEPT
```

### Earlier findings

| Id | Status | Evidence |
|---|---|---|
| B1 · R3 orphaned native worker | **Resolved** | See below |
| B2 · R5 session lock only in synchronized mode | **Resolved in L3** | See below |
| S1 · dead in-place branch of `atomic_copy` | **Resolved** | See below |
| S2 · `.link-*` non-folder guard untested | **Resolved** | See below |
| S3 · duplication | **Resolved** | See below |
| S4 · records | **Resolved** | See below |
| N4 / M7 · lock placement not test-enforced | **Resolved** | See below |
| N7 · `_sync_shared_theme_static` | **Recorded for L3c** | Not changed, as intended |

- **B1 · R3 orphaned native worker.**
  - `run_native(..., *, owner)` now starts the worker with `pass_fds=(owner,)`, and `prepare_actual` passes
    `owner=scratch.owner`.
  - New test with the real `prepare_actual` / `run_native` (Sphinx replaced by a writer), plus a negative
    control.
  - My mutant **B1m**, which drops `pass_fds=(owner,)`, makes 8 tests fail.
  - Probe `probes/r3_orphan_v3.py`: see "Correction to my first-round probe" below.
- **B2 · R5 session lock only in synchronized mode.**
  - `watcher.run_live`: `descriptors = (descriptor,)` in every mode, with the control-folder owner added when
    synchronized.
  - `run_child`, `PrewarmedRenderer` and the English renderers (`english_edits.start(..., pass_fds=)` →
    `EnglishRenderer`) all receive it.
  - The unsynchronized HTTP server is deliberately left without it (watcher.py:1604–1608, reasoned in place).
  - Tests: `test_every_mode_hands_the_session_lock_to_every_child` and
    `test_prime_hands_the_session_descriptors_to_every_warm_renderer`.
  - My mutant **B2m**, which restores `descriptors = ()` when unsynchronized, makes 1 test fail.
  - `probes/r5_lock.py` re-run: the inheritance semantics are unchanged (synchronized: held by the orphan;
    `pass_fds=()`: free). The watcher no longer takes the `()` path in any mode.
  - Qualification row D (unsynchronized, watcher only SIGKILLed): `d_session_lock_held_by_orphan: true`, freed
    0.11 s later.
- **S1 · dead in-place branch of `atomic_copy`.**
  - `atomic_copy(src, dst, *, scratch)` now requires the argument, and the `dst.parent` branch is gone.
  - The docstring states the staging rule.
  - **M1** (staging beside `dst` again) now makes 2 tests fail.
- **S2 · `.link-*` non-folder guard untested.** The test now plants a file and a link to a folder under the
  prefix. **M2** (glob in place of `own_folders`) makes 1 test fail.
- **S3 · duplication.**
  - `common.scratch.own_folders(directory, prefix)` is the one ownership scan. It is used by
    `discard_publications`, `discard_link_staging` and `_discard_stages`.
  - `stage_prefix(kind)` replaces both prefix functions. No reference to the old names remains in tools/ or
    tests/.
  - `_discard_stages(directory, kind, is_leftover, message)` is the one stage sweep. The English sweep keeps
    its content rule (the author's mutant S3a is KILLED), and the environment sweep has none.
  - `_stage_owner_alive(name, kind)` no longer has a default.
  - `discard_abandoned_scratch` keeps its own scan, which is justified: it needs the stat result for the
    same-inode check and requires the private mode.
- **S4 · records.**
  - The R3 bullet in the architecture review is struck through and corrected, and the R5 claim carries a
    correction plus an addendum.
  - The docstrings (`run_native`, `_discard_stages`) and the commit message now state the invariants with
    their source.
  - Every qualification log is now non-empty: unbuffered stdout explains the earlier 0-byte logs.
- **N4 / M7 · lock placement not test-enforced.**
  - `test_every_sweep_runs_under_the_exclusive_root_lock` asserts that a shared nonblocking lock fails inside
    each sweep, in both `prepare` and `refresh_shared_images`.
  - **M7** makes 1 test fail.

### Correction to my first-round probe (honest record)

My first-round `r3_orphan.py` ran the parent with `capture_output=True`. The orphaned worker inherited those
pipes, so `subprocess.run` returned only when the worker exited. The sweep in that probe therefore ran
**after** the worker had finished, and its printed label "orphan still writing" was not proven by that probe.

B1 itself stands. The lock really was free while the orphan lived:
- the code shows no `pass_fds`;
- the author's new negative-control test shows the lock free while the orphan writes;
- the corrected probe below shows the same.

`probes/r3_orphan_v3.py` sends the parent's output to `/dev/null` instead. The worker writes for about 4 s
after its parent is SIGKILLed:

| Worker started as | Worker alive during sweep | Sweep result | After the worker exits |
|---|---|---|---|
| fixed `run_native` (`pass_fds=(owner,)`) | yes | removed 0 | sweep removed 1, no leftovers |
| old behaviour (`pass_fds=()`) | yes | **removed 1** | the orphan's `mkdir(parents=True)` **recreated the folder without its owner file**: a permanent leftover (`['.actual-static-p4vh2v5a']`) |

This confirms both consequences named in B1, and shows the fix removes them.

### Mutants (my own runs, in v2; tree restored and checked with `cmp` after each)

Focused set: `tests/resources`, `tests/assets`, `tests/livehtml` and `test_prewarmed_sphinx`. The baseline is
285 passed.

| Mutant | Result |
|---|---|
| M1 `atomic_copy` stages beside the destination | KILLED (2 failed) |
| M2 link sweep without `own_folders` | KILLED (1 failed) |
| M7 `discard_publications` before the root lock in `prepare` | KILLED (1 failed) |
| B1m `run_native` without `pass_fds=(owner,)` | KILLED (8 failed) |
| B2m unsynchronized `descriptors = ()` | KILLED (1 failed) |

The author's `fix/mutants.txt` records 18/18 KILLED, and the tree was clean after the restore.

### Qualification rows (`fix/evidence/qual.json`, logs present for every row)

- **B2: only the watcher SIGKILLed, during the actual-static worker.**
  - 1 orphan; `b2_owner_lock_held_by_orphan: [true]`; freed 0.47 s later.
  - The folder stays until the orphan exits, and C's start sweeps it (`c_ready` is empty).
  - No leftover process.
  - The first fix-round run is kept apart as `evidence-run1-b2-invalid`. Its trigger fired on row B's leftover
    folder before any worker ran, and the record says why. This is correctly not counted.
- **D: unsynchronized, only the watcher SIGKILLed 0.24 s after a vi stage appeared.**
  - 3 orphans: two prewarmed workers and the HTTP server.
  - The session lock was held by an orphaned worker and freed 0.11 s later.
  - The stage `…/.prewarmed-environment-29537-…` stays after the orphans exit.
  - `d_leftover_processes` lists the unsynchronized HTTP server, which by design does not hold the lock. The
    harness stopped it, and pid 29578 is no longer running (checked).
- **E: unsynchronized restart.**
  - The log reads "Prewarmed renderer removed 1 abandoned environment stage(s)", and the edit was served.
  - `e_after_render` and `e_after_stop` are empty for every family.

### Full suite and records

- **Full suite** (v2, repository root, owner command `-n 4 -p no:cacheprovider -rf -rs`, no path arguments):
  **1495 passed, 2 skipped**, 48 subtests, exit 0. **1497 collected**, as expected.
  - The skips are the integration matrix and the re-wrap index case.
  - That first run overlapped my mutant runs in the same worktree, so I re-ran it on the restored tree. The
    clean re-run's result is in `$S/cp8/c5l3b-review/full-v2-clean.txt`; see the final line below.
- **Architecture script:**
  - 130 modules, **436** runtime edges, 334 top-level;
  - the same two runtime SCCs (sizes 2 and 14);
  - 27 private uses (22 names).
  - This matches the record. Relative to L3, L3b's three new edges all point down to `common.scratch`. No cycle.
- **pyflakes** on the 9 changed files: clean.
- **The seven §3a fields** are present in the commit message and the pre-commit review, and are now consistent
  with the code: one ownership scan, one stage sweep, one prefix rule, and the in-place branch removed.

### Residual notes (non-blocking)

- **R1.** An orphaned **unsynchronized** HTTP server survives a watcher SIGKILL (row D) without the session
  lock, by design. It does not write stages, but it keeps the port. That is outside L3b. Worth an L3c or
  lifecycle row if one is not already planned.
- **R2.** Previously, English stages had to be real folders only. They now also need this user's ownership
  (`own_folders`). That is stricter: a foreign-owned stage is kept. The record states this side effect.
- **R3.** Two first-round notes still stand and need no action: N1 (PID reuse only keeps a stage longer) and N2
  (an all-digit legacy suffix, probability about 3.5e-5).
- **Clean full-suite re-run** on the restored tree (`full-v2-clean.txt`): **1495 passed, 2 skipped**, 48 subtests,
  exit 0, 201 s. The same 2 skips. 1497 collected.

**Final verdict: ACCEPT.** Every blocking and should-fix finding is resolved and re-checked. B2 is resolved in
L3, so L3b must commit after L3 (the planned order).
