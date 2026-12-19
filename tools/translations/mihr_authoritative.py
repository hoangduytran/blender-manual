"""The native baseline and checks that MIHR's direct publication shares.

What a direct publication may assume of native Sphinx: the supported
extensions and listeners (``_supported``), the native baseline of a proven
render (:func:`native_baseline`, :func:`baseline_current`), the translated
doctree leaves (:func:`replace_leaves`), the page's native search terms
(:func:`index_terms`) and the REPEAT records (:func:`repeat_unchanged`,
:func:`verified_repeat`). The multi-document lane (``mihr_multi_proof``,
``mihr_multi_render``) and English edits (``mihr_english``) use them.
"""

from enum import StrEnum
from pathlib import Path
import pickle
import threading
import weakref

from docutils.utils import DependencyList, new_document
from sphinx.search import IndexBuilder
from sphinx.transforms.i18n import _NodeUpdater
from sphinx.util.docutils import LoggingReporter
from sphinx.util.i18n import format_date

from common.constants import HTML_SUFFIX, ManualExtension, RepeatableEnv
from common.durability import file_version
from translations.compiler_receipt import safe_slug
from translations.mihr_keys import NATIVE_INDEX, SearchIndexKey, NativeBaseline


class _PreviewExtension(StrEnum):
    """Shared-asset preview extensions; Sphinx retains these registration names for existing environments."""

    STAGE5D_GUARD = 'shared_stage5d_guard_preview'
    DOCUMENT = 'shared_stage6_document_preview'


class _SphinxExtension(StrEnum):
    """The Sphinx and third-party extensions the qualified Manual uses."""

    MATHJAX = 'sphinx.ext.mathjax'
    TODO = 'sphinx.ext.todo'
    INTERSPHINX = 'sphinx.ext.intersphinx'
    COPYBUTTON = 'sphinx_copybutton'


# Only the extensions used by the qualified managed Manual, plus native fixtures
# (``native_index_entries`` is set up by search_index_builder in the Manual and
# named directly by fixtures whose native oracle must be the clean-build index).
_EXTENSIONS = frozenset({*ManualExtension, *_SphinxExtension, *_PreviewExtension})
_MANAGED_LISTENERS = {
    'resources.managed_sphinx_hook', 'resources.urls',
    'livehtml.sphinx_documents', 'incremental_build.document_removals',
}
# Top-level modules whose event listeners are native Sphinx or a supported theme.
_NATIVE_LISTENER_PACKAGES = frozenset({'sphinx', 'sphinxcontrib', 'furo', 'alabaster'})
_SUPPORTED_THEMES = frozenset({'furo', 'basic'})
# The events whose listeners must all be native or managed for a direct render.
_CHECKED_EVENTS = ('source-read', 'include-read', 'doctree-read', 'env-purge-doc', 'env-updated',
                   'env-get-updated', 'doctree-resolved', 'html-page-context', 'build-finished')
# The only last-updated format whose rendering a page can be bound to.
_STABLE_DATE_FORMAT = '%Y-%m-%d'
_LAST_UPDATED = 'last_updated'
# Page metadata that keeps a page's body out of the search index.
_NO_SEARCH_METADATA = frozenset({'no-search', 'nosearch'})
# The term maps an ``IndexBuilder`` aliases from the environment.
_INDEXER_MAPS = ('_titles', '_filenames', '_mapping', '_title_mapping', '_all_titles', '_index_entries')


def _footer(app):
    fmt = app.config.html_last_updated_fmt
    if fmt is None:
        return None
    if fmt != _STABLE_DATE_FORMAT:
        raise ValueError('MIHR document freshness requires a stable native date format')
    return format_date(fmt, language=app.config.language, local_time=not app.config.html_last_updated_use_utc)


def _listeners_are_native_or_managed(app) -> bool:
    """Whether every listener of the checked events is native Sphinx, a supported extension or managed."""
    native_packages = _NATIVE_LISTENER_PACKAGES | {extension.partition('.')[0] for extension in _EXTENSIONS}
    for event in _CHECKED_EVENTS:
        for listener in app.events.listeners.get(event, ()):
            module = getattr(listener.handler, '__module__', '') or ''
            is_managed = module in _MANAGED_LISTENERS
            is_native = module.partition('.')[0] in native_packages
            if not (is_managed or is_native):
                return False
    return True


def _supported(app):
    """Whether MIHR may replace a native render of *app*: known extensions, theme and index, no pending journal.

    A configuration MIHR cannot reproduce exactly (an unknown extension or
    listener, another theme or search index, ``reread_always``, or a document
    addition or removal still to publish) makes every page render natively.
    """
    # In order, as each check is only defined when the previous ones hold
    # (a non-HTML builder has no ``searchindex_filename``).
    has_only_known_extensions = set(app.config.extensions) <= _EXTENSIONS
    if not has_only_known_extensions:
        return False
    uses_supported_theme = app.config.html_theme in _SUPPORTED_THEMES
    rereads_always = bool(app.env.reread_always)
    if not uses_supported_theme or rereads_always:
        return False
    uses_native_index = app.builder.searchindex_filename == NATIVE_INDEX
    if not uses_native_index:
        return False
    has_document_extension = _PreviewExtension.DOCUMENT in app.config.extensions
    if has_document_extension:
        # Function level, as before C3a: only configurations with the document extension load it, and the
        # edge is recorded with the function kind in CYCLE_EDGES (the C5 knot).
        from incremental_build.document_removals import pending_changes

        if pending_changes(app):
            return False
    return _listeners_are_native_or_managed(app)


def has_repeat_extension(app) -> bool:
    """Whether the REPEAT extension is loaded (it then extracts records on translated HTML builds)."""
    return ManualExtension.REPEATABLE_BUILDER in app.extensions


def repeat_qa_enabled(app) -> bool:
    """Return whether the REPEAT extension is loaded and writes its QA catalogue.

    :param app: the Sphinx application of the render.
    :returns: True when the extension is loaded and ``is_check_repeatable``
        (read as a plain config attribute, as ``repeatable_builder`` reads it) is true.
    """
    return has_repeat_extension(app) and bool(app.config.is_check_repeatable)


def qa_artifacts(app):
    """The REPEAT catalogue a native render wrote, which a MIHR baseline is bound to."""
    if repeat_qa_enabled(app):
        return (app.config.repeatable_po_filename,)
    return ()


def _qa_versions(app, out: Path) -> dict:
    return {name: file_version(out / name) for name in qa_artifacts(app)}


def _index_version(app, out: Path):
    return file_version(out / NATIVE_INDEX) if app.builder.search else None


def native_baseline(app, dependent_html):
    """Bind direct reconciliation to the files verified by a native render (its JSON form)."""
    out = Path(app.outdir)
    try:
        if not _supported(app):
            return None
        footer = _footer(app)
        if footer != app.builder.globalcontext.get(_LAST_UPDATED):
            return None
        baseline = NativeBaseline(footer=footer, dependent_html=dependent_html,
                                  index=_index_version(app, out), qa=_qa_versions(app, out))
        return baseline.to_dict()
    except (OSError, RuntimeError, ValueError):
        return None


def _read_baseline(stored) -> NativeBaseline | None:
    """The stored native baseline, or ``None`` when *stored* is not a current one."""
    try:
        return NativeBaseline.from_dict(stored)
    except (KeyError, TypeError, ValueError):
        return None


def baseline_current(app, stored):
    """Whether a stored native page baseline still matches this application's native state.

    The baseline holds only while the configuration is supported, the footer,
    the dependent pages, the QA files and the search index are the versions it
    recorded. An unreadable baseline, or any error reading the current state,
    counts as not current.
    """
    baseline = _read_baseline(stored)
    if baseline is None:
        return False
    out = Path(app.outdir)
    dependents = baseline.dependent_html
    has_valid_dependents = isinstance(dependents, dict) and all(safe_slug(doc) for doc in dependents)
    if not has_valid_dependents:
        return False
    try:
        if not _supported(app):
            return False
        if baseline.footer != _footer(app):
            return False
        current_dependents = {doc: file_version(out / (doc + HTML_SUFFIX)) for doc in dependents}
        if dependents != current_dependents:
            return False
        if baseline.qa != _qa_versions(app, out):
            return False
        return baseline.index == _index_version(app, out)
    except (OSError, KeyError, RuntimeError, ValueError):
        return False


def replace_leaves(update):
    """Replace each translated node of *update*'s doctree as native Locale does (``update_leaves``).

    Every replacement is already Sphinx's own parse of its message, validated
    by ``mihr_multi_occurrences.prepare_document``.

    :param update: the document's ``FragmentUpdate``; each of its
        ``replacements`` is a node of ``update.doctree`` and its new node.
    :returns: None. The doctree changes in place: each node takes its new
        node's children.
    :raises: nothing of its own. Sphinx's ``update_leaves`` only moves
        children; every check that can refuse an occurrence ran in
        ``prepare_document``, whose ``None`` the caller turns into a native
        render before this is reached.
    """
    for node, patch in update.replacements:
        _NodeUpdater(node, patch, update.doctree, noqa=False).update_leaves()


# CP-5: one stem memo per search language object kind, shared by every
# document of a generation. Sphinx memoises stems per ``feed`` call only; the
# stemmers are pure functions of the word, so sharing changes no result.
_STEMS: dict = {}


def _shared_stems(lang):
    """Make *lang*'s stemmer read and fill the memo of its search language kind (:data:`_STEMS`).

    :param lang: the ``SearchLanguage`` of a document's local ``IndexBuilder``.
    :returns: None. ``lang.stem`` is replaced on this object only; the memo
        is shared with every later object of the same kind and language.
    :raises: nothing itself; the replaced ``stem`` raises what the native one raises for a word,
        and memoises nothing then.
    """
    key = (type(lang).__module__, type(lang).__qualname__, lang.lang)
    memo = _STEMS.setdefault(key, {})
    stem = lang.stem

    def cached(word):
        try:
            return memo[word]
        except KeyError:
            memo[word] = value = stem(word)
            return value

    lang.stem = cached


def index_terms(app, doc, tree, frozen):
    """Read the native title and body term sets from one updated document.

    :param app: the Sphinx application of the render.
    :param doc: the document name.
    :param tree: the document's updated doctree (already serialized); it is
        resolved in memory, as native Sphinx resolves the page it writes.
    :param frozen: the native search index the generation loaded.
    :returns: ``IndexBuilder.get_terms`` for this document alone: its body
        terms and its title terms, the document numbered ``0``.
    :raises ValueError: the native search inventory's version differs from
        *frozen*'s, so the terms would not fit the loaded index.
    """
    builder, env = app.builder, app.env
    indexer = IndexBuilder(env, app.config.html_search_language or app.config.language,
                           app.config.html_search_options, app.config.html_search_scorer)
    _shared_stems(indexer.lang)
    if frozen[SearchIndexKey.ENV_VERSION] != indexer._env_version:
        raise ValueError('Native search inventory version changed')
    # The constructor aliases the environment's maps. This local collector
    # needs just one document and must never persist its postings in env.
    for field in _INDEXER_MAPS:
        setattr(indexer, field, {})
    # The caller has already serialized the read form. Resolve this same tree
    # in memory to avoid deserializing a second copy for native search.
    tree.settings.env = env
    tree.reporter = LoggingReporter(str(env.doc2path(doc)))
    resolved = env.get_and_resolve_doctree(doc, builder, tags=builder.tags, doctree=tree)
    title = env.longtitles[doc].astext()
    is_unsearchable = bool(_NO_SEARCH_METADATA & env.metadata.get(doc, {}).keys())
    indexed = new_document('') if is_unsearchable else resolved
    indexer.feed(doc, env.doc2path(doc, base=False), title if indexed is resolved else '', indexed)
    return indexer.get_terms({doc: 0})


def pickle_doctree(tree, stream):
    # Use the on-disk representation from Sphinx 9.1 Builder.write_doctree.
    tree.reporter = None
    tree.transformer = None
    tree.settings = tree.settings.copy()
    tree.settings.warning_stream = None
    tree.settings.env = None
    tree.settings.record_dependencies = DependencyList()
    pickle.dump(tree, stream, pickle.HIGHEST_PROTOCOL)


# The REPEAT records each MIHR publication verified, by application and
# document: the records its environment commit encodes (``verified_repeat``).
_VERIFIED_REPEAT = weakref.WeakKeyDictionary()
_VERIFIED_REPEAT_LOCK = threading.Lock()


def repeat_unchanged(app, doc: str, tree) -> bool:
    """Whether native Sphinx would extract the REPEAT records *doc* already has from *tree*.

    Every MIHR publication asks this of each page it publishes: a page whose
    records would change renders natively. The extension records REPEAT
    entries only on translated HTML builds (``repeatable_builder``); there is
    nothing to compare on any other. A page found unchanged is remembered for
    :func:`verified_repeat`.
    """
    if not has_repeat_extension(app):
        return True
    from _doctree_extract import is_html_builder, is_translated_language
    from repeatable_builder import _build_context, extract_repeatable_records

    keeps_repeat_records = is_html_builder(app) and is_translated_language(app.config.language)
    if not keeps_repeat_records:
        return True
    records = extract_repeatable_records(tree, _build_context(app, doc))
    if records != getattr(app.env, RepeatableEnv.RECORDS.value).get(doc):
        return False
    with _VERIFIED_REPEAT_LOCK:
        _VERIFIED_REPEAT.setdefault(app, {})[doc] = records
    return True


def verified_repeat(app, docs) -> dict | None:
    """``{document: records}`` for an environment commit of *docs*, each checked by :func:`repeat_unchanged`.

    ``None`` when the build keeps no REPEAT records. A document published
    without the check is refused here, so a commit never carries REPEAT
    files a later bootstrap would reuse without the check behind them.
    Each check is used once: the entries are removed here, so a later
    commit in the same process needs its own check.
    """
    if getattr(app.env, RepeatableEnv.RECORDS.value, None) is None:
        return None
    with _VERIFIED_REPEAT_LOCK:
        verified = _VERIFIED_REPEAT.get(app, {})
        missing = sorted(doc for doc in docs if doc not in verified)
        if missing:
            raise RuntimeError(f'REPEAT records of {", ".join(missing)} were not checked against the published doctree')
        return {doc: verified.pop(doc) for doc in docs}


def gains_reading_hint(node):
    """Whether the project's reading-hint annotation would mark this updated node.

    The annotation (``reading_hint_metadata.mark_document``) runs at doctree
    read; its decision depends only on the node, its msgid and its text, so
    it is asked on a copy and the tree is left untouched.
    """
    from reading_hint_metadata import _has_marker, mark_document

    probe = node.deepcopy()
    mark_document(probe)
    return _has_marker(probe)
