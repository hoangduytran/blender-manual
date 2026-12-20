# One private MIHR Git repository per installation

Instruction: Hoang, 2026-12-18 09:21 UTC. Change detection comes from Git
differences between recorded snapshots. The Manual has no editing modes: the
Selection, Page and All modes of the external editor were withdrawn by the owner on 2026-12-18 at 18:59 UTC from the
Manual's design. There is exactly one private MIHR Git repository per Blender Manual
installation. It persists across builds, LiveHTML sessions, restarts and
changes to the active language selection.

## 1. What exists today (investigated 2026-12-18)

| Item | Where | Finding |
|---|---|---|
| Private Git store | `tools/translations/environment_git.py` (`EnvironmentGit`) | **One bare repository per language**: `<private parent>/<checkout>-<hash>/<build root>-<hash>/<lang>.git`, with a lock file per language. Branch `refs/heads/environment`, pins under `refs/mihr/`. |
| What it stores | same | Sphinx environment records changed by authoritative MIHR (per-document JSON plus the native environment). It does **not** store RST or PO content. |
| Activation | `build_config.py`: `BF_LIVEHTML_ENVIRONMENT_GIT`, `BF_LIVEHTML_ENVIRONMENT_GIT_AUTHORITATIVE`; parent `path_for_private_git_livehtml`, default `../livehtml_git_repo` | Opt-in, off by default. The production parent does not exist, so no production state needs migrating. The only existing stores are benchmark copies under `BLENDER-REDUCED-MANUAL-EVIDENCE/git-*` (CP-2 Git policy comparison). |
| PO baseline for semantic change detection | `smart_mo_compile._write_po_snapshot`, `<build>/.translation_cache/<lang>.po.snapshot` | A **complete copy of the catalogue** is rewritten after each accepted generation (vi 19.6 MB, fr 18.4 MB on the Reduced Manual), plus a pickled cache (`<lang>.pkl`, about 21–24 MB). (Retired by CP8 C5 L4: see §10.) |
| RST change detection | Sphinx's own environment (modification times and dependencies) and the watcher's file events | No recorded snapshot. |

So the current design has separate repositories per language, and keeps
the catalogue baselines outside Git as full copies.

## 2. Target layout

```
<private parent>/<checkout>-<hash>/mihr.git      one bare repository
  refs/sources/observed/<lang>     latest recorded snapshot for <lang>
  refs/sources/published/<lang>    snapshot that the current HTML, doctrees and Find records correspond to
  refs/sources/observed/en         English sources (also the dependency of every translation)
  refs/environment/<build>/<lang>  environment branch (today's refs/heads/environment)
  refs/mihr/<build>/<lang>/...     environment pins (today's refs/mihr/...)
  index/<lang>                     one Git index per language (stat cache, never shared)
```

A language snapshot is one commit whose tree holds the files at their
relative paths in the checkout: `manual/**/*.rst` plus `manual/conf.py`
(English sources), and for a translation also
`locale/<lang>/LC_MESSAGES/blender_manual.po`. The English sources are in
every language's snapshot, so `git diff published/<lang> observed/<lang>`
lists both catalogue and English changes that the language still has to
publish. Identical files share one blob, so English history is stored once.

Images and other resources stay with the existing resource watcher for now
(274 MB in the Full Manual); tracking them in Git is a separate decision.

## 3. Behaviour

| Event | Repository action |
|---|---|
| First use of a language | Register it: build its index, write its first snapshot, set observed and published to it (the first build is native, so it is published). |
| Language already registered | Refresh its index (stat cache, only changed files are read); commit only if the tree changed. |
| Save of a catalogue or RST file | Commit the new snapshot to `observed/<lang>` for each active language; nothing for inactive ones. |
| Generation published | Move `published/<lang>` to the snapshot the generation rendered (compare-and-swap). |
| Rendering fails | `published/<lang>` stays; `observed` is ahead, so the change remains pending and survives a restart. |
| Language inactive | Its refs stay untouched. |
| Language active again | Its index and refs are reused; the difference to the working files is the pending work. |
| Nothing changed | No commit. |
| Upstream Git changes | Irrelevant: the repository reads the working files, never the upstream `.git`. |

The Git difference says *which files and hunks* changed. The existing
semantic compiler (`po_delta`, receipts, pending invalidations,
acknowledgement and recovery) still decides *what that means*; a text
difference never replaces it.

## 4. Safety and concurrency

- `git --git-dir <private> --work-tree <checkout>` with the sanitized
  environment already used (`_git_env`: no global or system config, no
  hooks, no replace objects). The upstream repository is never opened.
- Each language has its own index file and its own refs, so languages can
  record and publish at the same time. Object writes are safe in parallel.
  Refs move with `update-ref <ref> <new> <old>` (compare-and-swap).
- One repository lock in two modes: shared for recording and publishing,
  exclusive for startup maintenance (ref packing, repacking) and compaction
  (one policy for the whole repository).
- An interrupted commit leaves only unreachable objects; refs move last.
- Git-disabled operation stays the default and keeps today's behaviour.

## 5. Migration

`<lang>.git` stores, where found, are fetched into `mihr.git` under
`refs/environment/<build>/<lang>` and `refs/mihr/<build>/<lang>/`; the old
store is renamed to `.<lang>.git.migrated-<id>`, never deleted, and receipts
that name old revisions stay valid because the object IDs are unchanged.

## 6. First measurements (scratch probe, Reduced Manual Vietnamese catalogue)

| Operation | Time |
|---|---|
| First registration of the 19.6 MB catalogue | 207 ms |
| Refresh with nothing changed | 31 ms |
| Snapshot after a one-message change (add, tree, commit) | about 200 ms |
| `git diff` between two snapshots | about 55 ms |
| Four catalogue versions after repack | 4.4 MB pack (deltas), against 4 × 19.6 MB as copies |

Recording costs about 200 ms per changed catalogue, so it runs after the
page is acknowledged, not before.

## 7. Increments

1. `tools/translations/mihr_repository.py`: the repository, registration,
   observed and published refs, locking; unit tests for successive sessions
   with different languages, unchanged content, concurrent languages,
   interrupted commits and restart.
2. LiveHTML wiring behind the existing Git switch: register active languages
   and English at start, record on save, publish after success, keep pending
   on failure.
3. Environment stores into the same repository, with the migration above.
4. ~~Replace the full catalogue copy (`<lang>.po.snapshot`) with the published
   blob, if the measured cost allows.~~ Superseded by CP8 C5 L4: the copy is
   retired in every mode, and nothing replaces it (§10).
5. Reduced Manual qualification: successive sessions (vi; en,vi,fr; fr),
   concurrent saves, English changes, interrupted commits, restart, rollback,
   unchanged content. Measure storage, commit latency, lock contention,
   semantic comparison cost and end-to-end latency.

## 8. Durable recording contract (P41 review, implemented in P43)

| Moment | Meaning | Where |
|---|---|---|
| Capture | Before a language renders: English sources staged into a private index copy, catalogue bytes read under a stable file signature and kept in memory | `LiveSnapshots.begin` |
| Visible | The generation is served (HTTP, and Find for the synchronous path) | coordinator batch end |
| Durable | The captured snapshot is committed as observed and the build's published ref moved to it; log `MIHR durable acknowledgement` | per-language queue, `_persist` |

The published ref moves only if the working inputs still match the capture
after the render (catalogue signature unchanged, sources unchanged by
`git diff-files`), so a newer working catalogue is never attributed to an
older generation; otherwise the snapshot is recorded as observed and stays
pending. A failed batch records observed only. A stop before the durable
record leaves the older published ref; the next startup renders and records
the working state. Published refs are `refs/sources/published/<build>/<lang>`.

Measured (Reduced Manual, 3-page concurrent saves, `/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/mihr-repo/live3/`):
ack median 467 / P95 548 ms (without the repository 445 / 524), visible→durable
median 627 / P95 944 ms, 12 MB repository after the session-end repack.
Repacking is not done between saves (it cost 1.2–2.7 s each, `/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/mihr-repo/live2/`).

## 9. Environment history in the same repository (increment 3, P44)

Each language's environment history for one build root now lives in
`mihr.git`: its head is `refs/environment/<build>/<lang>`, its receipt pins
and staging refs are under `refs/mihr/<build>/<lang>/`. `EnvironmentGit`
keeps its interface; it holds the repository lock shared plus its own
language lock (`<build dir>/.<lang>.lock`), and the exclusive repository lock
only for repair; object-store maintenance belongs to the repository (9.2). Shared plumbing (ownership checks, syncs, Git environment)
moved to `tools/translations/private_git.py`.

Migration: on first use a `<build dir>/<lang>.git` store is fetched into
the new refs (object IDs unchanged, so receipts stay valid) and renamed to
`.<lang>.git.migrated-<id>`; it is never deleted. If both the old store and
the new head exist, the store refuses to open rather than choose.

### 9.1 Legacy migration is transitional (owner decision, 2026-12-18 11:30 UTC)

Source: Hoang's message in the project thread, 2026-12-18 11:30 UTC
(`cmsg_01RX7f8DFeCHhStPSMragkTb76iY5CfgYrPWCpevohjEVd`), section 4: "document
it as a temporary, explicitly authorized migration mechanism, with a defined
removal condition".

`EnvironmentGit._migrate_legacy` with `LEGACY_HEAD` and `LEGACY_PIN` is a
compatibility mechanism kept on purpose: earlier development required safe
migration of the per-language stores, including recovery from an
interrupted migration, and the stores made by that development (Reduced
Manual evidence copies and any developer installation that enabled Git
persistence before P44) still exist. It is not dead code: the retention
tests migrate a per-language store and resume an interrupted migration
(section 9.3).

Removal condition: remove the method, the two constants and their tests
together in one commit once (1) no supported installation has a
`<build dir>/<lang>.git` store left (a store renamed to
`.<lang>.git.migrated-<id>` does not count), and (2) the owner has
approved the removal. Production never enabled Git persistence, so no
production store depends on it.

### 9.2 One owner of object-store maintenance (independent audit, 2026-12-18)

The environment histories and the source snapshots share one object
database, so `MihrRepository` is the only component that packs, merges,
indexes or deletes objects: `compact` (loose objects, geometric repack with a
multi-pack index), `merge_small_packs` (in-session merge of the small
environment packs), `refresh_pack_index`, `remove_stale_temporaries`,
`pack_refs` (Git's `pack-refs --all`: every loose ref into `packed-refs`,
nothing deleted; CP8 C5 L1) and `collect_unreachable` (rewrites every pack
and writes the multi-pack index, so the index is never deleted or left
naming removed packs; drops only objects no ref reaches). `EnvironmentGit.retain`,
`compact` and `maintain` keep their policy (the thresholds, the protected
commits that must still be retained) and delegate the object-store work.
No pin ref is ever deleted (owner 2026-12-19 23:25; the count-based
deletion, `retain(keep=…)` and `_retire_pins`, was removed in CP8 C5 L1).
Storage is not bounded: packed refs remove the per-ref file cost only, and
every pinned commit and its history stay stored. Before this change `retain` ran its own
`repack -a -d` and deleted the multi-pack index written by
`MihrRepository.compact`. All Git commands go through one builder,
`git_commands.run_git` (its own module, owner request 2026-12-18), and every
lock file through `private_git.owned_lock`.

In-session compaction merges only the small environment packs
(`pack-objects --stdin-packs`, then `multi-pack-index write
--preferred-pack` and `expire`) under the shared lock and one maintenance
lock, beside saves. Loose objects and large packs (source and catalogue
snapshots) are left to the repository compaction at session end. Measured on
the way (`/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/mihr-repo/`):

| Run | Compaction | Concurrent ack median / P95 |
|---|---|---|
| live3b, previous code, same hour | 124–396 ms (per-language stores) | 505 / 625 ms |
| live4, geometric repack of the shared repository, exclusive lock | 675–957 ms | 494 / 582 ms |
| live5, `multi-pack-index repack`, exclusive lock | 727–953 ms (waiting for snapshot writers) | 485 / 614 ms |
| live6, small packs only, beside saves | 160–168 ms; one 1,370 ms run that waited for the exclusive lock because a running writer's temporary pack looked like debris | 499–514 / 655–678 ms |
| live7, only temporaries older than the Git timeout are debris | 144–152 ms; first run 1,096 ms | 466 / 562 ms |

Startup retention now repacks the whole repository (sources and catalogues
included): 1.9–3.2 s against 0.7 s for a per-language store, and only when
its thresholds are reached. Since CP8 C5 L1 it also packs loose refs
whenever any exist (files under `refs/` that are not ref-shaped, such as
`.DS_Store` or a symbolic ref, do not count). It runs under the exclusive
lock: `pack-refs --all --no-prune`, a directory sync, then `pack-refs --all`,
so the packed copy is durable before any loose ref file is removed. That
durability is argued from Git's ordering, not tested; power-loss validation
is LEDGER P6. A `packed-refs.lock` left by a killed process is removed
beforehand by `remove_stale_temporaries` (below); one still present may be
held by a Git child orphaned when only its Python parent was killed, or an
outside Git command, and that start then skips packing and raises nothing. Cost (independent review, same hour,
n = 15 per arm, two rounds, 64 pins, shared machine): +62 to +117 ms per
language on the startup critical path after a session with saves, because
each save leaves its pin and HEAD loose. No-op starts are unchanged.
`_set_aside_history` syncs the repository directory after it moves refs,
because deleting a packed ref rewrites `packed-refs`. An environment commit on its own costs the same
in either layout (about 87 ms median, `envbench` probe).

What a killed process leaves in the repository home (CP8 C5 L3) is removed by
ownership and liveness, never by age or name alone. `remove_stale_temporaries`
(in-session compaction and every startup `retain`) takes the exclusive lock only
when it finds work, and removes: Git's temporary packs and lock files
(`objects/pack/tmp_*`, `packed-refs.lock`, `refs/**.lock` of a killed
`update-ref`) older than `GIT_TIMEOUT_SECONDS`; index copies whose creating
process no longer exists (`index/.<lang>.<pid>-*.idx`: a copy lives from
`stage` to `commit_snapshot` across a render, outside every lock; copies named
before L3 carry no process id and are left); and `.mihr-init-*` creation stages.
`EnvironmentGit.retain` then removes, under the exclusive lock, the language's
`staging-*` refs and the build's `.environment-pack-*` folders: a save holds
the shared lock for their whole life, so under the exclusive lock any found is
a killed save's. The startup report counts them (`temporary_files_removed`,
`abandoned_removed`). `collect_unreachable` no longer removes temporary packs of
any age: the one age rule above is the only remover, so a young one an
orphaned Git child may still write is kept, and alone it is no reason to
rewrite the packs. A removal that fails is reported and left for the next
start; it never fails the start. Cost: no-op startup retention 22.9 → 23.6 ms median
(n = 15 per arm, alternated, 64 pins); the in-session check 82 → 261 µs
(microbenchmark, n = 200).

### 9.3 Recovery is scoped to what is damaged (owner review of P44, 2026-12-18)

Before P49, a damaged environment history renamed the whole shared
repository aside and started an empty one, so one language's damage hid every
language's environment history and every source snapshot. Now:

- **A history that does not read, in a repository that validates**
  (`git fsck --full` passes, but the language's HEAD names no readable
  environment commit): `EnvironmentGit._set_aside_history` moves only that
  language's refs to `refs/damaged/<build>/<lang>/<stamp>/` (kept, never
  deleted) and that language re-anchors to native Sphinx. Nothing else moves.
- **Damaged objects** (`fsck` fails): `MihrRepository.salvage` renames the
  repository aside (kept, never deleted), initializes a new one and fetches
  every ref from the old one separately, with `fetch.fsckObjects` and
  `transfer.fsckObjects`. The receiving side re-hashes each object, so a ref
  is kept exactly when its whole history validates. Healthy languages, build
  roots and source snapshots stay available, and the refs that failed are
  reported and remain in the set-aside copy.
- **Wrong ownership or layout** (a check failed before anything was read):
  the repository is set aside and nothing is read from it, as before.

Objects kept alive by `refs/damaged/` are never collected by retention; the
owner removes them.

Interrupted migration: if a stop falls between the fetch into the single
repository and the rename of the old store, the next open compares the two.
When the single repository holds exactly the old store's refs at the same
commits, the rename is completed (resumed, idempotent). Any difference is
refused with both histories left as they are; neither is chosen.

Tests (`tests/translations/test_environment_git_retention.py`):
`test_corruption_in_one_language_keeps_the_other_histories`,
`test_an_unreadable_language_history_is_set_aside_without_touching_the_repository`,
`test_an_interrupted_migration_resumes_when_both_histories_match`,
`test_an_interrupted_migration_with_differing_histories_is_refused`.

## 10. The full catalogue copies (`<lang>.po.snapshot`): retired (P49, CP8 C5 L4)

What they were: the compiler's last accepted catalogue bytes, in
`<build>/.translation_cache/<lang>.po.snapshot` (19.6 MB vi, 18.4 MB fr on
the Reduced Manual). Written by the conventional compile
(`smart_mo_compile._publish_po_snapshot`) and by the incremental compiler's
`DeferredCache.persist`; read only by the conventional compile's RST touch
step (`_touch_rsts_for_snapshot_diff`), which `no_touch_rst` disables, and
there only when the cached per-document hashes were unavailable.

P49 stopped writing them with private Git (`catalogue_in_git`). CP8 C5 L4
retired them in every mode. The touch step's fallback now compares each new
shard's bytes with the shard on disk, the previous compile's output
(`_touch_rsts_for_changed_shards`): every source document has a shard (empty
when untranslated), so the documents whose shards differ, or whose shards
are deleted, are those the cached hashes would have named. The bytes it
serializes are the ones `_emit_shards` then writes, so it costs no second
serialization. A first build has no shards and touches nothing, as before.
`tests/translations/test_touch_recovery_native.py` holds the case the copy
covered (a semantic identity migration, which keeps the Sphinx environment,
after a document lost every translation) and passes with both designs.

`retire_po_snapshot` remains only to remove a copy an earlier build left
(called at every compile under the language lock and at
`IncrementalCompiler.prime`); it can be retired once no build root of an
earlier build is in use. Configuration snapshots written by earlier builds
still name `translation.snapshot_path`; they are read without a shim
(`from_json` rebuilds from the stored inputs, and the launcher's diff reports
the field as removed once).

Derived data that stays: the compiler cache (`<lang>.cache`, the semantic
map and shard layout) and the recovery baselines
(`<lang>.recovery-baseline-*.pkl`). Both are projections of the catalogue,
not copies of it, and both are reconstructible: without them the compiler
does a full compile from the working catalogue. They are kept because they
make a save an incremental compile instead of a full one (P42: incremental
compile of one save in tens of milliseconds against seconds for a full one).

The owner's guarantees, and where each is held:

| Guarantee | Held by | Test |
|---|---|---|
| The published blob is exactly the catalogue the published generation used | Bytes captured before the render; publish only if the file signature is unchanged after it became visible | `test_live_snapshots_publish_exactly_the_captured_inputs` |
| Rapid saves cannot pair a newer catalogue with an older generation | Same signature check: a save during the render leaves the snapshot observed, not published | `test_live_snapshots_never_publish_a_newer_working_catalogue` |
| A failed render leaves its changes detectable | `abandon` records observed only; `observed != published` | `test_live_snapshots_failed_batch_stays_pending_and_restart_recovers`, `test_failed_render_keeps_the_change_pending_across_restart` |
| Restart reconstructs pending work | The published ref names the older generation; the startup render re-establishes the newer one | same tests; Reduced Manual restart check in every soak |
| Unchanged content makes no commit or snapshot write | `commit_snapshot` reuses the tree; no copy is written | `test_unchanged_content_makes_no_commit`, `test_no_full_catalogue_copy_is_kept_and_an_old_one_is_retired` |
| Inactive languages stay untouched | Per-language refs and indexes | `test_successive_sessions_share_one_repository` |
| Operation without Git works independently | No copy in either mode; the touch fallback reads the shards on disk | `test_no_full_catalogue_copy_is_kept_and_an_old_one_is_retired`, `test_touch_recovery_native.py`, every Git-off test |
| The translator's working PO is never overwritten | The repository reads the checkout through `--work-tree` and never checks out; the retired copy is in the build root, never the working catalogue | `test_no_full_catalogue_copy_is_kept_and_an_old_one_is_retired` |

## 11. Qualification across successive sessions (increment 5, P45)

`tests/conductor/repository_sessions.py` runs seven LiveHTML sessions on one
private parent and reads the repository after each: vi; en,vi,fr (English
file edited afterwards, while no session runs); fr; fr again; vi (English
file restored afterwards); vi with Git disabled; vi. English is registered
in every session (it is a dependency of every language). Checks, all true in
three runs (`/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/mihr-repo/sessions1/`, `sessions2/`, `sessions3/`):

- the first session registers vi (and English) and not fr; the next registers fr;
- unchanged content makes no commit, also on restart;
- an English change made while vi is inactive is recorded for fr and English
  only, and vi records it when it is next active;
- every active language's published ref equals its observed snapshot;
- a Git-disabled session leaves the repository byte-for-byte unchanged in
  refs, commits and size;
- no failed records; one repository (`mihr.git`) and no other store;
- sources and catalogues are byte-identical at the end.

Lock waits of 10 ms or more are now logged (`MIHR repository lock wait`).
The first runs found the exclusive lock taken before checking for work
(after every durable record, by startup retention and by pack lookup
upkeep): waits of 0.2-1.9 s. Each now decides under the shared lock and
takes the exclusive lock only when there is work; sessions3 logged no
exclusive wait. Storage: 6.2 MB after the first session, 12.4 MB with three
languages, 14.9 MB after seven sessions and two English changes.
Startup records (capture before the first build, durable after it) take
1.0-2.2 s from visibility for a catalogue's first or changed snapshot,
0.1-0.9 s when unchanged.
