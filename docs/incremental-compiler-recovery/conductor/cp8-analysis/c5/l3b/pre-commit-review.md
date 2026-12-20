# CP8 C5 L3b: abandoned resource and environment-stage temporaries (R1–R5): pre-commit review

- **Base:** HEAD 91cd75731 (C3f 7e5fcab7f plus its documentation-only record) plus L3 (`../L3/patch.patch`,
  which is under independent review). L3b applies on top of L3: it imports `common.scratch`, and it has hunks
  in `prewarmed_sphinx.py`. The commit order is therefore L3, then L3b.
- **Architecture review:** `architecture-review.md` was written before the code. The R5 addendum was written
  before the R5 code, after C3f landed.
- **Scope (Conductor, 04:2x):** one increment for R1–R5. The `.serve_docs_reload.<port>` and
  `.searchindex.pkl.gz.*` families become L3c, after the logging lane lands.

## Files (`files.txt`, explicit paths)

Production:
- `tools/resources/prepared_tree.py`: `publication_scratch`, `discard_publications`, `sync_shared(scratch=)`,
  and the sweeps placed under the exclusive `.lock`.
- `tools/resources/images.py`: `discard_link_staging`.
- `tools/resources/sphinx_static_assets.py`: `OwnedScratch` for `.actual-static-*`, the sweep in
  `prepare_actual`, and `publish` staging in `publication_scratch`.
- `tools/translations/prewarmed_sphinx.py` (R5 hunks only; the file is also in L3):
  `environment_stage_prefix`, `discard_abandoned_environment_stages`, `_stage_owner_alive(prefix=)`, and the
  sweep at `PrewarmedRenderer` start.

Tests:
- `tests/resources/test_resource_temporaries.py` (new, 5 tests);
- `tests/translations/test_prewarmed_sphinx.py` (+2 tests);
- `tests/resources/test_prepared_tree.py`: `sync_shared` now gets its required staging folder.

No C3f file, logging-lane file or `test_architecture.py` is touched. LEDGER is left to the Conductor.

## §2 addition inventory

| Kind | Item | Why | Why not existing |
|---|---|---|---|
| Function | `prepared_tree.publication_scratch(root)` | one staging place for every copy made under the exclusive `.lock` (R1, R4) | replaces the inline `TemporaryDirectory` of `_refresh_shared`; now shared by its three call sites |
| Function | `prepared_tree.discard_publications(root)` | removal under the next exclusive lock (liveness rule c) | no sweeper existed; `reconcile` does not visit the root |
| Function | `images.discard_link_staging(directory)` | removes `.link-*` left by a killed `set_link` in a language folder, by shape | `reconcile` already removes these in the folders it manages; a language folder is the one parent it never visits |
| Function | `prewarmed_sphinx.environment_stage_prefix()` | puts the creating watcher's PID in the stage name | mirrors `english_stage_prefix()` |
| Function | `prewarmed_sphinx.discard_abandoned_environment_stages(directory)` | R5 sweep at renderer start | `discard_stale_stages` checks English stage contents (named files only), but an environment stage holds a pickle and nested pages. The PID probe is shared through `_stage_owner_alive(prefix=)`. |
| Parameter | `sync_shared(..., *, scratch)` (required) | in-tree staging must not remain possible | a default would keep the R4 path |
| Parameter | `_stage_owner_alive(name, prefix=ENGLISH_STAGE_PREFIX)` | one PID-in-name parse for both stage kinds | — |
| Persisted | stage name `.prewarmed-environment-<pid>-<random>` | liveness | temporary. The consumers (`_environment_snapshot`, `mihr_multi_render._staging_directory`, `serving._is_staged_page`) check only the prefix. |
| Internal dependency | `resources.sphinx_static_assets` → `common.scratch` | downward | — |
| New module, class, switch, lock, rename, format | none | | |

## Architecture report (`python3 tests/architecture/test_architecture.py`)

| Tree | Modules | Runtime edges | Top-level edges | Runtime SCCs | Private cross-module uses |
|---|---|---|---|---|---|
| Base 7e5fcab7f (clean worktree) | 129 | 428 | 326 | 2 (sizes 2 and 14) | 27 (22 names) |
| L3 alone (`../L3/full.txt`) | 130 | 432 | 330 | same 2 | 27 (22 names) |
| L3 + L3b (`full.txt`) | 130 | 433 | 331 | same 2 | 27 (22 names) |

- L3b adds one edge, `resources.sphinx_static_assets` → `common.scratch`. `common.scratch` imports only the
  standard library, so no SCC can form through it.
- `LOCKS`, `RENAMES` and `RETIRED` are unchanged:
  - no new flock site; `OwnedScratch` and `discard_abandoned_scratch` are already catalogued;
  - no new rename; `atomic_copy` and `set_link` keep theirs;
  - no retired symbol.

## Tests and negative controls

| Test | Proves |
|---|---|
| `test_a_shared_copy_killed_midway_does_not_block_the_next_preparation` | R1, R4: a child is killed by SIGKILL right after its first `shutil.copy2` during `sync_shared`. Nothing is left in `shared/_images`. The next preparation copies the file and removes the staging folder. |
| `test_a_generated_copy_killed_midway_does_not_block_the_next_preparation` | R3, R4: the same during the generated-static `publish`. `_static` is unchanged. The killed `.actual-static-*` carries its owner file, and the next `prepare_actual` removes it and the publication staging. |
| `test_the_next_lock_holder_removes_only_staging_folders` | R1: removal through both `prepare` and `refresh_shared_images`. A symbolic link or a file with the prefix is kept, and so is the link's target. |
| `test_link_staging_left_in_a_language_folder_is_removed_by_shape` | R2: an empty folder, or one holding only `link`, is removed; one holding another file is kept. |
| `test_actual_static_scratch_is_removed_only_when_its_owner_is_gone` | R3: a folder held by a live child is kept, and so is a legacy folder with no owner file. |
| `test_an_abandoned_environment_stage_is_removed_and_nothing_else` | R5: a dead-PID stage with nested content is removed. A live-PID stage, a legacy name, a file and a link are kept. |
| `test_a_starting_renderer_removes_abandoned_stages_before_its_worker` | R5: the sweep runs in `PrewarmedRenderer.__init__`, before the worker is spawned. |

**Negative controls.** All of them ran in named disposable worktrees, since removed:
`$S/cp8/c5l/L3b/negwt` and `negwt5`.
- 14/14 mutants were KILLED (`negative-controls.txt`, `negative-controls-r5.txt`); the restored tree passes.
- Resources mutants:
  - B1 and B1b: no publication sweep in `prepare` / in `_refresh_shared`;
  - B2 and B3: staging back in the published folder (`sync_shared` / `publish`);
  - B4: no link sweep;
  - B5: any `.link-*` shape removed;
  - B6: `TemporaryDirectory` without an owner file;
  - B7: no actual-static sweep;
  - B8: the sweep follows links and files.
- R5 mutants:
  - R5a: no sweep at renderer start;
  - R5b: PID liveness ignored;
  - R5c: no real-directory check;
  - R5d: prefix without a PID.
- The run also included the L3 mutant OM1, KILLED.

## Validation

- **Focused suites.** `tests/livehtml`, `tests/resources`, `tests/architecture`, `test_common_scratch`, the
  `environment_git` abandoned and retention tests, and `test_prewarmed_sphinx` (9 tests) all pass.
- **Full tree.** From the root, with no path arguments, on HEAD 91cd75731 + L3 + L3b in the main checkout
  (`full.txt`):
  - 1482 passed, 2 skipped, exit 0;
  - 1484 collected = 1456 (C3f) + 21 (L3) + 5 (`test_resource_temporaries`) + 2 (`test_prewarmed_sphinx`).
  - The skips are the usual two: the integration matrix, which needs `BLENDER_MANUAL_BUILD_TESTS`, and the
    re-wrap index case.
- **Reduced Manual SIGKILL qualification** (`qual.py`, `qual.json`, `evidence/`). It ran on a disposable clone,
  `$S/cp8/c5l/L3b/rm`, made from the L3 clone with the current `tools/` and `build_files/`, using
  `liveall en,vi,fr` with MIHR, synchronized Find, DOM and authoritative Git, and build root `build/l3b`.
  - **A. Cold start, everything killed by SIGKILL 1.57 s in, while a shared copy was staged.**
    `.shared-publication-wwtaaqml` was left. No `tmp*` file was in `shared/` or in any `_static`.
  - **B. Restart, everything killed by SIGKILL 1.33 s in, while the actual-static worker ran.**
    `.actual-static-9qglqpa2` was left, with its owner file. The publication staging from A was already gone.
  - **C. Restart to ready.** All families were at zero: no publication or link staging, no actual-static
    folder, no `tmp*` file, no environment stage. Nothing was deleted by hand.
  - **D. A vi PO save; the watcher's process group was killed by SIGKILL 0.276 s after the stage appeared.**
    - `.doctrees/vi/.prewarmed-environment-48039-sovn74_7` was left, carrying the killed watcher's PID 48039.
    - The orphaned renderer held the session lock for another 0.2 s.
    - The stage was still there after the orphan exited.
  - **E. Restart, then a second save.** The page was served with the new text. The log reads
    `Prewarmed renderer removed 1 abandoned environment stage(s)`, and the stage count is 0. A SIGINT stop
    leaves 0 of every family.
  - The PO file was restored. No qualification process remains.
- **Cost.**
  - The sweeps make one `scandir` of the root and one of each prepared language folder, under a lock that is
    already held.
  - At each renderer start there is one glob of the language's doctree folder.
  - Each native initialisation makes one `open` and one `flock`.
  - No per-file system call was added.
- **Observation.** `/tmp/manual-view-cpkt500t` appeared at 04:37:06 with no owner file. It is held by PID 49235,
  `serve_docs.py` from `$S/cp8/logimpl/q/rm-base`: the logging lane's pre-L3 base clone, which is live. It is
  not from this run; my session folders carry `.serving-owner`.

## §3a code-retirement assessment

```
Introduced:   publication_scratch and discard_publications (prepared_tree); discard_link_staging (images);
              OwnedScratch and discard_abandoned_scratch use in sphinx_static_assets; environment_stage_prefix and
              discard_abandoned_environment_stages (prewarmed_sphinx); 7 permanent tests.
Superseded:   in-place staging by atomic_copy in sync_shared and publish; the inline publication
              TemporaryDirectory in _refresh_shared; TemporaryDirectory for .actual-static-*; environment stages
              without the creator PID.
Removed:      the tempfile import of sphinx_static_assets; sync_shared's in-tree staging, which is impossible now
              that scratch is required; the inline TemporaryDirectory call in _refresh_shared.
Remains, and why: cleanup(scratch) in sphinx_static_assets (the existing hook, now OwnedScratch.cleanup);
              reconcile's own removal of undesired real folders (it already covers every managed folder);
              legacy .actual-static-* folders and environment stages without ownership proof are left by
              design (none exist in the checkout now).
Temporary or experimental code remaining: none.
Permanent behavioural coverage preserved: yes. Every existing resources, prewarmed and LiveHTML test passes
              unchanged, apart from the staging argument in SharedCopyRecoveryTests.
Unnecessary complexity or duplication: none. One PID parse serves both stage kinds; one staging helper
              serves the three copy sites.
```

## Sequencing and open items

- **Commit order.** L3b commits after L3. If the L3 review changes `prewarmed_sphinx.py`, the R5 hunks will
  need re-applying, which is a rebase of the L3b patch only.
- **L3c.** `.serve_docs_reload.<port>` and `.searchindex.pkl.gz.*` follow once the logging lane lands.

## Independent review fixes (`review-c5l3b.md`: B1, B2, S1–S4, M7)

Done in the main checkout. `patch.patch` (917 lines) and `files.txt` (9 paths) are regenerated **relative to
the new L3** (`git diff --cached <L3 tree>` in the disposable L3+L3b worktree `$S/cp8/c5l/L3b/wt`); the earlier
ones are kept as `*-before-review-fixes.*`. HEAD + `L3/patch.patch` + `L3b/patch.patch` reproduces the
checkout byte for byte (`cmp`, disposable worktree, removed). New in the file list:
`tests/resources/test_sphinx_static_assets.py` (the runner signature) and `tools/common/scratch.py`
(`own_folders`).

| Item | Fix | Proof |
|---|---|---|
| B1 (R3) | `run_native(..., *, owner)` starts the worker with `pass_fds=(owner,)`; `prepare_actual` calls the runner with `owner=scratch.owner` (test runners take it). `test_a_worker_orphaned_by_a_killed_preparation_keeps_its_scratch_until_it_exits` runs the real `prepare_actual` and `run_native` in a child (Sphinx replaced by a worker module that writes for ~1.5 s), SIGKILLs the child once the worker runs: the sweep keeps the folder while the orphan lives and removes it after; all 30 writes landed. `test_negative_control_a_worker_without_the_descriptor_leaves_its_scratch_unprotected`: the same run with the worker started without the descriptors — the owner lock is free while the orphan writes. | mutant L3b-B1 KILLED; qualification B2 |
| B2 (R5) | Fixed in L3 (descriptor plumbing), see L3's record. The sweep's docstring states the invariant and its source. | L3 F1–F3; qualification D |
| S1 | `atomic_copy(src, dst, *, scratch)`: required; the `dst.parent` branch removed. | M1 KILLED |
| S2 | The `.link-*` test also plants a file and a link to a folder under the prefix; both stay. | M2 KILLED |
| S3 | `common.scratch.own_folders` (one ownership scan, used by `discard_publications`, `discard_link_staging` and both stage sweeps); `stage_prefix(kind)` replaces the two prefix functions; `_discard_stages` is the one stage-sweep skeleton; `_stage_owner_alive(name, kind)` has no default. `discard_abandoned_scratch` keeps its own scan (stat result for the inode check, private mode). Side effect: English stages now also need this user's ownership. | B8, R5c, S3a KILLED |
| S4 | Architecture review (R3 bullet struck through and corrected; R5 claim corrected; addendum), docstrings and commit message corrected. Empty logs: Python's stdout to a file is block-buffered and the watcher was SIGKILLed before a flush; the fix-round harness sets `PYTHONUNBUFFERED=1` and every row now has its log. | evidence below |
| M7 | `test_every_sweep_runs_under_the_exclusive_root_lock`: each staging sweep, in `prepare` and in `refresh_shared_images`, finds the root `.lock` held exclusively (a fresh shared nonblocking lock fails). | M7 KILLED |
| N7 | `shared_assets._sync_shared_theme_static` (non-atomic `unlink` + `copy2` into `shared/_static`): recorded for L3c, not changed. | — |

**Mutants** (`fix/mutants.py`, `fix/mutants.txt`; disposable `L3b/wt`, restored from the index, clean at the
end): my B1, B1b, B2–B8 and R5a–R5d adapted to the merged helpers, L3b-B1 (worker without the descriptor),
S3a (English content rule dropped), and the reviewer's M1, M2, M7: **18/18 KILLED**.

**SCC report, L3+L3b** (`full.txt`): 130 modules, **436** runtime edges, 334 top-level, the same 2 SCCs, 27
private uses (22 names). L3b adds three edges, all down to `common.scratch`: `resources.sphinx_static_assets`,
`resources.images`, `resources.prepared_tree`.

**Full tree, L3+L3b** (`full.txt`; `L3b/wt`, repository root, no path arguments): **1495 passed, 2 skipped,
exit 0; 1497 collected** = 1487 (L3) + 7 (L3b before) + 3 (orphan worker, its control, lock placement).

**Reduced Manual qualification, fix round** (`fix/qual.py`, `fix/qual.out`, `fix/evidence/`; disposable
clone `L3b/rm` with the checkout's tools; root `build/l3bfix2`; `liveall --langs en,vi,fr`, MIHR, authoritative
Git; rows A–C synchronized, D–E unsynchronized). Logs are present for every row.

| Row | Kill | After the kill | Recovery |
|---|---|---|---|
| A | every process, 1.54 s into a cold start, while a shared copy was staged | one `.shared-publication-*` | swept by B's start |
| B | every process, 1.38 s into the restart, during the actual-static worker | one `.actual-static-*` with its owner file | swept by B2's start |
| B2 | **the watcher only**, 1.27 s in, while the actual-static worker ran (L3b B1) | the worker orphaned (1 process); its folder's owner lock **held by the orphan**, freed 0.47 s later when it exited | swept by C's start |
| C | — (restart to ready, then SIGINT) | every family empty | — |
| D | **the watcher only**, of an **unsynchronized** session, 0.24 s after a vi save created its environment stage (L3b B2) | 3 orphans (two prewarmed workers, the HTTP server); the session lock **held by an orphaned worker**, freed 0.11 s later when the workers exited; the HTTP server kept running **without** the lock and was stopped by the harness | — |
| E | — (unsynchronized restart, a vi save, SIGINT) | log: "Prewarmed renderer removed 1 abandoned environment stage(s)"; the edit served; every family empty | — |

The first fix-round run (`fix/evidence-run1-b2-invalid/`, `fix/qual-run1-b2-invalid.out`) is kept but not
counted: its B2 trigger fired on row B's leftover folder (0.012 s), before any worker ran. The trigger now
needs a new folder and a running worker. Its other rows agree with the counted run.

**`/tmp/manual-view-*`:** 13 now, none with an owner file, so none was made by L3 code (my sessions and test
runs all carry `.serving-owner` and are removed). 10 appeared at 04:38–04:42 and one at 05:12:41, while
other lanes' pre-L3 worktrees were running; 2 predate today. Left alone.

### §3a, revised

```
Introduced:   publication_scratch and discard_publications (prepared_tree); discard_link_staging (images);
              common.scratch.own_folders; OwnedScratch for .actual-static-* and run_native's owner descriptor;
              prewarmed_sphinx.stage_prefix, _discard_stages and discard_abandoned_environment_stages;
              10 permanent tests.
Superseded:   in-place staging by atomic_copy; the inline publication TemporaryDirectory in _refresh_shared;
              TemporaryDirectory for .actual-static-*; environment stages without the creator PID;
              english_stage_prefix (stage_prefix); discard_stale_stages' own loop (_discard_stages).
Removed:      atomic_copy's optional scratch and its dst.parent branch; the tempfile import of
              sphinx_static_assets; the stat imports and scandir/lstat loops of images.discard_link_staging and
              prepared_tree.discard_publications; prewarmed_sphinx's function-level shutil import and S_ISDIR
              import; english_stage_prefix; _stage_owner_alive's default prefix.
Remains, and why: cleanup(scratch) (existing hook); reconcile's own removal of undesired real folders;
              discard_abandoned_scratch's own scan (inode identity and private mode need the stat result);
              legacy folders without ownership proof; _sync_shared_theme_static (L3c).
Temporary or experimental code remaining: none.
Permanent behavioural coverage preserved: yes.
Unnecessary complexity or duplication: corrected from the earlier "none" (review S3): now one ownership scan,
              one stage sweep and one stage-prefix rule.
```

## Count update after L3's verification item V1 (record only; no L3b file changed)

L3 gained one test, so the L3+L3b full tree (`full.txt`, rerun in `L3b/wt`) is now **1496 passed, 2 skipped,
exit 0; 1498 collected** = 1488 (L3) + 10 (L3b). SCC unchanged: 130 modules, 436 runtime edges, 334
top-level, same 2 SCCs, 27 private uses. `patch.patch` regenerated relative to the new L3: byte-identical.
