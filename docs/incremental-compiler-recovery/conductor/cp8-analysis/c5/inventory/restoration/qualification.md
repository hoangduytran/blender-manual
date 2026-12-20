# Restoration qualification (owner 02:03, task A)

**Originals unchanged.** Each store was copied with `cp -Rp`. The digests of `for-each-ref` and of the sorted
`rev-list --all` were taken on the original before and after its copy was qualified, and they are equal for all
16 stores (`original_unchanged: true` in `qualification.json`). Every write (`update-ref`, `pack-refs`,
`repack`, `fsck`) ran only on the copies, under `restoration/copies/`. The copies are left in their final,
repacked state.

Script: `scripts/restoration_manifest.py`. Raw results: `qualification.json`.

## Manifest

The input is `restorable-pins.tsv`: 3,685 rows, which are the pins that retention deleted and that the logs of
their own run name.

| File | Rows | Meaning |
|---|---|---|
| `manifest.tsv` / `manifest.json` | **3,676** | verified completed pins |
| `unverified.tsv` / `unverified.json` | **9** | dp2XGt attempt-5 pins, marked `UNVERIFIED`, not restored |

**Columns of `manifest.tsv`:**
- `store_path`: absolute path of the store.
- `root_commits`: from `rev-list --max-parents=0 --all`. This is the stable repository identity together with the path.
- `lang`
- `original_ref`: `refs/mihr/pin-<sha>` in a legacy store, `refs/mihr/f95ee64853f84230/vi/pin-<sha>` in a partition `mihr.git`.
- `commit`
- `generation`: from the commit subject `Environment generation N`.
- `manifest_generation`: from the commit's `manifest.json`. It equals `generation` on all 3,676 rows.
- `evidence`: `<log>:<line>` of the `LiveHTML environment Git committed|prepared|reused … (completed pin)` line.
- `child_pin`
- `non_pin_children`

**A row is verified only when all of these hold:**
- exactly one log line records the pin (all 3,676 rows have one);
- the ref name is `…pin-<commit>`;
- the commit has a generation subject;
- at least one child commit is itself a logged or current pin.

That last condition holds because `commit_authoritative` takes the receipt pin as its parent, so the child pin
proves this pin was the durable receipt pin. In all 3,676 rows the commit has exactly one child, the child is a
pin, and there are no non-pin children.

**The 9 unverified pins** are dp2XGt `attempt-5/watcher-1.log`, vi 4 and fr 5:
- 36a5ecf4f752…, 8121d338a413…, 9289629826…, b395141eabb1…
- 884c2f335804…, bd8a3d2b3980…, db992c84cac1…, e6036b04b268…, f32ea5fb3c22…

Each has a commit log line. Its only child, however, is not a pin; it is the attempt-5 bootstrap commit. No
completion is claimed for them, and they were not restored. They remain stored and reachable in the copies, as
the `manifest_commits_reachable` counts below show.

## Results on copies

Each stage was checked in order: refs restored as loose refs, then after `git pack-refs --all`, then after
`git repack -a -d`. For every store and every stage:
- **Exact SHA.** Every restored ref equals its manifest SHA in `for-each-ref`, and `rev-parse --verify <ref>^{commit}` gives the same SHA.
- **Reachability.** Every manifest commit, the 9 unverified ones included, is in `rev-list --all`.
- **No side effects.** Every ref that existed before the restore is unchanged.
- **fsck.** `git fsck --full --strict --no-dangling` exits 0. The only output is "HEAD points to an unborn branch (sources)" in the two partition `mihr.git` stores, which is their normal layout.

| Store copy | Root commit(s) | Restored | Unverified | Refs before → after | Loose ref files: loose / pack-refs / repack | fsck |
|---|---|---|---|---|---|---|
| dp2XGt fr.git | d52a24e5 | 155 | 5 | 65 → 220 | 220 / 0 / 0 | 0 / 0 / 0 |
| dp2XGt vi.git | fe0b045a | 155 | 4 | 65 → 220 | 220 / 0 / 0 | 0 / 0 / 0 |
| 22sILT fr.git | da870447 | 1,019 | 0 | 65 → 1,084 | 1,084 / 0 / 0 | 0 / 0 / 0 |
| 22sILT vi.git | 1a293ac1 | 1,019 | 0 | 65 → 1,084 | 1,084 / 0 / 0 | 0 / 0 / 0 |
| burst-compact-off fr / vi | 4c338167 / 6602b9cf | 80 / 80 | 0 | 65 → 145 | 145 / 0 / 0 | 0 |
| burst-compact-on-background fr / vi | 71a25b45 / 22217b55 | 80 / 80 | 0 | 65 → 145 | 145 / 0 / 0 | 0 |
| burst-compact-on-synchronous fr / vi | 18412f3f / cda4d6aa | 80 / 80 | 0 | 65 → 145 | 145 / 0 / 0 | 0 |
| lane-compact-off fr / vi | 789acd04 / e34e6897 | 209 / 209 | 0 | 65 → 274 | 274 / 0 / 0 | 0 |
| lane-compact-on fr / vi | 9bb277f9 / 13b36075 | 209 / 209 | 0 | 65 → 274 | 274 / 0 / 0 | 0 |
| partition run7 mihr.git (vi) | 6 roots: one per namespace history | 6 | 0 | 135 → 141 | 141 / 0 / 0 | 0 (notice only) |
| partition run8 mihr.git (vi) | as run7 | 6 | 0 | 135 → 141 | 141 / 0 / 0 | 0 (notice only) |
| **Total** | | **3,676** | **9** | | | |

## Limits

- This qualifies restoring the refs on copies only. Nothing was restored in any original store, as the brief requires.
- Verification rests on the run's own logs plus the parent link. A completed pin with no child pin, for example
  the last pin before a rollback, would show up as unverified, not as verified. That is the case of the 9.
