# CP8 C5 L1 — retention: pre-commit review

Base: ecf66bb89 (7c578d60f + the Conductor's RET-5 commit, which touches only `tests/translations/test_mihr_markers.py`).
Architecture review: `architecture-review.md` (written before the code; S4 correction marked in place). Auditor round 45
(R45-1, R45-2) addressed. Independent review `cp8/review-c5l1.md` (ACCEPT AFTER FIXES): S1–S5 and the notes
N2, N3, N5, N6 resolved in this revision (table at the end).

## Files (explicit paths; nothing else staged)

See `files.txt`. Not touched: `manual/getting_started/configuration/defaults.rst`,
`tests/po_copies/20261218_blender-manual-manual-vi.po`, `tests/po_db`, `.cursor`, `build-managed/`,
`en-manual/quarantine-20261220`, the C3f worktree.

## §2 addition inventory

| Kind | Item | Why necessary | Why existing code cannot provide it |
|---|---|---|---|
| Function | `MihrRepository.pack_refs` | owner 02:03: adopt Git `pack-refs` under the maintenance owner; the per-pin cost is one loose ref file (measured) | no existing method packs refs; `MihrRepository` is the sole owner of repository-wide storage rewrites (MIHR-REPOSITORY §9.2). Not a forwarder: decides whether there is work, removes a stale `packed-refs.lock` under the exclusive lock, orders the durable write, reports |
| Function | `MihrRepository._loose_refs` | the work check (shared lock) and the report count; only ref-shaped files (regular, not dot-named, not `.lock`, content one object id), so a stray `.DS_Store` or a symbolic ref does not force the exclusive lock on every start | none lists ref files on disk (Git's `for-each-ref` cannot tell loose from packed) |
| Constants | `_REFS_FOLDER`, `_PACKED_REFS_LOCK` (module-private) | named values (no magic strings) | — |
| Enum member | `MaintenanceMetric.LOOSE_REFS_PACKED` | report field of the new step, in the existing enum | — |
| Enum member | `RetentionMetric.PINS` (replaces `PINS_BEFORE`) | with no deletion, "before" is wrong | — |
| Persisted | Git's own `packed-refs` in `mihr.git` | Git native storage; readers all use Git commands | no new format; older code reads it through Git (rollback-safe) |
| Recovery mechanism | `pack-refs --no-prune` → `fsync(repo dir)` → `pack-refs` | packed copy durable before any loose ref is removed | Git does not sync the directory entry of its rename |
| Recovery mechanism | left `packed-refs.lock` removal under the exclusive repository lock, only when older than `GIT_TIMEOUT_SECONDS`; a younger one skips packing for that start without raising | a SIGKILL inside `pack-refs` leaves it and Git then refuses every later `pack-refs` and every deletion of a packed ref | the rule of `MihrRepository.stale_temporaries` (exclusive lock plus age); the exclusive lock alone does not cover a Git child orphaned when only its Python parent was killed, nor an outside Git command (review L1-S2) |
| Recovery mechanism | `fsync(repo dir)` after `_set_aside_history` | deleting a packed ref rewrites `packed-refs` (review L1-N2) | `_sync_refs` syncs only the HEAD and pin folders |
| Tests | `test_maintenance_keeps_every_pin_packs_refs_and_repacks`, `test_unreachable_objects_are_removed`, `test_completed_pins_off_head_survive_maintenance_after_a_receipt_rollback`, `test_refuses_to_maintain_with_an_unretained_protected_commit`, `test_interrupted_maintenance_keeps_every_pin` (5 kill points), `test_a_packed_refs_lock_left_by_a_killed_process_is_removed`, `test_a_young_packed_refs_lock_skips_packing_without_failing`, `test_packing_waits_for_writers_and_leaves_their_lock_alone`, `test_files_that_are_not_refs_do_not_force_packing`, `test_h_the_count_based_pin_deletion_cannot_come_back` | transferred or new coverage | — |
| Switch | none | | |
| Internal dependency | none (no import added or removed) | | |

SCC count (§7): unchanged — no import line added or removed in production (`git diff -U0 -- tools | grep import` empty).

## §3a code-retirement assessment

```
Introduced:   MihrRepository.pack_refs (+ _loose_refs), MaintenanceMetric.LOOSE_REFS_PACKED, RetentionMetric.PINS;
              permanent tests: non-ancestor survival, every-pin maintenance, 5-point interrupted maintenance,
              stale packed-refs.lock, unpinned-unreachable collection, retired-symbol negative control.
Superseded:   count-based pin deletion (owner 23:25, RET-1).
Removed:      EnvironmentGit.retain(keep=...), EnvironmentGit._retire_pins, RETAINED_PINS,
              RetentionMetric.PINS_DROPPED, RetentionMetric.PINS_BEFORE (renamed PINS), _retention_needed's keep
              branch, maintenance_interrupt.py --keep and its keep-bounded pass criterion; 8 test call sites.
              Added to RETIRED_SYMBOLS: _retire_pins, RETAINED_PINS, PINS_DROPPED,
              translations.environment_git::keep (floor 15 -> 19).
Remains, and why: maintenance_interrupt.py (reusable qualification tool, run by soak.sh and run-smoke.sh; now
              checks every pin survives); RETENTION_PACKS (repack threshold, unchanged); collect_unreachable and
              temporary-pack removal (owner: keep repacking); historical evidence scripts in
              cp8-analysis/c5/inventory/scripts (non_ancestor_demo.py, measure_startup.py) that call keep= —
              evidence of the withdrawn mechanism, not executable project code.
Temporary or experimental code remaining: none.
Permanent behavioural coverage preserved: yes. Interruption safety (3 boundaries -> 5, incl. both pack-refs runs),
              protected-commit refusal, temporary-pack removal, startup-keeps-every-pin, edit-pin base (now every
              pin) all kept; test_keeps_newest_pins... (count window) retired with its behaviour and replaced by the
              every-pin test; test_unreachable_side_commits_are_removed relied on deleting a pin ref: its surviving
              behaviour (objects no ref reaches are collected) is kept with an unreferenced packed commit, and the
              pinned side commit is now asserted KEPT.
Unnecessary complexity or duplication: none.
```

Known limit of check h (R45-2): `keep` is retired in `translations.environment_git` only (parameter, keyword,
name there, or an import of it). A `keep=` keyword passed by a caller in another module is not caught by check h;
`EnvironmentGit.retain` would reject it with `TypeError` at run time.

## §4 validation

- Architecture checks: `tests/architecture/test_architecture.py` 39 passed (includes the new check-h negative
  control). One existing negative control (`test_h_a_qualified_entry_whose_module_is_gone_fails`) asserted exactly
  one qualified entry; generalized to every qualified entry (it still fails if any qualified owner is missing).
- Focused: retention (22), compaction, partial pins, startup, environment_git and architecture: 103 passed.
- Static: py_compile clean; pyflakes clean on all changed files except pre-existing fixture-import notices in
  `test_mihr_partial_pins.py` (pytest fixture pattern, unchanged by this patch); pylint -E clean.
- Negative controls, disposable detached worktree `$S/cp8/c5l/L1/negwt` (ecf66bb89 + patch; removed afterwards),
  `negative-controls.txt`:
  M1 retain deletes every unprotected pin (count deletion back) -> 4/4 KILLED (incl. the non-ancestor test);
  M2 no pack_refs -> 3/3 KILLED; M3 a stale packed-refs.lock never removed -> KILLED; M5 protected refusal
  removed -> KILLED; R1 pack_refs under the shared lock -> KILLED (`test_packing_waits_for_writers_and_leaves_
  their_lock_alone`); S2 no age guard -> KILLED (`test_a_young_packed_refs_lock_skips_packing_without_failing`);
  N3 every file under refs/ counts -> KILLED (`test_files_that_are_not_refs_do_not_force_packing`);
  restored: 22 passed. Second run in a fresh disposable worktree `$S/cp8/c5l/L1/negwt` (70e7c3016 + patch,
  removed with `git worktree remove`).
  **Durability is argued, not tested.** The directory syncs (between the two `pack-refs` runs, and after
  `_set_aside_history`) cannot be checked without a power-loss rig (LEDGER P6); the reviewer's R2 survives.
  The earlier M4 control (single `pack-refs`) is withdrawn: it failed only because the hooked kill point no
  longer existed, not because durability was tested.
- Interrupted maintenance on a real store layout: `maintenance_interrupt.py` (new version) on a disposable
  fixture store (41 pins incl. a rollback branch, 42 packs; `maint_fixture.py`), 7 SIGKILLs at 30–95 % of the
  reference run (4 inside pack-refs/repack): every pin kept (41/41), fsck clean, recovered environment identical,
  completion leaves 1 pack. `maint/maintenance-interrupt.json`. The c3q soak stores could not be used: their
  checkout (`c3q/rm`) no longer exists and the store key depends on its file identity (originals read only;
  digest unchanged). Tool fix found on the way: `os.killpg` raises `PermissionError` on macOS when the group
  leader has just exited; now tolerated only when the process has exited.
- Cost of pack-refs. **Authoritative figure (independent review, same hour, HEAD against the patch, the real
  startup call `environment_authority.retain`, 64 pins, n = 15 per arm, two alternating rounds, shared
  machine): +62 to +117 ms per language on the startup critical path after one save** (HEAD median 51.8 / 44.3
  ms, patch 168.5 / 114.3 ms; p90 204.9 / 122.1 ms). No-op starts are unchanged (HEAD 49.6 / 45.1, patch
  55.7 / 34.4 ms). `bootstrap` runs once per language, one after another, on the coordinator thread before
  serving starts, and the exclusive lock also waits for writers of other sessions sharing the repository (not
  measured). My earlier "+44 ms" (patched no-op against patched after-save, `store.retain` alone, n = 1) is
  withdrawn. One-time first start that packs N loose refs (`evidence/measure-pack-refs.jsonl`, synthetic,
  indicative): 77 ms (64 pins), 128 ms (256), 342 ms (1,024); pin listing loose -> packed: 9.2 -> 8.6,
  11.8 -> 8.6, 23.1 -> 10.1 ms (n = 10).
- Full suite: `full.txt` (command and collected count inside). The checkout also held L2's uncommitted test-tool
  change (3 files disjoint from L1), so this run covers L1 + L2; the exact-commit run belongs to the Conductor.

## §5 independent review

`cp8/review-c5l1.md`: ACCEPT AFTER FIXES, no blocking finding. Resolution:

| id | Resolution |
|---|---|
| S1 | `test_packing_waits_for_writers_and_leaves_their_lock_alone`; R1 KILLED (disposable worktree above) |
| S2 | age guard (`GIT_TIMEOUT_SECONDS`, rule of `stale_temporaries`); a younger lock returns 0, no raise; tests for old (removed) and young (left, no packing, pins verify) locks; S2-off mutant KILLED |
| S3 | the reviewer's same-hour figures in this record, the `pack_refs` docstring, MIHR-REPOSITORY §9.2 and LEDGER P4; +44 ms withdrawn |
| S4 | correction note in `architecture-review.md` §Concurrency |
| S5 | `collect_unreachable` docstring (left staging refs and failed-transaction pins keep their objects); `environment-git-authoritative.md` startup-maintenance paragraph rewritten (also its stale "separate private repository" sentence) |
| N1 | left `staging-*` refs (now kept in `packed-refs`): open, owned by the L3 single sweeper |
| N2 | `fsync(repo dir)` after `_set_aside_history`; durability stated as argued, not tested; M4 withdrawn |
| N3 | `_loose_refs` counts only ref-shaped files; test with `.DS_Store` and a symbolic ref; mutant KILLED |
| N4 | performance only; no test (as the reviewer notes) |
| N5 | evidence copied into `evidence/` (interrupt JSON and log, fixture and measurement scripts, measurements, negative controls) |
| N6 | REPEAT-JSON: repack only at the threshold or with temporary packs |
| N7 | no action |
