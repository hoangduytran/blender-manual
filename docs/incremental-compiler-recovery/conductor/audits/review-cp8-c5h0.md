# Independent review: CP8 C5h-0 (the staged English page is synced before its rename)

## Scope

- **Patch:** `cp8/c5l/C5h0/patch.patch` (sha256 bbda081b…, verified) against 7d5993e13. It changes three files:
  - `tools/translations/mihr_english.py`: one import and one call, `fsync_path(stage / S.PAGE)`, after `_write_page`;
  - `tests/translations/test_mihr_english.py`: one test, parametrized as the fix and a negative control;
  - `tests/architecture/test_architecture.py`: the reason text of the `RENAMES` entry.

## Method

- **Worktrees:** a fresh detached worktree of 7d5993e13 plus the patch (`git apply --index`) at
  `cp8/c5h0-review/wt`, and a base worktree at `cp8/c5h0-review/base`. Both are removed. I did not use the main
  checkout or `git stash`.
- **Code read:** the whole of `publish_edit`, plus `_stage`, `_replace`, `_write_page`, `_stage_find` and
  `record_publication`. Also `NativeIndexUpdate.stage` and `_sync`, `search.index_builder.write_index`, and the
  multi-document stage writers (`mihr_multi_render._write_stage`, `_publish`, `_publish_files`).
  `durability.file_version` and `durable_version`, `private_git.fsync_path`, `catalogue_capture.signature`, and
  the consumer of the staged PIN in `prewarmed_sphinx`.
- **Full suite:** the owner's command, from the root with no path arguments. **1556 passed, 2 skipped** (the
  known skips), exit 0. **1558 collected.** `test_runs_quickly` passed in this run, so no rerun was needed.
  Output: `cp8/c5h0-review/full.txt`.
- **Architecture report:** base 131 modules / 446 runtime edges / 344 top-level. After: 131 / 447 / 345. The
  runtime SCCs are identical (sizes 2 and 14) and private uses stay at 27. The one new edge is
  `translations.mihr_english → translations.private_git`.
- **Mutants:** my own, in `cp8/c5h0-review/mut.py` and `mut.txt`, plus two variants that keep the exact sync line
  in the source (W1 and W2, below).

## 1. Placement and completeness

**The page sync.** It comes immediately after Sphinx writes `stage/page` (`_write_page` → `handle_page(...,
outfilename=stage/page)`). That is before any `_replace`, and before the directory syncs that follow the renames.
This is the right place: the file is complete there, and nothing else writes it afterwards.

Every other staged artefact on the English path is synced before its rename:

| Artefact | How it is synced |
|---|---|
| doctree | `_stage` (`flush` + `sync_fd`) |
| native index | `NativeIndexUpdate.stage` → `_sync` |
| Find | `write_index` writes a temporary file, `fsync`s it, renames it into the stage and syncs the directory |
| environment (pickle) | `_stage` |
| environment (Git) | `edit.commit`, under `core.fsync=all` |
| directories | `publish_edit` syncs the parent of every target after the renames |

**The staged PIN.** `(stage / S.PIN).write_text(...)` is not synced. It is not published: it is never renamed
onto any target. It is an in-process handoff that the parent reads back at once (`prewarmed_sphinx.py:1069`),
while the durable pin lives in Git. So it needs no sync. **Note N1:** say so in the `RENAMES`/record text, so that
nobody reads it as a second gap.

**The multi-document path.** It writes the page body itself through `_write_stage` (synced), and also the doctree
(`_stage_native_tree` → `_write_stage`), the index (`NativeIndexUpdate.stage`) and the environment
(`_write_stage`). Its directories are synced in `_publish_files`. I found no unsynced staged artefact.

**Shared assets.** `_write_page` calls only `prepare_writing`, `write_doc_serialized` and `write_doc`.
`post_process_images` only records images; copying images, downloads and static files happens in the builder's
`finish`, which this path never calls. No shared asset is written here.

**Conclusion:** the page was the only unsynced published artefact, and the fix closes it.

## 2. Linked paths, and the layering

**`fsync_path` on linked paths.** It opens with `O_RDONLY|O_NOFOLLOW` and calls `sync_fd`. `O_NOFOLLOW` applies
only to the last path component, so a linked parent (`/var` → `/private/var`) is accepted, and a page that is
itself a link is refused. That is the correct behaviour for a file the process has just written in its own
private stage.

**The edge `mihr_english → private_git`.**

- It is within `translations`, points downward (`private_git` imports only `common`), and makes no new cycle.
- **Note N2:** `private_git` is the private Git store's module, and syncing a file by its path is a general
  durability primitive. `common.durability` has `sync_fd` and `sync_directory` but no "sync a file at this path".
  When the C5h refactor unifies stage-and-publish, move `fsync_path` (or an equivalent) into `common.durability`,
  so that page publication does not depend on a Git module. This does not block: reusing the existing primitive
  is better than adding a second one now.

**Do other parts of the English path refuse linked build paths?** No.

- The English path identifies files with `catalogue_capture.signature` (`lstat` + `S_ISREG`, the last component
  only), `_stat` and `os.replace`. None of them resolves parents.
- `file_version`, `previous_version` and `durable_version` (`resolve(strict=True) != path`) are not used in
  `mihr_english` or `english_edits`.
- The author's trial confirms that using `durable_version` here would have refused a stage under
  `/var/folders`.
- The multi-document `_publish` does use `file_version` on its targets. Whether that is safe depends on its routes
  being canonical. That is exactly the D3 precondition the Conductor set for the C5h refactor, and it is recorded
  as such. I found no current English-path refusal, so there is no latent bug on this path today.

## 3. The test

`test_the_staged_page_is_synced_before_its_rename` traces two things by inode:

- every data sync, at `durability._sync`, which every `sync_fd` binding passes through;
- every `os.replace`.

It asserts that the inode of the staged page is among those synced before the rename onto `page.html`. With
`BF_DURABILITY_TRACE` set, it also asserts that the project's trace shows the call site in `mihr_english`.

**Claims.** The docstring and the records say explicitly that this shows "data synced, then renamed" and not
durability across a power loss. The test does not over-claim.

**Finding S1 (should-fix, records): the author's C1–C3 kills are confounded.** All three controls delete the exact
source line `fsync_path(stage / S.PAGE)`. The test looks that line up with `next(...)` to check the trace, so it
raises `StopIteration` in **both** parameters. `controls.txt` shows both the fix and the negative control failing
under every control. Those kills therefore do not show that the order assertion detects anything.

I checked the order assertion with mutants that keep the line:

| Mutant | Result |
|---|---|
| W1: `fsync_path` turned into a no-op in `mihr_english`, line kept | KILLED, by the **order** assertion ("renamed before its data was synced"); the negative control passes |
| W2: the page synced only after its rename, line kept | KILLED, by the **order** assertion; the negative control passes |
| V1: the stage directory synced instead of the page | KILLED (also by `StopIteration`) |
| V3: another staged file synced instead | KILLED (also by `StopIteration`) |
| V4: open and close with no sync | KILLED (also by `StopIteration`) |

So the test is sound, but the recorded controls do not prove it.

Fix:

- replace C1–C3 with variants that keep the line (as W1 and W2), or record W1 and W2 as the controls;
- make the source-line lookup fail with a clear message instead of `StopIteration`, for example
  `assert any(...)`, or look up the call site by the `_trace` line only.

## 4. Latency

`bench/strict.txt` and `bench/standard.txt` (07:49 UTC, same process, alternating A/B, 30 rounds per arm, a
15 121-byte page on the internal SSD):

| Policy | Page sync alone, p50 / p90 / max |
|---|---|
| strict | 4.336 / 5.774 / 9.778 ms |
| standard | 0.037 / 0.094 / 0.549 ms |

The end-to-end medians are inside the noise: standard shows "after" faster by 18 ms, an order effect the record
acknowledges. "Strict costs about 4.3 ms per save" is supported, as the direct measurement of the added call. The
record correctly calls it indicative: not measured on the external build volume or with a full-size Manual page.
Accepted.

## 5. Full suite

1556 passed, 2 skipped, **1558 collected**, exit 0. This matches the author's run 3. In the author's runs 1 and 2,
`test_runs_quickly` failed under load from other lanes. It passed in mine, so I did not need to run it alone.

## 6. Records

- The commit message has all seven §3a fields, and they are accurate:
  - Introduced: one call, one comment, one edge, one test.
  - Superseded: the unsynced page publication.
  - Removed: nothing else.
  - Remains: the C5h refactor, gated on D3.
  - Temporary code: none.
  - Coverage: preserved.
  - Duplication: none.
- The new `RENAMES` reason is accurate: data is synced by `_stage` and by `fsync_path`, and the directories after
  the renames.
- The records are mirrored byte for byte to `tests/project_files/c5-c5h/c5h0/` (I checked `patch`,
  `commit-message`, `pre-commit-review`, `architecture-review` and `controls` with `cmp`).
- The SCC figures match my run.

## Findings

| Id | Severity | Location | Finding |
|---|---|---|---|
| S1 | should-fix | `controls.py` / `controls.txt`; the test's source-line lookup | The C1–C3 kills come from `StopIteration` in both parameters, not from the order assertion. Re-record controls that keep the line (W1 and W2 here, which the order assertion kills), and make the lookup fail with a clear message. |
| N1 | note | `publish_edit`, `(stage / S.PIN).write_text` | Unsynced on purpose: it is an in-process handoff, never published. Say so in the record. |
| N2 | note | `mihr_english → private_git.fsync_path` | A general path-sync primitive lives in a Git module. Move it to `common.durability` during the C5h refactor. |

## Verdict

**Accept.** The defect is real, the fix is minimal and in the right place, and there is no other unsynced published
artefact on the English or multi-document paths. The linked-path reasoning holds, and the test is sound, as W1 and
W2 show. S1 is a correction to the records and the test's diagnostics; it can be made before the commit without
another review round.
