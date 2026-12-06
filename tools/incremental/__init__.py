"""Incremental LiveHTML: compile one large translation catalog into per-document shards.

Reader orientation
------------------
Blender's translators maintain one GNU gettext PO file per language, for
example::

    locale/vi/LC_MESSAGES/blender_manual.po

The PO is human-editable source data. Sphinx renders translated HTML from
compiled binary MO catalogs. This module is the bridge between those forms:
it keeps the monolithic PO as the translator-facing source of truth, but
publishes one generated MO file per Sphinx document for runtime builds.

The surrounding build invokes this module before Sphinx. A normal build runs
it once; ``sphinx-autobuild`` runs it as a pre-build hook whenever a watched
RST or PO changes. English is the source language and is therefore a no-op.

Evidence used by this explanation
---------------------------------
The legacy behavior below is derived from the examined baseline checkout, not
from benchmark estimates or an assumed Sphinx implementation:

* its ``requirements.txt`` pins Sphinx 9.1.0 and sphinx-autobuild 2025.8.25;
* its ``Makefile`` defines ``livehtml`` as one direct sphinx-autobuild command
  with no ``--watch`` or ``--pre-build`` arguments;
* its ``manual/conf.py`` sets ``locale_dirs = ["../locale/"]`` and
  ``gettext_compact = "blender_manual"`` and does not override
  ``gettext_auto_build``;
* Sphinx 9.1.0 supplies the default ``gettext_auto_build = True`` and the
  relevant behavior in ``Builder.compile_update_catalogs()``,
  ``Environment.find_files()``, ``_has_doc_changed()``, and
  ``CatalogInfo.is_outdated()/write_mo()``; and
* sphinx-autobuild 2025.8.25 constructs its watched set as the source
  directory plus explicit ``--watch`` directories.

The replacement behavior is derived from this package, the current ``Makefile``
and ``manual/conf.py``, and ``build_files/extensions/i18n_shards.py``. Function
names are included below so each claim has a direct review route.

Shortcomings of the legacy Sphinx setup
---------------------------------------
The baseline manual build used these settings and no separate compiler::

    locale_dirs = ["../locale/"]
    gettext_compact = "blender_manual"
    # gettext_auto_build retained Sphinx's default value: True

The examined Vietnamese PO in that checkout is 15,595,446 bytes. The following
limitations follow directly from the configuration and pinned dependency code.

1. PO edits are invisible to the live watcher.

   The baseline passes ``./manual`` as sphinx-autobuild's source directory and
   supplies no ``--watch`` argument. sphinx-autobuild 2025.8.25 builds
   ``watch_dirs`` from that source directory plus explicit ``--watch`` values;
   therefore ``locale/vi/LC_MESSAGES/blender_manual.po`` is not in the watched
   set and saving it is not itself a watcher event.

2. One catalog change invalidates the whole manual.

   ``gettext_compact = "blender_manual"`` maps every document to the same
   ``blender_manual.mo`` domain. Sphinx 9.1.0
   ``Environment.find_files()`` iterates over every found document, computes
   that document's domain, and calls ``note_dependency()`` with the matching MO.
   Its outdated-file check then compares every recorded dependency mtime with
   the document's last-read time. With one shared domain, the same MO path is
   recorded and checked for every document.

3. Sphinx's automatic compiler understands timestamps, not meaning.

   Sphinx 9.1.0 ``CatalogInfo.is_outdated()`` returns true when the MO is absent
   or its mtime is older than the PO mtime. It performs no byte or semantic
   comparison. Consequently a newer PO timestamp is sufficient to select the
   catalog for ``compile_update_catalogs()``; whether a ``msgstr`` changed is
   not part of that decision.

4. Selected updates read and write the monolithic catalog.

   ``CatalogInfo.write_mo()`` opens and parses the selected PO, then opens
   ``blender_manual.mo`` and serializes the resulting catalog. Because the
   configured domain is global, that code has no per-document catalog files to
   select or preserve independently.

5. The pinned writer has neither a temporary-file commit nor a locale lock.

   ``CatalogInfo.mo_path`` places the MO beside its PO in
   ``locale/<lang>/LC_MESSAGES``. ``CatalogInfo.write_mo()`` opens that final
   path directly with ``open(..., "wb")`` and writes to it. The Sphinx method
   contains no temporary path, ``os.replace()``, or per-language file lock.

Design used here
----------------
The replacement keeps translation authoring and runtime delivery separate.
The canonical monolithic PO remains the input used by the repository's
``make gettext`` and ``tools/translations/update_po.py`` workflows. Runtime
catalogs are generated build products under::

    build/.i18n_shards/locale/<lang>/LC_MESSAGES/<document-slug>.mo

The implementation addresses the legacy problems as follows.

1. Run before Sphinx and explicitly watch translation input.

   The current Make targets call this module before one-shot builds and pass it
   through ``sphinx-autobuild --pre-build`` for live builds. Those live recipes
   also pass ``--watch locale/<lang>/LC_MESSAGES`` and explicit ``--ignore``
   globs for MO, hash, lock, shard-root, and cache-root outputs. These command
   arguments place the PO in the watched set and generated outputs in the
   ignored set.

2. Give each document its own gettext domain.

   Runtime ``conf.py`` sets ``gettext_compact = False``. Sphinx then maps a
   document such as ``modeling/meshes/introduction`` to a catalog with the same
   slug. This module resolves each PO ``#:`` source location back to an RST,
   converts it to that slug, and copies the effective message into the matching
   sub-catalog. ``incremental.outdated.outdated_documents()`` (registered by the ``i18n_shards`` extension) checks the shard path
   derived from each found docname, rather than a shared global MO path.

   Every RST receives a shard, including a header-only shard when the page has
   no translated messages; this is implemented by
   ``shards.add_empty_shards_for_untranslated()``. Effective messages with no safe,
   resolvable RST location are kept in ``__orphan__.mo``. The extension only
   asks for shard paths derived from ``env.found_docs``, so the orphan shard is
   not assigned as a dependency of every page.

3. Make this module the only runtime MO writer.

   Runtime ``conf.py`` sets ``gettext_auto_build = False`` and searches the
   generated shard root before the canonical locale tree. In Sphinx 9.1.0,
   ``Builder.compile_catalogs()`` returns immediately when that setting is
   false. A stale legacy ``blender_manual.mo`` is removed by
   ``shards.delete_stale_global_mo()`` after shard emission.

4. Avoid work progressively, from cheap metadata checks to targeted writes.

   The per-language cache is evaluated in increasing cost order:

   * Tier 1 compares PO ``mtime_ns`` and size and verifies that the shard tree
     still exists. A hit performs no PO content read or PO parse; the cache
     file itself has already been read by ``state.read_cache()``.
   * Tier 2 computes a raw SHA-256. A hit handles a touched but byte-identical
     PO by refreshing only the cached stat fields.
   * Tier 3 parses the PO and compares two BLAKE2 hashes. The semantic hash
     contains only effective ``msgid``/``msgstr`` pairs; headers, comments,
     empty translations, and fuzzy translations do not masquerade as runtime
     content. The layout hash separately records ``msgid``-to-document routing,
     so moving a message between RST files cannot be mistaken for no change.
   * Tier 4 regenerates catalogs after a cache miss, or unconditionally when
     ``--force-rebuild`` requests bypassing tiers 1 through 3.

   A valid cache also stores the previous effective translation map and both
   ``msgid -> documents`` and ``document -> msgids`` indexes. When
   ``state.partial_cache_inputs()`` validates those structures and the layout hash
   is unchanged, ``compiler.shard_tier4_partial_run()`` diffs changed msgids, combines
   their old and current document edges, and rewrites or deletes only those
   document shards plus the orphan shard when necessary. A failed validation,
   changed layout hash, or missing shard directory returns ``False`` to
   ``compiler.shard_tier4_run()``, which performs the full split.

5. Preserve mtimes when output bytes are unchanged.

   Each sub-catalog is serialized in memory and compared with its existing MO.
   ``shards.write_shard_if_changed()`` returns without opening the destination when
   the byte strings match. The shard mtime therefore remains unchanged for
   byte-identical serialized output and advances when atomic replacement writes
   different bytes.

6. Detect generated-MO changes without touching RSTs in live mode.

   Sphinx 9.1.0 ``Environment.find_files()`` obtains catalog paths from
   ``CatalogRepository.catalogs``; that repository enumerates PO files. This
   runtime shard tree contains generated MO files only, so the current
   ``i18n_shards`` extension performs the missing check explicitly: it compares
   each found document's shard mtime with ``env.all_docs[docname]`` and returns
   only documents whose shard is newer.

   Live targets pass ``--no-touch-rst`` because the PO watcher already starts
   Sphinx and the extension supplies per-shard invalidation. The watched source
   directory includes those RST files, so changing an RST mtime is itself an
   additional watcher event. One-shot recipes do not pass ``--no-touch-rst``;
   their fallback touches only RSTs selected by changed msgids or document
   shard hashes. A normalized PO snapshot and cached document hashes provide
   the baselines for that fallback.

7. Publish a consistent per-language state.

   A POSIX advisory lock serializes concurrent compiler runs for one language.
   ``state.atomic_write_bytes()`` uses ``mkstemp`` followed by ``os.replace()`` for
   MO shards and cache data; ``state.write_po_snapshot()`` uses the same temporary
   file and replace pattern. In both full and partial paths, the calls are
   ordered as shard updates, legacy-MO removal, snapshot write, then cache
   write. On a run where ``state.read_cache()`` returns ``None``, stale doctree state
   and obsolete sidecars are removed before cache-tier evaluation.

Package layout for reviewers
----------------------------
Feature-neutral entry identity, effective translations and page resolution
live in ``common.page_mapping`` (shared with the server's PO watcher).

    smart_mo_compile.py   command line (launcher stage, sphinx-autobuild --pre-build)
    compiler.py           tiers 1-3, partial or full tier 4, language lock
    shards.py             per-document shard split, byte-compared writes
    state.py              tier cache, PO snapshot, purges
    touch.py              RST-touch fallback for one-shot builds
    run_config.py         one language's view of the build configuration

    main
      -> parse_args                 one ShardRunConfig
      -> main_shard                 validate PO, create dirs, acquire lock
      -> shard_locked_body          evaluate cache tiers 1 through 3
      -> shard_tier4_run            select partial or full regeneration
         -> shard_tier4_partial_run update only affected indexes and shards
         -> catalog_to_shards       full msgid/document partition fallback
         -> emit_shards             write changed bytes, delete stale shards

Persistent artifacts
--------------------
With the current Make arguments and CLI defaults, generated state lives under
the build directory alongside the Sphinx doctrees::

    <cache_dir>/<lang>.pkl
        Stat fields, raw/semantic/layout hashes, translation baseline,
        msgid/document indexes, and per-document shard hashes.

    <cache_dir>/<lang>.po.snapshot
        Normalized previous PO used by the RST-touch fallback.

    <cache_dir>/<lang>.lock
        Per-language advisory lock file.

    <shard_root>/<lang>/LC_MESSAGES/<document-slug>.mo
        Generated runtime catalogs consumed by Sphinx.

The monolithic PO is the translator input and shard MOs are generated runtime
output. In both regeneration paths, ``state.write_cache()`` is called after shard
and snapshot writes; its atomic replacement leaves either the previous cache
bytes or the newly assembled payload, rather than an in-place partial pickle.
"""
