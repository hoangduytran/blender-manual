# Independent review: CP8 C4h, C4f, C4e (98f6c99b8, 4eed7a177, 3a760471a; parent f0e0a85e7)

Scope: `tools/livehtml/source_snapshots.py`, `tools/livehtml/watcher.py` (`LanguageRenders`, `run_live`),
`tools/translations/mihr_repository.py` (`stage`, `copy_index`, `_index_copy`), `compiler_keys.py`,
`compiler_receipt.py`, `environment_authority.py`, `pending_invalidations.py`, `prewarmed_sphinx.py`,
`tests/architecture/test_architecture.py`, the new tests in `tests/livehtml/test_language_renders.py` and
`test_source_snapshots.py`, `ENGLISH-RST.md`.

Method: I read the diffs and the code around them myself: `mihr_english._cached_doctree_is_capture` and
`publish_edit`, `catalogue_capture.read`/`racy`/`ambiguous_at`, `MihrRepository.locked`/`unchanged`/
`commit_snapshot`, `private_git.timed_flock`, `environment_authority.bootstrap`/`prepare_native`, and the
`run_live` startup sequence. I also read the implementer's run logs (`c4efh/runs/*/watcher*.log`).
The repository was not changed. I ran everything in a `git archive 3a760471a` copy at
`$S/cp8/c4efh-review/src` with `PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3`:
- focused tests `tests/livehtml/test_source_snapshots.py tests/livehtml/test_language_renders.py`: 31 passed;
- `tests/architecture`: 29 passed (after I added `docs/` and `manual/conf.py` to the copy). C4h tests
  (`test_environment_git_startup`, `test_mihr_edit_pins`, `test_mihr_partial_pins`, `test_mihr_multidoc_native`,
  `test_mihr_repository`): passed;
- my probes in `$S/cp8/c4efh-review/src/tests/livehtml/test_review_c4efh.py`;
- 12 mutations of my own, with `$S/cp8/c4efh-review/mutate.py` → `mutations.txt`, plus 3 C4h mutations.

Note: the skill puts reviews in `tests/project_files/audits/`. This review is in the scratchpad because the
brief makes the review read-only. Copy it there when the review is accepted.

## Verdict: accept after fixes (1 blocking)

## Findings

### B1 · blocking · `source_snapshots.LiveSnapshots.begin` (`read_ns`) + `watcher.LanguageRenders.bind_startup_snapshots`: an exact startup snapshot can be bound to a version whose bytes it does not hold

**Problem.** `read_ns` is taken *after* `repository.stage(...)`. The inventory version that
`bind_startup_snapshots` binds comes from `warm.inputs`, which runs after `begin`. The sequence:
1. Git reads page P (bytes B0) during `git add --all`.
2. The author saves B1 (version S1) before staging ends.
3. `warm.inputs` records S1. On the unverified path, the startup render reads B1, so the environment holds B1.
4. The stable re-check passes.
5. The author undoes the change and saves B0 (version S2) before `_persist` runs.

`_persist` then finds the snapshot exact: `diff-files` sees the stat change, hashes the file again, and finds
the same content. `startup_source` returns `Capture(B0, S1, read_ns)`. That capture is **not racy**, because
`read_ns` follows S1's modification by more than the floor. `_cached_doctree_is_capture` accepts it, since the
environment read S1 after S1's modification time. MIHR then publishes the first edit against B0 while the
doctree holds B1, which gives a wrong page. Exactness proves that the content is the same at both ends of
the window, not that the version stayed the same between them. The docstring's claim "So the commit holds the
bytes of that version" is therefore false.

The Git-off path does not have this hole: `catalogue_capture.read` checks the identity across the read.

**Evidence.** `test_review_c4efh.py::test_c4e_save_during_staging_then_reverted_binds_wrong_bytes` passes on
HEAD: `old.signature == inventory version`, `old.data == B0 != B1`, and `not old.racy()`. Mutation M12
(`read_ns = time.time_ns()` inside `startup_source`) survives, so no test constrains `read_ns`. The restart
fixture takes `versions` *before* `begin`, unlike `run_live`, which is why the fixture cannot see the hole.

**Fix.** Take `read_ns` *before* `repository.stage`. It must be a lower bound of Git's reads. With that
change the probe's capture is racy and is refused, and all 31 focused tests still pass (verified). Also:
- correct the `Staged` and `bind_startup_snapshots` docstrings;
- add a test that saves an English page during staging, with and without an undo, and orders `versions`
  as `run_live` does.

**Likelihood.** Low: it needs a save and an exact undo inside the startup window, on the unverified path.
It is blocking because the failure is a silently wrong page, the same class as the C4d B1.

### S1 · should-fix · `LiveSnapshots.exact_startup` / `drain`: the wait before serving is unbounded and includes compaction

- `bind_startup_snapshots` runs before the `Coordinator` and server spawn, so the drain is on the serving
  critical path.
- `drain()` waits for the whole `_persist`, which includes `_compact(SESSION_COMPACT_LOOSE)` under the
  exclusive repository lock. One compaction in `auth-restart/watcher-english-restart-2.log:964` took 5.3 s.
- `timed_flock` has no timeout, so another process's exclusive lock can block startup indefinitely. Each Git
  call is limited only to 120 s.
- The reported 430–598 ms is the *residual* wait after bootstrap and prime. The startup
  `visible_to_durable_ms` for fr/vi was 1.9–2.3 s in all four logs, so a faster startup waits up to about
  that long. Load was 3.6–4.6, so these numbers are not qualified.

**Fix.** Signal each language's startup decision (an Event set after `publish`, before `_compact`, and set
on failure too) and wait with a timeout. A language that times out stays unbound, so its first edits render
natively. Measure the full visible→decision time on a quiet machine.

### S2 · should-fix · tests: protective code that my mutations did not kill

| Mutation | Result |
|---|---|
| M6: `begin` gives an empty index copy when English staging fails | survived. `diff-files` on an empty index reports a match, so an empty English tree could be published as exact. |
| M12: `read_ns` | survived (B1) |
| M16: `except Exception` → `except KeyError` around `startup_source` | survived. A Git read failure would fail the batch. |
| M18: bind the current stat in place of the inventory version | survived |

These were killed: M1 (startup recorded when not exact), M2 (no drain), M3 and M4 (B1 rule ignores bindings),
M5 (startup capture marked as published), M7 (shared copy kept), M15 (bind every language), M17 (startup
flag dropped).

The not-exact test changes only a catalogue. No test saves an English page during startup.

### N1 · note · provenance "always observed": correct

A startup commit proves bytes, not who set `env.all_docs[doc]`. Observed status brings the clock floor and
`racy()`, which is the conservative choice. Its cost: a page MIHR published within the floor before a restart
is refused once. Environments materialized from an older pin (authoritative `prepare_native`, edit-pin base)
are refused by `read_us < mtime` in `_cached_doctree_is_capture`. This holds for non-authoritative and
authoritative Git alike.

### N2 · note · threads: the claims hold

- `_startup` is written on the queue threads and read after `Future.result()` (happens-before).
- The outer `startup_sources` dict is assigned on the main thread before the coordinator starts. Each inner
  dict is touched only by its own language's `build`, and its finally block drops changed bindings (the B1
  rule applies to bindings: M3 and M4 are killed).
- A failed `_persist` or a publish `Conflict` leaves the language unbound. A `blob` failure is caught, and
  the edit renders natively.
- `environment_git` is fixed for the session, so Git cannot be disabled mid-session.
- A PO save during startup also drops that language's English bindings. This is conservative.
- Eager `blob` read: it happens even when the edit will not be attempted (no edit renderer). That costs one
  `cat-file`.

### N3 · note · C4f concurrency

- `begin` now takes the `en` index lock for every batch. A catalogue-only batch therefore waits for English's
  previous `commit_snapshot`/`publish` on its queue.
- There is no deadlock: the coordinator holds no repository lock while it waits, queue threads never wait on
  the coordinator, and the order is repository lock → language lock throughout.
- No `lock wait` of 10 ms or more appears in the runs, but those are English lanes. Parallel catalogue-only
  batches were not measured.
- The shared copy is removed in `finally` (M7 is killed).
- An index copy whose write fails after `mkstemp`, or one left by a killed process, is never removed:
  `stale_temporaries` covers packs only. This existed before these commits.

### N4 · note · C4f byte identity: verified

`test_c4f_trees_equal_per_language_staging_with_deletions_and_additions` covers:
- a deletion, a rename and an addition;
- a language whose catalogue did not change (fr);
- a catalogue-only batch (`['vi', 'fr']`).

In every case each commit equals per-language staging (`commit_snapshot` makes no new commit), and the refs
equal the published state. Caveat: `indexes/en` now serves everyone. If the pathspecs change, entries outside
them persist there, as they did per language before.

### N5 · note · C4h

- No forwarding alias remains. `git grep` finds `authority.PIN_*` only in
  `tests/translations/data/edit_pin_receipts_5ea90b0e2/generate.py`, which runs against 5ea90b0e2's code,
  so that is correct.
- The architecture entries are removed, and the ceilings 7/32 are exact (29 passed).
- A re-planted cycle import fails the check.
- Blind spot: using a constant *through* `environment_authority` (`authority.PIN_PARTIAL`, an implicit
  re-export of its import) passes `tests/architecture`, and so does `RECEIPT_PIN = RECEIPT_PIN` there. Add
  this to the C6 list of the architecture test's blind spots.

### N6 · note · documentation

- PEP 257 docstrings are present on everything added.
- The lock order is documented in `begin` and in the `LiveSnapshots` class.
- `ENGLISH-RST.md` should state the B1 fix once it is made.

## Earlier findings (C4d review)

- B1 (stale association): extended to the startup bindings and tested; it remains closed.
- S2: closed.

## Fix verification: ec8ab8b61 (parent 0f6c0f534; C4e 3a760471a)

Method: I read `git diff 3a760471a ec8ab8b61 -- tools/` and ran everything in a `git archive ec8ab8b61` copy
(`$S/cp8/c4efh-review/fix`). The focused tests and the 7 new tests pass (39 in all). My mutations are in
`c4efh-review/mutate2.py` and their results in `mutations-fix.txt`.

Verdict: accept. B1, S1 and S2 are closed. Two notes remain, neither blocking.

**B1 · closed.** `begin` now takes `read_ns = time.time_ns()` before `repository.stage`, and the `Staged`
and `bind_startup_snapshots` docstrings now state the true guarantee. My probe
`test_c4e_save_during_staging_then_reverted_binds_wrong_bytes` now fails on its "hole" assertion: the capture
is racy, so `publish_edit` refuses it as observed. Moving `read_ns` back after the staging (M12b) or
using the current time (M12) is killed by the new tests.

**S1 · closed.**
- An Event is created in `published(startup=True)` on the coordinator thread before the record is queued.
  The queue thread writes `_startup[code]` and then sets the event, after `publish` and before `_compact`.
  `finally` also sets the event on failure, inexactness or a `Conflict`.
- `exact_startup(timeout)` waits against one shared monotonic deadline and reads `_startup` only after it
  sees the event set, so the ordering is sound. A late language is logged and left unbound, so its first
  edits render natively.
- Compaction is no longer awaited: M20 (signal after compaction) is killed by
  `test_the_startup_wait_does_not_wait_for_compaction`.
- Removing the `finally` set (M19) or the bound (M21) is killed.
- Languages whose capture failed have no event and are not bound.
- Note: the deadline reuses `SERVING_READY_TIMEOUT_SECONDS` (45 s), which has another meaning. In the worst
  case 45 s is added before serving. A dedicated, shorter constant would be clearer. Not blocking.

**S2 · closed.** The four mutations that survived before are now killed: M6 by
`test_a_failed_english_staging_captures_no_language`, M12 by
`test_a_save_during_the_startup_staging_is_a_racy_startup_capture`, M16 by
`test_a_failed_git_read_of_the_startup_snapshot_renders_natively`, and M18 by
`test_a_save_during_the_startup_staging_gives_a_racy_first_previous_version`.

**New note.** M22 survives: changing `elif` to `if` in `exact_startup` would bind a language that was
decided just after the deadline. It is almost equivalent and sound, because `_startup` is written only for
exact snapshots and before the event. No test is needed.
