# Retention step 3: can a completed pin be a non-ancestor of every kept ref?

**Yes.** The code allows it, and a repack after the pin ref is deleted loses the commit. It has not happened in
any surveyed store (every surveyed pin is an ancestor of a later pin or of HEAD, `mihr-git-inventory.md` §4),
and with `RETAINED_PINS = None` (202ff3c7a) no completed pin ref is deleted, so nothing is lost today.

## Code path

1. `EnvironmentGit.commit_authoritative(pin, …)` takes `parent = pin['revision']` (the **receipt** pin), not
   HEAD, and moves HEAD from its current value to the new commit (`_publish(revision, expected_head)`).
2. Whenever the receipt names an older pin than HEAD's history, the commits after that pin leave HEAD's
   history. This happens:
   - after a failed transaction (commit made, receipt not written): the side commit is a temporary
     transaction, correctly collectable (`test_unreachable_side_commits_are_removed`);
   - after the receipt is **rolled back** to an older completed pin while the private store, which lives
     outside the build root, keeps the newer history: restoring a build-root snapshot
     (`tests/conductor/upgrade_rollback_rehearsal.sh`, the soak's `receipts-before-rollback/` +
     `native-rollback.log`, the C4p-4 item-2 rollback). The later pins were completed recovery points, and
     each is then retained only by its own `pin-<sha>` ref.
3. `retain(keep=int)` → `_retire_pins` deletes pin refs by count (ordered by manifest generation, so a
   rolled-back branch can even outrank the live one); then `MihrRepository.collect_unreachable` runs
   `git repack -a -d` **without `-k`/`--cruft`**, which drops every packed object no ref reaches. No reflog
   exists (`core.logAllRefUpdates=false`), so nothing else protects them.
4. Other refs do not cover the gap: `refs/sources/*` are source snapshots (another history), `protected`
   covers only the current receipt and completed pins, `refs/damaged/*` only set-aside histories.

## Demonstration (disposable, existing test helpers)

`scripts/non_ancestor_demo.py`, output `non-ancestor-demo.txt`: `_history(store, native, 3)` makes completed
pins p1→p2→p3; the receipt is rolled back to p1 and the next save commits from it.

| keep | pin refs dropped | p2, p3 after `repack -a -d` |
|---|---|---|
| None (production since 202ff3c7a) | 0 | both exist |
| 1 | 2 (p1, p2; generation order keeps p3) | both exist (p2 is p3's ancestor; p1 is HEAD's) |
| 0 | 3 | **both lost** |

## Tests

- `test_unreachable_side_commits_are_removed` (`tests/translations/test_environment_git_retention.py:73`): a
  pinned side commit is collected once its pin is dropped (keep=0). Covers the failed-transaction case only.
- `test_startup_retention_keeps_every_completed_pin` (:289): 70 pins survive startup — **linear history only**
  (`_history` chains every commit on the previous pin).
- `test_retention_and_compaction_keep_the_partial_and_completed_pins` (`test_mihr_partial_pins.py:204`):
  protected pins survive keep=0.
- **No test** covers a completed pin that is a non-ancestor of HEAD (receipt rollback) under the default
  retention plus a forced repack. Proposed permanent test for C5: the demo above with `keep=None` and
  `minimum_packs=1`, asserting `verify_authoritative` on p2 and p3.

## Consequence for the retention design

A policy that deletes pin refs cannot rely on ancestry to keep history. Any future deletion (owner approval
required) must check reachability from the remaining refs first, or keep the commits with Git's own
mechanism (`repack --cruft`/`-k`), not with a new archive.
