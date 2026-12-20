# CP8 C5k: independent review (managed `search-index` fresh-root lockout)

```
Scope:    patch $S/cp8/c5l/C5k/patch.patch (sha256 03c4179e674cd2a29cbd680bd83b7046bf175f5c49d561efced829135921b681),
          rebased onto origin HEAD 06bb78140 (logging L2). Files: tools/resources/managed_command.py (run_managed),
          tests/resources/test_client_configuration_publication.py (T1 + negative control, T2, T3).
Verdict:  ACCEPT. No blocking finding. Two should-fix items are follow-ups and do not hold the commit (S1, S2).
          S3 is a record-keeping item that the Conductor must handle before publication.
```

## Method

- I made a fresh detached worktree of 06bb78140 at `$S/cp8/c5k-review/wt`. `git apply --check` and then
  `git apply` of the patch were both clean, so the patch rebases cleanly over L2. A second worktree, `wt2`, held the
  mutants. Both were removed at the end.
- I read the code myself:
  - `managed_command.run_managed` and `select`;
  - `prepared_tree.managed_root`, `marked_root`, `session` and `lock`;
  - `generated_assets.is_marked_dir`;
  - `launcher.main` (managed dispatch), `announce` and `cmd_search_index`;
  - `build_config.write_snapshots`, `to_json`, `snapshot_path`, `invocation_snapshot_path` and the `output_dir`
    derivation;
  - `durability.replace_file` and `_create_temporary`;
  - the other `write_snapshots` / `announce` callers (`sphinx_static_assets.run_native`, `livehtml.watcher`).
- Full suite: `python3 -m pytest -q -n 4 -p no:cacheprovider -rf -rs` from the worktree root.
- Collection count: `--collect-only`.
- Architecture report: `python3 -B tests/architecture/test_architecture.py .`, run with the patched and with the
  base `managed_command.py`.
- `pyflakes` on both changed files.
- My own mutants (K0–K8). I wrote these myself and did not reuse the author's `mutants.py`.
- Reduced Manual probes (R1–R8) on a new disposable copy of `blender-manual-test` at `$S/cp8/c5k-review/rm`.
  `build/` was excluded from the copy. `tools/` came from the review worktree, and the rest of the implementation
  was synced with `sync_from_production.py --production <review worktree>`; nothing came from the main checkout.
  Script: `$S/cp8/c5k-review/rq.sh` / `rq2.sh`. Output: `rq.out`, `rq2.out`. Logs: `evidence/`.

## Results

| Check | Result |
|---|---|
| Patch on 06bb78140 | applies cleanly; diff 2 files, +62 / −2 |
| Full suite | **1556 passed, 2 skipped, 48 subtests passed** (307 s). The skips are the known two: the opt-in integration matrix and the re-wrap case |
| Collected | **1558**, as expected (1555 + 3) |
| Architecture report | 131 modules, 446 runtime edges, 344 top-level, SCCs (2) and (14), 27 private uses (22 names), **0 PROBLEM lines**; **byte-identical** to the base report |
| pyflakes on the changed files | clean |
| Focused (`-k "fresh_root or marked_root"`) | 5 passed |

### Mutants (my own; run against the six test files that exercise `run_managed` and `announce`, K8 against the full suite)

| Id | Mutation of the `write=` argument | Result |
|---|---|---|
| K0 | unmutated | all pass |
| K1 | `root.exists()` instead of `root.is_dir()` | survives: an **equivalent** mutant, because `managed_root` refuses a non-directory root |
| K2 | `(root / MARKER).is_file()` | survives: an **equivalent** mutant under the `managed_root` precondition |
| K3 | `root.parent.is_dir()` | **killed** by T1[fix] |
| K4 | `args.command in PREPARING_COMMANDS` | **killed** by T2 |
| K5 | `root.is_dir()` (so `snapshot` writes too) | **killed** by `test_a_managed_snapshot_publishes_the_setting` |
| K6 | `False` | **killed** by T2 |
| K7 | `search-index` never writes | **killed** by T2 |
| K8 | `args.command == SEARCH_INDEX and root.is_dir()`: preparing commands stop writing | **survives the full suite** (1556 passed). See S1 |

The author's M1–M3 match my K-series: removed, inverted, and search-index exempted.

**The negative control is sound.** T1[negative-control] swaps in `_old_announce`, the unconditional
`write=True`. It then reaches the real `session()` and gets "Refusing unmarked managed build root". T1[fix] asserts
two things: the root is absent, and `session()` then creates the root and marks it. T1 also replaces `launcher.run`
with an `AssertionError`. That proves that `search-index` on a fresh root starts no child.

### Reduced Manual probes (my own, on 06bb78140 + C5k tools)

| Id | Case | Result |
|---|---|---|
| R1 | `search-index` on fresh `build/rvb` | rc 0; root **absent** |
| R2 | `build --langs en,vi` on the same root | rc 0; root carries `.resource-only-v1` and both snapshots |
| R3 | `search-index` on the built root | rc 0; `.build_config.json` mtime 1797751257 → 1797751294; `vi/searchindex.pkl.gz` 1797751292 → 1797751299 ("Building search index: vi"; en and fr skipped) |
| R4 | root is a regular file | rc 2, "Refusing unmarked managed build root"; the file is untouched |
| R5 | root is a symlink to a directory | rc 2, "Invalid managed build root"; nothing written into the target |
| R6 | root is a dangling symlink | rc 2, "Invalid"; the target is **not** created |
| R7 | unmarked empty directory | rc 2, "Refusing unmarked"; it stays empty |
| R8 | `snapshot` on fresh `build/rvs` | rc 0; root absent (V1 holds with the real announcement) |

The first R2 attempt, on the unsynced copy, failed with rc 1: `conf.py` raised `KeyError: 'is_pilling_repeatable'`.
This was fixture drift. The production test copy lags the branch's `build_files/` and `manual/conf.py`. It was
cleared by `sync_from_production.py` from the review worktree, and it is unrelated to C5k. The partial root
`build/rva` from that attempt was abandoned, and R1–R3 were re-run on `build/rvb`.

My probe script ran R4–R8 twice. The second `ln -s` therefore created a link *inside* the R5 target, so
"linktarget entries: 1" in `rq2.out` is my artefact and not the launcher's doing. The first pass shows 0 entries.

## Verification questions

**1. Does `root.is_dir()` imply an existing, marked root on every path?** Yes, apart from the races listed below.

- `run_managed` calls `managed_root(repo, config.build_root)` on its first line. It is also called earlier through
  `select`. It raises for:
  - a symlink anywhere on the path, the root included: the `chain` contains the root itself, which covers R5 and R6;
  - a non-directory, or an unmarked directory: `root.exists() and not is_marked_dir(root, MARKER)`, where
    `is_marked_dir` requires a real directory plus a regular, non-linked marker. This covers R4 and R7.
- What survives `managed_root` is either an absent path or a marked real directory. So `root.is_dir()` is true only
  for the marked root, or for a root that appeared after the check.
- `root` and `config.snapshot_path.parent` are the same path. `select` stores the resolved absolute
  `managed_root` in `args.build_root`, and `repo / <absolute>` is that absolute path.
- Races between `managed_root` and `is_dir()`:
  - A concurrent `session()` is part-way through `marked_root`: `mkdir` has run but the marker has not been
    touched. The snapshots go into a root that is about to be marked. This is harmless.
  - A concurrent **unmanaged** launcher creates the same root without a marker. Our snapshots land in a root that
    is already unmarked. The lockout is caused by the other process, not by C5k, so this is no worse than before.
  - The root is removed after the check. `is_dir()` is now false, so nothing is written. This is better than
    before.
- For the preparing commands, `launcher.main` wraps `run_managed` in `session()`, which creates and marks the root
  first. `root.is_dir()` is therefore always true there, and their behaviour is unchanged.

**2. On a fresh root, does any child need the snapshot? Do other commands write without preparing?**

- No child needs it.
  - `snapshot` returns right after `announce`, with `write=False` as before (V1).
  - `search-index` calls `cmd_search_index`, which skips English. It skips every translated language whose
    `output_dir`, `<build_root>/<code>` (`build_config` ~l.913), is not a directory. On a fresh root that is every
    language. No `index_builder` child starts, and no child reads `invocation_snapshot_path`. T1 shows this with
    the `launcher.run` trap, and R1's log shows all three languages skipped.
- Managed `COMMANDS` minus `PREPARING_COMMANDS` leaves `snapshot`, `search-index` and `restart-server`.
  `restart-server` is handled in `launcher.main` before `run_managed`, writes no snapshot, and only spawns
  `serve_docs --reload`.
- The other `write_snapshots` callers are not a gap:
  - `sphinx_static_assets.run_native` writes into its owned scratch directory, after `WORKER_MARKER`, and never
    into the managed root.
  - `livehtml.watcher` calls `announce(write=True)` inside `session()`.
- No other managed command writes snapshots without preparing first.

**3. Known limitation: a root deleted between `is_dir()` and the write.**

- It is no worse than before. Before C5k, a root deleted at *any* point before the write, or never present, was
  recreated unmarked by `to_json`'s `mkdir(parents=True)`. Now that can only happen in the window between
  `is_dir()` and the two `to_json` calls. The exposure is strictly smaller.
- A cheap fix exists that needs no new mechanism or lock rule (recommendation N1 below). It is not blocking.

**4. Tests.**

- T1–T3 use the real `announce` and the real `cmd_search_index`. The negative control fails for the right reason.
- My mutants K3–K7 are killed. K1 and K2 are equivalent mutants.
- K8 exposes a coverage gap that existed before C5k (S1).

**5. Suite and architecture:** see Results. 1558 collected, 1556 passed and 2 known skips; the architecture report
is unchanged.

**6. Q1/Q2 evidence and the seven fields.**

- The author's `qual.out` and `evidence/*.log` agree with the summary:
  - Q1-before: rc 0, then rc 2 "Refusing unmarked", with only the two `.build_config*.json` files in the root;
  - Q1-after: root absent, then rc 0 with a marked root;
  - Q2: both mtimes advance, and vi is rebuilt.
- That evidence was taken with dd3d91a77 tools. My R1–R3 reproduce Q1-after and Q2 on 06bb78140 + C5k.
- All seven §3a fields are present in both `pre-commit-review.md` and `commit-message.txt`, and their content is
  accurate.
- The "Remains, and why" field is correct. Its claim that closing the window "would need search-index to take the
  root lock" is too strong: see N1.

## Findings

| Id | Severity | Location | Problem | Evidence / recommendation |
|---|---|---|---|---|
| S1 | should-fix (follow-up; existed before C5k) | `managed_command.run_managed` / tests | No test checks that a **preparing** command (`html`, `build`, `ensure`, `serve`) writes the invocation snapshot before its first child. Every child reads that snapshot (`smart_mo_argv`, `sphinx_build_argv`, `serve_argv`: `--build-config`; `child_environment`: `ENV_BUILD_CONFIG`). C5k edits exactly this expression. | Mutant K8, where preparing commands stop writing, passes the whole suite (1556 passed). Add one test: a managed `html` on a fresh root under `session()`, using the real `announce`, asserting `config.invocation_snapshot_path.is_file()` at the moment `launcher.run` is first called. |
| S2 | should-fix (cosmetic) | `tests/resources/test_client_configuration_publication.py::test_a_fresh_root_search_index_then_a_session_is_accepted` | `from resources.prepared_tree import MARKER as ROOT_MARKER, session`: `MARKER` is already imported at module level (l.34), and T2 uses it. The alias duplicates a name that is already there. | Import only `session` locally (as l.205 does for `managed_root`) and use `MARKER`. |
| S3 | should-fix (records, not code) | `pre-commit-review.md`, `full.txt`, `qual.out` | The records give base dd3d91a77 and 1522 passed / 1524 collected. The commit will sit on 06bb78140, where the real figures are 1556 passed / 1558 collected. | The Conductor's exact-commit suite must record the rebased figures (this review's run can be cited) before the push, as CLAUDE.md item 4 requires. |
| N1 | note: recommendation, not implemented | `build_config.MultiLanguageBuildConfig.to_json` / `write_snapshots`; `run_managed` | The residual window can be closed without a lock. `replace_file` already documents "Its directory must exist" and raises `FileNotFoundError` (`_create_temporary`: `os.open(... O_CREAT\|O_EXCL\|O_NOFOLLOW)` in the existing directory). Only `to_json`'s own `mkdir(parents=True)` recreates the root. | Add a keyword, e.g. `write_snapshots(create_root: bool = True)` → `to_json(path, create_parents=...)`. Have the managed path write without creating (`run_managed` calls `announce(write=False)` and then `config.write_snapshots(create_root=False)`, or `announce` takes the keyword). Treat `FileNotFoundError` as "no root, no snapshot". This replaces the `is_dir()` look-before-you-leap check with try-and-handle, so there is no window, no new lock and no new rule. The unmanaged `announce` keeps `create_root=True`, because its first run needs the root. |
| N2 | note (existed before C5k) | `launcher.main` → `run_managed` for `search-index` | Managed `search-index` on an existing root runs without the session or root lock. A concurrent `session()` in `marked_root` (directory made, marker not yet touched) can make `managed_root` refuse with rc 2 for a moment. A concurrent unmanaged launcher on the same path can create an unmarked root. | Neither is caused by C5k, and C5k does not widen either. Recorded for the C5 lifecycle inventory. |
| N3 | note | standards | The `independent-review` skill names the output `tests/project_files/audits/review-<short-sha>.md`. The brief names `tests/project_files/c5-c5k/review-c5k.md`, and the commit does not exist yet, so it has no sha. | I followed the brief. The Conductor may copy the file to `audits/` once the commit sha exists. |
| N4 | note | Reduced Manual fixture | `blender-manual-test` lags the branch: its `conf.py` raises `KeyError: 'is_pilling_repeatable'` on a cold `build` until `sync_from_production.py` is run. | Qualification copies must be synced from the commit under test, as the author's clone was. |

## Earlier findings

- V1 (review-c4p2b): resolved and still holding. T3 now uses the real announcement, and R8 confirms it.

## Verdict

**ACCEPT.**

- The fix is one condition inside the existing owner. It adds no new mechanism, edge, switch or persisted format,
  and the architecture report is identical.
- The defect is reproduced and closed, both in tests and on the Reduced Manual.
- The residual race is strictly smaller than before.
- S1 and S2 can follow in a later commit. S3 must be recorded by the Conductor's exact-commit qualification before
  the push.

## Verification of fixes (v2)

```
Patch:    $S/cp8/c5l/C5k/patch.patch, sha256 97da4ce628d31639d6b585f116abaf6eef968826cd09575e13e1760b884d0286.
          4 files: managed_command.py, launcher.py, common/build_config.py, test_client_configuration_publication.py.
Base:     7d5993e13 (C5 L5). Fresh detached worktrees $S/cp8/c5k-review/v2 (suite) and v2m (mutants).
          `git apply --check` and `git apply` were clean; +210 / −11.
Verdict:  ACCEPT. N1, S1 and S2 are resolved; S3 needs one more refresh for the new base (see V-S3).
          There is no new blocking or should-fix finding.
```

### What changed

- `to_json(..., *, create_parents=True)` makes its `mkdir` conditional.
- `write_snapshots(*, create_root=True)` passes the flag through. When `create_root` is false it catches
  `FileNotFoundError`, and re-raises unless the build root is missing. In that case it returns `None`.
- `announce(..., create_root=True)` forwards the flag.
- `run_managed` calls `announce(config, write=command != SNAPSHOT, create_root=False)`. The `is_dir()` condition is
  gone.

### Earlier findings

| Id | Status | Evidence |
|---|---|---|
| N1 | **resolved** | The managed write now uses try-and-handle, with no window and no lock. `replace_file` / `_create_temporary` create no directory (`O_CREAT\|O_EXCL\|O_NOFOLLOW` in the existing parent), so the only directory creation left was `to_json`'s `mkdir`, which is now gated. T4 covers a root removed before the write and a root removed between the two snapshot writes, each with a negative control. |
| S1 | **resolved** | T7 `test_a_preparing_command_writes_the_invocation_snapshot_before_its_first_child` checks that the invocation snapshot exists at the first `launcher.run`. My K8 is now killed by T7. |
| S2 | **resolved** | The `ROOT_MARKER` alias is gone; T1 imports only `session` locally. |
| S3 | **resolved for 06bb78140; needs a refresh for 7d5993e13** | The records (`pre-commit-review.md`, `full.txt`: 1563 passed / 1565 collected) are on 06bb78140. On 7d5993e13 the figures are 1564 passed / 1566 collected (below). The Conductor's exact-commit qualification must record those before the push. |

### Check: no other caller's behaviour changes

- Every other caller uses the defaults (`create_root=True` / `create_parents=True`):
  - `launcher.main` (the unmanaged `announce`, l.598);
  - `livehtml.watcher` (`announce(config, write=True)`, inside `session()`);
  - `sphinx_static_assets.run_native` (`config.write_snapshots()` into its owned scratch).
- With those defaults, `to_json` runs `mkdir(parents=True, exist_ok=True)` exactly as before. `write_snapshots`
  re-raises every `FileNotFoundError`, because `create_root or ...` short-circuits, and returns the same tuple.
- The return type widened to `tuple | None`. No caller uses the return value (`grep` over `tools/` and
  `build_files/`).
- Mutant F8 (default flipped to `False`) is killed. Probe R9 confirms the behaviour on the Reduced Manual: an
  **unmanaged** `snapshot` on a fresh `build/unm` gives rc 0 and still creates the root with both
  `.build_config*.json` files.

### Check: `FileNotFoundError` is swallowed only for a missing root (T6)

- Both snapshot paths sit directly in `build_root`. The only directory `to_json` needs is therefore the root, so the
  "deeper path" case is any other `FileNotFoundError` while the root exists.
- The guard `if create_root or self.build_root.is_dir(): raise` re-raises in that case. T6 forces
  `replace_file` to raise inside an existing root and expects the error to propagate.
- Mutants:
  - F1 (swallow every `FileNotFoundError`): killed by T6;
  - F7 (inverted guard): killed;
  - F6 (`exists()` for `is_dir()`): survives. It is equivalent here, because `managed_root` has excluded a
    non-directory root.
- `snapshot()` (the projections and fingerprints) does no file I/O, so the `try` block cannot hide an unrelated
  missing input.
- `publish_client_documents()` sits outside the `try`.

### Mutants (my own script `$S/cp8/c5k-review/mut2.py`, output `mut2.out`, 6 focused test targets, 182 tests)

| Id | Mutation | Result |
|---|---|---|
| K0 | unmutated | 182 passed |
| K1 | `create_root=True` in `run_managed` (N1 reverted) | **killed** (T1[fix], T4[fix] ×2, publishes_the_setting) |
| K2 | `is_dir()` guard added back | survives: equivalent (redundant with N1) |
| K5 | `write=True` (snapshot writes) | **killed** (publishes_the_setting) |
| K6 | `write=False` | **killed** (T2, T4) |
| K7 | search-index never writes | **killed** (T2, T4) |
| K8 | only search-index writes | **killed** (T7) |
| F1 | swallow every `FileNotFoundError` | **killed** (T6) |
| F2 | never swallow | **killed** (T1, T4 ×2, T5) |
| F3 | `to_json` always runs `mkdir` | **killed** (T1, T4 ×2, T5) |
| F4 | the second `to_json` creates the root | **killed** (T4[between-the-snapshots-fix]) |
| F5 | `announce` drops `create_root` | **killed** (T1, T4 ×2) |
| F6 | `exists()` for `is_dir()` in the guard | survives: equivalent |
| F7 | guard inverted | **killed** |
| F8 | default `create_root=False` | **killed** (T5, T4 negative controls) |

The worktree was restored after every mutant: `git diff --stat` shows the patch only.

### Suite, collection and architecture (v2 worktree)

- **Full suite:** `pytest -q -n 4 -p no:cacheprovider -rf -rs` from the root.
  - Clean run (`v2-full3.txt`): **1564 passed, 2 skipped, 48 subtests passed**. The skips are the known two.
  - **1566 collected**, as expected (1565 + L5's 1).
- **Intermittent failures** (note for the intermittent tracker): two earlier full runs each had one different,
  unrelated failure. Both ran while two other agents' full suites and my mutant runs shared the machine.
  - `test_reading_hints_browser.py::test_a_poll_mode_restart_with_another_setting_reaches_the_open_tab[False]`:
    Playwright `Route.fetch: read ECONNRESET`.
  - `test_bench_txn.py::test_killed_detached_run_is_refused_then_recovered_and_resumed[15]`: "run … is still
    running".
  - Neither file touches `build_config`, `launcher` or `write_snapshots`. In isolation each file passed 3 out of 3
    times (80 passed and 5 passed).
- **Architecture report:** 131 modules, 446 runtime edges, 344 top-level, the same SCCs, 27 private uses,
  0 PROBLEM lines. It is **byte-identical** to the report for 7d5993e13 with the three tool files reverted.
- **pyflakes:** clean on all four changed files.

### Reduced Manual (disposable copy `$S/cp8/c5k-review/rm`, synced from the v2 worktree; `rq3b.sh`, `rq3.out`)

| Id | Case | Result |
|---|---|---|
| R1 | `search-index` on fresh `build/rvc` | rc 0; root **absent** |
| R2 | `build --langs en,vi` on that root | rc 0; marked (`.resource-only-v1`), both snapshots present |
| R3 | `search-index` on the built root | rc 0; `.build_config.json` 1797753826 → 1797753854; `vi/searchindex.pkl.gz` 1797753852 → 1797753857 |
| R8 | `snapshot` on fresh `build/rvt` | rc 0; root absent |
| R9 | **unmanaged** `snapshot` on fresh `build/unm` | rc 0; root created with both snapshots (default behaviour unchanged) |

The author's `qual2.out` (on 06bb78140) agrees: Q1-before gives rc 2 "Refusing unmarked"; Q1-after gives an absent
root and then rc 0; Q2 sees both modification times advance; Q3 leaves the `snapshot` root absent.

### New notes (non-blocking)

| Id | Severity | Location | Note |
|---|---|---|---|
| V-N1 | note | `build_config.MultiLanguageBuildConfig.write_snapshots` | Suppose the root is removed mid-write and recreated by another process's `session()` before the `is_dir()` re-check. The `FileNotFoundError` is then re-raised, and `launcher.main` reports "managed build: …" with `FAILED`. That outcome fails safe: no unmarked root is created. It needs a remove followed by a recreate inside microseconds. No change needed. |
| V-N2 | note | commit message, "Remains, and why" | It now says "none for C5k", and cites N2 (`search-index` without the session lock) as existing before C5k and recorded. That is accurate. All seven §3a fields are present. |

### Verdict

**ACCEPT.**

- N1, S1 and S2 are resolved, with tests whose negative controls and mutants show they detect regressions.
- No other caller's behaviour changes.
- The architecture report is unchanged.
- Before publication, the Conductor's exact-commit record must carry the 7d5993e13 figures (1564 passed / 1566
  collected).
