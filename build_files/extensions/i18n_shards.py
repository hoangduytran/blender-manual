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

from sphinx.util import logging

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
        return int(os.path.getmtime(source) * 1_000_000)


logger = logging.getLogger(__name__)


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
        yield locale_root / language / "LC_MESSAGES" / (domain + ".mo")


def _env_get_outdated(app, env, added, changed, removed):
    """Return docs whose generated shard `.mo` is newer than the doctree."""
    if not getattr(app.builder, "use_message_catalog", True):
        return []
    if not app.config.language or app.config.language == "en":
        return []

    pending = getattr(app, "_translation_render_documents", None)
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
            if _last_modified_time(mo_path) > last_read:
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
        if doc in found and doc not in already and any(
            os.path.normpath(srcdir / dependency) in paths for dependency in dependencies
        ):
            docs.add(doc)
    return sorted((docs & found) - already)


def _output_version(path):
    try:
        stat = path.stat()
    except FileNotFoundError:
        return None
    return stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size


def _record_page_writes(builder, directory, documents, reconciliation=None, fragment=None, verified=None,
                        *, multi=None):
    """Record a page only when Sphinx wrote the complete HTML it rendered."""
    original = builder.handle_page
    positions = {doc: index for index, doc in enumerate(documents)}

    def handle_page(pagename, addctx, templatename="page.html", *, outfilename=None, event_arg=None):
        selected = reconciliation is not None and pagename in reconciliation.selected_pages
        if (pagename not in positions and not selected) or event_arg is None:
            return original(pagename, addctx, templatename, outfilename=outfilename, event_arg=event_arg)

        path = Path(outfilename) if outfilename else builder.get_output_path(pagename)
        before = _output_version(path)
        render = builder.templates.render
        expected = None

        def capture(template, context):
            nonlocal expected
            html = render(template, context)
            expected = html.encode(context["encoding"], errors="xmlcharrefreplace")
            return html

        builder.templates.render = capture
        try:
            original(pagename, addctx, templatename, outfilename=outfilename, event_arg=event_arg)
        finally:
            builder.templates.render = render
        if expected is not None and _output_version(path) != before and path.read_bytes() == expected:
            if reconciliation is not None:
                reconciliation.record_html(pagename, builder.get_output_path(pagename), expected)
            if pagename in positions:
                if fragment is not None:
                    try:
                        fragment.confirm_native_paragraph(event_arg, addctx.get('body'), expected)
                    except Exception as exc:
                        logger.info('MIHR native paragraph proof unavailable: %s', exc)
                if multi is not None:
                    try:
                        multi.confirm(builder, pagename, event_arg, addctx.get('body'), expected)
                    except Exception as exc:
                        logger.info('MIHR native occurrence proof unavailable for %s: %s', pagename, exc)
                if directory is not None:
                    (directory / str(positions[pagename])).touch()
                if verified is not None:
                    verified.add(pagename)

    builder.handle_page = handle_page


def _write_translation_first(builder, document, reconciliation=None):
    """Let the edited page precede dependent output selected by Sphinx."""
    write = builder.write_documents

    def write_documents(documents):
        if reconciliation is not None:
            reconciliation.record_selection(documents)
        if document in documents and len(documents) > 1:
            write({document})
            write(documents - {document})
        else:
            write(documents)

    builder.write_documents = write_documents


def _start_render(app):
    from common.build_config import MultiLanguageBuildConfig
    from common.constants import ENV_BUILD_CONFIG, ENV_MIHR_FRAGMENT
    from translations.mihr_reconciliation import multidoc_enabled
    from translations.pending_invalidations import render_lock, render_snapshot_locked
    from translations.render_acknowledgement import (
        MIHR_DURABLE_RENDER, PREWARMED_RENDER, PRIORITIZE_TRANSLATED_PAGE, RENDER_PROOF_ENV, write_ticket,
    )
    from translations.smart_mo_compile import ShardRunConfig

    if not (directory := os.environ.get(RENDER_PROOF_ENV)):
        return
    config = MultiLanguageBuildConfig.from_json(os.environ[ENV_BUILD_CONFIG])
    code = app.config.language
    if app.builder.name != "html" or not code or code == "en":
        raise RuntimeError("Render acknowledgement requires a translated HTML builder")
    cfg = ShardRunConfig.from_build_config(config, code)
    with ExitStack() as stack:
        stack.enter_context(render_lock(cfg))
        receipt, ticket = render_snapshot_locked(cfg)
        if os.environ.get(PREWARMED_RENDER) == '1':
            from translations.compiler_receipt import input_signature

            if receipt.get('input_signature') != input_signature(cfg.po_path):
                raise RuntimeError('The compiled translation generation no longer matches the PO')
        directory = Path(directory)
        write_ticket(directory, ticket)
        app._translation_render_documents = ticket.documents
        reconciliation = fragment = multi = None
        if os.environ.get(MIHR_DURABLE_RENDER) == '1':
            if multidoc_enabled():
                from translations.mihr_multi_proof import MultiDocumentProof

                multi = reconciliation = MultiDocumentProof(app, cfg, directory, ticket, (receipt, ticket))
                app._mihr_multi = multi
            else:
                from translations.mihr_reconciliation import ReconciliationProof

                reconciliation = ReconciliationProof(app, cfg, directory, ticket)
                if os.environ.get(ENV_MIHR_FRAGMENT) == '1':
                    from translations.mihr_fragment import FragmentRender

                    fragment = FragmentRender(app, reconciliation)
                    app._mihr_fragment = fragment
            app._mihr_reconciliation = reconciliation
        if ticket.documents:
            _record_page_writes(app.builder, directory, ticket.documents, reconciliation, fragment, multi=multi)
        if multi is not None:
            _write_translation_first(app.builder, None, reconciliation)
        elif len(ticket.documents) == 1 and (
                reconciliation is not None or os.environ.get(PRIORITIZE_TRANSLATED_PAGE) == '1'):
            _write_translation_first(app.builder, ticket.documents[0], reconciliation)
        app._translation_render_lock = stack.pop_all()


def _finish_render(app, exception):
    from translations.render_acknowledgement import PREWARMED_RENDER

    prewarmed = os.environ.get(PREWARMED_RENDER) == '1'
    stack = getattr(app, "_translation_render_lock", None)
    try:
        if exception is None and app.builder.name == "html":
            from translations.fragment_owners import publish
            from translations.render_acknowledgement import RENDER_PROOF_ENV

            publish(app)
            directory = os.environ.get(RENDER_PROOF_ENV)
            documents = getattr(app, "_translation_render_documents", ())
            if directory:
                for index, doc in enumerate(documents):
                    if doc not in app.env.found_docs and not app.builder.get_output_path(doc).exists():
                        (Path(directory) / f"{index}.retired").touch()
            reconciliation = getattr(app, '_mihr_reconciliation', None)
            if reconciliation is not None and not prewarmed:
                try:
                    reconciliation.finish(app)
                except (OSError, RuntimeError, ValueError) as exc:
                    # Sphinx removes its otherwise valid environment if a
                    # build-finished listener raises. The coordinator treats
                    # the missing proof as a failed acknowledgement instead.
                    logger.info('MIHR document state proof unavailable: %s', exc)
    finally:
        if stack is not None and not prewarmed:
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

    app._environment_serialization = (time.perf_counter(), _environment_stamp(app))


def _serialization_finished(app, env):
    """Report Sphinx's own environment pickle, written between these two events.

    The interval also holds Sphinx's dependent-document check, which is small
    beside the pickle. Nothing is reported when Sphinx wrote no pickle.
    """
    import time

    started = getattr(app, '_environment_serialization', None)
    after = _environment_stamp(app)
    if started is None or after is None or after == started[1]:
        return
    elapsed = (time.perf_counter() - started[0]) * 1000
    logger.info('Environment serialization %s: %.1f ms, %d bytes', app.config.language, elapsed, after[1])


def setup(app):
    from translations.mihr_fragment import CaptureFragmentSource

    app.add_transform(CaptureFragmentSource)
    app.connect("builder-inited", _start_render)
    app.connect("env-get-outdated", _env_get_outdated)
    app.connect("env-get-outdated", _source_event_outdated)
    app.connect("build-finished", _finish_render, priority=999)
    # Last env-updated listener to first consistency check: Sphinx pickles
    # the environment in between (owner 17:19 UTC measurement).
    app.connect("env-updated", _serialization_started, priority=10000)
    app.connect("env-check-consistency", _serialization_finished, priority=0)
    return {
        "version": "1.0",
        "parallel_read_safe": True,
        "parallel_write_safe": True,
    }
