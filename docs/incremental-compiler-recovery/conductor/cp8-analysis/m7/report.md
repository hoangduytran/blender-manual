# M7 (RC-5 / LG-1): logging end-to-end latency on a quiet machine — report

**Verdict: BLOCKED by machine load.** LG-1 is **not passed**: no class reached the frozen minimum of 10 valid pairs
(B-C1 1, B-C2 1, B-C3 2, A-C1 2). The decision is with the owner: keep waiting, adopt the frozen option-2 criterion, or
accept the data as descriptive only.
The driver stopped itself at 19:38:52 UTC, when the auditor's stop condition fired: 7230 s (≥ 7200 s) of 1-min load above
the strictest pre-wait threshold (1.57) while no M7 soak ran, counted from 17:10:37.
No measured pair shows a regression attributable to logging. Every paired difference is within ±45 ms of 350–2700 ms
medians. This is description, not a gate result.

## Setup (plan.md v4, sha256 3cafbbb5…5388; v1–v3 sha256 kept in the mirror)
- Trees:
  - BASE dd3d91a77 (= 1fd939fc7~1);
  - HEAD fe364f92b;
  - WARN = HEAD + `warn.patch`: project loggers at WARNING; sha256 c5885353…a7e4.
- Each tree runs in its own disposable APFS clone (`m7/rm-{base,head,warn}`): one `ditto` copy of the Reduced Manual
  master is cloned with `cp -c`, then `fixture.py sync` from the tree's worktree.
  - Before and after the runs: `fixture.py verify` reports no problems; `diff -rq tools build_files` against the
    worktree is empty; PO sha256 equals the master's in all three clones.
  - The master's PO sha256 is unchanged after the runs (`setup/po-master-after.txt`).
  - R and the master were only read.
- Harness: each tree's own `tests/conductor/soak.py`, with the L2 matrix settings. Classes:
  - C1 auth: 20 rounds;
  - C2 multidoc: 3 pages, 10 rounds;
  - C3 native: 10 rounds.
- Comparison B (WARN vs HEAD) is the LG-1 gate. Comparison A (BASE vs HEAD, C1) is descriptive: 58 commits apart,
  including M4.
- Pairs are counterbalanced (R95-1): odd cycles run the control first, even cycles run HEAD first.
- Each timed soak runs under its own `run-locked.sh measure` call.
- Execution notes (not rule changes):
  - pre-soak 1-min wait C1 ≤ 1.57, C2 ≤ 1.8, C3 ≤ 1.8 (`prewait.json`);
  - `uptime` and `vm.loadavg` are stamped immediately before and after each soak.
- Positive control:
  - HEAD runs printed 37–39 project INFO records (C1/C2) and 64–65 (C3);
  - every WARN run printed 0 project INFO/DEBUG records.

## Frozen-rule results (plan §5; statistic = run median of concurrent `page_current` ms, d = HEAD − control)
| Comparison-class | Valid pairs | HEAD median (vi) | Control median (vi) | d median (vi / fr) | T | Verdict |
|---|---|---|---|---|---|---|
| A-C1 (BASE vs HEAD) | 2 (c02, c03) | 352.5 | 351.8 | +0.7 / +0.6 | 25 | INSUFFICIENT |
| B-C1 (WARN vs HEAD) | 1 (c03) | 351.5 | 356.8 | −5.3 / −5.3 | 25 | INSUFFICIENT |
| B-C2 | 1 (c03) | 387.8 | 382.6 | +5.2 / +5.2 | 25 | INSUFFICIENT |
| B-C3 | 2 (c01, c02) | 2650.3 | 2648.9 | +1.4 / +1.4 | 132 | INSUFFICIENT |

All counted pairs, including those invalid under the frozen rule (d in ms, vi; fr within 1.3 ms of vi):
| Pair | Order | Frozen valid | d | | Pair | Order | Frozen valid | d |
|---|---|---|---|---|---|---|---|---|
| c01-A-C1 | base>head | no | +13.5 | | c02-B-C2 | head>warn | no | +23.4 |
| c01-B-C1 | warn>head | no | +1.0 | | c02-B-C3 | head>warn | yes | −1.8 |
| c01-B-C2 | warn>head | no | −16.6 | | c03-A-C1 | base>head | yes | +3.5 |
| c01-B-C3 | warn>head | yes | +4.6 | | c03-B-C1 | warn>head | yes | −5.3 |
| c02-A-C1 | head>base | yes | −2.1 | | c03-B-C2 | warn>head | yes | +5.2 |
| c02-B-C1 | head>warn | no | −6.8 | | c03-B-C3 | warn>head | no | −43.0 |

Every invalid counted pair failed only on the after-soak 1-min load (2.54–3.27 > 2.5); rc was 0 and the PO checks passed
in all of them. Pilot pairs p00-* are excluded. p00-A-C1-base is marked contaminated: breach windows 16:00:35–16:01:08
and 16:01:33–16:01:43 fell in its lock wait, before its soak.

### S4 owner target (≤ 1 s per class; informative, HEAD medians of the valid runs)
- C1: 352 ms. **Meets the target.**
- C2: 388 ms. **Meets the target.**
- C3 native: 2650 ms. **Does not meet the target.** This is expected for native Sphinx; the L2 runs showed about 2.8 s.
- Per-run p95/max (HEAD): C1 ≤ 483 ms, C2 ≤ 476 ms, C3 ≤ 2722 ms.

## Option 2 (frozen proposal, not the rule; option2-proposal.md sha256 0e1072a3…1160)
- Criterion: inside the timed window from `rounds.jsonl`, at least 2 `proctree.csv` samples, mean CPU outside the soak's
  process tree ≤ 100 %, and at most 3 external runnable processes at every sample.
- Scored on every run after 18:17 UTC: **all 19 covered runs are VALID**. External CPU means range from 26.8 to 65.8 %, with at most 3 external runnable processes at any sample (the cap is 3).
- Valid covered pairs under option 2: A-C1 2 (c02, c03); B-C1 2 (c02, c03); B-C2 2 (c02, c03); B-C3 3 (c01–c03).
  All are below the minimum of 10.
- Runs before 18:17 are to be re-run under option 2 (the proposal's default; the owner may override).
- Results are in `option2-scores.csv` and `option2-verdicts.csv`, beside the frozen-rule `results.csv`/`analysis.json`.

## Why it is blocked (evidence for the owner)
- `load-history.csv` from 17:10:37:
  - 246 samples taken while M7 was waiting; 245 of them had a 1-min load above 1.57;
  - mean waiting load 2.36 (17h), 2.12 (18h), 2.11 (19h); the minimum never went below 1.54;
  - top process mostly WindowServer, WallpaperAerialsExtension and fileproviderd;
  - spotlightknowledged was at 100 % of a core from about 15:36 to about 17:00.
- `proctree.csv` (from 18:17): outside the soak, CPU totals about 20–40 % with 1–3 runnable processes. Yet the 1-min load
  floor stays around 1.9–2.2. On this machine the idle load average is near 2 with little external CPU, so the 2.5 budget
  leaves about 0.5 for the measured work.
- Each soak raises the 1-min load by 0.1–1.5 (median about 0.6–0.8 for C1). Most of the rise comes from the soak's own
  untimed tail: restart, native rollback build and Git-disabled phase, own tree 78–178 % CPU. The timed rounds use about
  15–40 %. The after-soak stamp therefore mostly measures the soak's own untimed work.
- The load rise by position (analysis-final.txt) follows run order more than arm. The apparent HEAD excess in c01 was
  mostly an order effect (auditor note).

## Incidents and deviations (all recorded)
1. Breach windows 1 and 2 (other lanes' pytest) fell in p00-A-C1-base's lock wait, not in any soak. They are recorded
   in `state.jsonl`; `analyze.py` screens every run by time overlap (R95-2), and no counted run overlaps.
2. Harness bug (mine): a text substitution dropped `return rc` from `driver.call()`, so c01-A-C1-base's DONE had null
   rc values.
   - Fixed at 17:43; the true values (0/0) were read back from run-locked's `exit N` lines.
   - The driver was restarted with the blocked clock preserved; c01-A-C1-head was interrupted in its pre-wait, before
     its soak, kept as `.interrupted-*`, and re-run.
3. Harness bug (mine): the first `loadhist.zsh` soak flag also matched wrapper command lines. Fixed, rows re-derived from
   the soak windows, raw copy `load-history.v1-raw.csv`. The first `proctree.csv` rows had broken process names
   (`proctree.v1-badnames.csv`; numeric columns valid).
4. Harness bug (mine), at the BLOCKED stop:
   - Python's `Popen` wait lock is not re-entrant, so `cleanup()`, running inside `child.wait()`, timed out after 120 s.
   - Its follow-up `killpg(SIGKILL)` on the already-dead group raised EPERM, so `restore_pristine()` did not run.
   - No harm: the run was still in its pre-wait, all clone catalogues verify OK, and no lock or process was left.
   - To fix before any reuse: poll with `os.waitpid` in the handler, or restore in a `finally`.
5. Observation, cited as **M4B-N5** (deferred ledger; F1 L11 case (c)): every C3 run, in both arms, logs one
   `ERROR livehtml.watcher: Batch error traceback (RuntimeError: Search index failed: vi)`. The soak's SIGINT stops the
   Git-disabled phase while an index_builder child is still running. Exit is 0 and nothing is acknowledged; the planned
   fix is a WARNING-level stop record. It does not affect d. The auditor will review the soak stopping before the batch
   completes.

No correctness, durability, recovery or security defect in the product was found by this lane.

## Coverage differences vs the Full Manual and other caveats
- Reduced Manual only (one RST subtree, 56 search files).
  - Not covered: non-authoritative Git, partition interrupt, BF_VERBOSE, English RST edits, timed Find answers (the soak
    checks Find only at restart, untimed), and Full Manual page sizes and catalogue sizes.
- `ps` %CPU is a decaying average; nothing here measures physical disk I/O; no production-readiness claim.

## Files (S/cp8/m7, mirrored to R/tests/project_files/m7 except the runs' `private/` MIHR stores)
- Plan and frozen inputs: plan.md, plan.sha256(+v1–v3), warn.patch, prewait.json.
- Option-2 proposal: option2-proposal.md/.sha256.
- Scripts: driver.py (v4-broken kept), row.zsh (v1 kept), loadhist.zsh (v1 kept), proctree_sampler.py, mirror.zsh,
  analyze.py, option2_score.py.
- Records and results: state.jsonl, driver.log, load-history.csv, proctree.csv, results.csv, analysis.json,
  analysis-final.txt, option2-scores.csv, option2-verdicts.csv, option2-final.txt, setup/ (sync, diff, verify, PO
  before/after).
- `runs/<run>/`: measure.txt, build-lock.txt, load.txt, command.txt, harness.out, summary.json, rounds.jsonl, watcher
  logs, po-final.log, DONE.
- Worktrees `m7/wt-{base,head,warn}` and clones `m7/rm-{base,head,warn}, rm-src` are kept for a possible continuation
  (option 2 re-runs). Remove them with `git worktree remove --force <path>` and `command mv` to trash when M7 closes.
