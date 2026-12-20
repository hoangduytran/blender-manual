# CP8 C5 L3: one rule for abandoned temporary state (architecture review, before code)

HEAD 4a17fe984 (L1 0eede759c, L2 4a17fe984 committed). Standards read: `.cursor/rules/architecture.mdc`,
`development-discipline.mdc`, skills `architecture-review`, `implementation-review`, `pre-commit-review`,
`code-retirement`. Inventory used: `cp8/c5-inventory/filesystem-inventory.md` (rows 9, 26, 39–45, 50–60;
findings F-9, F-10, F-11).

## Problem

A process killed (SIGTERM without unwinding, SIGKILL) leaves temporary state that nothing removes:
`/tmp/manual-view-*` control-socket folders (136 now), `staging-*` refs, `<ref>.lock` files of a killed
`update-ref`, `index/.<lang>.*.idx` copies, `.environment-pack-*`, `.mihr-init-*` (F-10, F-11). Required:
each item is removed by the owner that created it, only when ownership is proven and its owner is provably
no longer running (liveness), never by age or name alone. Done when every family is removed after a kill
and restart, and kept while its owner runs (permanent tests with negative controls; Reduced Manual
qualification for the control socket).

## Who kills watchers (the `/tmp/manual-view-*` source)

- No pytest test runs a synchronized `run_live` end to end (`grep SERVING_SOCKET tests`: only
  `test_mihr_partition`/`test_mihr_multidoc_native` set the environment variable to their own socket). The
  suite left the count unchanged in both L2 runs (136→136, 137→137).
- Conductor qualification harnesses kill synchronized sessions: `tests/conductor/partition_interrupt.py`
  (SIGKILL of the group, line 107), `english_edit.py` (SIGKILL of the group, 142), `soak.py` (SIGINT,
  then SIGKILL after a timeout, 185–189), `repository_sessions.py` (138–142), `override_lifecycle.py`
  (214–218), `manual_shared_acceptance.py` (SIGTERM of the group, 309).
- Cause: the folder is a `TemporaryDirectory` in `run_live`'s `ExitStack` (`watcher.py:1405–1408`).
  The watcher has no SIGTERM handler, so SIGTERM ends it without unwinding, like SIGKILL. The leak dates
  (Dec 18 16:24–18:05, Dec 20 02:02–02:05) match the harness runs, not the suite.

## Existing implementations (searched by behaviour: "remove what a killed process left")

| Mechanism | Owner | Rule | Reused how |
|---|---|---|---|
| `.find-native-*` + `.serving-owner` | `livehtml.serving.NativeSnapshot`, `_cleanup_abandoned_snapshots` | owner file `flock`ed by its creator for the folder's life; removed when a nonblocking `flock` succeeds, the folder is a real, private, user-owned folder and the same inode | **promoted** to `common.scratch` (one mechanism) and used by serving and the control socket |
| `.english-edit-<pid>-*` | `prewarmed_sphinx.discard_stale_stages` (`_stage_owner_alive`) | owner PID in the name; removed when that process no longer exists | PID probe **promoted** to `common.scratch.process_exists`, used by English stages and index copies |
| `tmp_pack_*` | `MihrRepository.stale_temporaries/remove_stale_temporaries` | exclusive repository lock + older than `GIT_TIMEOUT_SECONDS` (an orphaned Git child may still write) | **extended**: the one sweeper of the private repository home |
| `packed-refs.lock` | `MihrRepository.pack_refs` (L1) | same exclusive lock + age rule | removal **moved** into the sweeper; `pack_refs` only skips a lock still present |
| durable-write temporaries | `common.durability.replace_file(remove_stale=True)` | single-writer target only | unchanged (out of L3a scope, see below) |

No other sweeper exists (inventory F-9: only `.find-native-*`, `.english-edit-*`, `tmp_pack_*`).

## Authoritative owners and the rule per family

| Family | Owner (creator = remover) | Ownership proof | Liveness proof |
|---|---|---|---|
| `/tmp/manual-view-*` | `watcher.run_live` through `common.scratch.OwnedScratch`; swept at every `run_live` start by `discard_abandoned_scratch` | real folder, not a link, owned by this user, no group/other bits; holds a regular owner file `.serving-owner` | nonblocking `flock` of the owner file succeeds. The watcher holds it and passes it with the session-lock descriptor to every child that may use the socket (`descriptors`: `run_child`'s children, the HTTP server, the prewarmed translation renderers and, since the review fixes, the English edit renderers), so the folder is live while any process that may use the socket lives. *Corrected after the independent review (N3):* the earlier text named only "serving, renders, English renderer"; English renderers did not receive the descriptors until the fixes |
| `.find-native-*` | `serving.NativeSnapshot` (unchanged behaviour, shared code) | same | same |
| `staging-*` refs | `EnvironmentGit` (writer `_commit`), removed in `retain` at startup | this language's `ref_prefix` + `STAGING` (one constant for writer and remover) | exclusive repository lock: every `_commit` holds the shared lock for the staging ref's whole life |
| `.environment-pack-*` | `EnvironmentGit` (`_commit`), removed in `retain` | real folder in the private `build_dir` + `ENVIRONMENT_PACK_PREFIX` | exclusive repository lock (same reason) |
| `refs/**.lock`, `packed-refs.lock` | `MihrRepository.remove_stale_temporaries` | regular file under the repository's `refs/` (or `packed-refs.lock`) | exclusive lock (no Git of ours runs) **and** older than `GIT_TIMEOUT_SECONDS` (an orphaned Git child or an outside Git command may still hold it: the L1 rule) |
| `index/.<lang>.<pid>-*.idx` | `MihrRepository` (`_index_copy` names the creating process) | regular file in the private index folder, exact name pattern | the named process no longer exists (`process_exists`). A copy outlives every lock (made by `stage`, completed by `commit_snapshot` after a render), so a lock cannot prove liveness |
| `.mihr-init-*` | `MihrRepository` (`initialize`) | real folder in the private home | exclusive repository lock (`initialize` runs under the shared or the init lock inside `locked`) |

`retain` (startup, every authoritative language) calls the store sweeper first (a stale `packed-refs.lock`
would block deleting a packed staging ref), then removes staging refs and pack-edge folders, then packs refs.
In-session `compact` keeps calling the store sweeper (unchanged call).

## Scope split (recorded, for the Conductor)

**L3a (this increment):** the shared mechanism, the control-socket leak and its sweep, the private-home
families above. **L3b (proposed next):** managed-root staging (`.prewarmed-environment-*` in
`prewarmed_sphinx`/`mihr_multi_render`, `.shared-publication-*` and `.link-*` under the root `.lock`,
`.actual-static-*` in the checkout, `.searchindex.pkl.gz.*`) and `.serve_docs_reload.<port>`: `serve_docs`,
`index_builder`, `po_watcher` are with the logging agent and `mihr_multi_render` with C3f, so they wait.
Design for L3b: `OwnedScratch`/`discard_abandoned_scratch` for folders whose life crosses locks; the root
`.lock` (exclusive, nonblocking) for those created only under it; the reload marker's PID with
`process_exists`.

**Legacy leftovers are not removed by the new rule:** the 136 `/tmp/manual-view-*` folders have no owner
file (ownership unproven), index copies named without a PID are not matched. Removing those existing files
is an owner-approved one-time step (as FS-1's ten markers), listed in the hand-back.

## Callers, imports, direction

- New module `common.scratch` (`OwnedScratch`, `discard_abandoned_scratch`, `process_exists`, `SCRATCH_OWNER`).
  It imports only the standard library. (Decided while implementing: `common.durability` is "the one place
  where written data is forced to storage"; temporaries left by killed processes are a separate concept, see
  the §2 justification in `pre-commit-review.md`.)
- `livehtml.serving` → `common.scratch` (exists). `livehtml.watcher` → `common.scratch` (exists).
  `translations.prewarmed_sphinx` → `common.scratch` (exists). `translations.mihr_repository` → `common.scratch`
  (exists). No new edge, no cycle.
- Dynamic consumers: `serve_docs` receives the endpoint path (unchanged); `pass_fds` grows by one descriptor
  (the owner file) for every child that already receives the session-lock descriptor. Shell/Makefiles: none
  reference these names. Sphinx hooks: none.
- Files of other lanes touched (minimal, for sequencing): `tools/livehtml/watcher.py` (C3f: ~8 lines in
  `run_live`), `tools/translations/mihr_repository.py` (C3f: sweeper, index-copy name, `pack_refs` lock
  removal moved), `tests/architecture/test_architecture.py` (C3f: the lock catalogue entries move from
  `livehtml.serving` to `common.scratch`; RETIRED list only if a symbol is retired).

## Persisted format

- Owner file name `.serving-owner` kept (so existing `.find-native-*` leftovers stay recognised); it now also
  marks the control-socket folder.
- Index copy name gains the creator PID (`.<lang>.<pid>-<random>.idx`); temporary, read only by the path
  `stage`/`copy_index` return. No reader parses the old name (tests glob `.*.idx`, still matched).
- No ref family added: `staging-` already exists; its constant is named once.

## Concurrency and recovery

- Sweeps that need the exclusive repository lock detect work under no lock / the shared lock first and take
  the exclusive lock only when there is work (the L1 rule: unconditional exclusive locking delayed startup up
  to 1.9 s).
- Crash during a sweep: every removal is of an abandoned item. `discard_abandoned_scratch` removes the
  folder's other entries first and the owner file last, so a sweep killed midway leaves the owner file and
  the next sweep finishes the folder (a folder without an owner file is never removed: ownership unproven).
- Owner-file creation race: a sweeper may lock a new owner file before its creator does and remove the
  folder; the creator, once it holds the lock, sees that its owner file is no longer the one in place and
  starts again with a new folder (decided while implementing: a rename into place would add a RENAMES
  entry, a catalogue capped by `test_no_collection_grows`).
- PID reuse can only keep an index copy longer (safe direction).

## New switch

None.

## New concepts and why

- `OwnedScratch` / `discard_abandoned_scratch`: the existing serving mechanism moved to `common` so a second
  user (the control socket) and the L3b users share one implementation; serving's private copy is removed.
- `process_exists`: the existing `_stage_owner_alive` probe made public; a second user (index copies).
- `STAGING`, `ENVIRONMENT_PACK_PREFIX` constants: the two literals named once for writer and remover.
- `RetentionMetric.ABANDONED_REMOVED`: the report says what startup removed.

## Tests (existing / to add / negative controls)

Existing: `test_serving_generation` (killed native snapshot), `test_environment_git_retention` (L1, 22),
`test_source_snapshots` (index copies removed), `test_durability`.
To add: `OwnedScratch` live/abandoned/foreign/linked/no-owner, SIGTERM and SIGKILL of the owner, owner passed
to a child; `retain` removes staging refs and pack folders after a SIGKILL inside `_commit`, waits for a
writer; ref locks old/young; index copies dead/live/legacy; `.mihr-init-*`; two languages' `retain`
concurrently. Negative controls (disposable worktree): skip the flock probe, skip the age rule, skip the PID
probe, sweep without the exclusive lock, drop the owner descriptor from `descriptors`.
Qualification (Reduced Manual clone): synchronized live session — normal stop, SIGTERM, SIGKILL then restart
(folder count before/after), two languages; interrupted maintenance (`maintenance_interrupt` fixture).

## Addendum after the independent reviews (L3 review B1, S1–S6, N3–N5; L3b review B2)

- **Session lock in every mode (L3b review B2; placed in L3, which owns the descriptor plumbing).** Before the
  fix, `descriptors` was `()` unless synchronized Find was on, so in fast mode and in MIHR without
  `BF_LIVEHTML_MIHR_SYNC_FIND` an orphaned prewarmed worker (its own session, `start_new_session=True`) did not
  hold the root's session lock, and a new session could start and sweep the stage it was still writing.
  Decision: `descriptors = (descriptor,)` always, plus the control folder's owner descriptor when synchronized;
  `run_child` always passes them; `LanguageRenders.prime` gives them to the prewarmed renderer and to both
  English renderer starts (`english_edits.start(..., pass_fds=)` → `EnglishRenderer(..., pass_fds=)`).
  **Exception, by design:** the HTTP server gets the descriptors only when synchronized. Only then does it run
  with `--serving-owner` and exit when it loses the watcher (`serve_docs`, `has_lost_owner`); an
  unsynchronized server orphaned by a killed watcher never exits on its own, so holding the lock it would keep
  every later session out. It writes no stage or output, so it needs no lock.
- **One sweeper rule for temporary packs (S5).** `collect_unreachable` removed every `tmp_*` pack regardless
  of age, beside `stale_temporaries`' age rule. It no longer removes any; a young temporary pack alone is no
  longer a reason to rewrite the packs (`_retention_needed`).
- **A failed removal never fails a start (S3).** `discard_abandoned_scratch`,
  `MihrRepository.remove_stale_temporaries` and `EnvironmentGit._discard_abandoned` catch only `OSError` from
  the removal itself (`FileNotFoundError`: removed meanwhile, not counted; any other: reported on the existing
  channel, kept for the next start, not counted). Ownership and liveness refusals are unchanged.
- **One home for constants (S4).** `common.scratch.GROUP_OTHER_PERMISSIONS` (public; `livehtml.serving`
  imports it, its own copy removed) and `common.constants.LOCK_FILE_MODE` for the owner file (`_OWNER_MODE`
  removed). New edge `common.scratch → common.constants` (downward).
- **Sweep identity.** `discard_abandoned_scratch` now also checks, under the lock, that the owner file it
  locked is still the one in the folder (`_is_same_file`), besides the folder's inode.
