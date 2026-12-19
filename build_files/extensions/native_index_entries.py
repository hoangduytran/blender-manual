"""Keep the index entries of unchanged pages in Sphinx's native ``searchindex.js``.

Sphinx 9.1's incremental HTML build loses them. ``IndexBuilder`` keeps each
page's index entries (``.. index::`` and glossary terms) in
``env._search_index_index_entries``. The search index is fed during the write
phase, after the environment is pickled, so the pickled map stays empty.
``IndexBuilder.load`` then restores the terms and titles of the pages that are
not written again from ``searchindex.js``, but not their index entries. An
incremental build therefore writes ``indexentries`` for the re-read pages only,
while a fresh build has every page's (reproduced on official Sphinx 9.1.0,
ENGLISH-RST §6h-2d).

This extension restores them from the same ``searchindex.js`` that Sphinx has
just loaded, for the pages Sphinx keeps, so an incremental build writes what a
fresh build would. The file is parsed once: the format object Sphinx passes to
``IndexBuilder.load`` is wrapped to keep the parsed data. Owner decision,
2026-12-19 01:01 UTC: correct this defect separately and keep the native
``searchindex.js`` format.

It is set up from ``search_index_builder.setup`` (``app.setup_extension``), so
the configured ``extensions`` list does not change: a change there would make
Sphinx discard every environment (``CONFIG_EXTENSIONS_CHANGED``).
"""

from __future__ import annotations

from typing import Any


class _Parsed:
    """A search-index format that keeps what it loaded."""

    def __init__(self, format: Any) -> None:
        self.format = format
        self.frozen: Any = None

    def load(self, stream):
        self.frozen = self.format.load(stream)
        return self.frozen


def restore(indexer, frozen, keep) -> int:
    """Put back the index entries of the pages in *keep* from *frozen*; return how many pages gained them.

    ``freeze`` writes each entry under its lower-cased text with the page's
    position, the target id and ``main_entry == 'main'``; the restored tuples
    freeze to the same values. Pages Sphinx writes again are left to ``feed``,
    and a page already holding entries (a warm process) is left as it is.
    """
    if not isinstance(frozen, dict) or not isinstance(frozen.get('indexentries'), dict):
        return 0
    names = frozen['docnames']
    found: dict[str, set[tuple[str, str, str]]] = {}
    for entry, references in frozen['indexentries'].items():
        for position, target, main in references:
            doc = names[position]
            if doc in keep:
                found.setdefault(doc, set()).add((entry, target, 'main' if main else ''))
    restored = 0
    for doc in sorted(found):
        if doc not in indexer._index_entries:
            indexer._index_entries[doc] = sorted(found[doc])
            restored += 1
    return restored


def _install(app) -> None:
    builder = app.builder
    # A prewarmed renderer emits builder-inited again for each render.
    if not hasattr(builder, 'load_indexer') or getattr(builder.load_indexer, 'keeps_index_entries', False):
        return
    load_indexer = builder.load_indexer

    def load_with_index_entries(docnames):
        indexer = builder.indexer
        parsed = None

        def load(stream, format):
            nonlocal parsed
            parsed = _Parsed(indexer.formats[format] if isinstance(format, str) else format)
            return type(indexer).load(indexer, stream, parsed)

        indexer.load = load
        try:
            load_indexer(docnames)
        finally:
            del indexer.load
        env = builder.env
        # A page removed since (or a warm process's stale page) has no
        # position in the next freeze: drop its entries, as prune does for
        # titles.
        for doc in [doc for doc in indexer._index_entries if doc not in env.all_docs]:
            del indexer._index_entries[doc]
        if parsed is not None:
            restore(indexer, parsed.frozen, set(env.all_docs).difference(docnames))

    load_with_index_entries.keeps_index_entries = True
    builder.load_indexer = load_with_index_entries


def setup(app):
    app.connect('builder-inited', _install)
    return {'version': '1.0', 'parallel_read_safe': True, 'parallel_write_safe': True}
