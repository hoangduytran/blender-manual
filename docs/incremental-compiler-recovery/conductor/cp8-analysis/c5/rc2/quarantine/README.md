# RC-2 legacy quarantine: how to run it (Conductor approves the run)

Script: `rc2_quarantine.py` (one-time; reuses the checks and run lock of `tests/conductor/legacy_view_quarantine.py`).
Destination: `/Users/Shared/manual-view-quarantine-20261220/rc2-<UTC stamp>/{view,proof}/`. The source dirs and
the destination are all on disk3s5 (the Data volume), so each move is a single rename(2). Nothing is ever deleted.

1. Only after RC-2 lands, in an inactive window (no launcher, serve_docs, Sphinx or prewarmed process; the script
   refuses otherwise):
   `$PY rc2_quarantine.py` → `out/dry-run-<stamp>.json` and `.md` (list, inode, mode, uid, bytes, mtime, verdict,
   reasons).
2. Within 15 minutes, with the Conductor's approval:
   `$PY rc2_quarantine.py --apply out/dry-run-<stamp>.json --paused "<who, since when>"`
   - re-verifies each folder just before its rename (same inode, no holder, not named by any process command line or
     environment, no owner file);
   - runs one restore round trip per kind;
   - checks the inactive window again after the last move;
   - writes `out/manifest-rc2-<stamp>.jsonl`, ending with a totals line (moved and skipped counts by kind).
3. `--verify-restore <manifest>` and `--restore-all <manifest>` (rollback).
4. `Run.cleanup()` removes only the script's partial files and run lock.

Pre-check, 13:25 UTC, read-only, gate bypassed, nothing written: view 12/12 and proof 193/193 pass the per-folder
checks. 4 transient proof folders from the running suite were "gone".

## Result (2026-12-20, run by the RC-2 agent; Conductor approval after RC-2 pushed)

- Earlier attempts were refused by the script's own inactive-window check: 13:34 (apply), 13:42 (apply). Other
  agents' pytest and Sphinx processes were running. Nobody was paused.
- **Dry run** `out/dry-run-20261220T134540Z.{json,md}`: examined 205 (view 12, proof 193), accepted 205,
  skipped 0, 2,328,402 bytes, owner uid 501, mode 0700.
- **Apply** `out/manifest-rc2-20261220T134540Z.jsonl`:
  - inactive-window check before: passed (13:46:20Z, no active process);
  - moves 13:46:20.9Z to 13:47:13.0Z, each folder re-verified and its inode checked just before the rename;
  - moved 205 (view 12, proof 193), skipped at move 0, 2,328,402 bytes; reconciled true.
- **Window after:** not inactive. 3 Python processes of another agent (a harness `python -c import os,
  subprocess, sys …` and its children) had started during the 52 s move phase; they had exited when inspected.
  - None of them could have used a moved folder: a render makes a new proof folder each time and never adopts an
    existing one, and a LiveHTML session makes a new socket folder.
  - Each folder still passed its own move-time checks (no holder, not named in any command line or environment).
- **Restore:** one round trip per kind during the apply (view `manual-view-63fe2xhs`, proof
  `manual-render-proof-00_60mmg`): identical. The standalone `--verify-restore`: view true, proof true.
- **Destination:** `/Users/Shared/manual-view-quarantine-20261220/rc2-20261220T134540Z/{view (12), proof (193)}`.
  `/tmp/manual-view-*` and `$TMPDIR/manual-render-proof-*` are now empty. Nothing was deleted.
- Rollback: `rc2_quarantine.py --restore-all out/manifest-rc2-20261220T134540Z.jsonl`.

## LQ-2 (auditor R89-1): the after-window processes


**LQ-2 (auditor R89-1, Conductor ~14:32): RC-3 quarantine, after-window finding resolved.**
- **The three processes.** The `window_after` check in the 13:45:40Z apply saw pids 93950, 93979 and 93980, which were active at 13:47:13Z.
  - Pid 93979's command line is the `owner_script` of `tests/search/test_serving_generation.py:515-521` (`-c "import os, subprocess, sys ..."`).
  - Pid 93980 is that script's `serve_docs.py` child.
  - Pid 93950 is the pytest worker that ran it: a focused or exact pytest run in a scratchpad worktree.
- **None of them used a moved folder.**
  - That test makes its own `TemporaryDirectory(prefix="view-test-", dir="/tmp")` (`:522`) and its own `tmp_path`. It never names a `manual-view-*` or `manual-render-proof-*` folder.
  - No current code adopts an existing view or proof folder: each session and render creates a new one.
  - Each move also re-verified the folder's inode, lsof and the process command lines and environment just before its rename.
- **`--verify-restore`, run again at 14:30** under `run-locked.sh build`: view true, proof true (`out/verify-restore-r89.txt`).
- **Rule from now on:** any quarantine `--apply` runs under `S/cp8/run-locked.sh measure`. That takes the shared FIFO lock, so no suite or build can run. Every agent also pauses CPU work while the lock mode is `measure` (G-L1). The script's own before and after window checks stay in place.
- **RC-3 is closed** on this evidence.
