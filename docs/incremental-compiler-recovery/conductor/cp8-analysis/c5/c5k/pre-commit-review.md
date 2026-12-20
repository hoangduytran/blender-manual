# CP8 C5k: managed `search-index` on a fresh root: pre-commit review (v2, after review-c5k)

- **Base:** 06bb78140 (rebased from dd3d91a77; `git apply -3` clean). Worktree `wt/`, uncommitted.
- **Patch:** `patch.patch` (sha256 97da4ce628d31639) and `files.txt`. 4 files, +210 / −11.
- **Architecture review:** `architecture-review.md`, written before code (option A approved). Review:
  `review-c5k.md` (ACCEPT); this version applies its N1, S1, S2 and S3 at the Conductor's request.
- v1 records kept as `pre-commit-review-v1.md`, `commit-message-v1.txt`, `qual-v1.out`, `mutants-v1.*`.

## Files

- `tools/resources/managed_command.py`: `run_managed` announces with `create_root=False` (the `root.is_dir()`
  condition of v1 is gone), with a comment.
- `tools/launcher.py`: `announce(..., create_root=True)` passes it to `write_snapshots`.
- `tools/common/build_config.py`:
  - `write_snapshots(*, create_root=True)`: with `False`, a `FileNotFoundError` while the build root is missing
    returns `None` (nothing written); if the root exists, the error propagates;
  - `to_json(path, *, create_parents=True)`: with `False`, no `mkdir`; `replace_file` then raises
    `FileNotFoundError` for a missing directory (its documented contract).
- `tests/resources/test_client_configuration_publication.py`: T1 (S2: imports only `session`), T2, T3 as v1, and:
  - T4 `test_a_root_removed_while_search_index_announces_is_not_recreated` ×{before-the-write,
    between-the-snapshots} ×{fix, negative-control};
  - T5 `test_the_root_keeping_write_creates_nothing_and_the_default_still_creates_the_root`;
  - T6 `test_the_root_keeping_write_does_not_hide_a_missing_file_inside_an_existing_root`;
  - T7 `test_a_preparing_command_writes_the_invocation_snapshot_before_its_first_child` (S1);
  - helper `_write_snapshots_creating_the_root` (negative control of T4); the B1 snapshot test's
    `assert_called_once_with` now includes `create_root=False`.

## Callers of `to_json` / `write_snapshots` (N1 stop condition)

No caller depends on the managed path creating parents. Only `run_managed` passes `create_root=False`; every
other caller (`launcher.main` unmanaged `announce`, `livehtml.watcher`, `sphinx_static_assets.run_native`, the
tests) keeps the default and still creates the directory. The preparing commands reach `run_managed` inside
`session()`, which has created and marked the root (T7 proves the snapshot exists at the first child).

## §2 addition inventory

| Kind | Item | Why | Why not existing |
|---|---|---|---|
| Keyword | `create_root` on `announce` / `write_snapshots`, `create_parents` on `to_json` | N1: try-and-handle instead of look-before-you-leap; closes the window without a lock | `replace_file` already refuses a missing directory; only `to_json`'s `mkdir` recreated the root |
| Tests | T1–T7 (T1, T4 with negative controls) | permanent fresh-root, removed-root and preparing-snapshot coverage | the V1 test mocked `announce`; nothing covered S1 |
| Test helpers | `_announcing_launcher`, `_old_announce`, `_write_snapshots_creating_the_root` | real announcement; pre-C5k behaviour for negative controls | `_launcher` mocks `announce` and is kept for B1/B2 |

No new module, class, check, switch, lock, file format or persisted file.

## SCC table (`full.txt`, `scc-after.txt`)

| | Base 06bb78140 | After |
|---|---|---|
| Modules | 131 | 131 |
| Runtime edges | 446 | 446 |
| Top-level edges | 344 | 344 |
| SCCs | 2 (2 and 14 members) | the same |
| Private uses | 27 (22 names) | 27 (22 names) |
| PROBLEM lines | 0 | 0 |

## Tests and checks

- **Full tree** (`full.txt`): **1563 passed, 2 skipped, 48 subtests; 1565 collected**. Base 06bb78140 collects
  1555 (review-c5k: v1 1558 = +3); v2 adds T4 (4 cases), T5, T6, T7 = +7. The 2 skips are the known ones.
- `pyflakes` on the four files: clean.
- **Mutants** (`mutants.py`, `mutants.txt`; the run_managed/announce test files, every file restored): **8 of 8
  killed**.
  - K8 preparing commands stop writing: T7. K6 nothing written: T2, T4, T7. K5 `snapshot` writes: B1 test.
  - N1a managed path with `create_root=True`: T1, T4, B1 test. N1b `announce` drops the keyword: T1, T4.
  - N1c `to_json` always `mkdir`: T1, T4, T5. N1d a missing root not tolerated: T1, T4, T5.
  - N1e any `FileNotFoundError` tolerated: T6.
  - K1/K2 of the review (variants of the `is_dir()` condition) no longer apply: the condition is gone.
- **Reduced Manual qualification** (`qual2.sh`, `qual2.out`, `evidence2/`), on the disposable clone
  `$S/cp8/c5l/L3b/rm`, first synced with `sync_from_production.py --production wt` (review-c5k N4):
  - **Q1-before** (the three files at 06bb78140): `search-index` on fresh `build/c5kb2` rc 0, leaving
    `.build_config.71a7ab2954a3.json` and `.build_config.json`; then `build --langs en,vi` **rc 2**, "Refusing
    unmarked managed build root".
  - **Q1-after** (C5k, clone `tools/` equal to the worktree): `search-index` on fresh `build/c5ka2` rc 0, root
    **absent**; `build --langs en,vi` **rc 0**, root carries `.resource-only-v1`, both snapshots and en/vi.
  - **Q2:** `search-index` on the built root rc 0; `.build_config.json` 1797752199 → 1797752213,
    `vi/searchindex.pkl.gz` 1797752211 → 1797752215 ("Building search index: vi").
  - **Q3:** `snapshot` on fresh `build/c5ks2` rc 0, root absent (V1 holds).
  - Roots moved to `$S/trash/c5k-qual2-roots/`.

## §3a code-retirement assessment

```
Introduced:   create_root (announce, write_snapshots) and create_parents (to_json) keywords; T1–T7; three test helpers.
Superseded:   the unconditional, root-creating snapshot write of managed commands; v1's root.is_dir() check.
Removed:      that write path and the is_dir() check; no parallel path is kept.
Remains, and why: none for C5k: the window between managed_root's check and the write is closed without a lock
              (review-c5k N1). Managed search-index still runs without the session lock (review-c5k N2,
              existed before C5k, recorded for the C5 lifecycle inventory).
Temporary or experimental code remaining: none.
Permanent behavioural coverage preserved: yes; fresh-root, removed-root and preparing-snapshot cases are covered.
Unnecessary complexity or duplication: none; no new mechanism, lock or rule. Growth: build_config.py
              +24/−5 (net +19: 8 code, 11 docstring), launcher.py +5/−3, managed_command.py +7/−1 (comment);
              build_config owns to_json and write_snapshots, the only place that can stop the mkdir (§7).
```

## §7 Growth (no-growth rule, precedent R42-3; auditor R64-1)

| File | +/− | Net | What |
|---|---|---|---|
| `tools/common/build_config.py` | +24 / −5 | **+19** | code net +8: two signatures changed in place; `try/except FileNotFoundError` (6 lines) in `write_snapshots`; `if create_parents:` around the existing `mkdir`. Docstrings +11: the `create_root` contract of `write_snapshots` (6) and a new `to_json` docstring with its `Raises` (5) |
| `tools/launcher.py` | +5 / −3 | +2 | `announce` takes and passes `create_root` (signature wrapped, one docstring line) |
| `tools/resources/managed_command.py` | +7 / −1 | +6 | one changed call; the 6-line comment that records why the managed write creates no root |

**Why there:** `MultiLanguageBuildConfig` owns `to_json` and `write_snapshots`, and `to_json`'s own
`mkdir(parents=True)` is the only thing that recreated the root; `replace_file` already refuses a missing
directory. No other module can stop that `mkdir` without duplicating the snapshot write. `announce` only passes
the flag through, and `run_managed` is the one caller that sets it.

**Could it be smaller (one keyword instead of two)?** Yes, by about 7 lines: drop `create_parents` from
`to_json`, move the `mkdir` up into `write_snapshots` (`if create_root: self.build_root.mkdir(...)`; both
snapshot paths sit directly in `build_root`), and leave `to_json` never creating directories. `to_json` has no
production caller other than `write_snapshots`, and all six direct test callers write into an existing
`tmp_path`, so nothing would break. Not done: it changes `to_json`'s contract for every direct caller (it would
stop creating parents), it was not the form the reviewer is verifying, and the saving is mostly docstring. It
is not clearly better, so the code is unchanged; the Conductor may ask for it.


## Lane check

None of the four files is in logging L2's or L5's files; `test_architecture.py` is untouched. `launcher.py` and
`build_config.py`: check against the logging L3 lane before commit (L3 owns serve_docs messages only; these
hunks touch no logging).

## Review

The Conductor asks the reviewer to verify N1 (code change).
