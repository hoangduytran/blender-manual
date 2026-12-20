# CP8 C5 L3 (d988da15c): what a killed process leaves is removed by ownership and liveness

This change follows the owner's decisions of 2026-12-20 02:03 §3, 04:01 §3 and 04:05, and auditor findings F-10 and F-11.

**What changed**
- `tools/common/scratch.py` (`OwnedScratch`) adds an owner file whose flock shows whether the creator is still alive.
- The `run_live` session lock, and the control folder's owner descriptor when Find is synchronized, are passed to every child: one-shot children, prewarmed translation renderers and English edit renderers.
  - The unsynchronized HTTP server is deliberately left out. It does not exit when the watcher dies, so if it held the lock it would lock out every later session.
- The MIHR-home sweeper removes temporaries left by dead processes:
  - stale Git lock files;
  - index copies tagged with a pid;
  - `.mihr-init-*`;
  - staging refs;
  - `.environment-pack-*`.
- `collect_unreachable` no longer removes `tmp_*` packs: the age-guarded sweeper is the only remover for that family.
- Pins are never touched. Legacy items without an owner record are left alone.

**Records**
- `architecture-review.md`: written before the code, with addenda.
- `pre-commit-review.md`: §2 inventory, the §3a seven fields, and the review-fix sections.
- `commit-message.txt` and `files.txt`.
- Independent review: `../../../audits/review-cp8-c5l3.md`.
  - Round 1 accepted after fixes: B1, S1–S6, N3–N5.
  - Round 2 accepted all fixes; V1 and V2 were fixed before the commit.

**Test runs**
- `full.txt`: the author's run: 1486 passed, 2 skipped, 1488 collected.
- `d988da15c-exact.txt`: the exact-commit suite in a disposable worktree: 1486 passed, 2 skipped, exit 0, 1488 collected.

**Evidence**
- `negative-controls.txt` and `negative.py`: the original mutants.
- `fix/mutants.*`: 16 of 16 mutants killed after the review fixes, including reviewer mutants R1–R5, R9 and R13.
- `qual.py`, `qual*.out` and `evidence/`: SIGINT, SIGTERM and SIGKILL with restart, on a Reduced Manual copy.
  - Logs are renamed from `.log` to `.txt`.
  - The copied private MIHR stores are not committed.
- `maint.out` and `fixture.py`: interrupted maintenance.
- `measure.*`: indicative cost.
