# Pin refs deleted by the old 64-pin window: exact evidence and restoration (owner 00:02, R34-3)

Nothing was restored. Read-only on the originals (`for-each-ref`, `rev-list`, `merge-base --is-ancestor`); the
procedure was rehearsed only on copies under `measure/`.

## Evidence used, and why it is exact

1. **Retention log line** (`LiveHTML environment Git retention <lang>: {... "pins_before": N, "pins_dropped": D}`),
   printed by `environment_authority.retain` (earlier: the watcher) at startup: how many pins existed and how
   many were deleted, not which.
2. **Pin creation log lines** name every pin's commit exactly, and a pin ref name is a pure function of its
   commit (`<prefix>pin-<commit>`, `environment_git.PIN`):
   - `LiveHTML environment Git committed <lang> <commit>`: printed by `mihr_multi_render` right after
     `commit_authoritative(..., retain=True)` created `pin-<commit>` (code at the soak revision ce4178f38,
     `mihr_multi_render.py:326`; still printed today);
   - `LiveHTML environment Git prepared|reused <lang> <commit> (…, completed pin)`: printed by
     `environment_authority.bootstrap` after `record_completed` → `retain_revision` created `pin-<commit>`.
3. **The store itself**: the deleted commits must still be present (`rev-list --all`).

A deleted pin is restorable exactly when its commit is named by (2), is present in the store, and is not a
current pin; the check passes only if the number of logged pins present in the store equals the log's
`pins_before` and the number restorable equals `pins_dropped`. Counts of reachable commits were **not** used
to infer pins.

## Result (`restoration/restorable-summary.tsv`, refs and commits in `restoration/restorable-pins.tsv`)

| Store (all evidence/test stores; production has no store) | Layout | pins_before / dropped (log) | Logged pins in store | Restorable exactly | Ancestor of HEAD | Parent of a later pin |
|---|---|---|---|---|---|---|
| CP-2 soak `BLENDER-CONDUCTOR-SOAK.dp2XGt` vi | legacy `vi.git` | 223 / 159 | 223 | **159** | 159 | 155 |
| CP-2 soak `…dp2XGt` fr | legacy `fr.git` | 224 / 160 | 224 | **160** | 160 | 155 |
| Long soak `…22sILT` vi | legacy | 1,083 / 1,019 | 1,083 | **1,019** | 1,019 | 1,019 |
| Long soak `…22sILT` fr | legacy | 1,083 / 1,019 | 1,083 | **1,019** | 1,019 | 1,019 |
| `burst-compact-off`, `-on-background`, `-on-synchronous` (vi, fr each) | legacy | 144 / 80 | 144 | **80 each** (480) | all | all |
| `lane-compact-off`, `lane-compact-on` (vi, fr each) | legacy | 273 / 209 | 273 | **209 each** (836) | all | all |
| `partition-auth/run7/interrupt` vi | `mihr.git` | 70 / 6 | 71 (one made after the retention) | **6** | 6 | 6 |
| `partition-auth/run8/interrupt` vi | `mihr.git` | 70 / 6 | 71 | **6** | 6 | 6 |
| **Total** | | | | **3,685 refs** | all | 3,676 |

In every store with a retention event the evidence is complete: logged pins present = `pins_before`,
restorable = `pins_dropped`, and every one of the 3,685 commits is still present and an ancestor of the
environment HEAD (no object was lost).

Completion status: 3,676 of the restorable pins were the parent of a later pin, i.e. the receipt pin when the
next generation started (`commit_authoritative` uses the receipt pin as parent), so they were completed
recovery points. **9 pins (dp2XGt vi 4, fr 5)** come from the earlier `attempt-5` session and are followed by
a native bootstrap commit, not by a pin; their logs name them as created pins, but whether their receipts
became durable is not proven by the evidence kept (`restoration/dp2XGt-<lang>-deleted-pins-classified.tsv`,
`child_is_pin = False`). They are restorable as pins; calling them completed would be an inference.

**Not restorable** (no store kept): the 14 CP-2 benchmark restarts that logged `pins_before 80, pins_dropped
16` (`BLENDER-CONDUCTOR-CP2-ACK.wnhjL3`, `CP2-ACKP.xjugmm`, `BLENDER-CONDUCTOR-FIXTURE/.../runs/*`; 224 refs),
listed in `restoration/retention-events.txt`. The `maintenance/` and `maintenance-before-tmp-fix/` stores
(keep 16) are the kill experiment's own outputs; their dropped pins are the source store's current 64, so
they are exactly known too, but restoring them would alter that experiment's evidence: not recommended.

## How to restore (rehearsed on copies; needs the owner's approval)

For each store, with no LiveHTML or test using it:

```
git --git-dir <store> -c core.fsync=all -c core.logAllRefUpdates=false update-ref --stdin <<EOF
create refs/mihr/pin-<commit> <commit>                 # legacy <lang>.git
create refs/mihr/<build>/<lang>/pin-<commit> <commit>  # mihr.git (build key f95ee64853f84230 for partition-auth)
...
EOF
```

`update-ref --stdin` applies all lines as one transaction, and `create` fails if a ref already exists. No
repack is needed: the objects are already packed. Then compare `for-each-ref refs/mihr/ | wc -l` with
`pins_before` (or `pins_before + 1` for partition-auth).

Rehearsal on copies (`measure/dp2XGt-vi.git`, `dp2XGt-fr.git`, `22sILT-vi.git`): 159, 160 and 1,019 refs
restored in 0.78 s, 0.77 s and 4.4 s; pack unchanged; on the vi copy all 223 pins classify as completed
(`classify-dp2XGt-vi-restored-copy.json`). Loose ref files cost 4 KiB of disk each (1,083 pins: 4.3 MiB, more
than half the 8.5 MiB pack); `git pack-refs` brings that to one file (`measurements.md`).

## Decisions for the owner

1. Restore the 3,685 refs (or a subset, e.g. the CP-2 soak's 319) in the evidence stores, or leave the stores
   as historical evidence of the old window (they are test stores, not production).
2. Whether the 9 `attempt-5` pins count as completed.
