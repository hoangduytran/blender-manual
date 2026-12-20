# CP8 C5 L3c-2: search-index stage and atomic theme refresh: pre-commit review

- **Base:** f4d9e815c (rebased from d8c2bdacb after the review; clean apply). Worktree `L3c2/wt`, uncommitted.
- **Patch:** `patch.patch` (sha256 4fdbce1f67b3d2f2), `files.txt`. 5 files, +231/−22:
  `tools/search/index_builder.py` +19/−11, `build_files/extensions/shared_assets.py` +30/−9,
  `build_files/extensions/search_index_builder.py` +2/−2 (docstring), `tests/search/test_index_stage_lifecycle.py`
  +97 (new), `tests/assets/test_shared_assets.py` +83.
- **Architecture review:** `architecture-review.md` (the §8 probe rerun, the design as implemented, and the
  remaining findings), on top of the approved L3c review §3, §4, §6 and §9.

## §2 addition inventory

| Kind | Item | Why | Why not existing |
|---|---|---|---|
| Constant | `index_builder.SEARCH_INDEX_STAGE_PREFIX` | the owner's stage name (§3) | the index had only loose temporaries |
| Constant | `shared_assets.SHARED_THEME_STAGE_PREFIX` | the owner's stage name (§4) | there was no stage |
| Imports | `index_builder` → `common.scratch`; `shared_assets` → `common.scratch`, `resources.images` | to reuse `OwnedScratch`, `discard_abandoned_scratch` and `atomic_copy` | copying `atomic_copy` into the extension would duplicate it (§7.2) |
| Tests | `test_index_stage_lifecycle.py` (4 tests); 4 theme tests | T6–T9 plus the lazy stage | none covered these lifecycles |

No new mechanism, module, function, switch, allowlist entry or ceiling.

## SCC / architecture

- Runtime edges 449 → 452 and top-level edges 347 → 350. The SCCs are unchanged: 2 and 14 members, with
  `search.index_builder` already in the 14-member SCC.
- 0 `PROBLEM` lines; 50 architecture tests pass (`arch-diff-patch.txt`).
- `RENAMES['search.index_builder::write_index']` still holds: `write_index` still renames and syncs the directory.

## §3a seven fields

1. **Introduced:** the two prefixes, the new test file and the four theme tests.
2. **Superseded:** the loose index temporary, and the theme refresh that unlinked then ran `copy2`.
3. **Removed:**
   - `write_index`'s `finally: tmp.unlink`;
   - in the theme refresh, `ensuredir(shared_file.parent)`, the unlink and the direct `copy2`.
   - No parallel path is kept.
4. **Remains, and why:** `_seed_or_link` (:588) and `_apply_overrides` (:760) still copy directly. They are other
   operations, outside L3c's scope, and are proposed as a follow-up.
5. **Temporary or experimental code remaining:** none.
6. **Permanent behavioural coverage preserved:** yes. The existing shared_assets and search tests pass unchanged.
7. **Unnecessary complexity or duplication:** none. The lazy stage costs 4 lines, and M5 pins it.

## Growth

- Code: +51/−22 across the three source files, including docstrings.
- Tests: +180.
- It cannot be smaller without dropping the sweep, the stage or the lazy creation, and each of those is pinned
  by a mutant.

## Evidence

- **Focused tests:** shared_assets + search + scratch, all pass.
- **Negative controls and mutants** (`mutants.py`, `mutants.txt`): all 9 killed.
  - N4: a loose temporary beside the index.
  - N5: the sweep ignores the lock.
  - N6: unlink + `copy2`.
  - N7: no theme sweep.
  - M1: no index sweep.
  - M2: `scratch=` inside `_static`.
  - M3: the theme stage is not cleaned up.
  - M4: the index stage is never cleaned up.
  - M5: a stage is made for every build.
- **Qualification on the Reduced Manual clone** (`qual/qual.py`, `qual/qual.json`; legacy builds, en and vi):
  - **Q2:** a writer of `build/l3c2/en/searchindex.pkl.gz` was SIGKILLed after its temporary was durable. It left
    only its stage, holding the temporary and the owner file. The next English build removed the stage.
  - **Q3:** a theme CSS edit was made in the clone and restored afterwards.
    - The shared file was polled at 1 ms during the build: 0 missing observations in 674 polls.
    - The shared file is now a regular file with the edit, and en and vi both resolve to it.
    - The planted abandoned stage was removed and the live one kept; no stage remained once the live one exited.
    - A rebuild restored the shared file.
  - Git on and off do not apply: these are legacy, unmanaged builds.
- **Legacy loose `.searchindex.pkl.gz.*` count** (read-only, `qual/legacy-count.txt`): 0 in the clone, 0 in
  `build` and 0 in `build-managed`.
- **Overhead** (`overhead.txt`; a microbenchmark, not end-to-end save latency):
  - sweep with nothing to remove: 29.6 µs median;
  - stage create and cleanup: 189.6 µs median (paid on every index write, and on a theme sync only when a file changed).
- **Full tree on f4d9e815c:** **1633 passed, 2 skipped (the known ones), 48 subtests; 1635 collected.** Load in
  `full-load.txt`: 10.04 at the start (9.94 at the gate a few seconds earlier), 48.53 at the end, as other agents' runs started.
- **pyflakes:** clean.

## After the independent review (`review-l3c2.md`: accepted)

- **S1:** the published index's mode 0600 is asserted in T6; the reviewer's X7 (0644 before publication) is killed.
- **S2:** `test_a_build_with_no_theme_change_makes_no_stage_and_still_sweeps`; the reviewer's X6 (the sweep moved
  into the lazy branch) is killed. All 11 controls and mutants are killed on f4d9e815c (`mutants.txt`).
- **Constraint recorded** (review N2; `architecture-review.md` §5): a shared `_static` linked to another file system
  would now fail the rename (`EXDEV`).
