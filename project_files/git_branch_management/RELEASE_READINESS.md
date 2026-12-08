# Phase 9 release readiness

**Hold deployment.** Neither preserved release ref has moved. No final corrected
pair has passed acceptance.

| Ref | Revision |
| --- | --- |
| Manual release | 0c102c2863314c9b9ff41e977fbae7b97aa2bcea |
| Manual runtime underlying the release | 3426caf63ad169d7efe9d9233c7ea652350b6a83 |
| Manual Phase 8 report | d476c093173322161e910fe184f65d7ce14c56b4 |
| GUI release | 717972b3cbae8b987bc2d6d8a32f12cc1f2d0553 |
| GUI transaction fix | 673853d08 (see Git metadata for full revision) |

## GUI transaction

All three cooperating merge helpers on the GUI branch lock a persistent sidecar
by canonical master PO path before loading the PO, and release it after writing
or detecting a no-op. No build or browser operation holds this lock. POSIX flock
covers threads and distinct processes; external writers and hardlink aliases do
not participate. The lock does not make the existing writer crash-atomic. For
simultaneous conflicting edits to the same entry, the last lock holder to apply
an actual change wins; the later transaction starts from the earlier one's
catalogue. The explicit Review action retains its existing RST touch behavior.

Focused suite: 14 passed. The deterministic two-panel native replay retained
both entries in the master PO and served both translations. A separate process
test verified that a file-mode writer waited before loading the catalogue.
Not all requested concurrent Merge scopes, message types, or interrupted write
cases were separately repeated.

## Watcher startup

Installed Sphinx Autobuild builds before filesystem observation begins. Phase 8
reproduced the missed event and stale page after stale-generation rejection.
The attached patch is an experimental dependency change, not applied to the
Manual runtime, launcher, or installed package. It starts the initial build on
the watch iterator's first yield (a batch or 500 ms idle timeout). One iterator
stays registered and buffers changes while the same loop awaits each build.
Empty batches after startup do not build; idle polling remains a tradeoff.
There is no compiler retry and genuine errors are not suppressed.

Scratch HTTP replay passed current startup (zero documents reread, no page
rewrite), offline PO edit, MO ahead of HTML, initial generation rejection after
a gated save, unchanged restart, and pending navigation recovery followed by
an unchanged startup. The latest translation appeared without a manual restart
or further edit. An existing-browser reload during startup, the full startup
fault matrix, and an adopted/pinned dependency update remain outstanding.

## Git and rollout

Local annotated checkpoint tags identify the frozen Manual runtime, GUI and
Phase 8 report. The rejected routing experiment is archived at
`archive/rejected-routing-reuse-20261208` (a119261584b6db296750388a2a3bffe886d067b7)
with its regression evidence; its original worktree was retained. No branch or
worktree was removed. Bundle verification covers committed objects only.

`origin/main` is the GitHub fork's deployed main. The official Blender source
is `upstream/main`. After fetching official upstream, local main has 88 unique
commits and official upstream has one. Main also has untracked work. Do not
reset or rebase main in place. Review official RST updates on a separate clean
worktree from official upstream, and review a reconciliation plan before
changing main. For a future clean, non-diverged main, fetch upstream then use
`git merge --ff-only upstream/main`. To inspect a saved branch independently,
verify the corresponding local bundle with `git bundle verify` and clone it to
a new directory; use the inventory to find the recorded ref or SHA.

```mermaid
flowchart LR
    GUI8["GUI Phase 8 / release: 717972b3c"] --> GUI9["GUI transaction: 673853d08"]
    M8["Manual Phase 8 / release: 0c102c286"] --> M9["Startup proposal: docs and dependency patch only"]
    M8 --> R8["Phase 8 report: d476c0931"]
```

Before any deployment, review and pin a watcher dependency correction, rerun
the complete scheduling/browser gates and matched full-size performance against
the exact integrated pair, and repeat migration and interruption recovery.
Phase 8 reference medians, not Phase 9 measurements: 8.02 s ordinary edit,
4.05 s unchanged build, 9.487 s Merge-to-browser. Do not publish if the new
pair regresses correctness. A deployment plan should retain the previous
deployed runtime and compatible GUI/environment, preserve the latest master PO,
and keep separate build outputs so rollback can restore the previous pair and
rebuild without overwriting translations. No migration or rollback was
performed in Phase 9. Optional include-parent reuse remains deferred.
