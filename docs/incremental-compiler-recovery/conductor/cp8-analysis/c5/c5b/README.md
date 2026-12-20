# CP8 C5b: no CLI re-resolution inside resources (197a202a7)

`resources/sphinx_static_assets.configure()` re-parsed the command line through the launcher. That was cycle edge C10, which kept the 4-module SCC (`launcher`, `watcher`, `managed_command`, `sphinx_static_assets`). C5b deletes it.
- `prepare_actual` and `run_native` now take the caller's resolved `MultiLanguageBuildConfig`.
- A worker's configuration comes from the new `MultiLanguageBuildConfig.derive()`, which rebuilds from stored inputs and reads no CLI or environment.
- The wrong-repository refusal has one owner: the first check in `prepare_actual`.

| Measure | Before | After |
|---|---|---|
| Runtime SCCs | [2, 14, 4] | [2, 14] |
| Runtime edges | 431 | 429 |
| Private cross-module uses | 29 | 28 |

`RETIRED_SYMBOLS` gains the qualified `resources.sphinx_static_assets::configure` (floor 15). A qualified entry fails if its module is missing (`retired_owner_violations`).

| Commit | Suite (full tree, detached worktree of the exact commit) |
|---|---|
| 197a202a7 | `exact/197a202a7-exact.txt`: 1527 passed, 2 skipped; 1529 collected |

## Contents (explicitly selected; no build roots, worktrees or symlinks)
- **Records:**
  - `architecture-review-c5b.md`, written before the code change, with an R42 addendum;
  - `pre-commit-review-c5b.md`: §2 additions, §3a retirement assessment, §7 line counts;
  - `commit-msg.txt`, `files.txt`.
- **Validation:**
  - `full.txt`: pre-commit full tree;
  - `mutants.py`/`mutants.txt`: 17/17 killed, in the disposable worktree `scratchpad/cp8/c5b/mutwt2`;
  - `review-mutants-*.txt`: the reviewer's mutants, with R7 surviving by design;
  - `report-before.txt`/`report-after.txt`: the measured architecture report;
  - `static.txt`, `pyright-summary.txt`.
- **`live-start/`:** auditor R44-1 and owner 21:32 item 4. One real cold `liveall --langs en,vi,fr --local` on a disposable Reduced Manual copy, ready in 26.74 s.
  - The session's configuration was resolved once, and `prepare_actual` ran once on that same object.
  - Each worker read exactly `session.derive(build_root=scratch, languages, **BUILD_LOCAL).snapshot()`.
  - Pages were served, the stop was clean, and the copy was moved to trash by `cleanup.sh`.
  - `probe/sitecustomize.py` was the observation hook on `PYTHONPATH`. It is not repository code.
- **Independent review:** `../../../audits/review-cp8-c5b.md`, accepted after fixes S1–S6, with an addendum verifying them at 197a202a7.

## Known limitation
A scratch snapshot carries the caller's runtime-only `server` and `jobs` values. Nothing on the worker path reads them, and the Sphinx values are identical (tested).

## Retirement summary (seven fields)
See `commit-msg.txt`.
