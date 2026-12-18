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
only for startup retention (`repack -a -d`), repair and removing stale
temporary packs. Shared plumbing (ownership checks, syncs, Git environment)
moved to `tools/translations/private_git.py`.

Migration: on first use a `<build dir>/<lang>.git` store is fetched into
the new refs (object IDs unchanged, so receipts stay valid) and renamed to
`.<lang>.git.migrated-<id>`; it is never deleted. If both the old store and
the new head exist, the store refuses to open rather than choose.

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
