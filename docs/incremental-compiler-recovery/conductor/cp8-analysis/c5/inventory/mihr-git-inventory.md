# CP8 C5: private MIHR Git inventory (FS-6, owner 23:25 retention steps 1–2)

HEAD f75f32827, 2026-12-20. Read-only. Listings used only `git for-each-ref`, `git count-objects -v`, `ls` and
`git rev-list --count` on the original stores (with `GIT_OPTIONAL_LOCKS=0`, no global/system config). The
classification in §4 ran further read-only commands (`rev-list --parents`, `cat-file blob <c>:manifest.json`)
**on copies** under `measure/`, never on an original. No gc, repack, prune, fsck or ref change on any original.

## 1. Where the stores are (from the code)

- `MihrRepository(parent, checkout)`: home `<parent>/<checkout name>-<short_key(file_identity(checkout))>/`,
  repository `home/mihr.git` (`REPOSITORY_NAME`), indexes `home/index/`.
- `EnvironmentGit(parent, checkout, build_root, lang)` (`environment_git.for_language`): same repository;
  per-build directory `home/<build root name>-<build_key>/` holding `.<lang>.lock`, `.environment-pack-*` and the
  legacy `<lang>.git`.
- `parent` = `MultiLanguageBuildConfig.path_for_private_git_livehtml`: `BF_PATH_FOR_PRIVATE_GIT_LIVEHTML`, default
  `../livehtml_git_repo` resolved against the checkout (`build_config.py:818, 883-884`).
- **Production**: `…/en-manual/livehtml_git_repo` does not exist, and Git persistence is off by default
  (`BF_LIVEHTML_ENVIRONMENT_GIT`). No production store exists; nothing in production needs restoring.
- **Evidence and test stores**: 339 `mihr.git` under `~/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE` and
  `BLENDER-CONDUCTOR-*`/`BLENDER-MIHR-*` (`store-locations.txt`, survey `raw-mihr-store-survey.json`), 1,234
  legacy per-language stores (`vi.git`/`fr.git`) plus 261 `.<lang>.git.migrated-*` copies (search depth 9;
  `en.git` not searched), the CP-2 soak stores
  (legacy layout, `BLENDER-CONDUCTOR-SOAK.dp2XGt`, `.22sILT`), the session's scratch stores
  (`cp8/c4p4/work/item2`, `cp8/f2/out-*`, `cp8/c3q/*`) and pytest `tmp_path` stores.

Raw listings (FS-6): `raw-listings/home-1.txt` (partition-auth run7 interrupt: most pins, interrupted),
`home-2.txt` (mihr-repo sessions3: seven successive sessions), `home-3.txt` (C4p-4 item 2: v5→v6 environment
upgrade and rollback), `home-4.txt` (english run35: leftover staging ref), `home-5.txt` (english run36: leftover
`tmp_pack`), `raw-soak-stores.txt` (CP-2 soak legacy stores).

## 2. Ref namespaces and the code that creates or deletes each

| Namespace | Created by | Moved / deleted by | Survey count (339 stores) |
|---|---|---|---|
| `HEAD` → `refs/heads/sources` (unborn) | `MihrRepository.initialize` (`init --bare --initial-branch=sources`) | never; no branch is ever created | every store |
| `refs/sources/observed/<lang>` | `MihrRepository.commit_snapshot` (`_move`, compare-and-swap) | never deleted; `salvage` re-fetches | 1,017 |
| `refs/sources/published/<build>/<lang>` | `MihrRepository.publish` (CAS) | never deleted | 996 |
| `refs/environment/<build>/<lang>` (environment HEAD) | `EnvironmentGit._publish` (from `bootstrap`, `update`, `commit_authoritative`) | `_set_aside_history` moves it under `refs/damaged/` | 873 |
| `refs/mihr/<build>/<lang>/pin-<commit>` | `EnvironmentGit._commit(retain=True)` from `commit_authoritative` (receipt pin: kind `edit`/`partial`/`complete`); `EnvironmentGit.retain_revision` (completed native pin, from `environment_authority.record_completed`) | `_retire_pins` only when `keep` is an int (no production caller since 202ff3c7a: `RETAINED_PINS = None`; test call sites and `tests/conductor/maintenance_interrupt.py`, RET-1); `_set_aside_history` moves them to `refs/damaged/` | 13,409 |
| `refs/mihr/<build>/<lang>/staging-<uuid>` | `EnvironmentGit._commit` (fast-import target) | `_commit` `finally` (`update-ref -d`); **a kill leaves it, nothing sweeps it** | 1 (english run35, `en`) |
| `refs/damaged/<build>/<lang>/<stamp>/...` | `EnvironmentGit._set_aside_history` | never (owner removes) | 0 |
| legacy `refs/heads/environment`, `refs/mihr/pin-<commit>` (per-language `<lang>.git`) | pre-P44 code | `_migrate_legacy` fetches into the namespaces above and renames the store to `.<lang>.git.migrated-<id>` | soak and older evidence stores |

Other files in the home (all listed in `filesystem-inventory.md` §1b): `.mihr.lock`, `.mihr.init.lock`,
`.mihr.maintenance.lock`, `index/<lang>`, `index/.<lang>.lock`, `index/.<lang>.<random>.idx` (17 left after the
partition interrupt run), `<build>-<key>/.<lang>.lock`, `objects/pack/{pack-*,multi-pack-index,tmp_pack_*}`,
`objects/info/packs`. No `packed-refs`, no reflogs (`core.logAllRefUpdates=false`), no `.mihr.git.damaged-*` in
any surveyed store.

## 3. Classes (owner 23:25 step 2) and how each is decided from the code

| Class | Definition used | How it is recognised | Retention today |
|---|---|---|---|
| **Protected** | the receipt pin (`compile-receipt.json` `environment_git.revision`) and the completed pin (`environment_git_completed.revision`) of each language | `environment_authority.protected_revisions`; `_retention_needed` refuses to run if one is missing | kept |
| **Pending** | a protected receipt pin whose `pending` list is non-empty (an acknowledged generation with documents still to render) | receipt `environment_git.pending` | kept (protected) |
| **Completed (superseded)** | a pin that was the receipt pin when the next generation started: `commit_authoritative` takes `parent = receipt pin`, so a pin that is an ancestor of a later pin or of the environment HEAD was a durable receipt pin; a native pin from `retain_revision` is completed by construction (`record_completed` writes it only after a complete native render) | ancestry on a copy (`classify.py`) or the `LiveHTML environment Git committed <lang> <sha>` / `prepared … completed pin` log lines | kept since 202ff3c7a; before that, all but the newest 64 deleted at startup |
| **Temporary transaction** | `staging-<uuid>` refs; pins of a transaction that committed but never reached the receipt (side commits: `commit_authoritative` again starts from the receipt pin, `test_unreachable_side_commits_are_removed`) | staging prefix; for pins: no descendant ref **and** not the newest pin **and** a receipt/log shows it never became the receipt pin | staging refs and side pins are kept forever today (nothing sweeps them) |
| **HEAD / legacy** | `refs/environment/<build>/<lang>`, `HEAD`, `refs/sources/*`; legacy `refs/heads/environment`, `refs/mihr/pin-*` | namespace | never deleted |

A pin with no descendant ref cannot be classified from the store alone: it is the newest pin, a failed
transaction, or a completed pin orphaned by a receipt rollback (§5). The receipt and the logs decide.

## 4. Classification of representative stores (on copies)

| Store (copy) | Protected | Completed (ancestor of a later pin/HEAD) | Native completed | Newest = HEAD | Unproven | HEAD/sources refs |
|---|---|---|---|---|---|---|
| C4p-4 item 2 (v5→v6 upgrade and rollback; receipts present) | 3 (vi receipt pin `complete`, pending 0; vi completed; fr completed) | 41 | 81 | 0 | 0 | 3 + 6 |
| f2 `out-head` / `out-fix` (receipts present) | 2 each (completed pins) | 14 | 4 | 0 | 0 | 3 + 6 |
| partition-auth run7 interrupt (no receipts kept) | — | 56 | 68 | 2 | 0 | 3 + 6 |
| CP-2 soak `dp2XGt` vi, after restoring the 159 logged pins in the copy | — | 223 | 0 | 0 | 0 | 1 |

Survey of all 339 `mihr.git`: largest per-language pin count 65 (two stores); 2 stores exceed 64. The legacy
soak stores had 223/224 (dp2XGt) and 1,083 (22sILT) pins before the 64-pin startup retention ran (§ pin-restoration.md).
In the surveyed stores only, every pin is an ancestor of a later pin or of HEAD, so in those stores no
completed pin is currently held by its own pin ref alone. This is not guaranteed in general: a receipt rollback
or a side commit leaves a completed pin reachable only through its own ref (`non-ancestor.md`), and such a pin
is lost if its ref is deleted and the store is repacked. Packed refs (`pack-refs`) reduce the per-ref file
overhead but do not bound object storage. Outputs: `classify-*.json`.

## 5. Mapping to the retention steps

- Step 1 (inventory) and step 2 (classification): §2–§4.
- Step 3 (non-ancestors): `non-ancestor.md`.
- Step 4 (measurements): `measurements.md`.
- Deleted-pin restoration (owner 00:02): `pin-restoration.md`.
