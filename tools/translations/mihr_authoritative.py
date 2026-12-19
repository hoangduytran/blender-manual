"""Reconcile one qualified translation paragraph without a native page build."""

from dataclasses import asdict, replace
from enum import StrEnum
import io
import json
from pathlib import Path
import pickle
import resource
import threading
import time
import weakref

from docutils import nodes
from docutils.utils import DependencyList, new_document
from sphinx.search import IndexBuilder, js_index
from sphinx.transforms.i18n import _NodeUpdater
from translations.mihr_parse import translated_paragraph, translating
from sphinx.util.docutils import LoggingReporter
from sphinx.util.i18n import format_date

from common.constants import HTML_SUFFIX, ManualExtension, RepeatableEnv
from common.durability import FileVersion, file_version, replace_file, sync_directory
from translations.compiler_receipt import safe_slug
from translations.mihr_keys import (
    MASTER_DOCTREE_CACHE, NATIVE_INDEX, NS_PER_US, PERMISSION_BITS, BaseKey, SearchIndexKey, InputKey, NativeBaseline, OutputKey,
    ProofKey, TimingMetric, elapsed_ms,
)
from translations.mihr_reconciliation import _inputs, _source_names, source_versions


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


def replace_leaves(app, update, source, doc):
    """Validate all native locale replacements before changing the doctree."""
    # Prepared paths hand over the paragraph Sphinx's parse already produced
    # (one parse per changed message); a plain msgstr is parsed here.
    with translating(app, doc):
        patches = [(node, value if isinstance(value, nodes.paragraph)
                    else translated_paragraph(app, update.doctree, node, source, value))
                   for node, value in update.replacements]
    if any(patch is None for _, patch in patches):
        return False
    for node, patch in patches:
        _NodeUpdater(node, patch, update.doctree, noqa=False).update_leaves()
    return True


# CP-5: one stem memo per search language object kind, shared by every
# document of a generation. Sphinx memoises stems per ``feed`` call only; the
# stemmers are pure functions of the word, so sharing changes no result.
_STEMS: dict = {}


def _shared_stems(lang):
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
    """Read the native title and body term sets from one updated document."""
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


def _posting_holds(offsets, position) -> bool:
    """Whether a search-index posting (one position or a list of them) names *position*."""
    return offsets == position or (isinstance(offsets, list) and position in offsets)


def _index_data(app, doc, tree, stream):
    """Replace only the changed document's native body terms."""
    frozen = js_index.load(stream)
    position = frozen[SearchIndexKey.DOCNAMES].index(doc)
    terms, title_terms = index_terms(app, doc, tree, frozen)
    prior_titles = {term for term, offsets in frozen[SearchIndexKey.TITLE_TERMS].items() if _posting_holds(offsets, position)}
    if prior_titles != title_terms.keys():
        raise ValueError('Direct MIHR would change native search title terms')

    body_terms = frozen[SearchIndexKey.TERMS]
    changed = False
    # A word no page holds any more is removed, as in a clean build (native
    # incremental Sphinx leaves ``[]``; ``native_index_entries`` drops it).
    only_here = [term for term, offsets in body_terms.items() if offsets == position and term not in terms]
    for term in only_here:
        del body_terms[term]
        changed = True
    for term, offsets in body_terms.items():
        if term in terms:
            continue
        if isinstance(offsets, list) and position in offsets:
            offsets = [offset for offset in offsets if offset != position]
            body_terms[term] = offsets[0] if len(offsets) == 1 else offsets
            changed = True
    for term in terms:
        offsets = body_terms.get(term)
        is_unposted = offsets is None or offsets == []
        if is_unposted:
            body_terms[term] = position
            changed = True
        elif isinstance(offsets, list):
            if position not in offsets:
                body_terms[term] = sorted([*offsets, position])
                changed = True
        elif offsets != position:
            body_terms[term] = sorted([offsets, position])
            changed = True
    return js_index.dumps(frozen).encode('utf-8') if changed else None


def _write_owned(path, before, write):
    """Atomically replace an owned output whose old version is known.

    Parameters:
        path: the output (doctree, environment pickle or native search index).
        before: its :func:`~common.durability.file_version` when the proof was made.
        write: writes the new content to the open binary stream.

    Returns:
        The new file version.

    Raises:
        RuntimeError: the output changed while preparing (before writing) or
            before publication (between the sync and the rename); it is left as it was.
        OSError: from writing, syncing or renaming (the temporary is removed).

    Side effects:
        The data is synced and the file keeps its permission bits; the directory
        is not synced here (``publish_authoritative`` syncs every output directory).
    """
    if file_version(path) != before:
        raise RuntimeError(f'MIHR output changed while preparing {path}')
    is_replaced = replace_file(path, write, sync_parent=False, permissions=path.stat().st_mode & PERMISSION_BITS,
                               prefix='.' + path.name + '.', before_replace=lambda: file_version(path) == before)
    if not is_replaced:
        raise RuntimeError(f'MIHR output changed before publication: {path}')
    return file_version(path)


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


def _read_after(version, read_time: int) -> bool:
    """Whether a file version was written after *read_time* (microseconds, as ``env.all_docs``)."""
    return FileVersion(*version).mtime_ns // NS_PER_US > read_time


def _proof_still_current(app, proof, after, direct) -> bool:
    """Whether inputs, sources, published files and the baseline are still the ones just written.

    Checked in turn: a later check may raise when an earlier one already failed.
    """
    if proof.inputs != _inputs(proof.cfg, proof.ticket):
        return False
    if proof.sources != source_versions(proof.cfg.srcdir, _source_names(app, proof.cfg, proof.doc)):
        return False
    if after != {key: file_version(path) for key, path in proof.outputs.items()}:
        return False
    return baseline_current(app, direct)


def reconcile_fragment(app, fragment, directory):
    """Complete document-owned artifacts while the compiler ticket is pending."""
    start = time.perf_counter()
    cpu = time.process_time()
    stored_baseline = (fragment.base or {}).get(BaseKey.DIRECT)
    proof, env = fragment.proof, app.env
    is_root_document = proof.doc == app.config.root_doc
    if is_root_document or not baseline_current(app, stored_baseline):
        return False
    baseline = NativeBaseline.from_dict(stored_baseline)
    update = fragment.prepare_authoritative()
    if update is None or not replace_leaves(app, update, fragment.source, proof.doc):
        return False
    read_time = time.time_ns() // NS_PER_US
    has_newer_input = any(_read_after(version, read_time)
                          for version in (*proof.sources.values(), proof.inputs[InputKey.MO]))
    if has_newer_input:
        return False
    if has_repeat_extension(app):
        adds_reading_hint = any(gains_reading_hint(node) for node, _ in update.replacements)
        if adds_reading_hint:
            return False
    if not repeat_unchanged(app, proof.doc, update.doctree):
        return False
    if not fragment.publish_page(update.body):
        return False
    html_ready = time.perf_counter()

    doctree_stream = io.BytesIO()
    pickle_doctree(update.doctree, doctree_stream)
    doctree_bytes = doctree_stream.getvalue()
    # Native Find publication is independent. Keep Sphinx's shipped search
    # index coherent as well, by recalculating only this document's body terms.
    after = {OutputKey.HTML.value: fragment.published[0]}
    index = index_data = None
    index_path = Path(app.outdir) / NATIVE_INDEX
    if baseline.index is not None:
        with index_path.open(encoding='utf-8') as stream:
            index_data = _index_data(app, proof.doc, update.doctree, stream)
        index = baseline.index if index_data is None else _write_owned(
            index_path, baseline.index, lambda out: out.write(index_data))
    index_ready = time.perf_counter()
    after[OutputKey.DOCTREE.value] = _write_owned(proof.outputs[OutputKey.DOCTREE], proof.before[OutputKey.DOCTREE],
                                                  lambda out: out.write(doctree_bytes))
    env.all_docs[proof.doc] = read_time
    env._pickled_doctree_cache.pop(proof.doc, None)
    env._write_doc_doctree_cache.pop(proof.doc, None)
    env.__dict__.pop(MASTER_DOCTREE_CACHE, None)
    env_started = time.perf_counter()
    after[OutputKey.ENVIRONMENT.value] = _write_owned(
        proof.outputs[OutputKey.ENVIRONMENT], proof.before[OutputKey.ENVIRONMENT],
        lambda out: pickle.dump(env, out, pickle.HIGHEST_PROTOCOL))
    env_ready = time.perf_counter()

    for parent in {path.parent for path in proof.outputs.values()} | {index_path.parent}:
        sync_directory(parent)
    direct = replace(baseline, index=index).to_dict()
    if not _proof_still_current(app, proof, after, direct):
        raise RuntimeError('Inputs or durable files changed during authoritative MIHR')
    proof.file.write_text(json.dumps({
        ProofKey.TICKET: asdict(proof.ticket), ProofKey.INPUTS: proof.inputs, ProofKey.SOURCES: proof.sources,
        ProofKey.OUTPUTS: after, ProofKey.DEPENDENT_HTML: baseline.dependent_html,
        ProofKey.NATIVE_INDEX: index, ProofKey.QA: baseline.qa,
        ProofKey.FRAGMENT_BASE: fragment.seed(after, direct=direct, authoritative=True,
                                              paragraphs=update.paragraphs),
    }), encoding='utf-8')
    (directory / '0').touch()
    finished = time.perf_counter()
    usage = resource.getrusage(resource.RUSAGE_SELF)
    print('MIHR authoritative timings ' + json.dumps({
        TimingMetric.FRAGMENT_COUNT: len(update.replacements),
        TimingMetric.NODE_UPDATE_COUNT: len(update.replacements),
        TimingMetric.HTML_PUBLICATION_COUNT: 1,
        TimingMetric.DOCTREE_WRITE_COUNT: 1,
        TimingMetric.ENVIRONMENT_SERIALIZATION_COUNT: 1,
        TimingMetric.NATIVE_INDEX_UPDATE_COUNT: int(index_data is not None),
        TimingMetric.PREPARE_AND_PUBLISH_MS: elapsed_ms(html_ready - start),
        TimingMetric.DOCTREE_PREPARATION_AND_NATIVE_SEARCH_MS: elapsed_ms(index_ready - html_ready),
        TimingMetric.DOCTREE_WRITE_MS: elapsed_ms(env_started - index_ready),
        TimingMetric.ENVIRONMENT_MS: elapsed_ms(env_ready - env_started),
        TimingMetric.VERIFY_MS: elapsed_ms(finished - env_ready),
        TimingMetric.CPU_MS: elapsed_ms(time.process_time() - cpu),
        TimingMetric.PEAK_RSS_OS_UNITS: usage.ru_maxrss,
    }), flush=True)
    return True
