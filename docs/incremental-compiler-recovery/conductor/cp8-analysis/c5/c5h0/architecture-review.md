# CP8 C5h-0: sync the staged English page before its rename (architecture review)

- **Base:** 7d5993e13 (L5 committed; the worktree was created at 06bb78140 and moved, clean, to 7d5993e13, so the
  `RENAMES` reason edit sits on L5's `test_architecture.py` with no collision).
- **Pre-code design:** the C5h record (`../C5h/architecture-review.md`, D6, finding 2) and the Conductor's decision
  on it: a defect fix, as its own increment before the C5h refactor; only `mihr_english.py`, a test, and the
  `RENAMES` reason text.

## Defect

`publish_edit` stages the doctree, index, Find and environment through writers that sync their data before the
rename (`_stage`, `NativeIndexUpdate.stage`, `write_index`). The page is written by Sphinx's own
`handle_page(outfilename=stage/page)`, by path, and nothing syncs it before `_replace` renames it onto the
published page. The directories are synced after the renames, so a crash after the directory sync could publish
a page name whose data never reached storage. The `RENAMES` reason "data synced by _stage" was wrong for the page.

## Options

| | Option | Verdict |
|---|---|---|
| A | `private_git.fsync_path(stage / S.PAGE)` after `_write_page` | **chosen**: the project's existing "sync a file by path without following a link" (`O_RDONLY|O_NOFOLLOW`, `durability.sync_fd`); one downward edge `mihr_english → translations.private_git` (a leaf over `common.*`) |
| B | `durability.durable_version(stage / S.PAGE)` | rejected after a trial: `file_version` refuses a non-canonical path (`resolve(strict=True) != path`). The latency run's stage under `$TMPDIR` (`/var/folders/...`, `/var` → `/private/var`) raised `RuntimeError: Linked render artifact`, which would turn every English save under a linked path into a failure. This is the D3 precondition of the C5h refactor, shown live (see below) |
| C | open-and-`sync_fd` inline in `mihr_english` | rejected: duplicates `fsync_path` |
| D | have Sphinx write into an open stream | rejected: Sphinx's writer is by path (`handle_page`) |

No new function, constant, module, lock, switch or format. One call and one comment.

## Evidence for D3 (to the C5h refactor)

Option B's failure is direct evidence that a `file_version`-based publication (`mihr_multi_render._publish` style)
refuses English targets reached through a link such as `/var` → `/private/var`. The C5h refactor must prove the
canonical-target property first, as the Conductor ruled, and that proof must include unmanaged builds whose
build directory is reached through a link.

## Test

`test_the_staged_page_is_synced_before_its_rename` (fix and negative control): it traces every data sync at the
one primitive (`durability._sync`, below every `sync_fd` binding) by file identity, and every rename, and asserts
that the staged page's file was synced before its rename onto `page.html`. With `BF_DURABILITY_TRACE` set it also
asserts that the project's own trace has a line from the page-sync call site. It proves the order "data synced,
then renamed", not durability across a power loss.

## Latency

Indicative, same hour, A/B alternating in one process (`bench/latency.py`): publish_edit's own timer, and the page
sync alone.

Run 07:49:07–07:49:30 UTC, internal SSD (`$TMPDIR`), page.html 15 121 bytes, 30 rounds per arm, alternating:

| Policy | base publish_edit p50 / p90 ms | after p50 / p90 ms | page sync alone p50 / p90 / max ms |
|---|---|---|---|
| standard (default) | 80.39 / 115.86 | 62.40 / 90.69 | 0.037 / 0.094 / 0.549 |
| strict (`F_FULLFSYNC`) | 113.90 / 180.47 | 115.41 / 172.60 | 4.336 / 5.774 / 9.778 |

The end-to-end difference is inside the noise in both policies (standard even shows the "after" arm faster, an
order effect); the cost is the page sync alone: about 0.04 ms under the default policy and about 4.3 ms under
`strict`, once per English save. Not measured on the external build volume or with a full-size Manual page; an
indicative figure, as asked.
