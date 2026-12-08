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
