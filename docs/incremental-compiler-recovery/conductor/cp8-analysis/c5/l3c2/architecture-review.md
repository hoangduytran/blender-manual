# CP8 C5 L3c-2: search-index stage and atomic theme-static refresh: architecture review

- **Base:** f4d9e815c (rebased from d8c2bdacb after the review; logging L3c's `index_builder` edits did not overlap,
  and the patch applied cleanly). Worktree `L3c2/wt`.
- **Design:** the approved L3c review (`tests/project_files/c5-l3c/architecture-review.md`) §3 (search index), §4
  (theme static), §6 (T6–T9, N4–N7, mutants, Q2, Q3), and §9 as revised: L3c-2 waited for logging option (a).
- **Precondition met:** logging L3a (8383c8cb3) moved `common.scratch`'s two stderr prints to the Sphinx-namespace
  logger at INFO (`sphinx.common.scratch`), so the sweep's reports never fail a `-W` build (L3 review L3-R2).

## 1. §8 probe, rerun on d8c2bdacb (`edge-probe/`)

The same two import lines (`probe-edge.diff`), applied to a clean tree and reverted.

| Condition | Result | Evidence |
|---|---|---|
| Check c accepts `shared_assets` → `common.scratch`, `resources.images` | **pass**: 50 architecture tests pass; 0 `PROBLEM` lines | `arch-pytest-after.txt`, `arch-after.txt` |
| SCC report unchanged | **pass**: same SCCs (2 and 14 members); only edge counts change, 449→451 runtime, 347→349 top-level | `arch-diff.txt` |
| No stdlib logger or `print` in the closure | **pass**: `check_prints --all` output byte-identical (329 lines), no line for `common.{constants,durability,utils,scratch}` or `resources.{images,resource_names}`; `common.scratch` imports only `sphinx.util.logging.getLogger` | `check_prints-diff.txt` (empty) |
| No new cycle | **pass**: no new SCC, no new `PROBLEM` | same |

With the whole patch: 449→452 runtime edges (the two above plus `search.index_builder` → `common.scratch`), same
SCCs (`arch-diff-patch.txt`).

## 2. Design as implemented (and where it differs from §3/§4)

**Search index (`tools/search/index_builder.py::write_index`)** — as §3:
- `discard_abandoned_scratch(out_path.parent, SEARCH_INDEX_STAGE_PREFIX)` first, then
  `with OwnedScratch(out_path.parent, SEARCH_INDEX_STAGE_PREFIX) as stage:` around the write and the publish.
- The temporary is still a `NamedTemporaryFile`, now `dir=stage.path`. Kept deliberately: it creates mode 0600,
  which is the published index's mode today (`searchindex.pkl.gz` is `-rw-------` in the Reduced Manual build), so
  the published bits do not change.
- `publish(tmp)` / `os.replace` are unchanged; the stage is in the same directory, so the rename stays on one file
  system and `guarded_publish` (render lock, generation check, directory sync, acknowledgement) is untouched.
- Retired: the `try/finally: tmp.unlink(missing_ok=True)`; the stage's cleanup removes the temporary with it.
- Prefix `.search-index-stage-`, distinct from the legacy loose `.<index>.XXXX` names, so legacy temporaries are
  never matched; `discard_abandoned_scratch` would refuse them anyway (not a private folder with an owner file).

**Theme static (`build_files/extensions/shared_assets.py::_sync_shared_theme_static`)** — as §4, with one change:
- `discard_abandoned_scratch(shared_root, SHARED_THEME_STAGE_PREFIX)` first; each refreshed file is published with
  `atomic_copy(src_abs, shared_file, scratch=stage.path)`; the stage is cleaned up in `finally`.
- **Difference:** the stage is created lazily, on the first file that needs a refresh, not once per call. Most
  builds refresh nothing (the `filecmp` skip), and an `OwnedScratch` is a `mkdtemp`, an owner file, a `flock` and an
  `rmtree`. `ensuredir(shared_root)` precedes it, since `mkdtemp` needs the parent. Mutant M5 pins it.
- Retired: `ensuredir(shared_file.parent)` (atomic_copy makes the parent), the unlink of the file or link, and the
  direct `shutil.copy2` into the shared tree.
- `atomic_copy` does not sync the directory; its documented recovery argument holds here: a rename lost with an
  unsynced directory leaves the previous file, and the next build's `filecmp` copies again.
- Verified before code: `shared_assets` walks only the configured subdirs (`_iter_files` under `shared_root/<subdir>`),
  and the managed-root readers of `shared/` never run with legacy sharing (`managed_sphinx_hook.scope` refuses it),
  so a dotted stage beside `_static` and `_images` is never published.

## 3. Ownership, liveness, concurrency

- Ownership and liveness are `OwnedScratch`'s: a private folder with an owner file whose `flock` its creator holds;
  the sweep removes only folders whose lock it can take. A concurrent legacy language build sharing `shared_root`,
  or a background search writer in another process, keeps its stage.
- No age or name decision; one sweeper per owner, at the owner's own entry (the writer itself), no second sweeper.
- The sweep reports through `sphinx.common.scratch` at INFO: inside Sphinx (`search_index_builder`, `shared_assets`
  at build-finished), a `-W` build is not failed by a kept folder.

## 4. Remaining findings (not in L3c-2's scope)

- `_seed_or_link` (`shared_assets.py:588`) seeds a missing shared file with a direct `shutil.copy2(out_file,
  shared_file)`, and `_apply_overrides` (`:760`) copies into a language tree directly. Same non-atomic family as §4 but a different
  operation (seeding/override, not the theme refresh). Proposed as a follow-up item if the Conductor wants the
  family closed; it would reuse the same stage and `atomic_copy`.
- Inventory rows 35 (search-index temporary) and the theme-static row can be marked resolved in the C5 inventory
  when the Conductor records L3c-2.

## 5. After the independent review (`review-l3c2.md`: accepted)

- **S1:** T6's killed-writer test now asserts the published index is mode 0600 (the reason `NamedTemporaryFile` is
  kept). Negative control X7 (`os.chmod(tmp, 0o644)` before publication) is killed.
- **S2:** `test_a_build_with_no_theme_change_makes_no_stage_and_still_sweeps`: a build that refreshes nothing makes
  no stage and still removes an abandoned one. Negative control X6 (the sweep moved into the lazy branch) is killed.
- **New constraint (review N2), recorded:** the theme refresh now publishes by `os.replace` from a stage in the
  shared root. If a configured `shared_assets_root/_static`, or a folder under it, were a symbolic link to
  **another file system**, the rename would fail with `EXDEV`, where the old direct copy did not. No layout in the
  repository makes such a link (`_shared_root` is `outdir/../shared` or a configured real path); a shared `_static`
  must be on the shared root's file system.
