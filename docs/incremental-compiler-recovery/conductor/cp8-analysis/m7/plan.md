# M7 (RC-5 / LG-1): logging end-to-end latency on a quiet machine — plan

Fixed before the first timed run (2026-12-20). The decision rule in §5 is not changed after measuring starts.
Any deviation is recorded in report.md as a deviation, not folded into the rule.

## 1. Question
LG-1: "Logging cannot be declared complete until the render-path increment has a quiet-machine end-to-end
measurement: interleaved pairs at load ≤ 2.5." The gate is **no material regression from logging** on the
LiveHTML edit-to-served-page path, measured on the current head fe364f92b (M4 complete).

## 2. Trees (one disposable Reduced Manual clone each)
| Arm | Code | Worktree | Clone |
|---|---|---|---|
| BASE | dd3d91a77 = 1fd939fc7~1 (last commit before logging L2, the first logging-lane code commit, LEDGER P140) | `m7/wt-base` | `m7/rm-base` |
| HEAD | fe364f92b | `m7/wt-head` | `m7/rm-head` |
| WARN | fe364f92b + `warn.patch` (one line: `configure_process_logging` sets the project namespaces to WARNING instead of INFO/DEBUG) | `m7/wt-warn` | `m7/rm-warn` |

Clones: the master is copied once (`ditto`) to `m7/rm-src`, then APFS-cloned (`cp -c -R`) to the three clones on the same
volume, then `fixture.py sync --production <worktree>` with each tree's own fixture.py. `diff -rq tools build_files`
against the worktree is empty, `fixture.py verify` reports no problems, PO sha256 equals the master's
(`po-master-before.sha256`). The same checks are repeated at the end. Master and R are only read.

**Why two comparisons.** BASE→HEAD spans 58 commits, not only logging: M4 folded FAST/SYNC_FIND/DOM/RECOVERY into
MIHR, retired the background Find (search now publishes in the foreground batch under the render lock), C5h, C5d, RC-2
and others changed the same path. A BASE-vs-HEAD difference therefore cannot be attributed to logging.
- **Comparison B (the LG-1 gate): WARN vs HEAD.** Identical code except that every project logger is raised to WARNING,
  so every INFO/DEBUG record the logging lane emits on the render path is dropped at the level check. HEAD − WARN is the
  end-to-end cost of logging at the default level on the current head. (It does not remove the disabled-level checks,
  ~67 ns each, L2 bench-micro.)
  Positive control per run: the number of project-format INFO records in the run's logs (HEAD > 0 expected where the path logs;
  WARN = 0 required, else the run is invalid as a counterfactual).
- **Comparison A (descriptive, as briefed): BASE vs HEAD**, auth class only. Reported with the same statistic, labelled
  "end-to-end change since before the logging lane, not attributable to logging". A regression there above the §5
  threshold is reported as a finding, not as an LG-1 failure.

## 3. Workload classes (harness `tests/conductor/soak.py` of each arm's own worktree; L2 matrix settings)
Common: `--build-root build/tests --locale-dir tests/locale --idle 3 --pause 1`, bench
`BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/bench`; env `BF_LIVEHTML_PARALLEL_LANGUAGES=1 BF_LIVEHTML_MIHR_PARTITION=1`, BF_VERBOSE unset
(PARTITION/FAST are read by BASE only; HEAD has no reader for them). Before each run: warm build
`launcher.py build --build-root build/tests --langs en,vi,fr --jobs auto --local` with `BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1
BF_LIVEHTML_MIHR=1 BF_LIVEHTML_FAST=1`, under `run-locked.sh build` (not timed). After each run: PO sha256 check, then the
pristine catalogues are restored if they differ.
| Class | Soak arguments | Comparisons |
|---|---|---|
| C1 auth | `--rounds 20 --page addons/rigify/bone_positioning --per-page 1 --workloads workloads-bone_positioning-baseline.json` (MIHR, authoritative environment Git) | A and B |
| C2 multidoc | `--rounds 10 --page bone_positioning,rig_types/limbs,bone_roll --per-page 2 --workloads cp2-multidoc/workloads-3pages-baseline.json` | B |
| C3 native | C1 page and workloads, `--rounds 10 --native` (MIHR and Git off, native Sphinx) | B |
Not covered: non-authoritative Git, partition interrupt, BF_VERBOSE, English RST edits, Find answer latency (the soak
checks Find only at restart, untimed), the Full Manual.

## 4. Pairing and load
- Each timed run is **one** `zsh S/cp8/run-locked.sh measure <run>/measure.txt zsh m7/row.zsh …` call (shared FIFO lock;
  waits until 1-min and 5-min load ≤ 2.5). That file records `uptime` immediately before and after the soak; `row.zsh`
  also records `sysctl vm.loadavg` with a timestamp right before and after the soak.
- Strict pairs, control first: A-pair = BASE then HEAD; B-pair = WARN then HEAD; both runs of a pair run the identical
  class and arguments. Pairs are never batched by tree.
- Order: pilot cycle (one pair each of A-C1, B-C1, B-C2, B-C3; **excluded from all statistics**; used only to check that the
  load rule is feasible), then cycles k = 1..10 of [A-C1, B-C1, B-C2, B-C3], then replacements (§5) appended at the end in
  the order they arose.

## 5. Decision rule (fixed)
- **Per-run statistic** X(run, lang): the soak's `summary.json` median of `concurrent/<lang>/page_current` (ms from the
  catalogue write to the page served with the new text; warm-up round excluded; vi and fr separately). Also reported,
  not gated: `ack` medians, run p95 and max.
- **Paired difference** d_i(lang) = X(HEAD) − X(control) for pair i.
- **Gate statistic**: median of d_i over valid pairs, with the distribution-free (sign-test order-statistic) confidence
  interval for the median: the widest symmetric (d_(k), d_(n+1−k)) with binomial coverage ≥ 95 % (n = 10: k = 2,
  97.9 %).
- **Material-regression threshold** T(class, lang) = max(25 ms, 5 % of the median of X(control) over valid pairs).
- **Verdict per class** (comparison B; both languages):
  - PASS if the CI upper bound ≤ T in both languages;
  - FAIL if the CI lower bound > T in either language;
  - otherwise INCONCLUSIVE: add pairs (same cycle order, that class only) up to 20 valid pairs; still inconclusive →
    reported INCONCLUSIVE, never PASS.
- **LG-1 overall**: PASS only if C1, C2 and C3 all PASS on comparison B.
- **Minimum**: 10 valid pairs per class and comparison.
- **Valid run**: harness rc = 0; PO sha256 equal to the master's after the run; the `measure.txt` uptime before the soak
  has 1-min and 5-min ≤ 2.5 (guaranteed by the lock) **and the uptime after the soak has 1-min ≤ 2.5**; for B, WARN run has
  0 project INFO records. **Valid pair**: both runs valid. An invalid pair is kept on disk, marked INVALID with its reason,
  excluded, and replaced by one new pair of the same comparison and class appended to the schedule. At most 10
  replacements per class and comparison; beyond that the class is reported INCONCLUSIVE with the reasons.
- **Pilot feasibility**: if every pilot run's after-load exceeds 2.5 because the measured workload itself raises the
  1-min load, measuring stops and the Conductor is asked; the rule is not changed by me.
- rc ≠ 0, a PO checksum failure or an unrestored catalogue is also reported as a finding, not only discarded.
- **Owner target S4** (≤ 1 s per workload class): reported per class from HEAD's medians (pass/fail per language);
  informative, not the LG-1 gate. C3 native is not expected to meet it (L2 runs: ~2.8 s).

## 6. Records (`S/cp8/m7/`, mirrored to `R/tests/project_files/m7/`)
plan.md, warn.patch, driver.py, row.zsh, analyze.py, schedule/state (`state.jsonl`), per run `<run>/` (measure.txt,
load.txt, command.txt, harness.out, summary.json, rounds.jsonl, watcher logs, po-final.log, DONE), setup/ (sync, diff,
verify, PO sha256 before/after), results.csv, analysis.json, report.md. The soak's `private/` MIHR store inside each run
folder is never mirrored. No claim about physical disk I/O, and no production-readiness claim.

## Changed (R95-1, auditor, before any timed run)
Reason: with the control always first, any carry-over between the two runs of a pair (page cache, leftover load) lands
in d in the same direction every time.
- §4 order is counterbalanced: in odd cycles (c01, c03, …) the control runs first; in even cycles (c02, c04, …) HEAD runs
  first. With 10 cycles that is 5 pairs in each order per class and comparison. The pilot keeps control first and stays
  excluded.
- d = HEAD − control is unchanged.
- A replacement pair keeps the order of the pair it replaces.
- Each pair's run order is recorded in the raw data (`state.jsonl` field `order`, and in results.csv).
- If extension to 20 pairs (§5 INCONCLUSIVE) is needed, extra cycles c11..c20 follow the same odd/even rule.

## Execution note (not a rule change; Conductor option (b), auditor accepted, 2026-12-20 ~16:20 UTC)
Reason: the pilot row p00-A-C1-base (rc 0) went from 1-min load 2.17 before to 2.85 after its 67 s soak. The soak adds
about one runnable process, so with a background near 2.2 (spotlightknowledged at 100 % of a core, a system service that is
not touched) no run could meet the after-load condition of §5.
- Inside the measure lock, `row.zsh` now also waits, before each soak starts, until the 1-min load is ≤ 1.8 (in addition
  to run-locked's 1-min and 5-min ≤ 2.5). The shared `run-locked.sh` is unchanged. The wait is logged in `<run>/load.txt`
  (`strict-wait`, `strict-wait-done waited=Ns`).
- `<run>/load.txt` stamps `sysctl vm.loadavg` and `uptime` immediately before and after the soak; §5's load conditions
  are applied to both these stamps and run-locked's `measure.txt` uptime lines (the stricter of the two).
- A run whose after-load is still above 2.5 stays invalid under §5 and is replaced as usual.
- Auditor condition: `loadhist.zsh` samples the load (1/5/15-min) and the top CPU process every 30 s into
  `load-history.csv`. If, from the start of the counted cycles, the 1-min load is above 1.8 while no M7 soak runs for
  about 2 hours in total (7200 s of samples), the driver stops and M7 is reported as "blocked by machine load" with
  that history. The quiet-machine rule is not relaxed.
- The §5 decision rule, threshold, statistic, pairing and replacement rules are unchanged.

## Execution note v4 (not a rule change; Conductor ruling (b2), 2026-12-20 ~17:15 UTC)
Pilot (excluded) 1-min load rise over each soak, from `<run>/load.txt` before/after stamps:
| Class | Runs | Rises | Largest |
|---|---|---|---|
| C1 | p00-A-C1-base, p00-A-C1-head, p00-B-C1-warn, p00-B-C1-head | 0.68, 0.81, 0.83, 0.68 | 0.83 |
| C2 | p00-B-C2-warn, p00-B-C2-head | 0.11, 0.51 | 0.51 |
| C3 | p00-B-C3-warn, p00-B-C3-head | 0.60, 0.29 | 0.60 |
Per-class pre-soak wait on the 1-min load = 2.5 − (largest rise + 0.1), never looser than the earlier 1.8:
**C1 ≤ 1.57, C2 ≤ 1.8 (formula 1.89), C3 ≤ 1.8 (formula 1.80)** (`prewait.json`, passed to `row.zsh` as `M7_PREWAIT`).
The run-locked ≤ 2.5 (1-min and 5-min) wait still applies. The 2-hour blocked clock counts samples whose 1-min load is
above the strictest pending threshold (1.57) while no M7 soak runs. The §5 decision and validity rules are unchanged; a run
whose after-load still exceeds 2.5 is invalid and replaced. The pilot rises rest on 2–4 runs per class.
