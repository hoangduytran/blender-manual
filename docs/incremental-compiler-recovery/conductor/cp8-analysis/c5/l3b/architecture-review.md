# CP8 C5 L3b: abandoned resource temporaries (architecture review, before code)

- **Base:** HEAD c60669244 plus the L3 patch (uncommitted). L3b is a separate patch; its paths are listed in
  `files.txt`, and none of them is an L3 path.
- **Standards read:**
  - `.cursor/rules/architecture.mdc` and `development-discipline.mdc`;
  - skills `architecture-review`, `implementation-review`, `pre-commit-review` and `code-retirement`.
- **Rule:** the same as L3. The owner removes its own temporaries, only with ownership plus liveness proven,
  never by age or name alone.
- **Quiet window:** this review and the code are edits only. Nothing has been run.

## Problem

A process killed by SIGKILL, or by SIGTERM without unwinding, can leave four kinds of state under the
managed build root or the checkout, and nothing removes them:

| # | Family | Created by | Where | Lock held for its whole life |
|---|---|---|---|---|
| R1 | `.shared-publication-*` (directory) | `prepared_tree._refresh_shared`, `TemporaryDirectory` | managed root | root `.lock`, exclusive (`_refresh_shared`) |
| R2 | `.link-*` (directory holding at most a symlink `link`) | `images.set_link` replacing a link atomically | `dst.parent` | root `.lock`, exclusive: every caller (`reconcile`, `image_links`) runs only inside `prepare` |
| R3 | `.actual-static-*` (directory, the native worker's Sphinx root) | `sphinx_static_assets.prepare_actual.after`, `TemporaryDirectory` | **the checkout root** | root `.lock`, exclusive, but of *one* build root; the checkout is shared by every build root |
| R4 (found) | `tmpXXXXXXXX` (file) | `images.atomic_copy` without `scratch=` | `dst.parent`: `shared/<kind>/…` (`sync_shared`) and `<lang>/_static/…` (`sphinx_static_assets.publish`) | root `.lock`, exclusive |

### What happens to each one after a kill

- **R1.** It stays in the root forever. Nothing reads it, so the only cost is the disk space of the
  interrupted copies.
- **R2.**
  - Leftovers inside a directory that `reconcile` manages are already removed on the next preparation:
    `reconcile` empties any undesired real directory of links and removes it.
  - The gap is the parent of a *collapsed* image link (`image_links(dst=<lang>/_images, …)` → `set_link`).
    Its staging folder is created in `<lang>/`, which nothing reconciles. There it stays, and the HTTP
    server serves it as `/.link-xxxx/link/…` (a second path into `_shared/_images`).
- **R3.**
  - It stays in the checkout.
  - `sphinx_ui` and the worker accept only a marked `.actual-static-*` folder directly under the
    repository, so it is inert.
  - The watcher ignores events under it (`watcher.ACTUAL_STATIC_PREFIX`).
- **R4.** This is a **liveness failure, not only a leak**:
  - After a kill during `sync_shared`, the next English preparation raises `Unmanaged shared file`
    (`sync_shared`'s scan).
  - After a kill during `publish`, the next preparation of that language raises
    `Unexpected real output file` (`reconcile` of `_static`, the temporary file not being `owned`).
  - Recovery today needs a person to delete the file.

## Existing implementations (searched by behaviour: "remove what a killed process left")

| Mechanism | Rule | Reused how |
|---|---|---|
| `common.scratch.OwnedScratch` / `discard_abandoned_scratch` (L3) | owner file locked for the folder's life | **reused** for R3, whose location is shared by several build roots and so has no single exclusive lock |
| root `.lock`, exclusive (`prepared_tree.lock`) | the one shared-resource writer lock; `prepare` and `_refresh_shared` hold it exclusively, builds hold it shared | **reused** as the liveness proof for R1, R2 and R4: every creator holds it exclusively for the temporary's whole life, so whoever holds it exclusively knows that none is live |
| `reconcile`'s removal of undesired real directories | the structure must be links only | unchanged; it already covers R2 except in the language directory |
| `MihrRepository.remove_stale_temporaries` (L3) | repository lock plus the Git age rule | not applicable: no Git child is involved here, so no age rule is needed |

There is no new mechanism, no new lock and no new file format.

## Design

**One staging family per exclusive-lock owner.** Every copy and link staged under the exclusive root
`.lock` goes through the same root-level staging folder, `.shared-publication-*`. That folder is removed on
the next exclusive acquisition.

1. **R1 + R4 in `prepared_tree`.**
   - Add `publication_scratch(root)`, a `TemporaryDirectory(dir=root, prefix=SHARED_PUBLICATION_PREFIX)`.
     Only a holder of the exclusive `.lock` calls it.
   - Add `_discard_publications(root)`. Under the exclusive lock, it removes every
     `root/.shared-publication-*` entry that is a real directory owned by this user (lstat).
   - Liveness: (c). Its creators all hold the exclusive lock for its whole life, and we hold that lock now.
   - Ownership: the managed root marker, which is checked under the lock, the prefix and the structure
     (real directory, our uid).
   - `_discard_publications` is called right after the lock is taken in `prepare` and in `_refresh_shared`.
   - `sync_shared(…, scratch)` and `_refresh_shared` stage their `atomic_copy` in that folder.
   - `sync_shared` takes `scratch=` as a required keyword, with no default, so no caller can keep the old
     in-tree staging. `prepare` passes it a `publication_scratch(root)`.
   - `sphinx_static_assets.publish(out, …)` is called only from `after`, under the same exclusive lock,
     with `out = root/<code>`. It stages its copies in `publication_scratch(out.parent)`.
     The `after_language` signature is unchanged.
   - R4 can therefore no longer arise in `shared/` or in `<lang>/_static`.
   - The root and its subtrees are on one file system. The root is created by `mkdir` and its children
     are real directories (`real_dir`). So `os.replace` from the root-level staging folder stays a rename,
     exactly as `_refresh_shared` already does today.
2. **R2 in `prepared_tree.prepare`.**
   - In each language's loop, under the exclusive lock, before the links are set, call
     `_discard_link_staging(out)`.
   - It removes `out/.link-*` entries that are real directories owned by us and contain nothing, or only a
     symlink named `link`. Anything else is left alone and reported, because it is not the shape we create.
   - Liveness: (c), as for R1.
   - This one call site covers the only parent that `reconcile` does not manage.
   - `set_link` itself is unchanged: it takes no lock, as its docstring says, and the lock stays with its
     caller.
3. **R3 in `sphinx_static_assets`.**
   - `after` creates its scratch with `OwnedScratch(repo, SCRATCH_PREFIX)` in place of `TemporaryDirectory`,
     and `cleanup(scratch)` keeps calling `scratch.cleanup()`.
   - ~~The worker child (`subprocess.run`) does not inherit the owner descriptor (`close_fds=True`). It does
     not need to: the parent waits for it, and the parent's lock covers the child's whole life.~~
     **Wrong (independent review B1):** that holds only while the parent lives. A SIGKILLed parent orphans the
     worker, which keeps writing while the owner lock is free, so another root's `prepare_actual` could sweep
     the folder under it. Corrected: `run_native` passes the owner descriptor to the worker
     (`pass_fds=(owner,)`); `prepare_actual` hands the runner `owner=scratch.owner`.
   - The `.serving-owner` file sits beside `WORKER_MARKER` and `PHYSICAL_FILENAME`.
     `is_owned_scratch`, the worker's check, only requires the marker. The worker writes under
     `scratch/<code>` and `scratch/.doctrees`.
   - `prepare_actual` calls `discard_abandoned_scratch(repo, SCRATCH_PREFIX)` once, before `prepare`.
     Liveness: (a), the owner lock is free.
   - A folder with no owner file, which a pre-L3b process created, is left alone. This is the same decision
     the owner made for `/tmp/manual-view-*` (04:01): legacy artefacts need verified ownership and
     inactivity.
   - The watcher's `ACTUAL_STATIC_PREFIX` filter is unchanged.

### Why R3 needs the owner file

The checkout is shared by several build roots: the default root, disposable roots and the benchmark's root
(L2). The exclusive `.lock` of one root therefore does not prove that a scratch folder created for another
root is abandoned. The name carries no PID, and adding one would be a second rule (b) beside (a). The owner
file is the mechanism that L3 already promoted for exactly this case.

## Alternatives rejected

- **A PID in the R3 name, checked with `process_exists`.** This is a second rule where (a) already exists.
  PID reuse also leaves a residual false "alive".
- **An age rule.** The owner forbids it, and no orphan child can write here after its parent is gone: R1,
  R2 and R4 involve no child process, and R3's child is waited for.
- **Sweeping R2 by walking the whole language tree.** It costs O(files) on every preparation, and it is
  unnecessary because `reconcile` already covers every other parent.
- **Leaving R4 in place and teaching `sync_shared` and `reconcile` to accept `tmp*` files.** That would
  widen what counts as a "managed" file and weaken the unmanaged-file guards. Staging outside the published
  tree keeps those guards strict.

## Cost

- One `scandir` of the root and one of each prepared language directory, under a lock that is already held.
- No extra system calls per copied file: `atomic_copy` already supports `scratch=`.
- R3 adds one `open` and one `flock` for each native initialization, which already runs a Sphinx process
  per language.

## Architecture checks expected

- **LOCKS:** no new flock site. `OwnedScratch` and `discard_abandoned_scratch` are already catalogued
  (L3), and `prepared_tree.lock` is unchanged.
- **RENAMES:** no new rename. `atomic_copy`'s `os.replace` and `set_link`'s `os.replace` exist already.
- **New dependency edge:** `resources.sphinx_static_assets` → `common.scratch`. Re-run the SCC report.
- **RETIRED_SYMBOLS:** nothing to add.
  - `cleanup(scratch)` stays, as the existing hook that tests patch.
  - `tempfile` stays imported if still used, otherwise it is removed.

## Superseded (code retirement)

- `TemporaryDirectory(dir=repo, prefix=SCRATCH_PREFIX)` in `prepare_actual.after` → `OwnedScratch`.
- `atomic_copy(src, target)` with `dst.parent` staging in `sync_shared` and `publish` → staging in the
  root's publication folder.
- The publication `TemporaryDirectory` inline in `_refresh_shared` → `publication_scratch(root)`, one
  helper for the three staging sites.

## Tests (permanent, to be written; nothing run during the quiet window)

The tests go in `tests/resources/` beside the existing preparation tests, using their fixtures.

| Test | Proves | Negative control (mutant) |
|---|---|---|
| a `.shared-publication-*` left by a killed refresh is removed by the next `prepare` and the next `_refresh_shared` | R1 | drop the `_discard_publications` call |
| R1 sweep leaves a link named `.shared-publication-x` and a file of that name alone | structure check | `stat` in place of `lstat` / no `S_ISDIR` |
| killed `sync_shared` (a `tmp*` in `shared/_static` before the patch) → next English preparation succeeds (subprocess SIGKILL during `atomic_copy` via a patched `shutil.copy2` that kills itself) | R4 liveness | stage in `dst.parent` again |
| same for `publish` into `<lang>/_static` | R4 | same |
| `<lang>/.link-*` holding only `link` is removed by the next `prepare`; one holding another file is kept | R2 + structure | drop the call / accept any contents |
| `.actual-static-*` of a SIGKILLed `prepare_actual` is removed by the next `prepare_actual`; one whose owner is alive (a child holding the lock) is kept; one without an owner file is kept | R3 | `TemporaryDirectory` again (no owner file, so the sweep never removes it) / sweep without the lock probe |
| existing `test_sphinx_static_assets` checks (`glob('.actual-static-*') == []` after a run, the scope refusal at line 239) still pass | no regression | — |

## Qualification (after the window)

- The focused suites `tests/resources`, `tests/livehtml`, `tests/architecture` and `test_common_scratch`.
- The full tree, from the root, with no path arguments.
- Mutants in a disposable worktree, named in the record.
- A Reduced Manual `liveall en,vi,fr` on a disposable clone:
  - SIGKILL during the English shared preparation, then a restart, with no manual deletion;
  - the counts of R1–R4 before and after.

## Open items / sequencing

- **Files outside my lane:** none. `watcher.py` is not touched by L3b. `prepared_tree`, `images` and
  `sphinx_static_assets` belong to no other active lane.
- **Owner families deferred** to later L3b increments, as instructed:
  - `.prewarmed-environment-*` waits for C3f;
  - `.serve_docs_reload.<port>` and `.searchindex.pkl.gz.*` wait for the logging agent.
- **Existing R3 folders without an owner file in the checkout** are legacy. They are counted in the
  qualification and not removed. If any exist, they join the legacy-cleanup proposal's inventory.

## Addendum (after C3f landed as 7e5fcab7f): R5 `.prewarmed-environment-*`

**Facts:**
- `PrewarmedRenderer.run` creates `TemporaryDirectory(prefix='.prewarmed-environment-', dir=<lang doctree_dir>)`
  for each request.
- The coordinator is the watcher process. The worker writes the staged environment and pages into the
  stage, and the coordinator publishes them.
- The only constructor is `watcher.LanguageRenders` (`watcher.py:968`), with `pass_fds=self.descriptors`.
  The worker therefore inherits the root's session lock (`.stage6-session.lock`) and runs in its own session.
  **Correction (independent review B2):** only with synchronized Find; `descriptors` was `()` otherwise. Since
  the L3 fix it holds in every mode (addendum below).

**What a kill leaves:** a killed watcher leaves its stage behind. An orphaned worker may still write into
it, but only while that worker holds the inherited session lock. Until the worker exits, no new session
can take that lock, and so no new renderer can be constructed.

**Design: reuse the sibling English-stage rule** (`discard_stale_stages`, liveness rule b), no new mechanism.
- The stage name carries the creator's PID: `.prewarmed-environment-<pid>-…`.
- When a `PrewarmedRenderer` starts, before the worker is spawned and with the session lock held by this
  session, it removes the stages in its `doctree_dir` whose PID no longer exists and which are real
  directories of this user.
- A stage of a live watcher, or one whose PID cannot be read (a legacy name), is kept.
- Why this is safe: a dead creator PID proves that the coordinator is gone. The session lock, which this
  session holds, proves that no orphaned worker of the killed session is still alive.

**Consumers keep working unchanged.** They check only `startswith(ENVIRONMENT_STAGE_PREFIX)`:
`_environment_snapshot`, `mihr_multi_render._staging_directory` and `serving._is_staged_page`.

## Addendum after the independent review (`review-c5l3b.md`: B1, B2, S1–S4, M7)

- **B1 (R3).** Every process writing an `.actual-static-*` folder holds its owner lock: the native worker
  inherits it through `pass_fds`. A worker orphaned by a killed preparation keeps its folder until it exits;
  the next sweep removes it then (test with the real `prepare_actual` and `run_native`, its parent SIGKILLed,
  plus the negative control in which the worker holds nothing).
- **B2 (R5).** The claim "the killed watcher's own worker inherits the session lock" held only with
  synchronized Find. The fix is in L3 (`watcher.run_live` owns the descriptor plumbing): the session lock goes
  to every working child in every mode. The sweep's docstring now states the invariant with its source.
- **S1.** `images.atomic_copy`'s `scratch` is required; the dead in-place branch (`dst.parent`) is removed.
- **S2.** The `.link-*` ownership scan is tested against a planted file and a link to a folder.
- **S3, one implementation each:**
  - `common.scratch.own_folders(directory, prefix)`: the ownership scan (real folder of this user) used by
    `discard_publications`, `discard_link_staging` and both stage sweeps. `discard_abandoned_scratch` keeps
    its own scan: it needs the stat result for the same-inode check and also requires the private mode.
  - `prewarmed_sphinx.stage_prefix(kind)` replaces `english_stage_prefix` and `environment_stage_prefix`.
  - `prewarmed_sphinx._discard_stages` is the one sweep skeleton; `discard_stale_stages` (English, with its
    content rule) and `discard_abandoned_environment_stages` (no content rule) are its two named callers.
    Side effect: English stages now also need this user's ownership (they needed only a real folder).
  - `_stage_owner_alive(name, kind)`: the prefix is explicit at its one call site.
- **M7.** A test asserts that every staging sweep runs while the root `.lock` is held exclusively, in
  `prepare` and `_refresh_shared`.
- **Out of scope, recorded for L3c:** `build_files/extensions/shared_assets._sync_shared_theme_static`
  publishes into `shared/_static` with `unlink` + `copy2` (not atomic), another publisher into a published
  folder and not an `atomic_copy` caller.
- **New edges:** `resources.images → common.scratch`, `resources.prepared_tree → common.scratch` (downward).
