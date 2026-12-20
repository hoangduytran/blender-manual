# C5 logging L2: mirror for the auditor (files only; refreshed 2026-12-20, after the verification round V1–V5)
- **Base:** origin HEAD dd3d91a77 (C5 L4).
- **Change:** `patch.patch` (16 files, +905/−216) and `files.txt`. Not committed; the Conductor commits.
- **Review:** `review-logl2.md` (independent; ACCEPT AFTER FIXES, then the verification round). R1–R4 and N1–N4
  are answered in `pre-commit-review.md` §4c and in the architecture-review addendum "Review fixes". V1–V5 are
  answered in §4d and §6.
- **Records:**
  - `architecture-review.md`, written before the code; the rebase and review notes are at the top, the addenda at
    the end;
  - `pre-commit-review.md`, rewritten with current figures and the §3a fields;
  - `commit-message.txt`.
- **Runs on dd3d91a77:**

| File | Result |
|---|---|
| `full.txt` | 1553 passed + 2 skipped = 1555 collected |
| `base-collect.txt` | 1521 |
| `focused.txt` | 176 passed; pyflakes clean |
| `negative-controls.txt` | 25/25 fail as required (driver `nc_l2v.zsh`) |
| `arch-report-{l2,base}.txt` | 436 → 446 edges; SCCs unchanged; no PROBLEM |

- **`check_prints`, base vs L2:**
  - `check_prints-{wt5,base5}.txt`: identical apart from line numbers.
  - The R2 extension (`check_prints-R2/`, with the patch and a planted file) was **applied to `.cursor`** by the
    Conductor at 07:45, under the owner's 03:11 approval (review V2). The reviewer verified it byte-identical. The
    original tool finds 1 planted form, the patched one 7. `check_prints-R2patched-*.txt` show that it adds no
    finding on either tree.
- **Qualification (indicative):**
  - `qualification.md`, `qual-analysis.json` and `latency.txt`.
  - `runs3/<row>/`, with gzipped logs. `matrix3.zsh` and `matrix3.out` are the driver and its log.
  - The default-level rows ran before the review fixes and were not rerun: with BF_VERBOSE unset the fixes add no
    record.
  - The BF_VERBOSE=1 rows were rerun on current code (V1): `runs4/`, `matrix4.*` and `qual-analysis-v1.json`.
  - `bench-micro.txt` was rerun after the fixes.
- **SocketIO `_sock` root cause:** `qualification.md` and `socketio/`. The proposed fix is in `../F1/proposal.md`,
  awaiting the owner, and is not implemented.
- **`earlier-bases/`:** the results on 4a17fe984, 7e5fcab7f and 943da929a, and `3472d419e-before-review/`. This
  includes the 7e5fcab7f traced rows.
