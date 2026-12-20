# CP8 RC-2 / RC-3: the source of abandoned temporary folders in test checkouts (architecture review)

- **Base:** origin a0e684815 (code tree = 32135210a). Worktree `$S/cp8/c5l/RC2/wt`.
- **Read first:** `.cursor/rules/*.mdc`, architecture-review, code-retirement, robustness (locks). No conflict found.

## 1. Survey (13:10 UTC)

**`/tmp/manual-view-*` (LiveHTML control-socket folders): 12 left, none of them written by current code.**

| Folders | Shape | Writer | Status |
|---|---|---|---|
| 9, created 04:38:59–04:42:44 | a `control` socket, no `.serving-owner` | the logging-L2 qualification row `logimpl/q/runs2/l2-interrupt` (`partition_interrupt.py`), run on a clone of pre-L3 code. It kills the watcher once per phase. Its `watcher-<phase>.log` files are created 04:38:54–04:43:03 at the same ~26 s cadence. Each log names its folder, for example `--serving-socket /tmp/manual-view-9y1akk5u/control`. | pre-L3 `run_live` used `TemporaryDirectory`, which a kill never removes. L3 (d988da15c, 05:34) replaced it with `OwnedScratch` plus `discard_abandoned_scratch` at every `run_live` start. |
| 3 (Dec 17 and 18), empty | no socket, no owner file | pre-L3 runs | skipped by the 04:05 quarantine ("contents [] are not exactly the control socket") |
| `manual-view-hbafy3zq`, 13:05 | `.serving-owner` + `control` | current code (an F1 kill cell) | **removed** by the next `run_live` start (13:07 liveall), so the L3 rule works. Proof that current code leaves no socket folder for longer than the next session start. |

Old checkouts (`.codex/worktrees/*`, `cp8/c3f/wt*`, `cp8/c4d/wt` and the two `BLENDER-CONDUCTOR-SOAK.*` checkouts) still run pre-L3 code. Any LiveHTML run in them would write unowned folders again. These worktrees are not run by any current harness; see Q1.

**`$TMPDIR/manual-render-proof-*`: a current writer, and the source this record fixes.**

- 193 folders: Dec 18 101, Dec 19 30, Dec 20 62. The newest is 13:07 today, from current code. Each holds `ticket.json`, `document-state.json` and proof files.
- **Writer:** `translations.render_acknowledgement.run_sphinx` uses `TemporaryDirectory(prefix="manual-render-proof-")` in the system temp dir, for each translated render. A process killed during the render (the F1 SIGKILL cells, partition interrupts, kill-matrix tests) never runs the cleanup.
- Nothing removes these folders later. The filesystem inventory (`filesystem-inventory.md` row 46) recorded "kill leaves it (system temp)" but left it open.
- The other `TemporaryDirectory` users (prewarmed stages, environment pack, MIHR init stage, image staging links) live inside build or Git roots and already have owners or sweepers (PE-1, L3, L4). Only the render proof sits in the shared system temp with no owner.

## 2. Fix (owner and rule: the existing L3 scratch rule, no new mechanism)

- `run_sphinx` takes its proof folder from `common.scratch.OwnedScratch(tempfile.gettempdir(), RENDER_PROOF_PREFIX)` in place of `TemporaryDirectory`. Same parent, prefix and mode (0700 from `mkdtemp`). The owner lock is held for the folder's whole life.
- Before the first proof folder of a process, `discard_abandoned_scratch(tempfile.gettempdir(), RENDER_PROOF_PREFIX)` removes the folders whose owner lock nobody holds.
  - This runs once per process (`functools.cache`), because a long-running watcher renders on every save. Listing a crowded temp dir costs about 45 ms here (16k entries), and that must not land on each save.
  - Folders made before this fix have no owner file. The sweep never touches them (the L3 rule), so they go only through the 04:05 reversible quarantine, as the Conductor ruled.
- **Children:** the Sphinx child and the prewarmed workers write into the folder through `RENDER_PROOF_ENV`. They do not get the owner descriptor.
  - Only the creating parent ever reads the proofs and acknowledges.
  - If the parent dies, a sweep may remove the folder under a still-running child. That child then fails its own proof write, and no acknowledgement can follow, so recovery is unchanged: the generation stays pending and is rendered again.
- **Tests (new `tests/translations/test_render_proof_scratch.py`):**
  - the proof folder seen by `run` is an owned folder whose lock is held during the render, and it is gone afterwards;
  - an abandoned owned folder (its owner process SIGKILLed) is removed at the next process's first render;
  - a live owner's folder and a legacy folder without an owner file are kept;
  - the sweep runs once per process.
- **Negative controls:** `TemporaryDirectory` back; the sweep removed; a sweep on every call (the once-per-process test); a sweep that ignores the lock.

## 3. Questions for the Conductor

- **Q1:** the old checkouts listed in §1 are not mine. Running LiveHTML in them would recreate unowned socket folders. Do you want them listed in §Q as "do not run LiveHTML there", or removed by their owners?
- **Q2:** the 193 `manual-render-proof-*` and 12 `manual-view-*` legacy folders. When should they be quarantined under the 04:05 procedure (inactive window verified before and after)? I'd do it after this fix lands, so no new unowned ones appear during the window.
