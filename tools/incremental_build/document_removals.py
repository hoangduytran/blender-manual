"""Durable creation and removal of owned Sphinx document outputs."""
import json
import os
from enum import StrEnum
from pathlib import Path

# document_removals runs inside Sphinx (the lifecycle listeners, and record_page_writes for i18n_shards), so it
# logs through the Sphinx logger (LR-1).
from sphinx.util.logging import getLogger as _get_logger

from common.build_commands import ENV_SOURCE_EVENTS
from common.constants import DOCTREES_DIRNAME, DOCTREE_SUFFIX, FILE_ENCODING
from common import durability
from common.durability import durable_version, previous_version, safe_parts, sync_directory, unlink_artifact


JOURNAL = ".pending-document-removals.json"
ADDITIONS_JOURNAL = ".pending-document-additions.json"
SOURCES_DIR = "_sources"
_ENCODE_ERRORS = "xmlcharrefreplace"
_CONTEXT_ENCODING = "encoding"      # html-page-context keys
_CONTEXT_BODY = "body"

_logger = _get_logger(__name__)


class LifecycleAppAttr(StrEnum):
    """Application attributes this module sets and reads back (``getattr`` takes ``.value``)."""

    ADDITIONS = "_managed_document_additions"
    OWNERS = "_managed_document_owners"
    REMOVALS = "_managed_document_removals"
    LIFECYCLE_HTML = "_managed_lifecycle_html"


def _read_journal(app, name, default):
    path = Path(app.doctreedir) / name
    if path.is_symlink() or path.parent.resolve() != path.parent:
        raise ValueError(f"Unsafe document removal journal: {path}")
    try:
        return json.loads(path.read_text(encoding=FILE_ENCODING))
    except FileNotFoundError:
        return default


def read(app):
    pending = _read_journal(app, JOURNAL, {})
    if not isinstance(pending, dict):
        raise ValueError("Invalid document removal journal")
    for doc, parents in pending.items():
        safe_parts(doc)
        if not isinstance(parents, list):
            raise ValueError("Invalid document removal journal")
        for parent in parents:
            safe_parts(parent)
    return pending


def pending_changes(app) -> bool:
    """Whether a removal or an addition recorded in the journals is still to be published.

    The journals live in *app*'s doctree directory; an unsafe or invalid
    removal journal raises ``ValueError`` (see :func:`read`).
    """
    has_removals = bool(read(app))
    has_additions = _read_journal(app, ADDITIONS_JOURNAL, []) != []
    return has_removals or has_additions


def _output_version(path):
    try:
        stat = path.stat()
    except FileNotFoundError:
        return None
    return stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size


def record_page_writes(builder, directory, documents, verified=None, *, multi=None):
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
                        multi.confirm(builder, pagename, addctx.get(_CONTEXT_BODY), expected)
                    except Exception as exc:
                        _logger.info('MIHR native occurrence proof unavailable for %s: %s', pagename, exc)
                if directory is not None:
                    (directory / str(positions[pagename])).touch()
                if verified is not None:
                    verified.add(pagename)

    builder.handle_page = handle_page


def source_path(app, env, doc):
    return Path(app.srcdir) / env.doc2path(doc, base=False)


def collect(app, env, added, changed, removed):
    """Save a retry record before Sphinx forgets its former owners."""
    previous_additions = _read_journal(app, ADDITIONS_JOURNAL, [])
    if not isinstance(previous_additions, list):
        raise ValueError("Invalid document addition journal")
    for doc in previous_additions:
        safe_parts(doc)
    additions = set(previous_additions)
    if ENV_SOURCE_EVENTS in os.environ:
        additions.update(added - env.all_docs.keys())
    active_additions = additions & env.found_docs
    if active_additions:
        doctrees = Path(app.doctreedir)
        setattr(app, LifecycleAppAttr.ADDITIONS.value, {
            path: previous_version(path)
            for doc in active_additions
            for path in (app.builder.get_output_path(doc), doctrees / (doc + DOCTREE_SUFFIX))
        })
    previous = read(app)
    # Sphinx forgets documents that it excludes as well as documents whose
    # source was removed. Keep ownership of an excluded document until its
    # source disappears or Sphinx finds it again.
    owners = {doc: parents for doc, parents in previous.items() if doc not in env.found_docs}
    for doc in removed | (set(previous_additions) - env.found_docs):
        safe_parts(doc)
        owners[doc] = sorted(env.files_to_rebuild.get(doc, set()) | set(owners.get(doc, ())))
    pending = {}
    for doc, parents in owners.items():
        source = source_path(app, env, doc)
        if not source.is_file() and not source.is_symlink():
            pending[doc] = parents
    if previous != owners:
        durability.durable_json(Path(app.doctreedir) / JOURNAL, owners)
    if active_additions != set(previous_additions):
        durability.durable_json(Path(app.doctreedir) / ADDITIONS_JOURNAL, sorted(active_additions))
    setattr(app, LifecycleAppAttr.OWNERS.value, owners)
    setattr(app, LifecycleAppAttr.REMOVALS.value, pending)
    reread = {parent for doc, parents in pending.items() if doc not in env.found_docs
              for parent in parents if parent in env.found_docs}
    affects_glob_toctree = bool(removed and env.glob_toctrees & env.found_docs)
    has_other_reads = bool(added or changed or reread or affects_glob_toctree)
    if pending and not has_other_reads:
        # Sphinx saves its environment only after a read. An orphan deletion
        # must persist even when nothing else depends on that document.
        reread.add(app.config.root_doc)
    if active_additions or pending:
        _require_lifecycle_html(app)
    return reread | active_additions


def _require_lifecycle_html(app):
    builder = app.builder
    write = builder.write_documents
    app.parallel = 1
    verified = set()
    setattr(app, LifecycleAppAttr.LIFECYCLE_HTML.value, verified)

    def write_documents(documents):
        original = builder.handle_page
        record_page_writes(builder, None, sorted(documents), verified=verified)
        try:
            write(documents)
        finally:
            builder.handle_page = original
        if missing := documents - verified:
            raise RuntimeError(f"Native Sphinx left lifecycle HTML unwritten: {sorted(missing)}")

    builder.write_documents = write_documents


def finish(app, exception):
    if exception is not None:
        return
    _verify_lifecycle(app)
    pending = getattr(app, LifecycleAppAttr.REMOVALS.value, {})
    if not pending:
        return
    from resources.managed_sphinx_hook import scope
    from sphinx.domains.std import StandardDomain

    out = scope(app)
    doctrees = Path(app.doctreedir)
    is_managed_doctrees = doctrees == out.parent / DOCTREES_DIRNAME / out.name and doctrees.resolve() == doctrees
    if not is_managed_doctrees:
        raise ValueError(f"Unsafe managed doctree directory: {doctrees}")
    retired = set()
    for doc in sorted(pending.keys() - app.env.found_docs):
        source = source_path(app, app.env, doc)
        if source.is_file() or source.is_symlink():
            raise RuntimeError(f"Document changed during removal; retry the build: {doc}")
        is_generated_page = doc in StandardDomain._virtual_doc_names or doc in app.config.html_additional_pages
        if not is_generated_page:
            unlink_artifact(out, doc + app.builder.out_suffix)
        unlink_artifact(doctrees, doc + DOCTREE_SUFFIX)
        # The managed Manual currently disables source copying.
        if app.builder.copysource:
            suffix = source.suffix
            if suffix != app.config.html_sourcelink_suffix:
                suffix += app.config.html_sourcelink_suffix
            unlink_artifact(out, SOURCES_DIR + "/" + doc + suffix)
        retired.add(doc)
    if retired:
        owners = getattr(app, LifecycleAppAttr.OWNERS.value)
        durability.durable_json(doctrees / JOURNAL, {doc: parents for doc, parents in owners.items()
                                                      if doc not in retired})
        print("MANAGED retired documents " + json.dumps(sorted(retired)), flush=True)


def _verify_lifecycle(app):
    """Verify and sync newly owned outputs before reporting native completion."""
    added = getattr(app, LifecycleAppAttr.ADDITIONS.value, {})
    removed = getattr(app, LifecycleAppAttr.REMOVALS.value, {})
    if not (added or removed):
        return
    from sphinx.application import ENV_PICKLE_FILENAME

    environment = Path(app.doctreedir) / ENV_PICKLE_FILENAME
    durable_version(environment)
    for path, previous in added.items():
        if durable_version(path) == previous:
            raise RuntimeError(f"Native Sphinx did not publish new document state: {path}")
    parents = {environment.parent, *(path.parent for path in added)}
    for doc in getattr(app, LifecycleAppAttr.LIFECYCLE_HTML.value, ()) or ():
        path = app.builder.get_output_path(doc)
        if path not in added:
            durable_version(path)
            parents.add(path.parent)
    for directory in parents:
        sync_directory(directory)
    if added:
        durability.durable_json(environment.parent / ADDITIONS_JOURNAL, [])
