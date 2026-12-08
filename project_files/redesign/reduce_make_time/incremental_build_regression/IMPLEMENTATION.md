# Minimal candidate

Expand the existing reverse include map to ordinary RST, walk through both source types, and deduplicate document domains. Cache closures only in memory for the current compiler invocation. Keep fragments out of standalone domains and skip common literal blocks and literal/code includes. This scanner is not a full Sphinx parser: it does not model all directive contexts, Sphinx source exclusions, or per-message clipping by include options. A clipped include can conservatively receive translations it does not use.

Phase 5 adds a final PO-generation stat after cache-hit validation in tiers 1 through 3. An observed mismatch returns nonzero without replacing cache state; there is no internal retry or launcher change. No reference-routing optimization was merged. To reuse the existing indexes safely, first distinguish effective message membership and raw filenames from the resolved layout. The partial writer drops cleared entries from the indexes, so it cannot reuse the indexes as a complete reference map after new translations become effective. A source stamp must also track additions, removals, aliases, include edits and configuration relevant to routing; the current fragment stamp alone is not sufficient proof.

Only the shard writer and regression tests are changed. The writer preserves
the raw byte fast path and only parses catalogs after bytes differ.

```python
# Previous: write_shard_if_changed(), after reading the existing MO.
if existing == new_bytes:
    return False
```

```python
# Candidate: the same fast path, followed by runtime comparison.
if existing == new_bytes:
    return False
if existing is not None:
    try:
        if _runtime_catalog(existing) == _runtime_catalog(new_bytes):
            return False
    except (OSError, ValueError, LookupError, struct.error):
        pass  # Replace an unreadable existing shard.
```

`_runtime_catalog()` uses GNU gettext's decoded entries, preserving context
and plural indexes. It compares catalog metadata except the explicit
translator, team and creation/revision date fields. Encoding and plural
rules still participate. No new cache, manifest, configuration or launcher
path is introduced. Existing readable shards with equivalent payload keep
their bytes and mtimes; provenance-only header metadata may remain old.

Phase 2 uses `current_docs = entry_documents(catalog, srcdir, po_dir)` in
`shard_locked_body()`. Previously `hash_shard_layout()` resolved all references
and discarded the map; partial resolved changed references again and full
resolved all references again. Now pass the same mapping into layout hashing
and tier 4, with partial taking only changed message keys. All catalog rows
are still read on a parsed-tier miss to validate routing; only selected
domains are compiled on partial. No state schema changed.

```python
current_docs = entry_documents(catalog, config_record.srcdir, config_record.po_dir)
layout_hash = hash_shard_layout(catalog, config_record, msgid_to_docs=current_docs)
# Partial writer uses only changed entries:
current_changed_docs = {mid: current_docs[mid] for mid in changed_msgids if mid in current_docs}
```

`shard_tier4_run()` reports its specific full gate; partial reports effective
entry and domain counts. The navigation hook keeps the same three signature
inputs but records per-component digests, with distinct recovery, structural,
and unchanged logs; it does not change its page-selection policy.

Phase 3 reuses the fragment fix: `entry_documents()` resolves fragment parents
and traverses nested includes before computing the page shards. The compiler
captures a stamp before resolution and checks it before persisting. An
unverified stamp blocks warm cache shortcuts until routing is recomputed.
The missing-source check is unchanged. The migration reassigns one bogus
fragment domain to real includers; runtime-equivalent catalog bytes still
retain their existing MO files.

Phase 4 replaces publication-time PO stat sampling with the initial
generation (mtime, size, ctime, device, inode). The generation must match
after raw hashing and again after parsing. Changes detected before emission
return an error without publishing; later saves leave the cache bound to
the previous generation. This is POSIX generation revalidation, not an
immutable file copy or a cross-process GUI lock.

```python
generation = _po_generation(config_record.po_path)
raw_hash = sha256_file(config_record.po_path)
# Validate the same generation after hashing and after load_po().
runtime_metadata = runtime_metadata_fingerprint(catalog)
# Tier 3 and partial require the same runtime metadata.
# Cache publication uses generation, never fresh path stats.
```

Runtime metadata and runtime-equivalence now both use _runtime_headers()
over GNU gettext metadata from emitted MO bytes. The additional key in the
existing v3 cache means old records receive one verified full pass without
discarding doctrees or rewriting equivalent MO shards.
