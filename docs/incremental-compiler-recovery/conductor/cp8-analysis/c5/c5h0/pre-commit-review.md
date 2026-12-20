# CP8 C5h-0: sync the staged English page before its rename: pre-commit review

- **Base:** d717ac292 (L3a, C5k, L3c-1 recorded; rebased from 7d5993e13, `git apply -3` clean). L3c-1's
  `durability.py` change is the `TEMPORARY_SUFFIX` rename only: `fsync_path` (`private_git`), `sync_fd` and `_sync`,
  which the test traces, are unchanged. Worktree `C5h0/wt`, uncommitted.
- **Patch:** `patch.patch` (sha256 1eb27179aa8982e0, v2 after review-c5h0 S1) and `files.txt`. 3 files: `mihr_english.py`
  +3/−0, `test_mihr_english.py` +47/−0, `test_architecture.py` +2/−1 (the reason text only).
- **Architecture review:** `architecture-review.md` (options, the D3 evidence, latency); the pre-code design is the
  C5h record D6 and the Conductor's decision on it.

## Files

- `tools/translations/mihr_english.py`: `fsync_path(stage / S.PAGE)` right after `_write_page`, with a comment; the
  import of `translations.private_git.fsync_path`.
- `tests/architecture/test_architecture.py`: the `RENAMES` reason of `mihr_english::_replace` now says the data is
  synced before the rename by `_stage` and, for the page Sphinx writes by path, by `fsync_path`. No ceiling, no
  entry, no other change. L5 is committed, so there is no collision with its hunks.
- `tests/translations/test_mihr_english.py`: `test_the_staged_page_is_synced_before_its_rename` [fix,
  negative-control]; `import os`.

## §2 addition inventory

| Kind | Item | Why | Why not existing |
|---|---|---|---|
| Call | `fsync_path(stage / S.PAGE)` in `publish_edit` | D6: the staged page's data reaches storage before its rename | the page is written by Sphinx by path, so `_stage`'s stream sync cannot reach it; `fsync_path` is the existing by-path sync; `durable_version` refuses linked paths (architecture review, option B) |
| Edge | `mihr_english → translations.private_git` | the reuse above | downward (`private_git` imports only `common.*`); SCCs unchanged |
| Test | the page-sync test with its negative control | permanent proof of "synced, then renamed" | no test covered the order |

No new function, class, constant, module, lock, switch, file format, or `RENAMES`/`LOCKS` entry.

## Growth

`mihr_english.py` +3 lines (one import, one comment, one call); `test_architecture.py` +1 (the reason wraps
to two lines). The defect fix cannot be smaller: one call at the one place the page exists staged.

## SCC table (`full.txt`, `scc-after.txt`; base `../L3c/L3c1/scc-base-7d5993e13.txt`)

| | Base d717ac292 | After |
|---|---|---|
| Modules | 131 | 131 |
| Runtime edges | 448 | 449 (+1: `mihr_english → private_git`) |
| Top-level edges | 346 | 347 (+1) |
| SCCs | 2 (2 and 14 members) | the same |
| Private uses | 27 (22 names) | 27 (22 names) |
| PROBLEM lines | 0 | 0 |

## Tests and checks

- **Full tree, v2** (`full.txt`, on d717ac292, 5-min load 8.29 at the start and 8.55 at the end, `full-load.txt`):
  **1606 passed, 2 skipped, 48 subtests; 1608 collected** (base 1606 + 2). The 2 skips are the known ones;
  `test_runs_quickly` passed. The v1 runs on 7d5993e13 (`full-run1.txt`, `full-run2.txt`, `full-run3.log`) are
  kept: runs 1–2 failed only `test_runs_quickly` under load; see R66-1 (`tests/project_files/c5-r66/`), which
  measured the analysis at 2.0 s on a quiet machine.
- **Focused:** `test_mihr_english.py` 34 passed (32 existing unchanged + 2). `pyflakes` on the two Python files:
  clean.
- **Controls, v2** (`controls.py`, `controls.txt`; review-c5h0 S1; every file restored). Each control **keeps** the
  page-sync line, so the test's line lookup succeeds; each is **killed by the order assertion** ("renamed before
  its data was synced") in the `fix` case, and the `negative-control` case still passes:
  - W1 `fsync_path` a no-op in `mihr_english` (the reviewer's W1);
  - W2 the page synced only after its rename (the line kept but rebound to a no-op; `targets[S.PAGE]` synced after
    the page `_replace`) (the reviewer's W2);
  - W3 the page line syncs another staged file (the doctree).
  - v1's C1–C3 deleted the looked-up line, so both cases died of `StopIteration` (`controls-v1.*`): confounded, as
    the review found. The lookup now fails with "expected one page-sync call in mihr_english.py, found lines []"
    (`control-line-removed.txt`).
- **Latency** (`bench/latency.py`, `bench/standard.txt`, `bench/strict.txt`; same hour, A/B alternating; see the
  architecture review): the page sync alone p50 0.037 ms (standard) and 4.336 ms (strict); end-to-end differences
  within noise. Indicative only: internal SSD, a 15 KB page.
- **What the test shows:** the order "data synced, then renamed", by file identity and in the project trace. It
  is not a test of durability across a physical power loss, and the records make no such claim.

## §3a code-retirement assessment

```
Introduced:   one fsync_path call and one comment in publish_edit; the downward edge mihr_english ->
              translations.private_git; one test with a negative control.
Superseded:   the unsynced publication of the staged English page.
Removed:      nothing else; no parallel path.
Remains, and why: the C5h refactor (one stage-and-publish mechanism) is a later increment, after C5e if
              ready first, and gated on the D3 canonical-target proof; option B's failure here is evidence that
              the proof must cover linked build paths.
Temporary or experimental code remaining: none.
Permanent behavioural coverage preserved: yes; the 32 existing English MIHR tests pass unchanged.
Unnecessary complexity or duplication: none; reuses fsync_path and sync_fd.
```

## Lane check

`mihr_english.py` is in no open lane's files (L5 committed; L3c-1 and C5k touch other files). `test_architecture.py`
changes only the reason string of one `RENAMES` entry.
