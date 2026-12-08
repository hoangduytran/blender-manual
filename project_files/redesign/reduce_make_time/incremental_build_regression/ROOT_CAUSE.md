# Root cause and evidence limits

1. On December 8 at 03:07, all 2,452 Vietnamese MO files were written. No manual
   RST had a December 8 mtime. Against the older preserved deployment backup,
   1,714 catalogs had the same translated entries but different metadata and
   738 had different entries. The backup is not the immediate pre-edit state.
2. `new_sub_catalog()` copies PO headers into every shard.
   `write_shard_if_changed()` originally accepted only byte equality. A full
   pass therefore propagates PO revision date, translator and language-team
   metadata into otherwise equivalent MO files. The matched A/C replay
   reproduces this independently of the PO watcher and server.
3. `outdated_documents()` maps each page to its MO domain and adds pages whose
   shard mtime exceeds `env.all_docs[docname]`. Sphinx also considers source,
   dependency and environment validity independently. The incident's immediate
   prior environment and complete command log were not available; the exact
   reason split for 2,450 pages, and why that compiler run took its full path,
   cannot be reconstructed from the surviving files.
4. `navigation_signature()` hashes title, serialized TOC and toctree includes.
   It does not hash ordinary paragraphs or MO mtimes. The deployed message also
   covers pending recovery; a marker survived the incident. The actual original
   signature delta is unknown. Neither the marker nor the PPI warning proves
   what initiated the rewrite. Do not narrow genuine navigation invalidation.
5. `shared_assets.progress.on_env_check_consistency()` prints document and image
   inventory. Actual images examined and copied come from the later
   `builder.images` loop. Warm narrow runs can visit zero images in that loop;
   Sphinx still runs static and extra-asset stages. The incident's physical
   copy/link totals are unavailable.
6. Port 8000 used `--no-search-html-rebuild`, so the running server's PO watcher
   did not own HTML dispatch. Parallel external triggers cannot be ruled in or
   out. The version_switch.js 404 is emitted before lookup to suppress the
   remote version request; the local server injects its own language switcher.

## Phase 2: compiler gates

`shard_locked_body()` reads `build/.translation_cache/vi.pkl` under the per-
language lock. The cache stores PO stat/raw/effective hashes, the effective
routing hash, old effective messages, both message-to-page indexes and shard
hashes. The PO snapshot accompanies it. Tiers 1/2/3 test stat, raw bytes, then
effective messages plus resolved routing, respectively, and require cached
outputs and their sources to exist. A timestamp or provenance-only edit is not
intrinsically a full trigger: unchanged content can hit tiers 2/3.

When those tiers miss, partial compilation needs valid indexes, the same
effective routing hash, the shard directory, and a nonempty effective delta.
It uses old and current references to select domains (a set), and handles
orphan entries separately. A fuzzy/add/remove change can alter the hash even
if the text's source references stay put: the hash includes **only effective
entries**. Missing or incompatible state, changed effective routing, missing
output directory, no effective delta after a validation miss, and explicit
`--force-rebuild` can take the full path. No gates were removed in Phase 2.

The surviving deployed cache names
`video_editing/edit/montage/modifiers/_common/masking.rst`. Its catalog exists
but validation looks for `masking.rst.rst`. A normal warm Make invocation
reproduced the full compiler fallback with zero effective changes for this
reason. That is distinct from the original incident: the old and new surviving
checkpoints have different layout hashes but are not adjacent. Partial can
still succeed despite the bad slug, as the ordinary paragraph replay proves.

## Phase 2: GUI and HTML state

In the GUI's `html_visualisation/panel.py`, `_build_and_open_worker()` calls
`merge_current_po_to_locale_po()` or `merge_table_content_to_locale_po()`.
They update existing entries by identity and keep locale references. The
file variant skips fuzzy/empty input and clears fuzzy on installed rows; table
rows can explicitly clear translations. `write_po_file()` applies optional
header policy at save time, including automatic revision date, even when the
effective translations are unchanged. Merge scope selects inputs, not compiler
flags. Offline it invokes `make -e BF_LANG=vi html` in the Manual checkout.
Online it touches unique references of the currently viewed message and
relies on the existing live build. The separate server-start command is
`make -e BF_LANG=vi O=<host/port options> livehtml`. Duplicate watchers and
historical GUI working-directory/environment were not observed directly.

The compiler cache records **compiled** state, not published HTML. Sphinx
compares MO timestamps with last reads. A failed Sphinx build may discard its
environment; navigation's pending marker survives an interrupted structural
write and clears on success. Do not tie compiler cache reuse to serving success
by discarding compiler state after every HTML error.
