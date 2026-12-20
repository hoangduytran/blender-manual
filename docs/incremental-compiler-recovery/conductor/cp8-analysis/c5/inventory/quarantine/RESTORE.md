# Quarantine 2026-12-20: what was moved and how to restore it

**Quarantine root:** `/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/quarantine-20261220/`. It sits
outside the build roots and outside `/tmp`, on the same volume as the repository (device 16777244).

Every move is a same-volume `rename`, so the inode, mtime, mode and owner are kept. Nothing was deleted.

The authoritative list is `manifest.tsv`. It has 15 rows, one per file, each with the original path, the
quarantine path, the sha256, the size and the mtime. A copy of `manifest.tsv` and of this file is also kept in
the quarantine root.

## Moved: 15 files

- **10 reload markers**: `build-managed/.serve_docs_reload.{49543,50599,51795,54067,54508,55399,59024,60447,64175,65527}`.
- **1 benchmark lock**: `build-managed/.manual-warm-benchmark.lock`.
- **4 retired REPEAT PKZ files**:
  - `build/vi/repeatable.pkl.gz` and `build/vi/repeatable.fingerprint`;
  - `build-managed/vi/repeatable.pkl.gz` and `build-managed/vi/repeatable.fingerprint`.

The full checks for each item are in `checks-move.json`. They were re-run immediately before each move.

## Skipped: 136 `/tmp/manual-view-*` directories

There were 127 at the time of the analysis; there are 136 now, because live test watchers keep creating them.

A move from `/tmp` (device 16777229) to the quarantine volume crosses devices. BSD `mv` then copies and
removes, but it cannot copy a Unix socket: it prints "is a socket (not copied)" and still removes the source.
This was reproduced on a scratch socket. So moving the 133 directories that are otherwise eligible would delete
their `control` socket node, which the owner forbade. Three more directories (`manual-view-63fe2xhs`,
`manual-view-a_7dhoy6`, `manual-view-g0z4adip`) were empty, not exactly a control socket, so they were uncertain
on two counts. None was moved.

Options for the owner:
- (a) A quarantine folder on the `/tmp` device but outside `/tmp`, where a rename keeps the socket node.
- (b) Accept that dead socket nodes, which have no listener and no content, are not preserved.
- (c) Leave them for the lifecycle fix in programme item 3.

## Restore procedure (exact, reversible)

1. Stop nothing. First make sure no build, LiveHTML or benchmark is using the root (`/bin/ps -axww | grep -E 'serve_docs|manual_warm_benchmark'`).
2. For each row of `manifest.tsv` you want back, with `ORIG` and `QPATH` from that row:

   ```sh
   test -e "$ORIG" && echo "refusing: $ORIG exists" || command mv -n -- "$QPATH" "$ORIG"
   shasum -a 256 "$ORIG"    # must equal the manifest sha256
   ```

   `-n` never overwrites. If a newer file now exists at the original path, the restore refuses and nothing changes.
3. To restore everything, loop over the manifest rows explicitly (no globs):

   ```sh
   tail -n +2 manifest.tsv | while IFS="$(printf '\t')" read -r ORIG QPATH SHA SIZE MTIME; do
     test -e "$ORIG" && { echo "skip (exists): $ORIG"; continue; }
     command mv -n -- "$QPATH" "$ORIG" && echo "$SHA  $ORIG" | shasum -a 256 -c -
   done
   ```

4. Restoring the reload markers recreates stale state: no process owns those PIDs or ports. Restore them only to
   reproduce the old condition.

## Restore test (done)

The test was a round trip of `build-managed/.serve_docs_reload.65527`: quarantine, then the original path, then
quarantine again (`restore-test.log`). At each step the inode (73413693), the size (5), the mtime (Dec 15
03:18:06) and the sha256 (`4fe03d27…`) were identical. The original path was absent before the restore and
after the re-quarantine.

## Checks that each moved item passed

- **Owner.** It is owned by uid 501 (hdt).
- **No holder.** `lsof` reports no holder of the path.
- **No live process names it.** No live process's command line contains the path or its name.
- **No running benchmark or server.** No `manual_warm_benchmark` process is running, and no `serve_docs` process runs on `blender-manual/build*`.
- **No reference anywhere.**
  - Not named in `build*/.translation_cache/*.json`. That is the only receipt, `build-managed/.translation_cache/vi.compile-receipt.json`; its `pending` is `{}`, and it has no `environment_git` pin.
  - Not named in `.warm-start-v1.json` or `.serve_docs_opts`.
  - Git persistence is off for this checkout, so no pin can refer to it: the private parent `../livehtml_git_repo` does not exist.
- **Reload markers.** Nothing listens on the port (`lsof -iTCP:<port>`), and the PID recorded in the marker is not running.
- **PKZ files.**
  - No reader or writer since commit 32710d5d2.
  - The warm-start receipt of `build-managed` fingerprints `vi/`. Its input fingerprint covers `tools/`, which has changed since the receipt (Dec 15 04:42), so the receipt could not match anyway. Moving the PKZ files therefore does not invalidate a usable receipt.
  - `build/` has no warm-start receipt.
