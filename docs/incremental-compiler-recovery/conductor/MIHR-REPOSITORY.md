# One private MIHR Git repository per installation

Instruction: Hoang, 2026-12-18 09:21 UTC. Change detection comes from Git
differences between recorded snapshots, not from separate Selection, Page or
All modes. There is exactly one private MIHR Git repository per Blender Manual
installation. It persists across builds, LiveHTML sessions, restarts and
changes to the active language selection.

## 1. What exists today (investigated 2026-12-18)

| Item | Where | Finding |
|---|---|---|
| Private Git store | `tools/translations/environment_git.py` (`EnvironmentGit`) | **One bare repository per language**: `<private parent>/<checkout>-<hash>/<build root>-<hash>/<lang>.git`, with a lock file per language. Branch `refs/heads/environment`, pins under `refs/mihr/`. |
| What it stores | same | Sphinx environment records changed by authoritative MIHR (per-document JSON plus the native environment). It does **not** store RST or PO content. |
| Activation | `build_config.py`: `BF_LIVEHTML_ENVIRONMENT_GIT`, `BF_LIVEHTML_ENVIRONMENT_GIT_AUTHORITATIVE`; parent `path_for_private_git_livehtml`, default `../livehtml_git_repo` | Opt-in, off by default. The production parent does not exist, so no production state needs migrating. The only existing stores are benchmark copies under `BLENDER-REDUCED-MANUAL-EVIDENCE/git-*` (CP-2 Git policy comparison). |
| PO baseline for semantic change detection | `smart_mo_compile._write_po_snapshot`, `<build>/.translation_cache/<lang>.po.snapshot` | A **complete copy of the catalogue** is rewritten after each accepted generation (vi 19.6 MB, fr 18.4 MB on the Reduced Manual), plus a pickled cache (`<lang>.pkl`, about 21–24 MB). |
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
  exclusive for retention and compaction (one policy for the whole
  repository).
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
4. Replace the full catalogue copy (`<lang>.po.snapshot`) with the published
   blob, if the measured cost allows.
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
tests migrate a per-language store and resume an interrupted migration.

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
environment packs), `refresh_pack_index`, `remove_stale_temporaries` and
`collect_unreachable` (after retired refs; rewrites every pack and writes
the multi-pack index, so the index is never deleted or left naming removed
packs). `EnvironmentGit.retain`, `compact` and `maintain` keep their policy
(which pins to keep, the thresholds) but retire only their own refs and
delegate the object-store work. Before this change `retain` ran its own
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
its thresholds are reached. An environment commit on its own costs the same
in either layout (about 87 ms median, `envbench` probe).

## 10. The full catalogue copies (`<lang>.po.snapshot`): investigated, kept

What they are: the compiler's last accepted catalogue bytes, in
`<build>/.translation_cache/<lang>.po.snapshot` (19.6 MB vi, 18.4 MB fr on
the Reduced Manual, which uses the full catalogues). Written by the
conventional compile (`smart_mo_compile._publish_po_snapshot`) and by the
incremental compiler's `DeferredCache.persist` only when its bounded
recovery chain (16 generations, 128 KB) starts again; read only by the
conventional compile's semantic comparison (`_touch_rsts_for_snapshot_diff`).
Between those points, saves record a 128 KB-bounded delta chain in the
receipt, not a copy.

Measured on the Vietnamese catalogue (probe on a copy of the live7
repository):

| Operation | Copy file | Git object in `mihr.git` |
|---|---|---|
| Durable write | 8.3 ms median, 10.3 P95 | 233 ms median, 282 P95 (`hash-object -w`, compression) |
| Read | 1.0 ms | 29 ms (`cat-file`) |
| Storage per version | 19.6 MB, one version kept | 5.5 MB loose until repacked, then a delta |

Finding: keep the copies. Writing the bytes into Git instead would add about
225 ms to every chain restart and conventional compile. Reusing the blob
that the source snapshot already publishes would avoid that, but the
compiler persists its generation before the asynchronous durable record
exists, so a stop in between would leave the compiler with no baseline, and
Git-disabled builds (the default) need the copy regardless. The cost of
keeping it is about 38 MB of disk per build root for two languages. This is
recorded for the standards audit, not changed.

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
