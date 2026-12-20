# CP8 C5 L3c-3: seeding and overrides through `atomic_copy`: pre-commit review

- **Base (after review-l3c3): c9408b06f.** Worktree `L3c3/wt2`, uncommitted: the reviewed patch
  (`patch-60780cfae-reviewed.patch`, sha256 9f74e18e41251f41) applied with `git apply --3way` (clean), then the
  review fixes (section at the end). **Patch now:** `patch.patch` (sha256 e4669a293a6826cf), 3 files, +243/−67.
- Earlier: base 60780cfae (L3c-2), worktree `L3c3/wt`. Reviewed patch: 3 files, +198/−67:
  - `build_files/extensions/shared_assets.py` +91/−61;
  - `tests/assets/test_shared_assets.py` +103/−5;
  - `tests/architecture/test_architecture.py` +4/−1 (one `RETIRED_SYMBOLS` entry; floor 51 → 52).
- **Architecture review:** `architecture-review.md`, written before the code.

## §2 addition inventory

| Kind | Item | Why | Why not existing |
|---|---|---|---|
| Class | `shared_assets._LazyStage` | one owned stage per copying operation: sweep first, create on first copy, clean up | L3c-2 had this inline in the theme refresh only; now one implementation serves three operations |
| Constant | `SHARED_ASSETS_STAGE_PREFIX` (renames `SHARED_THEME_STAGE_PREFIX`) | the stage is no longer only the theme's | the old name is retired |
| Tests | 5 functions (6 cases) | seed failure, dangling shared link, symlink/hard-link overrides, override failure, sweep without copies | none covered these |

No new import, module, switch or mechanism. The architecture report has the same 454 edges, the same SCCs and
0 PROBLEM lines.

## §3a seven fields

1. **Introduced:** as in the table above.
2. **Superseded:** the direct copies in `_seed_or_link` and `_apply_overrides`; the theme refresh's inline stage;
   `SHARED_THEME_STAGE_PREFIX`.
3. **Removed:** `ensuredir` + `copy2` (seed); `unlink` + `ensuredir` + `copy2` (override); the inline
   stage/`try`/`finally`. No parallel path.
4. **Remains, and why:** the link replacement in language trees (`out_file.unlink()` then `link_or_copy`) is a link
   operation, not a copy. The EXDEV constraint for a link to another file system is unchanged from L3c-2.
5. **Temporary or experimental code remaining:** none.
6. **Permanent behavioural coverage preserved:** yes. All existing shared_assets tests pass, including T7–T9 and S2.
7. **Unnecessary complexity or duplication:** none.

## Growth

- Code: +91/−61 in `shared_assets.py`. Of that, about 28 lines are `_LazyStage`, about 17 are new docstrings, and
  the override loop is re-indented under `with`.
- Tests: +103.

## Evidence

- **Focused:** `tests/assets`, 41 passed.
- **Controls** (`controls.py`, `negative-controls.txt`): all 7 killed:
  - K1: seed back to `copy2`;
  - K2: override back to `unlink` + `copy2`;
  - K3: override copying through the link;
  - K4: the override stage inside `out_dir`;
  - K5: the sweep moved to the first copy;
  - K6: no cleanup;
  - K7: an eager stage.
- **Reduced Manual clone** (`qual/qual.py`, `qual/qual.json`; legacy builds en then vi, into a fresh root):
  - the seed leaves the shared CSS as a regular file, links en to it, seeds 184 images, and leaves no stage;
  - the vi override (given with `-D shared_assets_override_root`, outside `tests/locale`) gives a regular file with
    `nlink` 1;
  - the shared bytes are unchanged and en still resolves them;
  - 0 missing observations in 420 polls at 1 ms;
  - the abandoned stages in the shared root and the vi output root were removed, and none remained.
- **Full tree** (through `run-suite.sh`, HEAD 60780cfae): **1644 passed, 2 skipped (the known ones), 50 subtests; 1646 collected.** Load (`full-load.txt`): 10.68 at the start (the runner gates on `int($3) <= 10`), 7.98 at the end.
- **pyflakes:** clean.


## Review-l3c3 fixes (on c9408b06f)

- **S1 (should-fix), test:** `test_a_seed_is_staged_beside_the_shared_subdirectory_never_inside_it`. It records
  the staged copy's folder and asserts it is `shared.parent/.shared-assets-stage-*`, a sibling of
  `shared/<subdir>`. Negative control (the reviewer's R1: `_dedup_subdir` stages in `_LazyStage(shared_dir)`):
  **KILLED**, by this test only (1 failed, 42 passed).
- **S2 (should-fix), wording:** the `_apply_overrides` docstring and the commit message now say "never writes
  through the target's own entry". The parent-directory-link case is recorded as a known pre-existing limitation
  that no supported layout produces (architecture review §4). Ruling: no new guard in this increment.
- **N1:** `_seed_or_link` logs at INFO (Sphinx logger) when it replaces a dangling link at a shared path, naming
  the link and its target. Test `test_a_replaced_dangling_shared_link_is_logged`; negative control (the record
  removed): **KILLED** (1 failed, 42 passed).
- **N2, N3, N4:** recorded in the architecture review §4 and the commit message's "Remains".
- **Prefix rename:** accepted as is.
- **RETIRED floor:** 52 on c9408b06f. C5e-1 sets 53 from the same line; whichever lands second sets 54.
- `tests/assets/test_shared_assets.py`: 43 passed.
- **Full suite:** through `run-suite.sh` (`full-c9408b06f.txt`), queued behind C5e-1's run on the shared lock.

## Rebase onto 7bc5d4d18 (C5e-1)

- Worktree `L3c3/wt3` at 7bc5d4d18. `git apply --3way`: `shared_assets.py` and `test_shared_assets.py` clean;
  `test_architecture.py` conflicted only where both changes touch `RETIRED_SYMBOLS`. Resolved by keeping C5e-1's
  two entries and L3c-3's one, and **floor 54** (51 + 2 + 1).
- Patch: `patch.patch` sha256 67ff8bd24e308d18…; the c9408b06f version is kept as `patch-c9408b06f.patch`.
- **Collected count:** `test_shared_assets.py` 35 → 43 (+8: the reviewed six cases, S1 and N1);
  `test_architecture.py` 50 → 50. So the commit collects the parent's count + 8. (The Conductor's note said
  "+6 plus the S1 test"; the N1 test adds one more.)
- Focused suites at 7bc5d4d18: `tests/assets` + `test_architecture.py` 93 passed (the retired-list check confirms
  floor 54); the other users of `shared_assets` (`test_document_removals`, `test_sphinx_static_assets`,
  `test_managed_command`, `test_build_config`) 116 passed, 16 subtests.
- Full suite: none by the author on this content (the c9408b06f run was cancelled before it got the lock); the
  Conductor runs the exact-commit suite.
