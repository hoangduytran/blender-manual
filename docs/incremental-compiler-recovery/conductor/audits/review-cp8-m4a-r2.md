# Delta verification: CP8 M4-a r2

**Verdict: ACCEPT.** Findings F-1 and F-2 of the r1 review are resolved. Nothing new is blocking.

## Scope

| Item | Value |
|---|---|
| Patch | `R/tests/project_files/m4/a/patch.patch` |
| Patch sha256 | e4b4b3b5ab6c55d13a7645d25f3724e1a49b611532bd5292a9e294e7fe8fcb49 (verified) |
| Base | dc05e2a07 |
| Earlier review | r1, 691cef3a… (`review.md`) |

## 1. Code delta, r1 → r2: only the floor changed

- **Recovering r1:** no saved copy of the r1 patch exists. The author's worktree `S/cp8/m4/wt` (on 675557e4e) produces
  a `git diff` with exactly the r1 sha256, 691cef3a4b02391e…, so I used that.
- **Comparison:** I compared that diff with the r2 patch after removing the `index` and `@@` lines. The only
  difference is one line in `tests/architecture/test_architecture.py`:
  - r1: `RETIRED_SYMBOLS_FLOOR` 64 → 69
  - r2: `RETIRED_SYMBOLS_FLOOR` 80 → 85
- **The floor is right:** C5d's 80, plus M4-a's 5 entries, gives 85. Every other hunk is byte-identical, in all 16
  files.

## 2. F-1 records: resolved

The default flip is named, and P49, P52 and P55 are cited, in each place:

- **`architecture-review.md`:**
  - §2 row `BF_LIVEHTML_MIHR_PARTITION` ("**Default change** (review F-1) … opt-in … now every managed MIHR session
    with a serving process partitions …");
  - §4, lines 140-141;
  - §R.
- **`pre-commit-review.md`:** lines 34-39, and the qualification row.
- **`commit-message.txt`:** lines 13-15.

Editorial only: the first F-1 bullet of §R repeats part of the sentence ("Result: `partition_interrupt.py` on the
disposable Reduced Manual clone …"). This does not affect the content.

## 3. F-1 qualification: valid (`m4/a/f1-interrupt-default/`)

### Default flags were used

- **The driver** (`f1-partition.zsh`) runs `unset BF_LIVEHTML_MIHR_PARTITION` before anything else.
- **Environment count:** `partition-env-count.txt` = **0**. That is `env | grep -c '^BF_LIVEHTML_MIHR_PARTITION='`,
  taken just before the warm build and the harness.
- **`command.txt`:** contains no PARTITION.
- **The harness:** the M4-a harness (`S/cp8/m4/wt2/tests/conductor/*.py`) has no PARTITION reference, so it sets
  none on its children.

### A refused page was exercised

- **Arguments:** `--refuse-page interface/undo_redo`, with three pages.
- **Logs:** they show
  `MIHR partition {vi,fr} … eligible=["files/blend/open_save","interface/selecting"] refused={"interface/undo_redo": "At least one occurrence needs native processing …"}`.

### Results

- **Rounds:** `partition-interrupt.json` has `ok: true`, and all 9 kill points were reached.
- **Partitioning:** `partitioned` is true in **8/9** rounds. The exception is `mihr_preparation`, which is killed
  before the decision.
- **Consistency:** every point is consistent at first answer and when idle:
  - all 3 pages are "new";
  - `find_pages` 3;
  - `find_previous_token` 0;
  - `consistent: true`.
- **Languages:** vi and fr are checked at 7 points. `native_reading` and `native_writing` record vi only, because
  the harness targets that kill at the one language in its native phase. Both languages are consistent wherever they
  are recorded.
- **Restart:** restart to first answer took 6.99–10.44 s. Restore after recovery was native and acknowledged for
  every language checked.
- **Exit codes:** harness rc 0; `DONE` rc=0.

### Isolation: nothing touched R or the master

- **Where it ran:** on the disposable APFS clone `S/cp8/m4/q/rm`, whose `tools/` and `build_files/` were checked
  equal to `wt2` before the run.
- **Clone catalogues:** `po-final.log` and `po-after-restore.log` both show the vi and fr catalogues OK against the
  pre-run sha256, and `restore.log` is empty.
- **R:** `git status` shows only the owner's existing `defaults.rst` and `po_copies` changes. No file under
  `R/manual`, `R/locale`, `R/tests/manual` or `R/tests/locale` is newer than 14:49 (the run was 14:50–14:54).
- **Read-only inputs:** the bench directory and `partition-auth/workloads-seed.json` have no file newer than 14:49.

## 4. F-2 wording: resolved

All four points are present in `pre-commit-review.md` lines 28-33 and §R:

1. **not run**;
2. the current default managed root (`prepared_tree.py:40-41`);
3. it now measures the **managed** lane, where it used to measure `live=True, managed=False`;
4. its LEDGER R2 evidence predates M4-a.

`commit-message.txt` lines 21-22 summarise the same points.

## 5. Focused run on the local F1 commit

- **Tree:** `S/cp8/m4a-chk` at 52b5efd91 (dc05e2a07 + RC-6 + C5i-d + C6-c + F1), with the r2 patch staged. I checked
  that the index equals the patch (`git apply --check -R --cached`) and that the worktree equals the index.
- **Lock:** owner in `suite` mode, not `measure`.
- **Command:** `pytest -n 4 tests/architecture tests/build_config tests/resources/test_managed_command.py tests/translations/test_mihr_partition.py tests/livehtml`.
- **Result:** **429 passed, 1 skipped, 7 subtests passed**, exit 0 (`S/cp8/review-m4a-r2-focused.txt`). This includes
  the architecture check of the floor of 85 on this stack.
