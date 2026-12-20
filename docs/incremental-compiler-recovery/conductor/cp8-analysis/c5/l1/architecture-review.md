# CP8 C5 L1 — retention: architecture review (written before the code)

Base: 7c578d60f. Standards read: `.cursor/rules/architecture.mdc`, `development-discipline.mdc`, skills
`architecture-review`, `code-retirement`, `pre-commit-review`. Owner decisions implemented: 23:25 (option 2),
00:02, 00:05 (permanent retirement gate), 01:00, 02:03 §1 and §3; Conductor notes 00:08 RET-1, 02:15, 02:40.

## Problem

1. The count-based pin deletion (`EnvironmentGit.retain(keep=N)` → `_retire_pins`, `RETAINED_PINS`) is a
   mechanism the owner withdrew (23:25: never delete pin refs by count, age or environment version). Since
   202ff3c7a it has no production caller but still exists for 8 test call sites and
   `tests/conductor/maintenance_interrupt.py`. RET-1 removes it in the FIRST C5 retention commit.
2. Every pin is one loose ref file (4 KiB, slower listings: `measurements.md` §2–3); Git's own
   `pack-refs --all` removes that cost without deleting anything. It is to run under the existing
   maintenance owner at the startup maintenance point.
3. No permanent test covers a completed pin that is a non-ancestor of HEAD after a receipt rollback
   (`non-ancestor.md`).

Done when: no `keep`, `_retire_pins`, `RETAINED_PINS`, `PINS_DROPPED` remain in production or tests (except
historical evidence); startup maintenance packs refs and repacks; the non-ancestor test passes and fails in a
disposable worktree with a deleting retention planted; the retired names are in `RETIRED_SYMBOLS`.

## Existing implementation(s) found

- Pin refs: written by `EnvironmentGit._commit(retain=True)` and `EnvironmentGit.retain_revision`; deleted only
  by `_retire_pins` (to be removed) and moved aside by `_set_aside_history` (kept).
- Object-store maintenance: `MihrRepository` is the declared sole owner (MIHR-REPOSITORY §9.2):
  `compact`, `merge_small_packs`, `refresh_pack_index`, `remove_stale_temporaries`, `collect_unreachable`.
  No existing code runs `pack-refs` (searched tools/, build_files/, tests/; only the measurement tool
  `tests/conductor/git_growth.py` runs it as a lane).
- Git commands: `git_commands.run_git` via `MihrRepository._git` (one owner, reused).
- Locks: `MihrRepository.locked` / `maintenance` (reused, no new lock).
- Directory durability: `private_git.fsync_path` (reused).

## Authoritative owner

- Startup retention policy: `EnvironmentGit.retain` (environment authority's startup call
  `environment_authority.retain`). After the change its policy is only: verify the protected commits are
  retained, then ask the repository to maintain itself.
- Ref packing: `MihrRepository.pack_refs` (new method on the existing owner; Git's own command).
- Repack + temporary-pack removal: `MihrRepository.collect_unreachable` (unchanged behaviour).

## Callers / consumers (every consumer checked, not only static imports)

| Consumer | Kind | Effect |
|---|---|---|
| `environment_authority.retain` (startup, from `bootstrap(startup=True)`) | production, only caller | calls `store.retain(protected)`; unchanged call, docstring corrected |
| `tests/translations/test_environment_git_retention.py` (6 call sites with `keep`) | tests | rewritten for the preserving maintenance |
| `tests/translations/test_environment_git_compaction.py:56` | test | `keep=4` dropped |
| `tests/translations/test_mihr_partial_pins.py:209` | test | `keep=0` dropped |
| `tests/translations/test_environment_git_startup.py:133` | test (monkeypatch keep=1) | rewritten: every pin kept |
| `tests/conductor/maintenance_interrupt.py` | qualification tool, run by `tests/conductor/soak.sh:94`, `reviewer-pack/scripts/run-smoke.sh:13` | `--keep` removed; final check becomes "every pin before is still a ref" |
| `docs/.../c5/inventory/scripts/non_ancestor_demo.py`, `measure_startup.py` | historical evidence scripts | left unchanged (evidence of the withdrawn mechanism; not executable code paths) |
| Sphinx hooks / `setup()` / `app.connect` | none touch retention (grep `retain` in build_files/: none) | — |
| Makefile / shell | `soak.sh`, `run-smoke.sh` call `maintenance_interrupt.py` without `--keep` | no change needed |
| Dynamic lookups (`getattr`, importlib) of `retain`, `_retire_pins`, `RETAINED_PINS` | none found | — |
| Log parsers of the retention report (`pins_before`, `pins_dropped`) | grep: only `environment_git.py` and the retention tests; docs evidence only | report keys change: `pins_before` → `pins`, `pins_dropped` removed, `loose_refs_packed` added |

New imports: none. Direction unchanged (translations.environment_git → translations.mihr_repository, existing
edge). SCC count unchanged (no import added or removed).

## Persisted format change

- No new file format. Git's own `packed-refs` file appears in `mihr.git` (Git's native ref storage; every Git
  command and every ref reader in the code uses `for-each-ref`/`show-ref`/`update-ref`, which read both).
  Checked consumers that read ref files from disk: `EnvironmentGit._sync_refs` (guards `exists()`),
  `_commit`/`retain_revision` fsync the ref's directory right after `update-ref` recreated it,
  `_check_layout` (`refs`, `refs/heads` folders: Git keeps them), `salvage` (`for-each-ref`). Test-only reader:
  `tests/conductor/git_growth.py` (counts loose refs on purpose).
- Compatibility: old stores have only loose refs; the first startup packs them. Rollback to older code: older
  code reads packed refs through Git, so it still works (no format only the new code understands).
- Retention report (log JSON) keys change; no reader outside tests.

## Concurrency / recovery impact

> **Correction (review L1-S4, after the code).** The design below first placed `pack_refs` under the shared
> `maintenance()` lock. The implementation takes the **exclusive** repository lock (checked first under the
> shared lock), because removing a left `packed-refs.lock` is unsafe beside writers. After review L1-S2 that
> removal also requires the lock to be older than `GIT_TIMEOUT_SECONDS`, and a younger lock skips packing for
> that start without raising. The paragraphs below are kept as written before the code.

- `pack_refs` runs under `MihrRepository.maintenance()` (shared repository lock + the single maintenance
  lock), like `merge_small_packs`. Git's `pack-refs` is safe beside writers: it takes `packed-refs.lock`, and
  prunes a loose ref only through a ref transaction that checks the ref still has the packed value; a
  concurrent `update-ref` deleting a packed ref waits on `packed-refs.lock` (`core.packedRefsTimeout`).
- Crash ordering: Git writes `packed-refs` (fsynced, `core.fsync=all`) and renames it, then unlinks the loose
  refs; Git does not sync the directory. A power loss could persist the unlinks and not the rename. To make the
  packed copy durable before any loose ref is removed, `pack_refs` runs `pack-refs --all --no-prune`, syncs the
  repository directory, then `pack-refs --all` (prune). A crash at any point leaves each ref either loose or in a
  durable `packed-refs` with the same value.
- Process kill (SIGKILL) during `pack-refs`: Git's lock files (`packed-refs.lock`, `<ref>.lock`) remain; Git
  refuses later updates while they exist. Existing handling: none for `packed-refs.lock`. This is a new
  failure surface; the new interruption test kills inside both `pack-refs` calls and checks the next startup.
  If a stale `packed-refs.lock` blocks the next run, the fix belongs to the same owner (under the maintenance
  lock no Git process of ours runs `pack-refs`, so a `packed-refs.lock` held then is stale only if no other
  writer deletes refs; to be settled by the test, not assumed).
- Repack (`collect_unreachable`, exclusive lock) unchanged; it now runs after `pack_refs`.
- Recovery: nothing deleted; protected-commit refusal kept (`ValueError ... not retained`).

## Configuration

New switch: none. `RETAINED_PINS` (a constant, not a switch) is removed. `RETENTION_PACKS` (repack threshold)
unchanged. No threshold for `pack-refs`: it runs whenever any loose ref file exists (no magic number).

## New concepts and why each is necessary

- `MihrRepository.pack_refs()` — the maintenance owner is the only component that may rewrite repository-wide
  storage (§9.2); `pack-refs` is repository-wide (all build roots, all languages, `refs/sources`). No existing
  method packs refs. Not a forwarder: it decides whether there is work (loose ref files), orders the durable
  write, syncs, and reports.
- `MaintenanceMetric.LOOSE_REFS_PACKED` — report field of the new step, in the existing metric enum.
- `RetentionMetric.PINS` replaces `PINS_BEFORE` (no "before" when nothing is dropped); `PINS_DROPPED` removed.
- Removed: `RETAINED_PINS`, `_retire_pins`, the `keep` parameter, `_retention_needed`'s keep branch,
  `RetentionMetric.PINS_DROPPED`, `maintenance_interrupt.py --keep`.

## Tests

Existing: `test_environment_git_retention.py` (thresholds, keep window, side commits, refusal, SIGKILL at three
boundaries, temporary packs, migration, corruption, startup keeps every pin), `test_environment_git_compaction.py`,
`test_mihr_partial_pins.py`, `test_environment_git_startup.py`.

Transfer (behaviour, not code):
| Old test | Behaviour | New form |
|---|---|---|
| `test_nothing_happens_below_the_thresholds` | no work below thresholds | kept; also: no loose refs → no work (refs packed first) |
| `test_keeps_newest_pins_protected_receipt_and_head` | count window (retired) | becomes `test_maintenance_keeps_every_pin_packs_refs_and_repacks`: every pin kept, refs packed, one pack, fsck, midx verify |
| `test_unreachable_side_commits_are_removed` | relied on deleting pin refs | retired behaviour (pins are never deleted, so a pinned side commit is kept); the part that survives — an UNPINNED unreachable object is collected — is kept with an unreferenced commit |
| `test_refuses_to_drop_an_unretained_protected_commit` | refusal | kept without `keep` |
| `test_interrupted_retention_keeps_the_protected_and_newest_commits` (3 boundaries) | SIGKILL safety | boundaries become: during `pack-refs --no-prune`, after it, during prune `pack-refs`, before and after repack; every pin exact after kill and after the next startup |
| `test_temporary_pack_files_of_an_interrupted_repack_are_removed` | tmp pack removal | kept without `keep` |
| `test_startup_retention_keeps_every_completed_pin` | no pin deleted at startup | kept; adds: refs packed (no loose pin files) |
| `test_startup_retention_keeps_the_base_of_an_edit_pin` (startup) | base pin kept | every pin kept (middle no longer dropped) |
| new | non-ancestor completed pins survive maintenance after a receipt rollback (`non-ancestor.md`) | `test_completed_pins_off_head_survive_maintenance_after_a_receipt_rollback` |

Negative controls (disposable detached worktree, named in the pre-commit record): plant a pin-deleting step in
`retain` → the non-ancestor test and the every-pin test fail; remove the `--no-prune` durability step → the
ordering test fails; remove `pack_refs` call → the packed-refs assertions fail.

## Blockers

None. The only open point (a stale `packed-refs.lock` after SIGKILL) is settled by the interruption test.
