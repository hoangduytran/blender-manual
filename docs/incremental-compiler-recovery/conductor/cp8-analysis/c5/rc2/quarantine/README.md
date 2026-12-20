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
