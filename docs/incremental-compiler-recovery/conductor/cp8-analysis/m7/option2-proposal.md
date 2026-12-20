# M7 option 2: validity criterion (frozen proposal — becomes the rule only if the owner chooses option 2)

The frozen plan.md (v4) rule governs every run until the owner decides. `option2_score.py` applies exactly the criterion
below and cites this file's sha256 (`option2-proposal.sha256`) in its output. Its results (`option2-scores.csv`,
`option2-verdicts.csv`) are kept beside the frozen-rule results; `results.csv` and `analysis.json` are not changed.

## Why
Per-process sampling (c01-B-C2-head) shows that the 1-min load after a soak is driven by the soak's own **untimed** tail
(restart, native rollback build, Git-disabled LiveHTML phase: own tree 78–178 % CPU), not by other processes
(17–35 % CPU). The frozen after-load condition therefore mostly rejects runs for their own untimed work.

## Criterion (replaces only the after-load condition of plan.md §5; every other §5 condition is unchanged)
1. **Timed window**, from the run's `rounds.jsonl`:
   - start = `time` of the warm-up row (round ≥ 9000) immediately before the first counted round (round < 9000);
   - end = `time` of the last counted round (round < 9000; the restore rounds are included).
   Rows 91xx (the Git-disabled phase) and everything after them are outside the window.
2. **Samples**: the `proctree.csv` rows (one every 5 s) whose time lies inside the window. External means outside the
   soak's process tree: the soak.py process and all its descendants, found by parent pid at each sample.
3. **A run is valid under option 2 only if all three hold:**
   - **at least 2 samples** in the window;
   - **mean external CPU ≤ 100 %** (summed `ps` %CPU of all external processes, averaged over the samples);
   - **at most 3 external processes runnable (state R) at every sample** (maximum over the samples ≤ 3).
4. Unchanged from §5: the run-locked before-soak wait (1-min and 5-min ≤ 2.5) and the per-class pre-wait (plan v4),
   rc = 0, PO checksum after the run, the WARN arm's zero project INFO/DEBUG records, breach-window overlap (R95-2), pair
   validity, replacement and caps.
5. **Runs started before 18:17 UTC** (no per-process data): under option 2 the default is to **re-run** them (new pairs
   in the same order), not to screen them with the frozen-rule load stamps, because mixing the two rules within one class
   biases d. The owner may override this.

The soak tree's own CPU is reported in `option2-scores.csv` but is not gated.

## Caveats
- macOS `ps` %CPU is a decaying average over recent seconds; 5-s sampling cannot see sub-second bursts (breach windows
  remain screened by time overlap, R95-2).
- Timed windows are short (C2 about 20 s), so a run has few samples (count reported per run).
- External CPU includes every other process on the machine (other sessions, system services).
