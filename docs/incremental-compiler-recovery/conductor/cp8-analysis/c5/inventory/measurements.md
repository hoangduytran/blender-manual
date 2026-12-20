# Retention step 4: storage, packs, ref lookup and startup cost against the number of pins

Read only on the originals; every mutation (restored pins, repacks, `pack-refs`, synthetic stores) ran on
copies or disposable stores under `measure/`. One machine, same hour (2026-12-20 01:40–02:10 UTC), other agents
active, so absolute times are indicative; medians of n repetitions as stated. Scripts: `scripts/measure_copy.py`
(Git commands with the production configuration `git_commands.GIT_CONFIG`), `scripts/measure_startup.py`
(production code: `environment_authority.retain`, `EnvironmentGit.retain/maintain/compact/_pins/verify_authoritative`,
stores built with the test helpers `workspace` and `_history`). Raw: `measure/*.json`, `measure/startup*.log`,
`measure/startup*/startup-results.json`.

## 1. CP-2 soak stores (originals, read only)

| Store | du | Packs | size-pack | Pins | Commits reachable (all = HEAD's) |
|---|---|---|---|---|---|
| dp2XGt vi.git | 34.9 MB | 1 | 34.6 MB | 64 | 259 |
| dp2XGt fr.git | 27.7 MB | 1 | 27.4 MB | 64 | 257 |
| dp2XGt en.git | 4.1 MB | 1 | 4.1 MB | 0 | 1 |
| 22sILT vi.git | 8.8 MB | 1 | 8.5 MB | 64 | 1,086 |
| 22sILT fr.git | 7.6 MB | 1 | 7.3 MB | 64 | 1,086 |

The 64-pin window deleted 159/160 (dp2XGt) and 1,019 (22sILT) pin refs. **In these surveyed stores only**, every
deleted commit is still stored, because their history happens to be linear and every pin in them is an ancestor
of the environment HEAD. This is an observation about the surveyed stores, not a property of the design: a
completed pin is **not** guaranteed to stay reachable through HEAD. After a receipt rollback, or for a side
commit, the pin ref is the only thing that keeps the commit, and deleting it lets the next
`repack -a -d` (no `-k`) drop the objects; `non-ancestor.md` demonstrates this (keep=0 loses p2 and p3). Deleting
pins therefore never bounded storage in a safe way: where it freed nothing it only removed recovery names,
and where it could free something it destroyed completed recovery points. Growth comes from environment
history itself: 219 vi saves logged a mean 8,797-byte payload each (dp2XGt `watcher-1.log`); native baselines
(bootstrap) are the large commits.

## 2. Ref lookup and repack against pins, on copies of real stores (deleted pins restored from evidence)

| Copy | Pins | refs/ on disk | `for-each-ref refs/mihr/` (n=30) | `show-ref --verify` one pin (n=30) | `rev-list --count --all` (n=5) | `repack -a -d --write-midx` (n=3) | size-pack |
|---|---|---|---|---|---|---|---|
| dp2XGt vi | 64 | 260 KiB | 20.7 ms | 17.7 ms | 24.3 ms | 156 ms | 34,574 KiB |
| | 223 (restored) | 896 KiB | 23.1 | 16.9 | 30.6 | 150 | 34,574 |
| | 223 + `pack-refs` | 0 (one `packed-refs`) | 20.0 | 18.2 | 18.8 | 163 | 34,574 |
| dp2XGt fr | 64 | 260 KiB | 16.0 | 17.6 | 19.1 | 125 | 27,371 |
| | 224 | 900 KiB | 24.0 | 17.4 | 21.8 | 149 | 27,371 |
| | 224 + `pack-refs` | 0 | 17.1 | 17.0 | 18.4 | 125 | 27,371 |
| 22sILT vi | 64 | 260 KiB | 18.7 | 19.5 | 21.1 | 113 | 8,514 |
| | 1,083 | 4,336 KiB | 40.2 | 18.0 | 46.5 | 171 | 8,514 |
| | 1,083 + `pack-refs` | 0 | 19.4 | 18.7 | 24.1 | 114 | 8,514 |

- Restoring pins adds **no pack bytes** (the commits are already stored).
- The cost of many pins is the **loose ref files**: one 4 KiB block per pin (1,083 pins = 4.3 MiB, half the
  pack) and listing time (for-each-ref ×2.1, rev-list ×2.2 at 1,083 pins). The code never packs refs
  (`gc.auto=0`, no `pack-refs`); Git's own `pack-refs --all` removes both costs (back to the 64-pin figures).
- Exact lookup of one pin (`show-ref --verify`, used by `verify_authoritative`/`verify_completed`) is flat.

## 3. Startup retain/maintain and runtime cost against pins (production code, disposable synthetic stores)

Stores built with `_history(store, native, N)` (one pinned authoritative commit per save, no in-session
compaction, so N+1 packs at the first start). `retain` = `environment_authority.retain(store, 'vi', {newest})`,
the LiveHTML startup call (keep None).

| N pins | Packs at first start | First start: retain+maintain | Next start (1 pack; n=5) | Forced `retain(minimum_packs=1)` (n=3) | `_pins()` (n=10) | `verify_authoritative` oldest / newest (n=10) | du before → after first start | refs/ |
|---|---|---|---|---|---|---|---|---|
| 64 | 65 (< 128: no repack) | 43 ms | 34 ms | 203 ms | 18.7 ms | 33 / 38 ms | 788 KiB → 788 | 260 KiB |
| 256 | 257 (repack) | 275 ms | 34 ms | 181 ms | 18.5 ms | 32 / 23 ms | 3,092 → 1,288 KiB | 1,028 KiB |
| 1,024 | 1,025 (repack) | 1,079 ms | 62 ms | 325 ms | 46.4 ms | 38 / 45 ms | 12,308 → 5,072 KiB | 4,100 KiB |
| 4,096 | 4,097 (repack) | 3,675 ms | 154 ms | 514 ms | 91.0 ms | 22 / 21 ms | 49,172 → 20,196 KiB | 16,388 KiB |

- No pin was deleted at any N (`pins_dropped 0`).
- The startup no-op path (shared lock, `_pins`, HEAD, pack and temporary check) grows with the loose-ref
  listing: 34 ms at ≤256 pins, 62 ms at 1,024, 154 ms at 4,096 (roughly linear above ~500 pins).
- Building 4,096 saves without compaction took 1,553 s (each Git process slows with the pack count), which
  is why in-session compaction exists; it is not a pin cost.
- The first-start cost is the repack of many packs (`collect_unreachable`), driven by the **pack count**, not
  the pins; in a real session in-session compaction keeps packs below 16 small packs (`COMPACT_PACKS`), so a
  real first start does not see 1,025 packs.
- In the synthetic stores the commits are tiny, so loose refs dominate the store (1,024 pins: 4.0 of 5.0 MiB).

## 4. Conclusions for step 7 (propose a policy only if measurements show a need)

1. In the measured stores only, deleting pin refs freed no object storage, because there every pin was an
   ancestor of HEAD. That does not hold in general: after a receipt rollback or for a side commit, a completed
   pin is held by its own ref alone (`non-ancestor.md`), so deleting it loses a completed recovery point.
   No measured need for a count/age retention policy, and the policy would be unsafe in the non-ancestor case.
2. The measured per-pin cost is loose ref files (4 KiB each, slower listings). Git's own `pack-refs` removes the
   ref-file overhead without deleting anything; it is a Git maintenance step, not a new mechanism. Packed refs do
   **not** bound object storage: every pinned commit, and all history, stays stored.
3. Disposable state that can be collected safely: `staging-*` refs, `tmp_pack_*`, `index/.<lang>.*.idx`,
   `.environment-pack-*`, `.mihr-init-*` (filesystem-inventory F-11). Pinned side commits from failed
   transactions are kept today; telling them apart from rollback-orphaned completed pins needs the receipt
   history (`non-ancestor.md`).
4. Storage growth is environment history (≈8.8 KB per save payload, plus native baselines), retained by HEAD
   (and, for completed pins off HEAD's history, by their pin refs); bounding it would mean rewriting or truncating history, which the owner has not
   authorised. Storage is therefore **not** bounded, as LEDGER P4 already states.
