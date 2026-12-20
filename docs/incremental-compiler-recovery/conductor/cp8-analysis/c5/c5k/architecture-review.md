# CP8 C5k: a managed `search-index` on a fresh root leaves an unmarked root (architecture review, written before code)

- **Base:** dd3d91a77. Worktree `$S/cp8/c5l/C5k/wt`, clean; no code has been written.
- **Sources:**
  - §Q Conductor note 20:40 (C5k) and owner 21:32 item 5: "C5k stays in the managed-command consolidation, with a
    permanent fresh-root regression test".
  - Earlier evidence: `cp8-analysis/c4/c4p2b/v1/si/`.
  - The V1 decision recorded in `run_managed` ("a fresh root is not created here").

## 1. Defect, reproduced at dd3d91a77

The path `launcher.main` → `run_managed(args=search-index)` → `launcher.announce(config, write=True)` →
`config.write_snapshots()` → `to_json()` runs `target.parent.mkdir(parents=True)`. That creates `<root>/` holding only
`.build_config.json` and `.build_config.<hash>.json`, with no `MARKER`. The next managed command that prepares
(`session` → `marked_root` → `managed_root`) refuses it with "Refusing unmarked managed build root" (rc 2).

**Reproduction:** a probe test outside the repository (`probe/test_c5k_repro.py`) uses the real `launcher.announce`
and `cmd_search_index` with the existing `project` fixture of `test_client_configuration_publication.py`. Result:
`root exists: True ['.build_config.f74d44512df1.json', '.build_config.json']`, and then `session()` raises the
refusal (`repro-dd3d91a77.txt`).

**Why the existing V1 test misses it:** `test_a_managed_snapshot_on_a_fresh_root_leaves_no_unmarked_root` covers
`snapshot`, which calls `announce(write=False)`, and its launcher stub mocks `announce`. `search-index` is the only
managed command that writes snapshots without first preparing:
- `RESTART_SERVER` returns in `launcher.main` before `run_managed`.
- `SNAPSHOT` does not write.
- Every `PREPARING_COMMANDS` member runs under `session()`, which creates the marked root first.

## 2. Owner and rule

- **Owner of the managed root's existence:** `resources.prepared_tree`. `managed_root` validates a root;
  `marked_root` / `session` create one with its marker.
- **Owner of what a managed one-shot command writes:** `resources.managed_command.run_managed`.
- **Rule (V1, applied to every command):** a managed command creates a build root only through `prepared_tree`. A
  command that builds nothing never creates one.

## 3. Options (both from the 20:40 note) and the recommendation

| Option | Change in `run_managed` | Fresh-root `search-index` afterwards | Consistency |
|---|---|---|---|
| **A (recommended):** write snapshots only into an existing root | `announce(config, write=<command writes> and root.is_dir())`. After `managed_root`, an existing root is a marked root | Root stays absent. The announcement still prints. `cmd_search_index` skips every language ("no <lang>/ yet"), so no child needs the invocation snapshot | Same as V1 for `snapshot`; a no-op command leaves the file system untouched |
| B: create the root through `marked_root` before the write | `marked_root(repo, config.build_root)` when the command writes | An empty marked root holding two snapshots | Also correct, but a command that builds nothing creates a root |

**Why A is safe:**
- Children read the invocation snapshot through `ENV_BUILD_CONFIG` / `--build-config` only when
  `cmd_search_index` runs `index_builder` for a language whose `output_dir` exists. Every output directory is inside
  the root, so when the root is absent no child runs.
- A root created concurrently between the check and the write can only come from `session()` / `marked_root`, so it
  is marked. Writing into it is what happens today.
- A root removed concurrently in that window would be recreated, unmarked, by `to_json`'s `mkdir(parents=True)`.
  That is the same exposure as today. The managed root's own lock is not held by `search-index`, and taking it would
  be a new rule, so it is not added. This residual is recorded, not fixed.

**No new mechanism:** A is one condition in the existing owner and uses the existing `managed_root` validation.
B would reuse `marked_root`.

**Files (A):**
- `tools/resources/managed_command.py`: one condition, and the V1 comment extended to cover snapshots.
- `tests/resources/test_client_configuration_publication.py`: permanent tests.

Neither file is in the logging L2 `files.txt` or in L5's files. `test_architecture.py` is not touched: no import
edge changes, because `managed_command` already imports `prepared_tree`.

## 4. Permanent tests and negative controls

All tests are in `tests/resources/test_client_configuration_publication.py` and use the real `launcher.announce` and
`launcher.cmd_search_index`, not a mock:

- **T1 `test_a_managed_search_index_on_a_fresh_root_leaves_no_unmarked_root`**, parametrized `fix` /
  `negative-control`:
  - Fix: after `run_managed(search-index)`, the root does not exist, and `session(project, root)` then succeeds and
    creates the marked root. This is the behavioural form of "the next managed build is accepted".
  - Negative control: monkeypatch the old unconditional write back in, through a stub announce that writes
    snapshots. `session()` must raise "Refusing unmarked managed build root".
- **T2 `test_a_managed_search_index_on_a_marked_root_still_writes_its_snapshots`:** with an existing marked root and
  one language output, both snapshot files are written and `cmd_search_index` reaches the language (its `run` is
  recorded). This guards against A over-correcting.
- **T3:** extend the V1 `snapshot` test to use the real `announce` (no mock). The root still stays absent.

**Mutants** (recorded in `mutants.txt`; all must be killed):
- the `root.is_dir()` condition removed (T1 fails);
- the condition inverted (T1 and T2 fail);
- the condition applied to `snapshot` only (T1 fails).

**Reduced Manual qualification** (a disposable clone only, with a fresh build root under it; no production root):
- **Q1:** `BF_MANAGED_BUILD=1 launcher search-index --build-root <fresh>`, then `launcher build --langs en,vi` on the
  same root. Before the fix: rc 2 with the refusal, reproducing `c4p2b/v1/si`. After: rc 0, and the root is marked.
- **Q2:** on an existing built root, `search-index` writes its snapshots and rebuilds the vi index as before. Show it
  with the snapshot mtimes and the index publish line.

## 5. Gates

- Full tree: `$PY -m pytest -q -n 4 -p no:cacheprovider -rf -rs`, `--collect-only`, and the architecture report
  (expected unchanged: 130 / 436 / 334, the same 2 SCCs, 27 private uses).
- `pre-commit-review` with the §2 inventory, the SCC table and the §3a seven fields.
- Code retirement: nothing is retired. The unconditional write is the superseded behaviour and leaves no parallel
  path.
- Independent review: this is small, but it is a managed-root lifecycle rule, so I recommend one. The Conductor
  decides.

## 6. Open points

- None that needs the owner. Option A versus B is the Conductor's choice; A is recommended.
- Lane: none of the files overlaps logging L2 or L5. If L5 lands first, it does not touch these files, so no rebase
  conflict is expected.

## 7. Decision and implementation note (Conductor, after this review)

- **Option A is approved:** the least change, consistent with V1, and nothing is created on a fresh root.
- **The remaining window is accepted as a known limitation**, recorded here and in the commit message's Remains
  line. If a root is deleted between `root.is_dir()` and the write, `to_json` recreates it without a marker. No lock
  rule is added.
- **Implemented as reviewed:** one condition in `run_managed` and the tests T1–T3. The `fix` branch of T1 is the
  permanent fresh-root test the brief asked for: a fresh root, then `search-index`, then `session()` succeeds and
  creates the marked root.
