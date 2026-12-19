"""Reconcile one qualified translation paragraph without a native page build."""

from dataclasses import asdict
import io
import json
import os
from pathlib import Path
import pickle
import resource
from tempfile import NamedTemporaryFile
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

from common.durability import sync_fd
from translations.compiler_receipt import fsync_directory, safe_slug
from translations.mihr_reconciliation import _inputs, _source_names, source_versions, _version


NATIVE_INDEX = 'searchindex.js'
_DOCUMENT_EXTENSION = 'shared_stage6_document_preview'
# Only the extensions used by the qualified managed Manual, plus native fixtures.
_EXTENSIONS = {
    '404', 'icons', 'i18n_shards', 'peertube', 'reference', 'search_index_builder',
    'repeatable_builder', 'shared_assets', 'kbd_fix', 'sphinx.ext.mathjax',
    'sphinx.ext.todo', 'sphinx.ext.intersphinx', 'sphinx_copybutton',
    # Sphinx retains these registration names for compatibility with existing environments.
    'shared_manual_guard_preview', 'shared_stage5d_guard_preview', _DOCUMENT_EXTENSION,
    # Set up by search_index_builder in the Manual; named directly by fixtures
    # whose native oracle must be the clean-build index.
    'native_index_entries',
}
_MANAGED_LISTENERS = {
    'resources.legacy_sphinx_hook', 'resources.managed_sphinx_hook', 'resources.urls',
    'livehtml.sphinx_documents', 'incremental_build.document_removals',
}
_VERSION = 1


def _footer(app):
    fmt = app.config.html_last_updated_fmt
    if fmt is None:
        return None
    if fmt != '%Y-%m-%d':
        raise ValueError('MIHR document freshness requires a stable native date format')
    return format_date(fmt, language=app.config.language, local_time=not app.config.html_last_updated_use_utc)


def _supported(app):
    if (not set(app.config.extensions) <= _EXTENSIONS or app.config.html_theme not in {'furo', 'basic'}
            or app.env.reread_always or app.builder.searchindex_filename != NATIVE_INDEX):
        return False
    native_modules = {'sphinx', 'sphinxcontrib', 'furo', 'alabaster'}
    native_modules.update(extension.partition('.')[0] for extension in _EXTENSIONS)
    if _DOCUMENT_EXTENSION in app.config.extensions:
        from incremental_build.document_removals import ADDITIONS_JOURNAL, _read_journal, read

        if read(app) or _read_journal(app, ADDITIONS_JOURNAL, []) != []:
            return False
    events = ('source-read', 'include-read', 'doctree-read', 'env-purge-doc', 'env-updated',
              'env-get-updated', 'doctree-resolved', 'html-page-context', 'build-finished')
    for event in events:
        for listener in app.events.listeners.get(event, ()):
            module = getattr(listener.handler, '__module__', '') or ''
            if module not in _MANAGED_LISTENERS and module.partition('.')[0] not in native_modules:
                return False
    return True


def qa_artifacts(app):
    """The REPEAT catalogue a native render wrote, which a MIHR baseline is bound to."""
    if 'repeatable_builder' in app.extensions and app.config.is_check_repeatable:
        return (app.config.repeatable_po_filename,)
    return ()


def native_baseline(app, dependent_html):
    """Bind direct reconciliation to the files verified by a native render."""
    out = Path(app.outdir)
    try:
        if not _supported(app):
            return None
        footer = _footer(app)
        if footer != app.builder.globalcontext.get('last_updated'):
            return None
        artifacts = {name: _version(out / name) for name in qa_artifacts(app)}
        index = _version(out / NATIVE_INDEX) if app.builder.search else None
        return {'version': _VERSION, 'footer': footer, 'dependent_html': dependent_html,
                'index': index, 'qa': artifacts}
    except (OSError, RuntimeError, ValueError):
        return None


def _baseline_current(app, baseline):
    if not isinstance(baseline, dict) or baseline.get('version') != _VERSION:
        return False
    out = Path(app.outdir)
    try:
        dependents = baseline['dependent_html']
        if not isinstance(dependents, dict) or not all(safe_slug(doc) for doc in dependents):
            return False
        return (_supported(app) and baseline['footer'] == _footer(app)
                and dependents == {doc: _version(out / (doc + '.html')) for doc in dependents}
                and baseline['qa'] == {name: _version(out / name) for name in qa_artifacts(app)}
                and baseline['index'] == (_version(out / NATIVE_INDEX) if app.builder.search else None))
    except (OSError, KeyError, RuntimeError, ValueError):
        return False


def _replace_leaves(app, update, source, doc):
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


def _index_terms(app, doc, tree, frozen):
    """Read the native title and body term sets from one updated document."""
    builder, env = app.builder, app.env
    indexer = IndexBuilder(env, app.config.html_search_language or app.config.language,
                           app.config.html_search_options, app.config.html_search_scorer)
    _shared_stems(indexer.lang)
    if frozen['envversion'] != indexer._env_version:
        raise ValueError('Native search inventory version changed')
    # The constructor aliases the environment's maps. This local collector
    # needs just one document and must never persist its postings in env.
    for field in ('_titles', '_filenames', '_mapping', '_title_mapping', '_all_titles', '_index_entries'):
        setattr(indexer, field, {})
    # The caller has already serialized the read form. Resolve this same tree
    # in memory to avoid deserializing a second copy for native search.
    tree.settings.env = env
    tree.reporter = LoggingReporter(str(env.doc2path(doc)))
    resolved = env.get_and_resolve_doctree(doc, builder, tags=builder.tags, doctree=tree)
    title = env.longtitles[doc].astext()
    indexed = new_document('') if {'no-search', 'nosearch'} & env.metadata.get(doc, {}).keys() else resolved
    indexer.feed(doc, env.doc2path(doc, base=False), title if indexed is resolved else '', indexed)
    return indexer.get_terms({doc: 0})


def _index_data(app, doc, tree, stream):
    """Replace only the changed document's native body terms."""
    frozen = js_index.load(stream)
    position = frozen['docnames'].index(doc)
    terms, title_terms = _index_terms(app, doc, tree, frozen)
    prior_titles = {term for term, offsets in frozen['titleterms'].items()
                    if offsets == position or isinstance(offsets, list) and position in offsets}
    if prior_titles != title_terms.keys():
        raise ValueError('Direct MIHR would change native search title terms')

    body_terms = frozen['terms']
    changed = False
    # A word no page holds any more is removed, as in a clean build (native
    # incremental Sphinx leaves ``[]``; ``native_index_entries`` drops it).
    for term in [term for term, offsets in body_terms.items() if offsets == position and term not in terms]:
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
        if offsets is None or offsets == []:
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
    """Atomically replace an owned output whose old version is known."""
    if _version(path) != before:
        raise RuntimeError(f'MIHR output changed while preparing {path}')
    mode = path.stat().st_mode & 0o777
    with NamedTemporaryFile(dir=path.parent, prefix='.' + path.name + '.', delete=False) as target:
        stage = Path(target.name)
        try:
            stage.chmod(mode)
            write(target)
            target.flush()
            sync_fd(target.fileno())
            target.close()
            if _version(path) != before:
                raise RuntimeError(f'MIHR output changed before publication: {path}')
            os.replace(stage, path)
            return _version(path)
        finally:
            stage.unlink(missing_ok=True)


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
    if 'repeatable_builder' not in app.extensions:
        return True
    from _doctree_extract import is_html_builder, is_translated_language
    from repeatable_builder import _build_context, extract_repeatable_records

    if not (is_html_builder(app) and is_translated_language(app.config.language)):
        return True
    records = extract_repeatable_records(tree, _build_context(app, doc))
    if records != app.env.repeatable_records.get(doc):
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
    if getattr(app.env, 'repeatable_records', None) is None:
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



def reconcile_fragment(app, fragment, directory):
    """Complete document-owned artifacts while the compiler ticket is pending."""
    start = time.perf_counter()
    cpu = time.process_time()
    baseline = (fragment.base or {}).get('direct')
    proof, env = fragment.proof, app.env
    if proof.doc == app.config.root_doc or not _baseline_current(app, baseline):
        return False
    update = fragment.prepare_authoritative()
    if update is None or not _replace_leaves(app, update, fragment.source, proof.doc):
        return False
    read_time = time.time_ns() // 1_000
    if any(version[3] // 1_000 > read_time for version in (*proof.sources.values(), proof.inputs['mo'])):
        return False
    if 'repeatable_builder' in app.extensions and any(gains_reading_hint(node) for node, _ in update.replacements):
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
    after = {'html': fragment.published[0]}
    index = index_data = None
    index_path = Path(app.outdir) / NATIVE_INDEX
    if baseline['index'] is not None:
        with index_path.open(encoding='utf-8') as stream:
            index_data = _index_data(app, proof.doc, update.doctree, stream)
        index = baseline['index'] if index_data is None else _write_owned(
            index_path, baseline['index'], lambda out: out.write(index_data))
    index_ready = time.perf_counter()
    after['doctree'] = _write_owned(proof.outputs['doctree'], proof.before['doctree'],
                                    lambda out: out.write(doctree_bytes))
    env.all_docs[proof.doc] = read_time
    env._pickled_doctree_cache.pop(proof.doc, None)
    env._write_doc_doctree_cache.pop(proof.doc, None)
    env.__dict__.pop('master_doctree', None)
    env_started = time.perf_counter()
    after['environment'] = _write_owned(proof.outputs['environment'], proof.before['environment'],
                                        lambda out: pickle.dump(env, out, pickle.HIGHEST_PROTOCOL))
    env_ready = time.perf_counter()

    for parent in {path.parent for path in proof.outputs.values()} | {index_path.parent}:
        fsync_directory(parent)
    direct = {**baseline, 'index': index}
    if (proof.inputs != _inputs(proof.cfg, proof.ticket)
            or proof.sources != source_versions(proof.cfg.srcdir, _source_names(app, proof.cfg, proof.doc))
            or after != {key: _version(path) for key, path in proof.outputs.items()}
            or not _baseline_current(app, direct)):
        raise RuntimeError('Inputs or durable files changed during authoritative MIHR')
    proof.file.write_text(json.dumps({
        'ticket': asdict(proof.ticket), 'inputs': proof.inputs, 'sources': proof.sources,
        'outputs': after, 'dependent_html': baseline['dependent_html'],
        'native_index': index, 'qa': baseline['qa'],
        'fragment_base': fragment.seed(after, direct=direct, authoritative=True, paragraphs=update.paragraphs),
    }), encoding='utf-8')
    (directory / '0').touch()
    finished = time.perf_counter()
    usage = resource.getrusage(resource.RUSAGE_SELF)
    print('MIHR authoritative timings ' + json.dumps({
        'fragment_count': len(update.replacements),
        'node_update_count': len(update.replacements),
        'html_publication_count': 1,
        'doctree_write_count': 1,
        'environment_serialization_count': 1,
        'native_index_update_count': int(index_data is not None),
        'prepare_and_publish_ms': round((html_ready - start) * 1000, 1),
        'doctree_preparation_and_native_search_ms': round((index_ready - html_ready) * 1000, 1),
        'doctree_write_ms': round((env_started - index_ready) * 1000, 1),
        'environment_ms': round((env_ready - env_started) * 1000, 1),
        'verify_ms': round((finished - env_ready) * 1000, 1),
        'cpu_ms': round((time.process_time() - cpu) * 1000, 1),
        'peak_rss_os_units': usage.ru_maxrss,
    }), flush=True)
    return True
