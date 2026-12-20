# Independent review: CP8 C5 L1 (retention without pin deletion, Git `pack-refs`)

Scope:    uncommitted patch `cp8/c5l/L1/patch.patch` (sha1 a25e5300…), 12 files (`files.txt`), applied on
          HEAD 70e7c3016 in the disposable detached worktree `cp8/c5l1-review/wt`
Standards read: `.cursor/rules/architecture.mdc`, `development-discipline.mdc`; skills `independent-review`,
          `pre-commit-review` §3a, `code-retirement`, robustness (locks and exceptions); owner §Q addenda
          23:25, 00:02 and 02:03 in `tests/project_files/CONDUCTOR-RESUME-PROGRAM.md`; C5 inventory
          `non-ancestor.md`.
Method:   read the whole diff, plus the unchanged code it relies on (`MihrRepository.locked`,
          `stale_temporaries`, `remove_stale_temporaries`, `collect_unreachable`; `EnvironmentGit._locked`,
          `_commit`, `_set_aside_history`, `_sync_refs`, `retain_revision`; `environment_authority.bootstrap`
          and `retain`; watcher startup loop; `git_commands.GIT_CONFIG`). Repository-wide greps for every
          retired name and every `update-ref -d`, `repack` and `prune` path. Own experiments and mutants
          (scripts in `cp8/c5l1-review/exp/`), the full suite, and a same-hour HEAD versus patch timing.
          None of the author's scripts was reused as proof.

## Verdict: ACCEPT AFTER FIXES

No blocking finding. Count-based deletion is gone from production, tests and tooling. No path deletes a completed
pin ref any more. The non-ancestor test has teeth. Pack-refs is correct under the exclusive lock, including when
several languages run at once. The fixes below are about test coverage of the lock rule, accurate records and
claims, and documentation. None of them changes behaviour. All of them should be done before the commit or in
the same commit.

## Findings

| id | severity | file:function | problem | evidence |
|---|---|---|---|---|
| L1-S1 | should-fix | `mihr_repository.py:MihrRepository.pack_refs` | No test enforces the exclusive lock. That lock is the only thing that makes removing a stale `packed-refs.lock` safe. | Mutant R1 (`locked(exclusive=True)` → `locked()`): SURVIVED, 61 passed across retention, startup, compaction, partial-pin and environment-git tests. Add a test in which a writer holds the shared lock, `pack_refs` waits, and a `packed-refs.lock` held by a writer is left alone (protection-off control: R1). |
| L1-S2 | should-fix | `pack_refs`, stale-lock rule | The ownership and liveness rule is not the strongest rule the codebase already has. `stale_temporaries` adds an age guard (> `GIT_TIMEOUT_SECONDS`) even under the exclusive lock. `pack_refs` follows the age-free rule of `collect_unreachable` and the index lock. The claim "under the exclusive lock no Git process of ours runs" does not cover a Git child orphaned when its Python parent alone is SIGKILLed: the parent's `flock` is released, but the child still holds `packed-refs.lock`. It also does not cover an external Git command on the store. Deleting a live lock could let two writers race on `packed-refs`. The window is milliseconds and a restart takes longer, so the risk is small. | Code reading. `pre-commit-review.md` row 23 says this is "the same ownership + liveness rule as … temporary-pack removal"; that is true only for `collect_unreachable`, not for `stale_temporaries`. Either record the limitation in the `pack_refs` docstring and MIHR-REPOSITORY §9.2, or skip packing (return 0) while a young `packed-refs.lock` exists. Do not raise: a failed `pack-refs` fails an authoritative startup through `report_bootstrap_failure`. |
| L1-S3 | should-fix | measurements (`measure-pack-refs.jsonl`, `pre-commit-review.md` "+44 ms") | The claimed cost is understated, and it is on the startup critical path. The author compared a patched no-op with a patched after-save run, using `store.retain` alone. My same-hour HEAD-versus-patch run of the real startup call `environment_authority.retain` (64 pins, n = 15 per arm, two alternating rounds) measured: after one save, HEAD median 51.8 / 44.3 ms against the patch's 168.5 / 114.3 ms (p90 204.9 / 122.1 ms), so +62 to +117 ms per language. No-op starts were unchanged (49.6 / 45.1 against 55.7 / 34.4 ms). `bootstrap` runs once per language, one language after another, on the coordinator thread before serving starts (`watcher.py:256-258`), and the exclusive lock also waits for writers of other sessions sharing the repository (not measured). About 0.1 s per language is acceptable next to a multi-second startup, but the record must state the corrected numbers and that the cost is on the critical path. | `cp8/c5l1-review/exp/measure.py`; the outputs are in the report below. The machine was shared with other agents, so the two rounds differ. |
| L1-S4 | should-fix | `architecture-review.md` §Concurrency | The architecture record says `pack_refs` runs under `MihrRepository.maintenance()` (shared lock plus maintenance lock). The code uses the exclusive lock. The pre-commit record describes the exclusive lock, but the architecture record was never corrected or marked as a deviation. The exclusive lock is the right choice, because the stale-lock removal is unsafe beside writers. | `architecture-review.md` lines 76-79 against the `pack_refs` code. |
| L1-S5 | should-fix | `mihr_repository.py:collect_unreachable` docstring; `docs/incremental-compiler-recovery/environment-git-authoritative.md:19` | Two inaccurate statements. (a) The new docstring says repack drops "failed transactions, staging". It does not: a staging ref left by a killed process, and the pin of a transaction whose receipt was never written, both keep their objects. The experiment showed a left-over `staging-*` ref packed and kept. Only objects no ref reaches are dropped, as the `retain` docstring and MIHR-REPOSITORY say correctly. (b) The authoritative-Git design doc still says "Startup maintenance only refreshes the Git multi-pack lookup table. It performs no pruning." Startup now packs refs and, at the threshold, runs `repack -a -d`. That doc was already stale before L1 and L1 moves it further from the code. | Experiment exp1: `staging kept packed True`. |
| L1-N1 | note | owner "distinguish completed recovery points from disposable transaction artefacts" | L1 makes that distinction only at the object level: unreferenced objects are collected (R3 killed). At the ref level it keeps everything, and that is correct. A failed-transaction pin has the same shape as a rolled-back completed pin (both are pin refs off HEAD's history, `non-ancestor.md`), and the owner forbids inferring completion from reachability. Left-over `staging-<uuid>` refs can be told apart by name and are disposable, but they now live in `packed-refs` for good. Their cleanup belongs to the 02:03 §3 lifecycle item ("abandoned staging … through the existing … maintenance owners"); record it as open there. | Experiment exp1. |
| L1-N2 | note | `pack_refs` durability | The argument holds. Git syncs `packed-refs.lock` before renaming it (`core.fsync=all`; Git uses F_FULLFSYNC on macOS). The directory sync then makes the first rename durable. The second run writes identical contents, because nothing can change refs under the exclusive lock. If its rename is lost, the durable first copy remains. A lost unlink leaves a loose file with the same value as its packed entry. This cannot be tested without a power-loss rig (LEDGER P6). Mutant R2 (directory sync removed) survives, and the author's M4 control kills only because the hooked step no longer exists, not because durability is tested. The records should not present M4 as a durability proof. A related, older gap that L1 makes visible: `_set_aside_history` now rewrites `packed-refs` when it deletes packed refs, and `_sync_refs` does not sync the repository directory. After a power loss the moved refs could come back under their old names. That would be detected and set aside again, so nothing is lost. | R2: SURVIVED. |
| L1-N3 | note | `pack_refs` and `_loose_refs` | Any non-ref file under `refs/` (a symbolic or broken ref, `.DS_Store`) counts as loose for ever. Every startup then takes the exclusive lock, runs two `pack-refs` and reports `loose_refs_packed: 1`. | exp1: `.DS_Store` gives `{loose_refs_packed: 1}` on two starts in a row. |
| L1-N4 | note | shared-lock pre-check | The check works: a no-op start does not take the exclusive lock, and the second language finds nothing to do. But every save leaves at least two loose refs (pin and HEAD), so in practice every start after a session takes the exclusive lock. No test covers the pre-check (R6 survives; it only affects performance). | R6: SURVIVED. |
| L1-N5 | note | interruption evidence | The 5 deterministic kill points sit between Git commands: after the `--no-prune` run, before and after the pruning run, before and after repack. A kill inside `pack-refs` is covered only by a lock file the test writes itself, and by the time-based tool, whose 0.5 row on vi killed during `pack-refs`; all 7 kills passed fsck, kept the exact pin, kept all 41 pins and recovered identical state. The trivial points (before the first `pack-refs`, between unlinking the stale lock and running `pack-refs`) need no test. No material kill point is missing. The `maintenance_interrupt` run used a synthetic 40-pin fixture with a rollback branch, not copies of the soak stores, and only vi. The interrupt and measurement evidence is only in the volatile scratchpad and is not in `files.txt`; commit it with the record. | `maint/maintenance-interrupt.json` |
| L1-N6 | note | `REPEAT-JSON.md` | "it packs loose refs …, repacks and removes temporary pack files" reads as if every start repacks. A repack happens only at `RETENTION_PACKS` or when temporary packs exist. MIHR-REPOSITORY §9.2 says this correctly. | |
| L1-N7 | note | `test_architecture.py` | `RETIRED_SYMBOLS` has 19 entries, matching the floor of 19. The qualified `translations.environment_git::keep` works (A1 killed), and `RETAINED_PINS` works (A2 killed). The documented limitation is acceptable: a `keep=` keyword in another module's call is not caught statically, but it raises `TypeError` at run time, and the behavioural tests catch any deletion whatever its name (author's M1; my R5). The change to `test_h_a_qualified_entry_whose_module_is_gone_fails` now checks every qualified key, so it is stronger, not weaker. `PINS_BEFORE` was renamed to `PINS` and not retired, which is fine. | A1 and A2: KILLED |

## Verified points (brief items)

1. **Count deletion is gone.** No `keep=`, `_retire_pins`, `RETAINED_PINS`, `PINS_DROPPED`, `pins_dropped` or
   `--keep` remains in `tools/`, `build_files/`, `tests/` (except the planted strings in the architecture
   negative control), the Makefile, `soak.sh` or `run-smoke.sh`. The only remaining hits are historical
   evidence (`reviewer-pack/data/*/maintenance-interrupt.json`, CHECKPOINT-2), which must be preserved.
   Every remaining `update-ref -d` was checked:
   - `_commit` deletes only its own staging ref;
   - `_set_aside_history` renames to `refs/damaged/…` and never deletes;
   - tests delete refs only to set up their scenarios.

   `collect_unreachable` is `repack -a -d` without `-k`, and drops only objects that no ref reaches:
   - pins, `refs/damaged/*`, `refs/sources/*` and staging refs are all refs, so they survive;
   - there are no reflogs (`core.logAllRefUpdates=false`);
   - `salvage` and the legacy migration keep set-aside copies.

   Mutant R5 (a policy that deletes pins off HEAD's history) is killed by the new permanent test.
2. **`pack_refs` correctness.**
   - **Locking:** the shared-lock check is followed by a recount under the exclusive lock, so there is no
     race between the check and the work.
   - **Concurrency:** vi made 60 saves while fr maintenance ran 50 times in two processes on the shared
     store, 25 of them forcing repacks. No pin was missing, every vi and fr pin verified, fsck was clean and
     no `packed-refs.lock` was left (exp2).
   - **Namespaces:** `refs/environment/*` (HEAD refs), `refs/mihr/*` (pins and staging) and every other
     namespace are packed. The symbolic `HEAD → refs/heads/sources` is untouched. `refs/heads`, `refs/mihr`
     and `refs/environment` survive the pruning, so `_check_layout` still passes.
   - **Readers:** every code reader of refs goes through Git, so reading from `packed-refs` works.
3. **Interruption:** see L1-N5.
4. **Tests.**
   - **The non-ancestor case is real.** Deleting the p2 and p3 pin refs and running maintenance makes both
     commits disappear (exp1: `teeth: p2 exists False p3 exists False`), so only their pins hold them.
   - **The side-commit change is right.** A pinned side commit cannot be told apart from a completed
     rolled-back pin, so keeping it is required.
   - **Collection is still tested:** R3 (`-k`) is killed by `test_unreachable_objects_are_removed`.
   - **The refusal order is tested:** R4 is killed.
5. **Retired symbols:** see L1-N7.
6. **Docs.** LEDGER P4, MIHR-REPOSITORY and REPEAT-JSON make no bounded-storage claim; each says explicitly
   that storage is not bounded. For accuracy, see L1-S5 and L1-N6.
7. **Measurements:** see L1-S3.
8. **Full suite** in the review worktree, using the exact command from the brief:
   **1532 passed, 2 skipped, 48 subtests passed in 429.80 s, exit 0; 1534 collected**. This matches the
   author. The 2 skips are the opt-in integration matrix and the re-wrap test. The output is in
   `cp8/c5l1-review/full.txt`.

## Mutant results (`cp8/c5l1-review/mutants.txt`; the worktree diff equals the patch afterwards, sha1 a25e5300…)

```
R1 pack_refs under the shared lock ............................ SURVIVED  (L1-S1)
R2 no directory sync between the two pack-refs runs ........... SURVIVED  (L1-N2, untestable here)
R3 collect_unreachable keeps unreachable objects (-k) ......... KILLED    test_unreachable_objects_are_removed
R4 refs packed before the protected-commit refusal ............ KILLED    test_refuses_to_maintain_with_an_unretained_protected_commit
R5 delete pins that are not ancestors of HEAD ................. KILLED    non-ancestor test + unreachable test
R6 shared-lock pre-check removed .............................. SURVIVED  (L1-N4, performance only)
A1 keep parameter back ........................................ KILLED    test_h_retired_symbols
A2 RETAINED_PINS back ......................................... KILLED    test_h_retired_symbols
```

## Timing (same hour, alternating, `environment_authority.retain`, 64 pins, n = 15 each)

```
HEAD : noop median 49.6 p90 65.4 | after one save median 51.8 p90 65.8
patch: noop median 55.7 p90 135.9 | after one save median 168.5 p90 204.9
HEAD : noop median 45.1 p90 53.4 | after one save median 44.3 p90 57.4
patch: noop median 34.4 p90 39.3 | after one save median 114.3 p90 122.1
```

## Conflicts or blockers

None. The owner decisions (23:25, 00:02, 02:03 §1) are met: no count-based or age-based deletion; the
mechanism is removed entirely; `pack-refs` runs under the existing maintenance owner; the permanent
non-ancestor test is present; and storage is not claimed to be bounded.
