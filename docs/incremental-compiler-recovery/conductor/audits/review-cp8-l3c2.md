# Independent review: CP8 C5 L3c-2 (search-index stage; atomic shared theme refresh)

```
Scope:    $S/cp8/c5l/L3c2/patch.patch (sha256 abaad4fb2885916d…), written on d8c2bdacb, applied with --3way
          (all clean) on origin e3a681813 in the disposable worktree $S/cp8/l3c2-review/wt.
          tools/search/index_builder.py (write_index), build_files/extensions/shared_assets.py
          (_sync_shared_theme_static), build_files/extensions/search_index_builder.py (docstring),
          tests/search/test_index_stage_lifecycle.py (new), tests/assets/test_shared_assets.py (+4 tests).
Method:   read the patch and its context: common.scratch (OwnedScratch, discard_abandoned_scratch, logging),
          resources.images.atomic_copy, index_builder.build_compiled_index.guarded_publish,
          shared_assets._shared_root / on_build_finished / link_or_copy. Read every record.
          Ran my own probes ($S/cp8/l3c2-review/probes/):
            - concurrency.py: 4 index writers + 4 theme refreshers + 1 reader;
            - killpoints.py: SIGKILL at 5 index points and 2 theme points.
          Ran my own mutants X6–X8, pyflakes and the architecture script.
          Applied the logging L3c patch in both orders (wt-ab, wt-ba).
          Ran the full suite with the owner command.
Standards: architecture.mdc, development-discipline.mdc; skills independent-review, robustness-guidelines,
          pre-commit-review §2/§3a, code-retirement.
Verdict:  ACCEPT (no blocking finding; two should-fix test gaps, best closed before the commit)
```

## Findings

**Should-fix**

- **S1 · `index_builder.write_index`: mode 0600 of the published index is not pinned by any test.**
  - The record keeps `NamedTemporaryFile` on purpose, so that the published index stays `-rw-------`, and
    the brief requires 0600.
  - My mutant **X7** adds `os.chmod(tmp, 0o644)` before publication: 173/173 pass (tests/assets, tests/search,
    test_common_scratch). No test in tests/search asserts the mode.
  - The behaviour itself is correct today: my kill-point probe found 0o600 after every point, and the
    concurrency probe found 0 wrong modes in 16,766 polls.
  - Fix: add `stat.S_IMODE(out.stat().st_mode) == 0o600` to one T6 test, with this mutant as its negative
    control.
- **S2 · `shared_assets._sync_shared_theme_static`: the "sweep first, even when nothing is refreshed" order is
  not pinned.**
  - My mutant **X6** moves the sweep into the lazy branch, so it runs only when a file needs refreshing:
    173/173 pass. T8 always refreshes one file.
  - Under X6 an abandoned theme stage would stay until the next theme edit. Most builds change no theme file,
    as the record itself says.
  - The code is correct today: killpoints `theme-after-rename` shows the next no-change refresh removing the
    killed stage.
  - Fix: extend `test_a_build_with_no_theme_change_makes_no_stage`, or add a test, so that an abandoned stage
    is removed by a build that refreshes nothing.

**Notes**

- **N1 · Hard-link mode (`shared_assets_link_mode` auto → hardlink fallback).** A language file hard-linked to
  the shared file keeps the old inode after the refresh. This was already true before the patch (the old
  `unlink` + `copy2` also made a new inode), so the patch does not change it. `_dedup_subdir(force_shared=True)`
  relinks afterwards. Symlinked languages, which are the default and what Q3 measured, see the edit at once.
- **N2 · A symbolic link at the shared path is replaced by a regular file.** That matches the old behaviour,
  and T9 pins it. The link's target is untouched (T9's `elsewhere` stays `OLD`).
  - Directory links inside the shared root are written through, as before.
  - If a configured `shared_assets_root/_static`, or a subfolder of it, were a link to **another file system**,
    `os.replace` from the stage in the shared root would now raise `EXDEV`; the old direct copy did not. No
    layout in the repository creates such a link (`_shared_root` is `outdir/../shared` or a configured real
    path), so I record it as a constraint, not a defect.
- **N3 · Mutant X8,** which moves the index sweep to after the stage is created, is equivalent and survives
  correctly. The sweep opens a new open-file description, so `flock` conflicts with the writer's own lock even
  inside the same process: the live stage is kept. The concurrency probe confirms this across processes.
- **N4 · `_seed_or_link` and `_apply_overrides`** still copy directly into the shared and language trees. The
  record declares this as remaining, with a proposed follow-up. Agreed: it is another operation.
- **N5 · Full-suite load.** The 5-minute load was 9.93 when the run started. Other agents' Sphinx runs pushed it
  to 40.66 by the end, which is outside my control. The run was green; the elapsed time (414 s) reflects the
  contention.

## 1. Sweep safety

- **Liveness is `OwnedScratch`'s owner-file `flock`.**
  - The writer holds the lock from before the folder is usable until `cleanup` has removed it.
  - The sweep takes a nonblocking exclusive lock on a newly opened descriptor. `flock` locks belong to the open
    file description, so a live stage refuses the sweep even from another thread of the same process.
  - The creator/sweeper race is handled by L3's retry and same-file check.
- **No child process uses either stage,** so `pass_fds` does not apply:
  - `write_index` and the theme refresh spawn nothing while the stage lives;
  - a stage is created and removed inside one call;
  - Sphinx's parallel workers are forked only during the read and write phases, before `build-finished`.
- **Sharing:**
  - Several legacy language builds share the theme root: each makes its own `mkdtemp` stage and refuses the
    others' while they live.
  - The index directory is per language. Concurrent writers to the same index (background search) each keep
    their own stage.
- **Concurrency probe** (4 writer processes on one index, 4 refresh processes on one shared root, 150
  iterations each, and a reader polling both):
  - 0 errors in every writer;
  - 16,766 polls: 0 missing and 0 partial theme files; 0 unreadable or wrong-mode indexes;
  - no stage left at the end.
- **Prefixes.** `.search-index-stage-` and `.shared-theme-stage-` are not prefixes of each other or of any other
  family (`.serving-owner`, `.actual-static-`, `.shared-publication-`, `.link-`, `.find-native-`). They live in
  different folders: the language output folder and the shared root.
  - The legacy loose `.searchindex.pkl.gz.*` names do not match `.search-index-stage-`.
  - `discard_abandoned_scratch` would refuse a loose file anyway (not a private folder with an owner file).
  - T6 pins that legacy files are kept.
- **The owner's preservation rule holds.** Only private, owner-file folders with the prefix and a free lock
  are removed. HTML, `_static`, `_images`, the index and shared resources are never candidates.

## 2. Index publication (`write_index`, `guarded_publish`)

- **Same rename, same folder.** The temporary is a `NamedTemporaryFile` (mode 0600) in a stage folder that is a
  child of `out_path.parent`, so `os.replace` remains a same-device rename.
- **`guarded_publish` is unchanged.** It still runs the render lock, the generation check, `os.replace`,
  `sync_directory` and `acknowledge`.
  - A refused generation (`RuntimeError`) leaves the old index, and the stage's `with` removes the temporary.
  - The stage is removed only after the publish returns.
- **SIGKILL at each point** (`killpoints.py`):

  | Kill point | Index after the kill | Mode | Left behind | After the next write |
  |---|---|---|---|---|
  | after the stage is made | old | 0o600 | the stage | nothing |
  | mid-write | old | 0o600 | the stage | nothing |
  | after the temporary is durable | old | 0o600 | the stage | nothing |
  | after the rename, before the directory sync | new | 0o600 | the stage | nothing |
  | inside the stage cleanup | new | 0o600 | the stage | nothing |

  The index is always the old one or the new one, and always readable.

## 3. Theme files

- **Atomic publication.** `atomic_copy` stages the copy, syncs it and renames it over the target, so a reader
  sees the old file or the new one.
  - Kill-point probe, mid-copy: the shared file stays `OLD`, `_static` holds only `t.css`, and the stage is
    left in the shared root, to be removed by the next refresh.
  - Kill-point probe, after the rename: the file is new, and the stage is removed by the next refresh, which
    changes nothing.
  - Concurrency probe: 0 missing and 0 partial in 16,766 polls with 4 concurrent refreshers.
  - This agrees with the author's Q3 (0 missing in 674 polls).
- **Symbolic and hard links:** see N1 and N2. Behaviour is unchanged from before the patch, apart from the
  cross-device constraint in N2.

## 4. Lazy stage creation (the deviation from the record)

- The stage is created on the first file that needs a refresh, after `ensuredir(shared_root)`.
  `test_a_build_with_no_theme_change_makes_no_stage` pins this (the author's M5 is killed).
- **Exceptions:**
  - `finally: stage.cleanup()` runs whenever a stage exists.
  - If `OwnedScratch` itself raises, `stage` stays `None` and nothing is left: `mkdtemp` and the owner file are
    cleaned up inside `OwnedScratch`.
  - If `atomic_copy` raises, its own `finally` removes the temporary, the stage is removed, and the exception
    propagates as the old `copy2` failure did. T7 pins this.
- The deviation is sound and recorded. The only gap is S2: the sweep happens before the lazy branch, but no test
  pins that.

## 5. Logging / `-W`

- `common.scratch` logs through `sphinx.util.logging.getLogger` (`sphinx.common.scratch`), and only at INFO: a
  removal that fails, and its count. There is no `warning` call anywhere in `common.scratch` or
  `resources.images`, and the patch adds no logger call.
- A kept folder therefore cannot fail a `-W` build.
- A real failure to create a stage (an `OSError`) raises, as `NamedTemporaryFile` did before. That is an error,
  not a warning, and the behaviour is unchanged.

## 6. Collision with logging L3c

- **Patch:** `tests/project_files/c5-logging/L3/L3c/patch.patch`, sha256 bc72eb2d…
- **Textual overlap: none.** Both patches touch `tools/search/index_builder.py`, but L3c's hunks are lines
  29–40 (removing the `debug_log` shim) and `build_index` / `_main` (`debug_log` → `_logger.debug` /
  `_logger.error`). L3c-2's hunks are the import block, the prefix constant and `write_index`.
- **Both orders apply cleanly with `--3way`,** and give byte-identical trees (`wt-ab` and `wt-ba`).
- **Semantic overlap: none.**
  - L3c does not touch `write_index` or the stage.
  - L3c-2 adds no `debug_log` call and no logger call.
  - `build_index` still calls `write_index` with the same arguments.
- **Combined tree (L3c-2 + L3c):**
  - focused run of tests/search, tests/assets, test_common_scratch, the two logging test files and
    tests/architecture: **235 passed**;
  - 1629 collected (1621 + 8 from L3c).
- **Order:** no dependency in either direction. Commit L3c-2 first: it is accepted now and its suite was run
  on the current origin, while L3c still has fixes awaiting verification. L3c then follows. Whichever comes
  second needs its own exact-commit suite.

## 7. Tests and evidence

- **Full suite** (wt = e3a681813 + L3c-2, repository root, `python3 -m pytest -q -n 4 -p no:cacheprovider -rf -rs`,
  no path arguments):
  - **1619 passed, 2 skipped** (the integration matrix and the re-wrap index case), 48 subtests, exit 0, 414 s;
  - **1621 collected**, which matches the record (1613 + 8);
  - load: start 09:29:42 `{2.32 9.93 16.70}`, end 09:36:36 `{50.76 40.66 29.30}`;
  - output in `$S/cp8/l3c2-review/full.txt` and `full-load.txt`.
- **Author's negative controls and mutants** (N4–N7, M1–M5): recorded as 9/9 killed in `mutants.txt`. Each one
  matches a test that fails for the right reason. I did not re-run the author's script (§24.1); I ran my own.
- **My mutants** (focused set, baseline 173 passed; tree restored and checked with `cmp`):

  | Mutant | Result | Meaning |
  |---|---|---|
  | X6 sweep only on refresh | survived | S2 |
  | X7 index mode 0644 | survived | S1 |
  | X8 index sweep after the stage is made | survived | equivalent, N3 |

- **Q2 and Q3** (author's `qual/qual.json`):
  - Q2: a SIGKILLed writer left only its stage (the temporary and the owner file); the next English build
    removed it; the index bytes are unchanged and 0 legacy loose files were found.
  - Q3: 0 missing in 674 polls; en and vi resolve to the edit; the abandoned stage was removed and the live one
    kept, then removed once it exited; the source and the shared file were restored.
  - I did not re-run Q2 and Q3 on a Reduced Manual clone. My probes cover the same claims at higher volume
    (16,766 polls, 7 kill points).
- **pyflakes** on the 5 changed files: clean.
- **Architecture script:** 131 modules, **452** runtime edges, 350 top-level, the same two SCCs (sizes 2 and 14),
  27 private uses. This matches `full.txt`/`arch-diff-patch.txt`. The new edges `search.index_builder`,
  `shared_assets` → `common.scratch` and `resources.images` point downward. No new cycle.

## 8. Records (§3a)

- All seven fields are present in `pre-commit-review.md` and `commit-message.txt`.
- **Removed** is accurate: the `try/finally tmp.unlink`, and the theme `ensuredir(shared_file.parent)`, unlink
  and `copy2`, with no parallel path. `shutil` and `ensuredir` remain in use elsewhere in the module (pyflakes
  clean).
- **Remains** is justified (N4).
- **Unnecessary complexity: none.** I agree; the lazy stage is 4 lines and it is pinned.
- The architecture review was written before the code and records the lazy-stage deviation.
- The record's base is d8c2bdacb. On origin e3a681813, the patch applies cleanly and gives the same edge counts
  and the same 1621 collected.
- The full-suite load the author recorded (end 11.51) is above 10. This run had 9.93 at the start, under
  heavier interference.

## Verdict

**ACCEPT.** S1 and S2 are test gaps in behaviour that is correct today. Add both tests, each with my mutant as
its negative control, before the commit. They need no re-review.

---

## Verification of fixes

```
Scope:   tests/project_files/c5-l3c/L3c2/patch.patch (sha256 4fdbce1f67b3d2f2…, rebased onto f4d9e815c), applied with
         --3way (all clean) on origin 0639a9e6f in a fresh worktree $S/cp8/l3c2-review/v2 (removed afterwards).
Verdict: ACCEPT. Both should-fix findings are resolved; nothing is open.
```

| Finding | Status | Evidence |
|---|---|---|
| S1: index mode 0600 not pinned | **Resolved** | See below |
| S2: sweep-first on a no-change build not pinned | **Resolved** | See below |
| N2: EXDEV constraint | **Recorded** | See below |

- **S1.** `test_a_killed_writers_stage_is_removed_by_the_next_write` now asserts
  `stat.S_IMODE(out.stat().st_mode) == 0o600`. My mutant **X7** (`os.chmod(tmp, 0o644)` before publication) is
  now **KILLED**: 1 failed, 178 passed.
- **S2.** The new `test_a_build_with_no_theme_change_makes_no_stage_and_still_sweeps` plants an abandoned owned
  stage (owner descriptor closed) and refreshes with no change. It asserts that no stage is made and that the
  abandoned one is removed. My mutant **X6** (theme sweep moved into the lazy branch) is now **KILLED**: 1 failed,
  178 passed.
- **N2.** The EXDEV constraint (a shared `_static` linked to another file system) is recorded in
  `architecture-review.md:78`, `pre-commit-review.md:87` and `commit-message.txt:41`.
- **Production code is unchanged** from the version I reviewed. The two production files differ from it only by
  the rebase (same `write_index` and `_sync_shared_theme_static`).

**Re-runs on v2**

- **Mutants** (focused set tests/assets, tests/search, test_common_scratch; baseline **179 passed**; tree
  restored and checked with `cmp`):

  | Mutant | Result |
  |---|---|
  | X6 | KILLED |
  | X7 | KILLED |
  | X8 | survives, as expected: it is equivalent (N3) |

- **`probes/killpoints.py`:** the same outcome as in round one at all 7 points.
  - Index: old or new, readable and mode 0600 at every point; the next write leaves no stage.
  - Theme: the file is old after a mid-copy kill and new after a kill following the rename; the next refresh
    leaves no stage.
- **`probes/concurrency.py`:** 9,191 polls, 0 missing or partial theme files, 0 bad indexes, no leftover stages.
- **pyflakes** on the 5 changed files: clean.
- **Architecture script:** 131 modules, 454 runtime edges, 352 top-level, the same two SCCs (sizes 2 and 14),
  27 private uses. That is base 0639a9e6f plus the same edges as before.
- **Full suite** (v2, repository root, owner command `-n 4 -p no:cacheprovider -rf -rs`, no path arguments):
  - **1638 passed, 2 skipped** (the integration matrix and the re-wrap index case), 50 subtests, exit 0, 466 s;
  - **1640 collected** (1632 + 8), as expected.
  - The run started only once the 5-minute load was ≤ 10: start 10:01:36 `{1.94 9.87 19.35}`.
  - Other agents raised the load to `{31.43 32.11 27.40}` by the end, 10:09:23.
  - Output in `$S/cp8/l3c2-review/full-v2.txt` and `full-v2-load.txt`.

**Final verdict: ACCEPT.** The commit order from §6 still applies: L3c-2, then logging L3c once its fixes are
verified.
