# CP8 C5 L3c-3: shared-asset seeding and per-language overrides through `atomic_copy`: architecture review

- **Base:** 60780cfae (L3c-2, committed locally). Worktree `L3c3/wt`. Written before any code.
- **Scope (Conductor):** route `_seed_or_link`'s and `_apply_overrides`' copies through `resources.images.atomic_copy`.
  Keep the symlink and hard-link preservation rule. This was finding N4 of the L3c-2 review, proposed in the L3c-2
  record §4.

## 1. What happens today (`build_files/extensions/shared_assets.py` at 60780cfae)

- **`_seed_or_link` (:586–588):** when the shared copy is missing, it runs `ensuredir`, then
  `shutil.copy2(out_file, shared_file)` straight into the shared tree, which every language links to.
  - A kill or a failure part-way leaves a partial file at `shared_file`.
  - The next build sees `shared_file.exists()` and compares it with `filecmp`. With `force_shared` (`_static`), it
    links the language to the partial file.
  - A dangling symbolic link at `shared_file` (`exists()` is False) is written *through* by `copy2`, which creates
    a file at the link's target, outside the shared tree.
- **`_apply_overrides` (:757–760):** unlinks the target (the language's link to shared), runs `ensuredir`, then
  `shutil.copy2(override_file, target)` into the language tree.
  - Between the unlink and the end of the copy, the page's asset is missing, then partial.
  - A kill leaves it missing or partial until the next build.

## 2. The preservation rule to keep

**No write ever reaches the shared base through a language's link.** The docstring states this, and the existing
override tests pin it for symbolic links.

- Today this holds because the target's directory entry is unlinked before `copy2` writes, so `copy2` creates a
  new inode.
- With `atomic_copy`, `os.replace(tmp, target)` replaces the directory entry itself. A symbolic link is replaced,
  not followed. A hard link to the shared file loses its name, and the shared inode is untouched. So the rule
  holds without the unlink.
- **New tests:**
  - an override whose target is a hard link to the shared file leaves the shared bytes unchanged (today no test
    covers the hard-link case);
  - the symbolic-link case is pinned likewise;
  - a seed over a dangling link replaces the link and writes nothing at its target.
- Separately, the linking step after a seed (`out_file.unlink(); link_or_copy(shared_file, out_file, mode)`) still
  makes a hard link or symbolic link to the shared file, as before. The mechanism (`link_or_copy`, the mode,
  `force_shared`) is unchanged.

## 3. Design

- **One stage helper, `_LazyStage(directory)`, private to `shared_assets`.** It replaces the inline lazy logic that
  L3c-2 wrote in `_sync_shared_theme_static`, so the pattern exists once.
  - On construction, it removes abandoned stages: `discard_abandoned_scratch(directory, SHARED_ASSETS_STAGE_PREFIX)`.
    This also runs when nothing is copied (the L3c-2 S2 rule).
  - `path()` creates the `OwnedScratch` on first use, after `ensuredir(directory)`.
  - Leaving the `with` block cleans it up.
- **Each copying operation owns its stage, in the parent of the tree it publishes into:**
  - the theme refresh: the shared root, unchanged;
  - `_dedup_subdir` → `_seed_or_link`: the shared root (`shared_dir.parent`);
  - `_apply_overrides`: the language output root (`out_dir.parent`).
  - In every case the stage is outside the walked subdirectory and on the file system of the files it replaces.
  - The lifetimes do not overlap, and a concurrent language's live stage is kept by its lock.
- **Prefix:** `SHARED_THEME_STAGE_PREFIX` (`.shared-theme-stage-`) becomes `SHARED_ASSETS_STAGE_PREFIX`
  (`.shared-assets-stage-`), because the stage is no longer only the theme's.
  - The old name joins `RETIRED_SYMBOLS`.
  - A stage left with the old prefix by a kill between L3c-2 and L3c-3 is not swept, because names are never matched
    loosely. It is harmless and was counted at 0 in the Reduced Manual qualification.
- **Retired:**
  - in `_seed_or_link`: `ensuredir(shared_file.parent)` and `shutil.copy2`;
  - in `_apply_overrides`: the `target.unlink()`, the `ensuredir(target.parent)` and `shutil.copy2`;
  - in the theme refresh: the inline `stage`/`try`/`finally`.
- **Unchanged:** `_log_asset_step` events and counts, `copy_new` and the orphan skip, `_materialize_symlinked_dir`,
  and `link_or_copy`.

## 4. Remaining (not in scope)

- **The link replacement in a language tree.** `out_file.unlink()` then `link_or_copy` (in `_seed_or_link`,
  `_materialize_symlinked_dir` and self-heal) leaves a short window with no file, and `link_or_copy`'s own copy
  fallback writes in place. This is a link operation, not a copy, and closing it would need staged links. Record it
  and propose it only if wanted.
  - **A kill inside that window (review-l3c3 N3)** leaves the language file missing. The next `_dedup_subdir`
    walks only existing files and does not restore it. Sphinx's static copy restores `_static` on the next build,
    and `copy_image_files` / `_link_missing_shared_images` (self-heal) restore `_images`.
- **A parent directory linked into the shared base (review-l3c3 S2).** Both the base and L3c-3 write an override
  through it into the shared base. It is pre-existing and no supported layout produces it: legacy sharing links
  only files (the legacy whole-directory `_images` link is expanded first by `_materialize_symlinked_dir`), and
  `managed_sphinx_hook.scope` refuses legacy sharing in a managed root, where directory links exist. Ruling: no new
  guard in this increment. The claim is narrowed to "never writes through the target's own entry".
- **One stage per operation is not pinned by a test (review-l3c3 N2).** A stage per file would only leave extra
  stages locked until the process exits; they are swept later.
- **An abandoned override stage (review-l3c3 N4)** in `<lang root>` is swept only when that language next applies
  overrides (its override directory must exist). It is private and never walked, so it is harmless.
- **Constraint (as in L3c-2 N2):** a configured shared or language subdirectory that is a link to another file
  system would fail the rename (`EXDEV`). No repository layout makes one.

## 5. Tests and negative controls

- **Seeding:**
  - a copy failing part-way leaves no shared file and the language file in place;
  - a dangling link at the shared path is replaced, and nothing is written at its target;
  - the stage is not left behind.
- **Overrides:**
  - a copy failing part-way leaves the language's previous link intact and readable (no missing window);
  - for a symbolic-link target and a hard-link target alike, the shared bytes are unchanged and the target becomes a
    regular file holding the override;
  - an abandoned stage in the output root is removed by an override run that copies nothing.
- **Theme tests:** T7–T9 and S2 keep passing with the shared helper.
- **Controls:**
  - `_seed_or_link` back to direct `copy2`;
  - `_apply_overrides` back to unlink plus `copy2`;
  - the override stage inside `out_dir`;
  - the `_LazyStage` sweep moved into `path()`;
  - the stage not cleaned up.
- **Gates:**
  - full tree at a 5-minute load of 10 or less (`$3`);
  - architecture report: `shared_assets` gains no new import (it already imports `common.scratch` and
    `resources.images`);
  - pre-commit review.
- **Qualification:** a legacy Reduced Manual build (en and vi) with a `locale/vi/_static` override and a seeded
  shared copy, on the disposable clone.
