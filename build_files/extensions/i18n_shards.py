"""Outdated-document detection for generated gettext shard catalogs.

The runtime translation flow writes one `.mo` file per document under
`build/.i18n_shards/locale/<lang>/LC_MESSAGES/`. Sphinx discovers catalog
dependencies by scanning `.po` files, so generated `.mo`-only shards are not
always registered as dependencies across Sphinx versions. This extension closes
that gap by marking a document outdated when its generated shard is newer than
the last time Sphinx read that document.
"""

from __future__ import annotations

import json
import os
from contextlib import ExitStack
from pathlib import Path

from sphinx.transforms import SphinxTransform
from sphinx.util import logging

from common.constants import (  # type: ignore[import-not-found]
    DEFAULT_LANGUAGE,
    ENV_FLAG_ON,
    HTML_BUILDER_NAME,
    LC_MESSAGES,
    MO_SUFFIX,
    RenderAppAttr,
    SphinxEvent,
)

_MICROSECONDS_PER_SECOND = 1_000_000

try:
    from sphinx.util.i18n import docname_to_domain
except ImportError:
    def docname_to_domain(docname, compaction):
        if isinstance(compaction, str):
            return compaction
        if compaction:
            return docname.partition("/")[0]
        return docname

try:
    from sphinx.util.osutil import _last_modified_time
except ImportError:
    def _last_modified_time(source):
        return int(os.path.getmtime(source) * _MICROSECONDS_PER_SECOND)


logger = logging.getLogger(__name__)

_MILLISECONDS_PER_SECOND = 1_000
_RETIRED_SUFFIX = ".retired"        # render-proof marker: a published document no longer exists
_ENCODE_ERRORS = "xmlcharrefreplace"
_CONTEXT_ENCODING = "encoding"      # html-page-context keys
_CONTEXT_BODY = "body"
_INPUT_SIGNATURE = "input_signature"
# Priorities: finish the render after every other build-finished listener; time
# Sphinx's environment pickle from the last env-updated listener to the first
# consistency check.
_FINISH_PRIORITY = 999
_LAST_PRIORITY = 10000
_FIRST_PRIORITY = 0
# Priority of the occurrence capture: just before Sphinx's Locale transform (20).
_CAPTURE_PRIORITY = 19


def _env_flag(name: str) -> bool:
    return os.environ.get(name) == ENV_FLAG_ON


def _is_translated(app) -> bool:
    language = app.config.language
    return bool(language) and language != DEFAULT_LANGUAGE


def _locale_roots(app):
    """Yield absolute locale roots from Sphinx's `locale_dirs` setting."""
    for locale_dir in app.config.locale_dirs:
        root = Path(locale_dir)
        if not root.is_absolute():
            root = Path(app.srcdir) / root
        yield root


def _mo_paths_for_doc(app, docname):
    """Yield possible generated `.mo` catalog paths for `docname`."""
    language = app.config.language
    if not language:
        return
    domain = docname_to_domain(docname, app.config.gettext_compact)
    for locale_root in _locale_roots(app):
        yield locale_root / language / LC_MESSAGES / (domain + MO_SUFFIX)


def _env_get_outdated(app, env, added, changed, removed):
    """Return docs whose generated shard `.mo` is newer than the doctree."""
    uses_catalogs = getattr(app.builder, "use_message_catalog", True)
    if not uses_catalogs or not _is_translated(app):
        return []

    pending = getattr(app, RenderAppAttr.DOCUMENTS.value, None)
    if pending is not None:
        return sorted((set(pending) & env.found_docs) - set(removed))

    already_outdated = set(added) | set(changed) | set(removed)
    outdated = []
    for docname in sorted(env.found_docs - already_outdated):
        last_read = env.all_docs.get(docname)
        if last_read is None:
            continue
        for mo_path in _mo_paths_for_doc(app, docname):
            if not mo_path.is_file():
                continue
            is_newer_than_read = _last_modified_time(mo_path) > last_read
            if is_newer_than_read:
                outdated.append(docname)
                break

    if outdated:
        logger.info(
            "i18n_shards: %d document(s) outdated by generated gettext shards",
            len(outdated),
        )
    return outdated


def _source_event_outdated(app, env, added, changed, removed):
    """Augment Sphinx discovery with actual watched source/dependency paths."""
    from common.build_commands import ENV_SOURCE_EVENTS

    if not (raw := os.environ.get(ENV_SOURCE_EVENTS)):
        return []
    srcdir = Path(app.srcdir)
    paths = {os.path.normpath(srcdir / name) for name in json.loads(raw)}
    found = env.found_docs - set(removed)
    docs = {env.path2doc(Path(path)) for path in paths}
    already = set(added) | set(changed)
    from translations.fragment_owners import read as read_includes

    includes = read_includes(Path(app.doctreedir)) or {}
    for path in paths:
        path = Path(path)
        if path.is_relative_to(srcdir):
            docs.update(includes.get(path.relative_to(srcdir).as_posix(), ()))
    included_docs = docs.copy()
    docs.update(doc for doc, included in env.included.items() if included & included_docs)
    for doc, dependencies in env.dependencies.items():
        is_pending = doc in found and doc not in already
        if not is_pending:
            continue
        has_changed_dependency = any(os.path.normpath(srcdir / dependency) in paths for dependency in dependencies)
        if has_changed_dependency:
            docs.add(doc)
    return sorted((docs & found) - already)


def _output_version(path):
    try:
        stat = path.stat()
    except FileNotFoundError:
        return None
    return stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size


def _record_page_writes(builder, directory, documents, verified=None, *, multi=None):
    """Record a page only when Sphinx wrote the complete HTML it rendered.

    Wraps ``builder.handle_page``. A page is recorded when Sphinx wrote to
    its output exactly the bytes its template rendered.

    Parameters:
        builder: the HTML builder.
        directory: the render proof directory: a written page of *documents*
            leaves the file named by its position; ``None``: none is left.
        documents: the pages whose writes are recorded.
        verified: a set that receives each written page of *documents*.
        multi: the durable render's :class:`MultiDocumentProof`: it records
            the digest of every page it selected or *documents* names
            (``record_html``) and binds each page of *documents* to its native
            occurrences (``confirm``); ``None`` for a render without proof.
    """
    original = builder.handle_page
    positions = {doc: index for index, doc in enumerate(documents)}

    def handle_page(pagename, addctx, templatename="page.html", *, outfilename=None, event_arg=None):
        is_selected = multi is not None and pagename in multi.selected_pages
        is_tracked = pagename in positions or is_selected
        if not is_tracked or event_arg is None:
            return original(pagename, addctx, templatename, outfilename=outfilename, event_arg=event_arg)

        path = Path(outfilename) if outfilename else builder.get_output_path(pagename)
        before = _output_version(path)
        render = builder.templates.render
        expected = None

        def capture(template, context):
            nonlocal expected
            html = render(template, context)
            expected = html.encode(context[_CONTEXT_ENCODING], errors=_ENCODE_ERRORS)
            return html

        builder.templates.render = capture
        try:
            original(pagename, addctx, templatename, outfilename=outfilename, event_arg=event_arg)
        finally:
            builder.templates.render = render
        is_written = expected is not None and _output_version(path) != before
        wrote_rendered_html = is_written and path.read_bytes() == expected
        if wrote_rendered_html:
            if multi is not None:
                multi.record_html(pagename, builder.get_output_path(pagename), expected)
            if pagename in positions:
                if multi is not None:
                    try:
                        multi.confirm(builder, pagename, event_arg, addctx.get(_CONTEXT_BODY), expected)
                    except Exception as exc:
                        logger.info('MIHR native occurrence proof unavailable for %s: %s', pagename, exc)
                if directory is not None:
                    (directory / str(positions[pagename])).touch()
                if verified is not None:
                    verified.add(pagename)

    builder.handle_page = handle_page


def _write_translation_first(builder, document, multi=None):
    """Wrap *builder*'s ``write_documents`` so the edited page precedes the output it makes Sphinx select.

    Parameters:
        builder: the HTML builder whose ``write_documents`` is replaced.
        document: the ticket's one document, written first; ``None`` keeps Sphinx's order.
        multi: the durable render's :class:`MultiDocumentProof`, which records
            every document Sphinx selects (``record_selection``); ``None`` records nothing.
    """
    write = builder.write_documents

    def write_documents(documents):
        if multi is not None:
            multi.record_selection(documents)
        precedes_others = document in documents and len(documents) > 1
        if precedes_others:
            write({document})
            write(documents - {document})
        else:
            write(documents)

    builder.write_documents = write_documents


class CaptureFragmentSource(SphinxTransform):
    """Capture a durable render's native gettext occurrences before the Locale transform.

    The occurrences of each document are what :class:`MultiDocumentProof`
    binds to the native page after it is written (``confirm``). Nothing is
    captured when the render holds no proof (``RenderAppAttr.MIHR_MULTI``).
    """

    default_priority = _CAPTURE_PRIORITY

    def apply(self, **kwargs):
        """Hand the document's doctree, as read before translation, to the render's proof."""
        multi = getattr(self.app, RenderAppAttr.MIHR_MULTI.value, None)
        if multi is not None:
            multi.capture(self.env.current_document.docname, self.document)


def _start_render(app):
    """Open the render proof for a translated HTML build that acknowledges its ticket.

    Runs on ``builder-inited`` when the coordinator set ``RENDER_PROOF_ENV``.
    Under the compiler's render lock it writes the pending ticket and limits
    Sphinx to the ticket's documents. A durable render (``MIHR_DURABLE_RENDER``)
    gets a :class:`MultiDocumentProof` for its documents, whatever their number:
    the one MIHR proof, unless native recovery's seeded environment was
    discarded by Sphinx (``render_acknowledgement.mark_seed_discarded``). A one-document ticket writes its page before the pages
    Sphinx selects because of it when the render is durable or the coordinator
    asked for the translated page first (``PRIORITIZE_TRANSLATED_PAGE``).

    Raises:
        RuntimeError: the builder is not a translated HTML builder, a
            prewarmed render finds the PO changed since its compilation, or
            :class:`MultiDocumentProof` refuses the durable render (an invalid
            ticket or output path, a PO or MO shard that no longer matches the
            compiler generation).

    Side effects:
        Keeps the render lock open on the app (``RenderAppAttr.LOCK``) until
        :func:`_finish_render`; sets ``RenderAppAttr.DOCUMENTS`` and, for a
        durable render, ``MIHR_MULTI``.
    """
    from common.build_config import MultiLanguageBuildConfig
    from common.constants import ENV_BUILD_CONFIG
    from translations.pending_invalidations import render_lock, render_snapshot_locked
    from translations.environment_authority import NATIVE_SEED  # type: ignore[import-not-found]
    from translations.render_acknowledgement import (
        MIHR_DURABLE_RENDER, PREWARMED_RENDER, PRIORITIZE_TRANSLATED_PAGE, RENDER_PROOF_ENV, mark_seed_discarded,
        write_ticket,
    )
    from translations.smart_mo_compile import ShardRunConfig

    if not (directory := os.environ.get(RENDER_PROOF_ENV)):
        return
    config = MultiLanguageBuildConfig.from_json(os.environ[ENV_BUILD_CONFIG])
    is_translated_html = app.builder.name == HTML_BUILDER_NAME and _is_translated(app)
    if not is_translated_html:
        raise RuntimeError("Render acknowledgement requires a translated HTML builder")
    cfg = ShardRunConfig.from_build_config(config, app.config.language)
    with ExitStack() as stack:
        stack.enter_context(render_lock(cfg))
        receipt, ticket = render_snapshot_locked(cfg)
        if _env_flag(PREWARMED_RENDER):
            from translations.compiler_receipt import input_signature

            is_po_compiled = receipt.get(_INPUT_SIGNATURE) == input_signature(cfg.po_path)
            if not is_po_compiled:
                raise RuntimeError('The compiled translation generation no longer matches the PO')
        directory = Path(directory)
        write_ticket(directory, ticket)
        setattr(app, RenderAppAttr.DOCUMENTS.value, ticket.documents)
        multi = None
        # Native recovery seeded this render with a materialized environment
        # that Sphinx discarded (an older environment version, for one): the
        # fresh environment learns each document's dependencies only by
        # reading it, so it cannot prove MIHR document state. Say so to the
        # coordinator, which then acknowledges the generation natively.
        is_seed_discarded = bool(os.environ.get(NATIVE_SEED)) and app.fresh_env_used
        if is_seed_discarded:
            mark_seed_discarded(directory)
        if _env_flag(MIHR_DURABLE_RENDER) and not is_seed_discarded:
            from translations.mihr_multi_proof import MultiDocumentProof

            multi = MultiDocumentProof(app, cfg, directory, ticket, (receipt, ticket))
            setattr(app, RenderAppAttr.MIHR_MULTI.value, multi)
        if ticket.documents:
            _record_page_writes(app.builder, directory, ticket.documents, multi=multi)
        is_single_document = len(ticket.documents) == 1
        puts_page_first = is_single_document and (multi is not None or _env_flag(PRIORITIZE_TRANSLATED_PAGE))
        first = ticket.documents[0] if puts_page_first else None
        if multi is not None or first is not None:
            _write_translation_first(app.builder, first, multi)
        setattr(app, RenderAppAttr.LOCK.value, stack.pop_all())


def _finish_render(app, exception):
    """Close a successful translated HTML render opened by :func:`_start_render`.

    Runs on ``build-finished``. After a successful HTML build it publishes the
    fragment owners, marks each ticket document that no longer exists as
    retired in the proof directory and, for a durable render outside a
    prewarmed fork, seals the native proof (``MultiDocumentProof.finish``). A
    proof that cannot be sealed is logged, never raised: Sphinx would discard
    its environment, and the coordinator refuses the missing proof instead.

    Side effects:
        Releases the render lock, except in a prewarmed fork (its parent owns it).
    """
    from translations.render_acknowledgement import PREWARMED_RENDER

    prewarmed = _env_flag(PREWARMED_RENDER)
    stack = getattr(app, RenderAppAttr.LOCK.value, None)
    try:
        is_finished_html = exception is None and app.builder.name == HTML_BUILDER_NAME
        if is_finished_html:
            from translations.fragment_owners import publish
            from translations.render_acknowledgement import RENDER_PROOF_ENV

            publish(app)
            directory = os.environ.get(RENDER_PROOF_ENV)
            documents = getattr(app, RenderAppAttr.DOCUMENTS.value, ())
            if directory:
                for index, doc in enumerate(documents):
                    is_retired = doc not in app.env.found_docs and not app.builder.get_output_path(doc).exists()
                    if is_retired:
                        (Path(directory) / f"{index}{_RETIRED_SUFFIX}").touch()
            multi = getattr(app, RenderAppAttr.MIHR_MULTI.value, None)
            if multi is not None and not prewarmed:
                try:
                    multi.finish(app)
                except (OSError, RuntimeError, ValueError) as exc:
                    # Sphinx removes its otherwise valid environment if a
                    # build-finished listener raises. The coordinator treats
                    # the missing proof as a failed acknowledgement instead.
                    logger.info('MIHR document state proof unavailable: %s', exc)
    finally:
        owns_lock = stack is not None and not prewarmed
        if owns_lock:
            stack.close()


def _environment_stamp(app):
    from sphinx.application import ENV_PICKLE_FILENAME

    try:
        info = (Path(app.doctreedir) / ENV_PICKLE_FILENAME).stat()
    except OSError:
        return None
    return info.st_mtime_ns, info.st_size


def _serialization_started(app, env):
    import time

    setattr(app, RenderAppAttr.ENVIRONMENT_SERIALIZATION.value, (time.perf_counter(), _environment_stamp(app)))


def _serialization_finished(app, env):
    """Report Sphinx's own environment pickle, written between these two events.

    The interval also holds Sphinx's dependent-document check, which is small
    beside the pickle. Nothing is reported when Sphinx wrote no pickle.
    """
    import time

    started = getattr(app, RenderAppAttr.ENVIRONMENT_SERIALIZATION.value, None)
    after = _environment_stamp(app)
    wrote_pickle = started is not None and after is not None and after != started[1]
    if not wrote_pickle:
        return
    elapsed = (time.perf_counter() - started[0]) * _MILLISECONDS_PER_SECOND
    logger.info('Environment serialization %s: %.1f ms, %d bytes', app.config.language, elapsed, after[1])


def setup(app):
    app.add_transform(CaptureFragmentSource)
    app.connect(SphinxEvent.BUILDER_INITED, _start_render)
    app.connect(SphinxEvent.ENV_GET_OUTDATED, _env_get_outdated)
    app.connect(SphinxEvent.ENV_GET_OUTDATED, _source_event_outdated)
    app.connect(SphinxEvent.BUILD_FINISHED, _finish_render, priority=_FINISH_PRIORITY)
    # Last env-updated listener to first consistency check: Sphinx pickles
    # the environment in between (owner 17:19 UTC measurement).
    app.connect(SphinxEvent.ENV_UPDATED, _serialization_started, priority=_LAST_PRIORITY)
    app.connect(SphinxEvent.ENV_CHECK_CONSISTENCY, _serialization_finished, priority=_FIRST_PRIORITY)
    return {
        "version": "1.0",
        "parallel_read_safe": True,
        "parallel_write_safe": True,
    }
