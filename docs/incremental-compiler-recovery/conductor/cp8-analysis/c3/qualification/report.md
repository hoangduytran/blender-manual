# CP8 C3 Reduced Manual qualification (93572d837)

Raw evidence: scratch runs/ (about 1.5 GB, not committed); drivers and tally committed here.

## CP8 C3 qualification on the Reduced Manual (commit 93572d837)

**Verdict: C3 passes every case the harnesses can exercise, in both marker modes and both Git modes.** There were 0 reconciliation errors in all 58 runs. No failure is attributable to C3.
- The only failing rows are the four case-4 runs, and they fail because of a harness gap, not the product. The workaround variants for that case pass.
- Some check deviations appear unrelated to C3: the same ones show up on a pre-C3 control at 64cba6342.
- No files were committed, staged or edited in the repository. No timing claims are made.

**Setup.** I made a detached worktree of 93572d837 and prepared a fresh disposable Reduced Manual from it with `tools/reduced_manual/fixture.py prepare`. The catalogues were copied from `blender-manual-test/tests/locale` and their SHA-256 values match `test-po.sha256`. The original Reduced Manual was only read: its `tools/` copy is older than HEAD, so it could not be used anyway.
- Every row ran `tests/conductor/*.py` from that worktree, with `BF_LIVEHTML_PARALLEL_LANGUAGES=1 BF_LIVEHTML_MIHR_PARTITION=1` and `BF_LIVEHTML_MIHR_MARKERS=0|1`.
- Each row starts with the run-smoke.sh warm build (`BF_LIVEHTML_MIHR=1 BF_LIVEHTML_FAST=1`).
- Git modes: **auth** is the harness default (authoritative environment Git on). **nonauth** is `--non-authoritative`.
- Each soak run also covers a restart, a native rollback build, and LiveHTML with Git fully disabled (`git_disabled_livehtml`).

**How to read the rows.**
- Driver: `$S/cp8/c3q/matrix.zsh`, plus `matrix2.zsh` for the 4a, 4b, 9b and 9c rows.
- Evidence: `$S/cp8/c3q/runs/<row>-m<0|1>-<auth|nonauth>/`. Each folder holds the exact `command.txt`, `harness.out`, `watcher-*.log`, `summary.json` or a report JSON, `po-final.log`, `rst-final.log` and `tally.json`.
- Counts come from all watcher logs of a run (warm-up, rounds, restart, Git-disabled saves), in this order: **publications / partial publications / declines / native renders / reconciliation errors**. Native renders are counted from `MIHR synchronized native snapshot vi|fr` lines.
- `*` marks the soak checks `pins_kept=false` and `rollback_verified=false`. They fail identically on the pre-C3 control, so they are unrelated to C3 (finding F2).

## Results

Common prefix for every command: `cd $S/cp8/c3q/rm && $PY $S/cp8/c3q/wt/tests/conductor/<harness> $T $B $OUT`, where B is `BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/bench` and workload files come from `BLENDER-REDUCED-MANUAL-EVIDENCE/`.

| Case | Command (after the common prefix) | m0 auth | m0 nonauth | m1 auth | m1 nonauth |
|---|---|---|---|---|---|
| 1 One message | `soak.py --rounds 10 --page addons/rigify/bone_positioning --per-page 1 --workloads workloads-bone_positioning-baseline.json` | PASS* 27/0/3/3/0 | PASS 27/0/3/3/0 | PASS* 27/0/3/3/0 | PASS 27/0/3/3/0 |
| 2 Several messages | same as 1 with `--per-page 5` | PASS* 27/0/3/3/0 | PASS 27/0/3/3/0 | PASS* 27/0/3/3/0 | PASS 27/0/3/3/0 |
| 3 Several documents | `soak.py --page bone_positioning,rig_types/limbs,bones/editing/bone_roll --per-page 2 --workloads cp2-multidoc/workloads-3pages-baseline.json` | PASS* 27/0/3/3/0 | PASS 27/0/3/3/0 | PASS* 27/0/3/3/0 | PASS 27/0/3/3/0 |
| 4 Shared messages | `soak.py --page modeling/curves/selecting,modeling/curves_new/selecting --per-page 2 --workloads cp2-shared/workloads-shared.json` | **FAIL** (harness gap F1) 0/0/2/2/0 | **FAIL** (F1) 0/0/2/2/0 | **FAIL** (F1) 0/0/2/2/0 | **FAIL** (F1) 0/0/2/2/0 |
| 4a Shared, first page checked | `soak.py --page modeling/curves/selecting --per-page 3 --workloads workloads-shared.json` | PASS* 27/0/3/3/0 | PASS 27/0/3/3/0 | PASS* 27/0/3/3/0 | PASS 27/0/3/3/0 |
| 4b Shared, second page checked | `soak.py --page modeling/curves_new/selecting --per-page 3 --workloads $S/cp8/c3q/workloads-shared-via-curves_new.json` | PASS* 27/0/3/3/0 | PASS 27/0/3/3/0 | PASS* 27/0/3/3/0 | PASS 27/0/3/3/0 |
| 5 RST only | `english_edit.py --page interface/selecting --rounds 5 --workloads partition-auth/workloads-seed.json` | PASS 0/0/0/20/0 | PASS 0/0/0/20/0 | PASS 0/0/0/20/0 | PASS 0/0/0/20/0 |
| 5 PO only | the same commands and results as rows 1–4b | see 1–4b | see 1–4b | see 1–4b | see 1–4b |
| 5 Mixed | same as RST only with `--rounds 3 --po-after` | PASS 0/0/6/24/0 | PASS 0/0/8/24/0 | PASS 0/0/6/24/0 | PASS 0/0/9/24/0 |
| 6 Git on / off | a column dimension on every row (auth vs nonauth); every soak also includes the Git-disabled phase | — | — | — | — |
| 7 Per-document fallback | `soak.py --page files/blend/open_save,interface/selecting,interface/undo_redo --per-page 2 --refuse-page interface/undo_redo --workloads workloads-seed.json` | PASS 0/0/30/30/0 (all native, F3) | PASS 0/0/30/30/0 (F3) | PASS 0/27/3/30/0 | PASS 0/27/3/30/0 |
| 8 Interrupt, restart, rollback | `partition_interrupt.py --page <3 pages> --refuse-page interface/undo_redo --workloads workloads-seed.json` | PASS 0/0/72/71/0 (4 MIHR kill points not reached, F3) | PASS 0/0/72/71/0 (F3) | PASS 0/58/8/70/0, all 9 points reached and consistent | PASS 0/58/8/70/0, all 9 reached |
| 9 Oracle, partial publication | `oracle_check.py --page <3 pages> --per-page 2 --refuse-page interface/undo_redo --workloads workloads-seed.json` | PASS, but both sides native (F3) 0/0/6/6/0 | PASS, native (F3) 0/0/6/6/0 | PASS, 4 partition saves, identical 0/4/2/6/0 | PASS 0/4/2/6/0 |
| 9b Oracle, direct publication | `oracle_check.py --page <case-3 pages> --per-page 2 --workloads workloads-3pages-baseline.json` | PASS, 4 MIHR saves, identical 4/0/2/2/0 | PASS 4/0/2/2/0 | PASS 4/0/2/2/0 | PASS 4/0/2/2/0 |
| 9c Oracle, shared message | `oracle_check.py --page modeling/curves/selecting --per-page 2 --workloads workloads-shared.json` | PASS 4/0/2/2/0 | PASS 4/0/2/2/0 | PASS 4/0/2/2/0 | PASS 4/0/2/2/0 |
| 10 Soak | `soak.py --rounds 40 --idle 10 --page <3 pages> --per-page 2 --workloads workloads-seed.json`, then `maintenance_interrupt.py` | PASS 0/0/82/82/0 (all native, F3; maintenance check had nothing to test) | PASS 0/0/82/82/0 (same) | PASS* 79/0/3/3/0, maintenance_interrupt ok | PASS 79/0/3/3/0 (maintenance check had nothing to test, no receipt pins) |

In every oracle row with MIHR saves, the page body, the doctree, self-containment and the served Find view are all identical to native Sphinx. In the shared-message runs, every publication covered both pages (`document_count: 2`, 56 of 56 lines).

Every row ends with the catalogues back at their pristine SHA-256 and `interface/selecting.rst` restored (`po-final.log`, `rst-final.log`).

**Declines.** In MIHR-capable rows there are 3 per run: the first save after each of the 3 LiveHTML starts declines (there is no proven base yet), and native rendering follows, as designed.

**Control runs on 64cba6342** (`$S/cp8/c3q/control/`):
- `c1-m0-auth`: 27 publications, the same `*` deviations.
- `c7-m0-auth`: 22 of 22 saves native.
- So the markers-off behaviour in F3 and the deviations in F2 were there before C3. C3 only adds the explicit decline log line.

## Findings

**F1 — harness gap, not a C3 defect (`tests/conductor/soak.py`).** `round()` counts a page's token only from that page's own workload group. A shared message edited through one page fails the check on the other page: `RuntimeError: round 9000 vi: pages lack ['modeling/curves_new/selecting']`. The page correctly shows the edit; the harness expected 0 tokens there.
- `oracle_check.py` reuses the same `round()`, so it has the same limit. Not fixed, as instructed.
- Workaround used: rows 4a and 4b each check one of the two pages, with a derived workload in `$S/cp8/c3q/workloads-shared-via-curves_new.json`. Rows 9c and 9b add oracle runs with direct publication.

**F2 — exists before C3, affects authoritative-Git soaks only.**
- After a restart the receipt pins are re-prepared ("complete pin materialized" followed by "Git prepared … completed pin" with a new revision), so `pins_kept=false`.
- The one-shot native rollback no longer prints "Managed build verified; build stages skipped". It runs Sphinx for all 3 languages ("no targets are out of date" ×3), so `rollback_verified=false`.
- In the 18 Dec evidence (`partition-auth/run10`) both checks were true. They are false on 64cba6342 as well, so the change came between 18 Dec and C3b. Worth a bisect.

**F3 — workload coverage gap with markers off; exists before C3.** The seed workload (open_save, selecting, undo_redo) was selected on the marker path. With `BF_LIVEHTML_MIHR_MARKERS=0`, every save of it is declined and rendered natively.
- Because of this, cases 7, 8, 9 and 10 at markers off exercise only native fallback and native interruption: 4 MIHR kill points not reached, and the oracle compares native with native.
- Markers-off MIHR publication is qualified only by cases 1–4b and 9b/9c.
- To cover partition with markers off, select a workload with `reduced_workloads.py --baseline` on a markers-off render.

**F4 — shutdown noise, not C3.** Stopping LiveHTML with SIGINT after Find searches leaves 2 `KeyboardInterrupt` tracebacks per oracle run, from `manual-find-regex` workers in `tools/search/resident_index.py:277`. These are all 24 tracebacks in all logs.

**F5 — my driver error, fixed.** Attempt 1 started the harness as a background job of a non-interactive shell. LiveHTML then inherited SIGINT as ignored, so each stop hung for 120 s before SIGKILL. Evidence is in `$S/cp8/c3q/trash/attempt1-sigint-ignored/`. The driver now runs the harness in the foreground and resets SIGINT before `exec`; all reported runs use the fixed driver.

**Other notes.**
- `maintenance_interrupt.py` tests nothing unless the soak ended with receipt pins. Only direct publications under authoritative Git leave one, so it ran only in c10 m1 auth (ok).
- Mixed case: catalogue saves made while an English edit is current are declined and rendered natively in every mode. With `BF_LIVEHTML_MIHR_ENGLISH` off this is expected, and native rendering is correct.
- No harness passes a retired switch; the flag tuples after C3e work as they are.

## Cleanup and timing

- No process I started is still running.
- The worktrees `wt` (93572d837) and `wt0` (64cba6342) and the disposable roots `rm` and `rm0` were moved to `$S/cp8/c3q/trash/disposable/`. `git worktree prune` removed only those two registrations.
- In the main checkout I touched nothing. While I worked, other agents moved HEAD to 109c954dc (C4) and modified tracked files. This qualification is of 93572d837 exactly.
- `defaults.rst`, `tests/po_copies`, `build-managed/`, `.cursor` and the original Reduced Manual were not modified.
- The evidence in `$S/cp8/c3q/runs` and the trash folder take about 1.5 GB each.

**Total wall time:** 11:11:36 to about 13:00 UTC, 6,478 s (1 h 48 min), for 58 matrix runs plus 2 control runs. Rows ran one at a time; the only overlap was the c7 control, which ran alongside one row. No measured timing is claimed.

Files are in /private/tmp/claude-501/s/796286061145/scratchpad/cp8/c3q:
- matrix.zsh
- matrix2.zsh
- control.zsh
- tally.py
- tally.txt
- matrix.log
- runs/
- control/
