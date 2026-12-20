# Launcher RSS in the upgrade rows: isolation (coordinator item 3)

**Observation to explain.** In the phase-2 upgrade rows, the first LiveHTML launcher peaked at 498/505 MiB
under base code (u1, u3) and at 591/587 MiB under C3f (u2, u4).

**Method.**
- `memx.zsh` ran one soak workload (the upgrade rows': bone_positioning, 6 rounds, 2 messages a page,
  authoritative Git) nine times on one disposable copy, `memx/rmx` (an APFS clone of `q/rmu`).
- The code alternated between three variants: B C M B C M B C M.
  - **B**: 70e7c3016 code, `BF_LIVEHTML_MIHR_MARKERS` unset (paragraph table, the old default).
  - **M**: 70e7c3016 code, `BF_LIVEHTML_MIHR_MARKERS=1` (markers before C3f).
  - **C**: the rebased C3f tree (wt2).
- Memory is the RSS from `/bin/ps`, sampled every 0.25 s. `memx_analyze.py` takes the first launcher
  of each run, i.e. the main start (`launcher.py liveall` whose parent is not a launcher).
- Load is recorded in `memx.log`: 16 → 29 → 3, because another agent's suites were running.

## Results (MiB)

| Run | Variant | Load at start | Launcher peak | Launcher median | Renderer server peak |
|---|---|---|---|---|---|
| 1 | B | 16.1 | 513 | 386 | 115 |
| 2 | C | 25.9 | 582 | 470 | 116 |
| 3 | M | 28.9 | 545 | 438 | 116 |
| 4 | B | 21.7 | 528 | 470 | 115 |
| 5 | C | 13.5 | 595 | 481 | 115 |
| 6 | M | 8.9 | 584 | 485 | 114 |
| 7 | B | 4.7 | 590 | 522 | 113 |
| 8 | C | 3.4 | 540 | 277 | 114 |
| 9 | M | 3.0 | 648 | 494 | 115 |

Ranges by variant:
- **B (paragraph table):** peak 513 to 590.
- **C (C3f):** peak 540 to 595.
- **M (markers at base):** peak 545 to 648.

The u1 to u4 rows sit inside these ranges: 498 and 505 (base), 591 and 587 (C3f).

## Conclusion

The +90 MiB in u1 to u4 is run-to-run variability, not a C3f regression.

1. **The ranges overlap.** Under B, the same code on the same copy and workload went from 513 to
   590 MiB (+77). Under C3f, run 8 (540) is below B's run 7 (590). The highest peak of all (648) is
   base code with markers on.
2. **The mean difference is smaller than one variant's own spread.** C − B is +29 MiB at the peak
   (n = 3 each). M − B is +49 MiB.
3. **The launcher runs no code that C3f changed.**
   - The locator runs in the prewarmed renderer servers and their forked workers, not in the
     launcher. The servers stay at 113 to 116 MiB in every variant.
   - In the launcher, C3f changes only the document limit (12 → 64) that `fits_mihr_lane`, the
     compiler receipt and the incremental compiler read. This workload never has more than 2 pending
     pages, so the limit decides nothing, and every MIHR publication in u1 to u4 reports
     `"document_count": 1`.
   - The most frequent watcher-log lines of u1 and u2 have the same counts.
   - `warm()`, which C3f now runs under `BF_LIVEHTML_MIHR`, runs in the renderer server
     (`prewarmed_sphinx._work`), a separate process started by `subprocess.Popen`.
4. **Where the variability comes from.** By its timing, the variation is in the launcher's
   steady-state phase (from 8 s to the end), where the launcher holds the resident Find views and
   the incremental compiler's state. At that point the RSS jumps by up to about 150 MiB at different times
   in different runs (for example +120 MiB between 25 s and 30 s in run 2, and +149 MiB between
   4 s and 6 s in run 9). I did not attribute it further with `tracemalloc`: the same-code spread
   already explains the observation, and this workload exercises no C3f change in that process.

**Files:** `memx.zsh`, `memx_analyze.py`, `memx.log`, `memx.json`, and `runs/<n>-<variant>/`
(`memory.txt`, `command.txt`, `rounds.jsonl`, `summary.json`). No build root and no private store were
selected as evidence.
