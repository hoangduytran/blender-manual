# Independent review: CP8 C5 L3c-3 (seed and overrides through atomic_copy; `_LazyStage`)

```
Scope:    patch $S/cp8/c5l/L3c3/patch.patch, sha256 9f74e18e41251f41…2eb15ce; the mirror is identical.
          Applied with --3way, cleanly, to c9408b06f (60780cfae + docs).
          Files: build_files/extensions/shared_assets.py, tests/assets/test_shared_assets.py,
          tests/architecture/test_architecture.py.
Reviewer: independent lane, in the fresh worktree $S/cp8/l3c3-review/wt (removed at the end).
          For base comparisons I used a mini tree (`basemini/`) holding the c9408b06f shared_assets.py.
          I wrote my own probes (probe.py, kill.py) and mutant runner (mut.py); I did not use the author's
          controls.py.
Verdict:  ACCEPT AFTER FIXES. No blocking finding. Two should-fix items (S1 a missing test, S2 a wording
          claim); both are small and need no change to production behaviour.
```

## 1. Shared resources and symbolic links

**The override replaces the language's own entry and never writes into the shared copy.**
- `atomic_copy` stages the file in `<lang root>/.shared-assets-stage-*`, then calls `os.replace(tmp, target)`.
  The rename replaces the language's directory entry. A symbolic link at the target is replaced, not
  followed. With a hard link, the shared inode keeps its bytes and its link count.
- The author's parametrised test covers both link kinds. My P4a probe checked the same under a live
  reader (shared bytes unchanged). K3, "copy through the link", is killed by 7 tests.

**Gap, present in the base too (S2): a linked parent directory.**
- If a directory between `out_dir` and the target is itself a symbolic link into the shared tree, both the
  base (`unlink` + `copy2`) and L3c-3 (`atomic_copy`) write the override into the shared base. P5 shows this:
  with `vi/_static/fonts` → `shared/_static/fonts`, the shared `f.woff` becomes `b'VI'`, on the base and on
  the patch alike.
- Legacy sharing creates only per-file links. The legacy whole-directory `_images` link is expanded first
  by `_materialize_symlinked_dir`.
- Managed mode does create directory links (`resources.images.set_link` / `static_assets.reconcile`), but
  `managed_sphinx_hook.scope` refuses legacy sharing in a managed root. So no supported layout reaches this.
- What needs correcting is the claim. The docstring and the commit message say "a copy never writes through
  a symbolic or hard link into the shared base", which is true only of the target's own entry.

**A dangling link at the shared path.**
- `exists()` is False for a dangling link, so the seed now replaces it with a regular file. The base
  `copy2` wrote through it: it created a file at the link's target, outside the shared tree, or failed if
  that target's folder was gone.
- The tool never creates a link inside the shared tree. Seed, image copy and theme refresh all write
  regular files. A link there can only be the owner's own.
- A dangling owner link would be replaced silently. That is still safer than writing outside the tree. It
  is also the precedent L3c-2 already accepted: its theme refresh replaces even a live link at a shared
  path.
- I see no supported layout in which an owner deliberately keeps a dangling file link inside the shared
  tree. Note N1 suggests an INFO record when a link at a shared path is replaced, so that the replacement
  is visible.

## 2. Prefix rename: recommend **accept as is**
- **Exposure is near zero.** L3c-2 (60780cfae) was committed at 10:09 today. An old-prefix stage exists
  only if a theme refresh was killed between that commit and this one. I searched `build/`,
  `build-managed/`, both `shared/` roots, and the Reduced Manual master's `build/shared` and
  `build/tests/shared`: there is no `.shared-*-stage-*` anywhere.
- **An orphan would be harmless.** It is a small private folder beside the configured subdirectories,
  which are the only things walked, so it is never published or linked.
- **Sweeping both prefixes is the wrong trade.** It would bring the retired literal back as live code
  (check h enforces the symbol, not the string), only to cover a case that does not occur.
- **Keeping the old name is also wrong.** The stage now serves seeding and overrides too, so a "theme" name
  would mislead.
- The author's §3 records that an old-prefix stage is never swept.

## 3. `_LazyStage` semantics and concurrency
**Lifecycle.**
- Construction sweeps the folder (`discard_abandoned_scratch`), even when nothing is then copied.
- `path()` creates the `OwnedScratch` on the first copy.
- `__exit__` cleans up on every path, including exceptions.
- The author's tests cover all three. My R2 mutant (cleanup on success only) is killed by 3 tests.

**Concurrent seeding (P1).**
- Setup: 4 processes (en, vi, fr, ru) seeded the same 64 MB shared file at once, each from different
  bytes, while a reader polled it.
- Result: 0 missing reads after the file first appeared, and 0 partial reads.
- The shared file was complete, every language linked to it, and no stage was left behind.
- The last rename wins. That was already true of the base, and every language still links to one complete
  file.

**The sweep never removes a live stage (P3).**
- Process A held a stage (with a marker inside) while process B constructed a `_LazyStage` in the same
  folder.
- A's stage survived and A exited 0.
- `OwnedScratch` closes the creation race (it re-checks the owner file after taking the lock). My R3
  mutant (sweep removes live stages too) is killed.

**Deterministic SIGKILL points** (a real SIGKILL at each point, then a "next build" in a new process):

| Path / kill point | Base | L3c-3 |
|---|---|---|
| seed, mid-copy | **shared PARTIAL**, linked by later builds | shared absent; vi file kept; stage swept by the next build |
| seed, before rename | — | shared absent; stage swept |
| seed, after rename | — | shared complete; vi still a real file, linked next build |
| seed, after `out_file.unlink()`, before `link_or_copy` | vi file **MISSING**, not restored by the next dedup | same (N3) |
| override, mid-copy | vi **PARTIAL** | vi still the shared link; shared intact; stage swept |
| override, before or after the rename | — | vi link or override, never missing; shared intact |

## 4. The remaining link-replacement window
- `out_file.unlink()` followed by `link_or_copy` (in `_seed_or_link`, `_materialize_symlinked_dir` and
  self-heal) leaves a short window with no file. It is recorded in the commit's "Remains" and in §4 of the
  architecture review. Closing it would need staged links, and its exclusion from scope is justified.
- **Not recorded: what a kill in the window leaves (N3).** The killed probe leaves the language file
  missing, and `_dedup_subdir` does not restore it, because it walks only files that exist.
  - Recovery depends on Sphinx copying `_static` again on the next build, and on
    `copy_image_files` / `_link_missing_shared_images` for `_images`.
  - The record should say this.

## 5. Tests and mutants
- **Author controls K1–K7:** all **KILLED**.
- **My mutants:**

| Mutant | Result |
|---|---|
| R1 seed stage inside the walked `shared/<subdir>` | **SURVIVED** (S1) |
| R2 cleanup only on success | KILLED |
| R3 sweep removes live stages | KILLED |
| R4 sweep uses the old prefix | KILLED |
| R5 a new stage for every file | SURVIVED (N2) |
| R6 seed skips a dangling shared link | KILLED |
| R7 orphan overrides copied despite `copy_new=False` | KILLED |

- pyflakes is clean on both changed Python files.

## 6. Full suite
- Run through `$S/cp8/run-suite.sh` (serialised and gated) on HEAD c9408b06f with the patch applied.
- The suite started at 10:50 at a load of 6.27 / 6.13 / 12.13 and ended at 10:54 at 6.67 / 6.91 / 11.10.
  It did not overlap my mutant runs, which finished by 10:45.
- **1644 passed, 2 skipped**, 0 failed, exit 0, 232.5 s. **1646 collected.**

## 7. Records
- **§3a fields.** The commit message and `pre-commit-review.md` have all seven.
- **Floor.** `len(RETIRED_SYMBOLS)` = 52 = floor. The old string `.shared-theme-stage-` is referenced
  nowhere outside docs.
- **Coordination with C5e-1.** `c5l/C5e1/patch.patch` changes the same line from the same base index
  (f537044dd): floor 51 → 53, two entries.
  - Merged, the count is 51 + 1 + 2 = **54**.
  - The two changes conflict textually on that line, so whichever lands second must set the floor to 54.
    After the rebase, `retired_list_violations` confirms it.

## Findings
| ID | Severity | Where | Problem / note |
|---|---|---|---|
| S1 | should-fix | `tests/assets/test_shared_assets.py` | **No test fixes the seed stage's location.** Moving it into `shared/<subdir>` (R1) passes all 41 tests. A seed stage left there by a kill would be walked by `_iter_files(shared_dir)`: self-heal would link it into every language, and the theme and materialize walks would see it. The record says "in every case the stage is outside the walked subdirectory". Add an assertion for the seed, such as the theme's `watched_copy` check (the parent of `dst` is `shared.parent/.shared-assets-stage-*`). |
| S2 | should-fix | `_apply_overrides` docstring; commit message | **The claim is too broad.** "Never writes through a symbolic or hard link into the shared base" holds for the target's own entry, not when a parent directory is a link into shared (P5; the same on base). Either narrow the wording to "the target's own entry", or add a guard that refuses an override whose `target.parent` resolves outside `out_dir`. |
| N1 | note | `_seed_or_link` | A dangling link at a shared path is replaced silently. This is acceptable (§1). An INFO record naming the replaced link would make an owner-made link's replacement visible. |
| N2 | note | `_LazyStage` | One stage per operation is not tested (R5 survives). With R5, extra stages stay locked until the process exits, and are swept later. |
| N3 | note | records §4 | A kill between `out_file.unlink()` and `link_or_copy` leaves the language file missing. The next dedup does not restore it; Sphinx's static copy and image self-heal do. Record this alongside the window. |
| N4 | note | `_apply_overrides` | An abandoned override stage in `<lang root>` is swept only when that language next applies overrides (its override dir must exist). It is a private, unwalked folder, so this is harmless. |

No conflicting instruction and no architectural blocker were found.

## Verdict
**Accept after fixes: S1 (a test) and S2 (wording, or an optional guard).**
- Seeding and overrides now leave the shared copy absent or complete, and the language entry as the link
  or the override, never missing or partial.
- They never change the shared bytes through the target's own link.
- Concurrent languages and the stage sweep behave correctly.
- The prefix rename is acceptable as is.
- Merged with C5e-1, the floor must be 54.

Reviewer artefacts (scratch): `$S/cp8/l3c3-review/{probe.py,kill.py,mut.py,full.txt}`.
