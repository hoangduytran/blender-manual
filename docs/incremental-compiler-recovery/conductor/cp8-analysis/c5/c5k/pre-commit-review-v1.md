# CP8 C5k: managed `search-index` on a fresh root: pre-commit review

- **Base:** dd3d91a77. Worktree `wt/`, uncommitted.
- **Patch:** `patch.patch` (sha256 03c4179e674cd2a2) and `files.txt`.
- **Architecture review:** `architecture-review.md`, written before code. The Conductor approved option A; see §7
  for the approval and the known limitation.

## Files

- `tools/resources/managed_command.py`: `run_managed` writes snapshots only when `root.is_dir()`, with a comment.
  The change is 1 line of code and 5 comment lines.
- `tests/resources/test_client_configuration_publication.py`:
  - T1 `test_a_fresh_root_search_index_then_a_session_is_accepted`, with a `fix` and a `negative-control` branch;
  - T2 `test_a_managed_search_index_on_a_marked_root_still_writes_its_snapshots`;
  - T3: the V1 `snapshot` test now uses the real `announce`;
  - helpers `_announcing_launcher` and `_old_announce`.

## §2 addition inventory

| Kind | Item | Why | Why not existing |
|---|---|---|---|
| Condition | `and root.is_dir()` on the snapshot write in `run_managed` | C5k: a command that builds nothing creates no root (V1) | uses the existing owner and `managed_root`'s validation |
| Tests | T1 (with its negative control), T2, T3 | permanent fresh-root regression test (owner 21:32 item 5) | the V1 test mocked `announce` |
| Test helpers | `_announcing_launcher`, `_old_announce` | the real announcement; the pre-C5k behaviour for the negative control | `_launcher` mocks `announce` and is kept for the B1/B2 tests |

There is no new module, function, class, check, switch, lock, file format or persisted file.

## SCC table (`full.txt`, `scc-after.txt`)

| | Base dd3d91a77 | After |
|---|---|---|
| Modules | 130 | 130 |
| Runtime edges | 436 | 436 |
| Top-level edges | 334 | 334 |
| SCCs | 2 (2 and 14 members) | the same |
| Private uses | 27 (22 names) | 27 (22 names) |
| PROBLEM lines | 0 | 0 |

## Tests and checks

- **Full tree** (`full.txt`): **1522 passed, 2 skipped; 1524 collected**.
  - That is base 1521, plus the new T1 (2 parametrized cases) and T2. T3 changes an existing test.
  - The skips are the 2 known ones: the opt-in integration matrix and the re-wrap case.
- **Focused:** `test_client_configuration_publication.py` 13 passed.
- **New tests against the base code** (`tests-on-base.txt`): with dd3d91a77's `managed_command.py`, T1[fix] fails,
  so the test detects the defect.
- **Mutants** (`mutants.py`, `mutants.txt`), run in a disposable worktree (since removed) with every file restored:
  all 3 killed.
  - M1, the condition removed: T1 fails.
  - M2, the condition inverted: T1 and T2 fail.
  - M3, `search-index` exempted: T1 fails.
- **Reduced Manual qualification** (`qual.sh`, `qual.out`, `evidence/`), on the disposable clone
  `$S/cp8/c5l/L3b/rm`, which is not a production root:
  - **Q1-before** (dd3d91a77's `managed_command`):
    - `search-index` on a fresh `build/c5kb`: rc 0, but it left `.build_config.d7a14b3a4f84.json` and
      `.build_config.json` and no marker;
    - `build --langs en,vi` on the same root: **rc 2**, "Refusing unmarked managed build root".
  - **Q1-after** (C5k tools):
    - `search-index` on a fresh `build/c5ka`: rc 0, and the root is **absent**;
    - `build --langs en,vi`: **rc 0**, and the root carries `.resource-only-v1`.
  - **Q2:** `search-index` on the built `build/c5ka`: rc 0. The `.build_config.json` mtime moved from 1797749360 to
    1797749390, and `vi/searchindex.pkl.gz` from 1797749388 to 1797749393 ("Building search index: vi"; en and fr
    skipped as before).
  - Both qualification roots were moved to `$S/trash/c5k-qual-roots/`. The clone's `tools/` now equals C5k's.

## §3a code-retirement assessment

```
Introduced:   one condition in run_managed; T1 (with its negative control), T2, T3; two test helpers.
Superseded:   the unconditional snapshot write of managed search-index.
Removed:      that write path; no parallel path is kept.
Remains, and why: if a root is deleted between root.is_dir() and the write, to_json recreates it without a
              marker. This is the same exposure as before. Closing it would need search-index to take the
              root lock, which is a new rule; by the Conductor's decision it is a known limitation.
Temporary or experimental code remaining: none.
Permanent behavioural coverage preserved: yes; the fresh-root case is now covered by T1.
Unnecessary complexity or duplication: none; no new mechanism.
```

## Lane check

Neither file is in the logging L2 `files.txt` or in L5's files. `test_architecture.py` is untouched.

## Review

Independent review requested by the Conductor (a root-lifecycle rule).
