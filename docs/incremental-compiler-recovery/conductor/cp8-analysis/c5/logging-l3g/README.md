# CP8 C5 logging L3g: a search publication held after returning False is a WARNING

Commit 56f692ffdd11a7bdd5936be37ce6653fce5e698b, on top of 82e161cab.

## What changed

`SearchMaintenance.step` now logs one WARNING from `livehtml.maintenance` when a pending search publication returns False. The language is then held until the next batch retries it.

- **When False is returned:** only when the input was superseded or is no longer current, or on a compact-mode replay error. I/O errors raise instead; review S-1 corrected this wording.
- **What is not added:** a traceback, a stdout line or a counter.
- **Test pins:**
  - The logger's name and type are pinned (review S-2).
  - The superseded and successful paths are shown to stay silent.

## Evidence

- **Exact-commit suite** (`run-suite.sh`): 0 uncommitted paths; 1685 collected = 1683 passed + 2 skipped; exit 0.
- **Negative controls:** 7 of 7 fail.
- **`check_prints`:** 0 / 81 / 172.
  - `check_prints-*-checker-defaults.txt` shows why an unqualified run scans the main checkout (R78-2).
- **Review:** `../../../audits/review-cp8-logging-l3g.md`, verdict accept after S-1 and S-2. Both are fixed.

## Remains

- **N1:** a duplicate WARNING on the exception path is untested.
- **N2:** the WARNING repeats once per retried batch until the update is superseded. This is bounded.
