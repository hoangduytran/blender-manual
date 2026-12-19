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

from enum import StrEnum
from typing import Any


class _Parsed:
    """A search-index format that keeps what it loaded."""

    def __init__(self, format: Any) -> None:
        self.format = format
        self.frozen: Any = None

    def load(self, stream):
        """Load the search index from *stream* with the wrapped format and keep the parsed data."""
        self.frozen = self.format.load(stream)
        return self.frozen


# Checked against Sphinx 9.1. The extension relies on these private names;
# if a later Sphinx lacks one, the build stops instead of changing silently.
SPHINX_TESTED = (9, 1)
_MINOR_VERSION_PARTS = len(SPHINX_TESTED)   # major.minor compared
_RELEASE_VERSION_PARTS = 3                  # major.minor.micro reported
_BUILDER_NAMES = ('load_indexer', 'dump_search_index')
_INDEXER_NAMES = ('_index_entries', '_mapping', '_title_mapping', 'formats', 'load')
_EXTENSION = 'native_index_entries'
_UPSTREAM_ISSUE = '#14877'
_BUILDER_INITED = 'builder-inited'
# Set on the installed load_indexer: a prewarmed renderer emits builder-inited again.
_KEEPS_ATTR = 'keeps_index_entries'


class FrozenKey(StrEnum):
    """Keys of Sphinx's frozen search index (``IndexBuilder.freeze``) read here."""

    DOCNAMES = 'docnames'
    INDEX_ENTRIES = 'indexentries'


# The third element of a frozen index-entry reference: ``main_entry == 'main'``.
_MAIN_ENTRY = 'main'
_NOT_MAIN_ENTRY = ''


def _require(owner, names) -> None:
    """Raise ``RuntimeError`` naming the Sphinx version when *owner* lacks one of *names*."""
    missing = [name for name in names if not hasattr(owner, name)]
    if missing:
        import sphinx
        raise RuntimeError(f'{_EXTENSION} was checked against Sphinx {SPHINX_TESTED}, '
                           f'and Sphinx {sphinx.__version__} lacks {missing}')


def check_version(version=None) -> None:
    """Stop on a Sphinx outside the verified range (Sphinx 9.1.x; review of 6fef4932).

    A later Sphinx may fix the defect itself (upstream #14877) or change the
    index format: this extension is then reviewed, not applied silently.
    """
    if version is None:
        import sphinx
        version = sphinx.version_info
    is_tested_version = tuple(version[:_MINOR_VERSION_PARTS]) == SPHINX_TESTED
    if not is_tested_version:
        tested = ".".join(map(str, SPHINX_TESTED))
        found = ".".join(map(str, version[:_RELEASE_VERSION_PARTS]))
        raise RuntimeError(f'{_EXTENSION} is verified for Sphinx {tested}.x '
                           f'only, not {found}: review it against upstream {_UPSTREAM_ISSUE}')


def restore(indexer, frozen, keep) -> int:
    """Set the index entries of the pages in *keep* from *frozen*; return how many pages hold entries.

    ``freeze`` writes each entry under its lower-cased text with the page's
    position, the target id and ``main_entry == 'main'``; the restored tuples
    freeze to the same values. Kept pages always take what the loaded index
    holds, as Sphinx does for their titles and terms, even in a warm process
    whose memory may hold an older version (review of f257bbf32). Pages
    Sphinx writes again are left to ``feed``.
    """
    has_index_entries = isinstance(frozen, dict) and isinstance(frozen.get(FrozenKey.INDEX_ENTRIES), dict)
    if not has_index_entries:
        return 0
    names = frozen[FrozenKey.DOCNAMES]
    found: dict[str, set[tuple[str, str, str]]] = {}
    for entry, references in frozen[FrozenKey.INDEX_ENTRIES].items():
        for position, target, main in references:
            doc = names[position]
            if doc in keep:
                found.setdefault(doc, set()).add((entry, target, _MAIN_ENTRY if main else _NOT_MAIN_ENTRY))
    for doc in keep:
        if doc in found:
            indexer._index_entries[doc] = sorted(found[doc])
        else:
            indexer._index_entries.pop(doc, None)
    return len(found)


def before_dump(indexer) -> None:
    """Make an incremental index freeze as a clean build's does.

    A clean build feeds pages in sorted order, and ``freeze`` lists each
    term's references in the order of ``_index_entries``: restored pages
    come first otherwise, so order it by page. ``prune`` leaves empty term
    lists for words no page holds any more, which a clean build never
    writes: drop them (owner: the clean build is the reference; deleted
    entries are removed).
    """
    entries = sorted(indexer._index_entries.items())
    indexer._index_entries.clear()
    indexer._index_entries.update(entries)
    for mapping in (indexer._mapping, indexer._title_mapping):
        for word in [word for word, pages in mapping.items() if not pages]:
            del mapping[word]


def _install(app) -> None:
    """Wrap the HTML builder's index load and dump so incremental builds keep every page's index entries.

    Runs at ``builder-inited``; does nothing for a builder that is not a
    ``StandaloneHTMLBuilder``, or when the wrapper is already installed (a
    prewarmed renderer emits ``builder-inited`` again for each render).
    Checks the Sphinx version and the private builder names first and
    raises ``RuntimeError`` when they do not match (:func:`check_version`).

    Replaces two builder methods on the instance:

    - ``load_indexer``: loads ``searchindex.js`` through a format wrapper
      that keeps the parsed data, drops the entries of pages no longer in
      the environment, and restores (:func:`restore`) the entries of every
      page that is not written again;
    - ``dump_search_index``: orders the entries and drops empty term lists
      (:func:`before_dump`) before the native dump.
    """
    builder = app.builder
    from sphinx.builders.html import StandaloneHTMLBuilder
    if not isinstance(builder, StandaloneHTMLBuilder):
        return
    # A prewarmed renderer emits builder-inited again for each render.
    if getattr(builder.load_indexer, _KEEPS_ATTR, False):
        return
    check_version()
    _require(builder, _BUILDER_NAMES)
    load_indexer, dump_search_index = builder.load_indexer, builder.dump_search_index

    def load_with_index_entries(docnames):
        """Load the previous index as Sphinx does, then restore the index entries of the pages kept.

        The indexer's ``load`` is replaced on the instance for the duration of
        the native call only (removed in ``finally``), so the parsed data of the
        file Sphinx just read is captured without reading it again.
        """
        indexer = builder.indexer
        _require(indexer, _INDEXER_NAMES)
        parsed = None

        def load(stream, format):
            """Load through a :class:`_Parsed` wrapper of the requested format, keeping what it parsed."""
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

    def dump_as_clean_build():
        """Order the index entries as a clean build does, then dump the search index natively."""
        if builder.indexer is not None:
            before_dump(builder.indexer)
        dump_search_index()

    setattr(load_with_index_entries, _KEEPS_ATTR, True)
    builder.load_indexer = load_with_index_entries
    builder.dump_search_index = dump_as_clean_build


def setup(app):
    """Connect :func:`_install` to ``builder-inited``; parallel read and write are safe."""
    app.connect(_BUILDER_INITED, _install)
    return {'version': '1.0', 'parallel_read_safe': True, 'parallel_write_safe': True}
