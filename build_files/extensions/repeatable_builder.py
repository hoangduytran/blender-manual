"""Sphinx extension for repeatable translation records and hint provenance.

The translated-language counterpart of ``search_index_builder``.  On a
translated HTML build it:

1. **Extracts** allowlisted translatable nodes as :class:`RepeatableRecord`
   values at ``doctree-read`` (read phase), so records persist in
   ``environment.pickle`` and survive incremental rebuilds for free.
2. **Records provenance** for reading hints in ordinary semantic HTML.
   The browser supplies visual presentation.
3. **Writes** the derived catalogue ``build/<lang>/repeatable.po`` (and the
   reading-hint QA report) atomically at ``build-finished``, from the merged
   record snapshot, when this build changed the records or the catalogue is
   missing; and the browser's ``reading_hints.json`` whenever its bytes
   differ from the digest the environment records for the current records
   (``RepeatableEnv.READING_HINTS``). With environment Git
   on, the records are also stored as JSON in each environment commit
   (``repeatable_json``, ``REPEAT-JSON.md``).

It is a no-op for the English/source build and for non-HTML builders.  Why the
read/write split (and why ``rawsource`` still yields the source msgid on a
translated build) is documented in
``tests/20260622_141959_repeatable-record-sphinx-extension-plan.md``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import enum
import hashlib
import sys
from pathlib import Path
import time
import uuid

from docutils import nodes
from sphinx.util import logging

# tools/ is on sys.path during a Sphinx build via conf.py; add it defensively so
# the shared constants import cleanly when loaded outside that bootstrap.
_REPO_ROOT = Path(__file__).resolve().parents[2]
_TOOLS = _REPO_ROOT / "tools"
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

from _doctree_extract import (  # noqa: E402
    is_html_builder,
    is_translated_language,
    make_rel_source,
)
from repeatable_json import encode_reading_hints  # noqa: E402
from repeatable_extract import (  # noqa: E402
    ExtractionContext,
    build_catalog,
    collect_hint_mismatches,
    extract_repeatable_records,
    format_mismatch_report,
    group_records_by_doc,
)
from reading_hint_metadata import (  # noqa: E402
    NodeKey,
    ReadingHintAttr,
    ReadingHintSide,
    install_navigation,
    mark_document,
    mark_navigation,
    navigation_hints,
    reset_navigation_cache,
)

from common.constants import (  # type: ignore[import-not-found]  # noqa: E402
    FILE_ENCODING,
    HINT_CLOSE_BRACKET,
    HINT_OPEN_BRACKET,
    HTML_SUFFIX,
    READING_HINTS_FILENAME,
    READING_HINTS_SCHEMA_VERSION,
    REPEATABLE_EXTENSION,
    REPEATABLE_FILE_CONF,
    REPEATABLE_PO_FORMAT,
    RepeatableConf,
    RepeatableEnv,
    RepeatableFile,
    SphinxEvent,
)

from common.durability import (  # type: ignore[import-not-found]  # noqa: E402
    OPEN_FILE_MODE,
    replace_file,
    replace_if_changed,
)
from common.po_catalog import write_po_atomic  # type: ignore[import-not-found]  # noqa: E402

logger = logging.getLogger(__name__)

_LOG_PREFIX = f"[{REPEATABLE_EXTENSION}]"

# Rebuild scope for this extension's config values. Everything it registers is
# post-build behaviour: the artifact filenames only name the files written at
# ``build-finished`` and ``is_check_repeatable`` only gates that write. None of
# them changes how a source is read or how a page is rendered, so the scope is
# "" -- Sphinx must not re-read 2295 documents (scope "env") or re-write every
# page (scope "html") because a translator toggled the QA inventory. A missing
# catalogue is simply rewritten (``on_build_finished``).
_CONFIG_REBUILD_SCOPE = ""


# Before handlers at the default priority 500 (a lower priority runs first): records
# are extracted from the translated doctree before other extensions annotate it.
_DOCTREE_READ_PRIORITY = 350


class RecordChange(enum.Flag):
    """How this build changed the records (logged with the catalogue rewrite)."""

    NONE = 0
    READ = enum.auto()      # a document read again with records that differ from the ones it had
    MERGED = enum.auto()    # the same, merged from a parallel-read worker
    REMOVED = enum.auto()   # a document with records purged and not read again
    PRUNED = enum.auto()    # records of a document no longer in the project


@dataclass
class _BuildState:
    """What this build did to the records; kept on the application for one build.

    The REPEAT revision (``RepeatableEnv.REVISION``) lives in Sphinx's
    environment, the authoritative record store (pickled by Sphinx, carried by
    every MIHR environment commit and restored with it on recovery or
    rollback). It is replaced whenever a build changes the records, before
    Sphinx pickles the environment (``env-updated``). The derived catalogue
    names the revision it was made from, so a catalogue that does not name
    the current one -- the build that changed the records stopped before
    exporting, the file was deleted or damaged, or the environment was rolled
    back -- is regenerated from the records, and only then. No local flag,
    timestamp or the file's existence decides it.
    """

    change: RecordChange = RecordChange.NONE
    # Records a purged document had, until it is read again (or merged) and compared.
    purged: dict = field(default_factory=dict)
    # Whether a document was read or merged, so Sphinx pickles the environment.
    has_read: bool = False
    # The reading_hints.json bytes derived at env-updated, when this build
    # recorded their digest (None: not derived this build, or refused).
    hints: "bytes | None" = None


_STATE_ATTR = "_repeatable_build_state"


def _state(app) -> _BuildState:
    state = getattr(app, _STATE_ATTR, None)
    if state is None:
        state = _BuildState()
        setattr(app, _STATE_ATTR, state)
    return state


def _settle(app, docname: str, records, change: RecordChange) -> None:
    """Record *change* when *docname*'s new records differ from those it had."""
    state = _state(app)
    state.has_read = True
    previous = tuple(state.purged.pop(docname, ()))
    records_differ = previous != tuple(records)
    if records_differ:
        state.change |= change


def _file_path(app, file: RepeatableFile) -> Path:
    """Where this build writes *file* (its name comes from conf.py)."""
    return Path(app.outdir) / getattr(app.config, REPEATABLE_FILE_CONF[file].value)


def _writes_files(app) -> bool:
    """Return whether this build writes the REPEAT files (``is_check_repeatable``).

    Registered (as ``RepeatableConf.IS_CHECK``) with rebuild scope "" on
    purpose: toggling it must leave ``targets for 0 source files`` intact.
    Records are extracted regardless.

    :param app: the Sphinx application whose config this extension registered.
    :returns: the config value as a bool.
    """
    return bool(app.config.is_check_repeatable)


# ---------------------------------------------------------------------------
# Legacy pickle names for caches created by the former pill renderer.
_LEGACY_MSGID_KEY = "msgid"


class i18n_en_hint(nodes.inline):
    """Legacy node of the former pill renderer (English bracket).

    Kept only so doctrees pickled by that renderer still load; it renders
    through :func:`visit_legacy_hint` as an ordinary reading-hint marker.
    """
    pass


class i18n_native_hint(nodes.inline):
    """Legacy node of the former pill renderer (native bracket); see :class:`i18n_en_hint`."""
    pass


def visit_legacy_hint(translator, node):
    """Open a legacy hint node as a reading-hint ``span`` and write its opening bracket.

    The node's text becomes the bracketed hint at offset 0; its side follows
    the node class, and its source is the msgid the old renderer stored on it
    (empty when none).
    """
    is_native = isinstance(node, i18n_native_hint)
    translator.body.append(translator.starttag(node, "span", "", **{
        ReadingHintAttr.HINT: f"{HINT_OPEN_BRACKET}{node.astext()}{HINT_CLOSE_BRACKET}",
        ReadingHintAttr.OFFSET: "0",
        ReadingHintAttr.SIDE: ReadingHintSide.NATIVE if is_native else ReadingHintSide.ENGLISH,
        ReadingHintAttr.SOURCE: node.get(_LEGACY_MSGID_KEY, ""),
    }))
    translator.body.append(HINT_OPEN_BRACKET)


def depart_legacy_hint(translator, node):
    """Write the closing bracket and close the ``span`` opened by :func:`visit_legacy_hint`."""
    translator.body.append(f"{HINT_CLOSE_BRACKET}</span>")


def _is_translated_html_build(app) -> bool:
    """True for a translated-language HTML build, regardless of any switch.

    Extraction runs whenever this is true. It is read-only on the doctree,
    incremental, and the inventories persist in the Sphinx environment.
    """
    return is_html_builder(app) and is_translated_language(app.config.language)


def _build_context(app, docname: str) -> ExtractionContext:
    """Assemble the per-document extraction inputs."""
    language = app.config.language
    html_page = f"/{language}/{docname}{HTML_SUFFIX}"
    return ExtractionContext(
        docname=docname,
        html_page=html_page,
        rel_source=make_rel_source(Path(app.srcdir)),
    )


def _records_store(env) -> dict:
    """Return (creating if needed) the per-document record store on *env*."""
    store = getattr(env, RepeatableEnv.RECORDS.value, None)
    if store is None:
        store = {}
        setattr(env, RepeatableEnv.RECORDS.value, store)
    return store


# ---------------------------------------------------------------------------
# Lifecycle handlers
# ---------------------------------------------------------------------------


def on_doctree_read(app, doctree) -> None:
    """READ phase: extract this document's records onto the env.

    Unconditional on translated HTML builds (see ``_is_translated_html_build``)
    so the persisted record store never has gaps, whatever the switches say.
    """
    if not _is_translated_html_build(app):
        return
    env = app.env
    docname = env.docname or env.path2doc(doctree.get("source") or "") or ""
    if not docname:
        return
    context = _build_context(app, docname)
    records = extract_repeatable_records(doctree, context)
    _records_store(env)[docname] = records
    _settle(app, docname, records, RecordChange.READ)
    reset_navigation_cache(app)
    mark_document(doctree)


def on_env_purge_doc(app, env, docname) -> None:
    """Drop a document's records before it is re-read (clears stale entries).

    The records are kept for this build so the re-read can be compared with
    them; a document that is not read again was removed (``build-finished``).
    """
    store = getattr(env, RepeatableEnv.RECORDS.value, None)
    has_records = store is not None and docname in store
    if has_records:
        _state(app).purged[docname] = store.pop(docname)
    reset_navigation_cache(app)


def on_env_merge_info(app, env, docnames, other) -> None:
    """Fold per-worker records back into the main env under ``-j auto``."""
    destination = _records_store(env)
    source = getattr(other, RepeatableEnv.RECORDS.value, None) or {}
    for docname in docnames:
        if docname in source:
            destination[docname] = source[docname]
            _settle(app, docname, source[docname], RecordChange.MERGED)
    reset_navigation_cache(app)


def on_doctree_resolved(app, doctree, docname):
    """WRITE phase: mark the reading hints of a resolved translated doctree.

    A doctree that does not carry the read-time mark
    (``NodeKey.DOCUMENT_MARKED``) is marked now; then its references and
    titles are marked from :func:`~reading_hint_metadata.navigation_hints`.
    No-op outside a translated HTML build.
    """
    if not _is_translated_html_build(app):
        return
    if not doctree.get(NodeKey.DOCUMENT_MARKED):
        mark_document(doctree)
    sources = navigation_hints(app)
    mark_navigation(doctree, sources)


def on_builder_inited(app):
    """Install the reading-hint translator and navigation wrapper on a translated HTML build."""
    if _is_translated_html_build(app):
        install_navigation(app)


def on_env_updated(app, env):
    """Settle this build's record changes and give them a new revision before Sphinx pickles the env.

    The digest of the ``reading_hints.json`` the records derive
    (``RepeatableEnv.READING_HINTS``) is recorded in the same step, so the
    pickle that carries the records and their revision also says what the
    file must hold (:func:`_export_reading_hints`). It is derived again only
    with a new revision, or once for an environment without it or with
    another schema.

    Sphinx pickles the environment only when a document was read. A new
    revision or digest with nothing read (a removal only, or an environment
    from before them) asks for the root document, so it is saved.
    """
    if not _is_translated_html_build(app):
        return None
    store = getattr(env, RepeatableEnv.RECORDS.value, None)
    if store is None:
        return None
    state = _state(app)
    if _prune_absent_docs(store, env.found_docs):
        state.change |= RecordChange.PRUNED
    was_removed_with_records = any(state.purged.values())  # purged and not read again
    if was_removed_with_records:
        state.change |= RecordChange.REMOVED
    state.purged.clear()
    # An environment from before revision times has a token but no time: it
    # gets a new revision once, so its catalogue is written with a fixed date.
    has_revision = (bool(getattr(env, RepeatableEnv.REVISION.value, None))
                    and getattr(env, RepeatableEnv.REVISION_TIME.value, None) is not None)
    needs_revision = bool(state.change) or not has_revision
    needs_hints = needs_revision or _recorded_hints_digest(env) is None
    if not needs_hints:
        return None
    if needs_revision:
        setattr(env, RepeatableEnv.REVISION.value, uuid.uuid4().hex)
        setattr(env, RepeatableEnv.REVISION_TIME.value, time.time())
    state.hints = _derive_reading_hints(app, store)
    _record_hints_digest(env, state.hints)
    return None if state.has_read else [app.config.root_doc]


# The recorded digest of refused records: no reading_hints.json may exist.
_REFUSED_DIGEST = ""


def _recorded_hints_digest(env) -> "str | None":
    """The digest *env* records for its ``reading_hints.json``; ``None`` if absent or of another schema.

    ``""`` means the records were refused, so no file may exist.
    """
    recorded = getattr(env, RepeatableEnv.READING_HINTS.value, None)
    if not (isinstance(recorded, tuple) and len(recorded) == 2):
        return None
    schema, digest = recorded
    is_current_schema = schema == READING_HINTS_SCHEMA_VERSION and isinstance(digest, str)
    return digest if is_current_schema else None


def _record_hints_digest(env, data: "bytes | None") -> None:
    """Record on *env* what its ``reading_hints.json`` must hold: the digest of *data* (``None``: no file)."""
    digest = _REFUSED_DIGEST if data is None else hashlib.sha256(data).hexdigest()
    setattr(env, RepeatableEnv.READING_HINTS.value, (READING_HINTS_SCHEMA_VERSION, digest))


def _derive_reading_hints(app, store: dict) -> "bytes | None":
    """The ``reading_hints.json`` bytes of *store*'s records; ``None`` (with a warning) if they are refused.

    Records the derivation refuses (two occurrences sharing an id or an
    ordinal) give no file rather than wrong hints: the browser then shows
    the pages unchanged.
    """
    try:
        return encode_reading_hints(app.config.language, store)
    except ValueError as error:   # records without stable occurrence ids: no hints rather than wrong ones
        logger.warning("%s %s not derived: %s", _LOG_PREFIX, READING_HINTS_FILENAME, error)
        return None


class PoRewrite(enum.Flag):
    """Why a build regenerates ``repeatable.po`` (logged; none: the catalogue is kept)."""

    NONE = 0
    RECORDS_CHANGED = enum.auto()   # this build changed the records (a new revision)
    MISSING = enum.auto()           # no catalogue
    STALE = enum.auto()             # the catalogue names no revision or another one


def po_rewrite_reason(po_path: Path, revision: "str | None", records_changed: bool) -> PoRewrite:
    """The reasons to regenerate *po_path* for the environment's *revision*."""
    reason = PoRewrite.RECORDS_CHANGED if records_changed else PoRewrite.NONE
    if not po_path.is_file():
        return reason | PoRewrite.MISSING
    names_revision = bool(revision) and exported_revision(po_path) == revision
    if not names_revision:
        reason |= PoRewrite.STALE
    return reason


_PO_COMMENT = "#"
_REVISION_COMMENT = REPEATABLE_PO_FORMAT.revision_comment


def exported_revision(po_path: Path) -> "str | None":
    """The REPEAT revision *po_path*'s header names, or None (missing, unreadable, or none named)."""
    try:
        with open(po_path, encoding=FILE_ENCODING) as stream:
            for line in stream:
                is_header_comment = line.startswith(_PO_COMMENT)
                if not is_header_comment:
                    return None
                if line.startswith(_REVISION_COMMENT):
                    return line[len(_REVISION_COMMENT):].strip() or None
    except (OSError, UnicodeDecodeError):
        return None
    return None


def on_build_finished(app, exception) -> None:
    """Write the derived catalogue and QA report when they do not name the current REPEAT revision.

    Records are extracted per document at ``doctree-read`` and persist in
    ``environment.pickle``, so a build that re-read nothing, or re-read
    documents whose records did not change, keeps the catalogue it already
    has. It is regenerated from the stored records, without reading any
    source, whenever its header does not name the environment's revision.
    The translator's catalogues are never read or rewritten to find this out.

    A catalogue that does not name the revision is removed before anything
    is derived, and written again only if this build writes the files
    (``is_check_repeatable``). A build that changed the records and failed
    removes them too: files left behind would describe records the
    environment no longer holds.

    ``reading_hints.json`` is not gated by ``is_check_repeatable`` and does
    not depend on the catalogue (:func:`_export_reading_hints`): it is
    checked against the digest the environment records for its records, so
    a build stopped at any point, an environment rolled back or a pinned
    environment materialized again is corrected by the next build. The
    stale catalogue is still removed before the hints are exported, so a
    stop before the new catalogue leaves none. A failed build that changed
    the records removes the hints, like the catalogue.
    """
    if not _is_translated_html_build(app):
        return
    env = app.env
    store = getattr(env, RepeatableEnv.RECORDS.value, None)
    if store is None:
        return
    change = _state(app).change
    records_changed = bool(change)
    build_failed = exception is not None
    if build_failed:
        if records_changed:
            _remove_artifacts(app)
            _reading_hints_path(app).unlink(missing_ok=True)
        return
    po_path = _file_path(app, RepeatableFile.PO)
    revision = getattr(env, RepeatableEnv.REVISION.value, None)
    revision_time = getattr(env, RepeatableEnv.REVISION_TIME.value, None)
    reason = po_rewrite_reason(po_path, revision, records_changed)
    is_catalogue_current = reason == PoRewrite.NONE
    if not is_catalogue_current:
        _remove_artifacts(app)   # before the hints: a stop until the rewrite leaves no catalogue
    _export_reading_hints(app, store)
    if is_catalogue_current or not _writes_files(app):
        return
    logger.info("%s regenerating %s: %s (records: %s)", _LOG_PREFIX, po_path.name, reason, change)
    all_records = [record for records in store.values() for record in records]
    _write_artifacts(app, group_records_by_doc(all_records), revision, revision_time)


def _reading_hints_path(app) -> Path:
    """Where this build keeps the browser's ``reading_hints.json``."""
    return Path(app.outdir) / READING_HINTS_FILENAME


def _export_reading_hints(app, store: dict) -> None:
    """Make ``reading_hints.json`` hold what the environment records for its records.

    The bytes are a pure function of the records
    (:func:`repeatable_json.encode_reading_hints`); the file carries no
    configuration and no REPEAT revision, which changes for edits that
    leave every hint as it was. Their digest is recorded in the environment
    with the records (:func:`on_env_updated`), before Sphinx pickles it and
    before this write, so it is restored with every pin and never claims a
    write that did not happen. Here the file is hashed (about 3 ms for the
    full Manual's 2.2 MB) and compared with it. Equal: nothing is done, and
    no derivation runs whether or not the catalogue exists. Otherwise (the
    file is missing, damaged, edited, or from other records after a stop or
    a rollback) the bytes derived this build are written, or derived again
    (about 0.3 s on the full Manual), through
    ``common.durability.replace_if_changed``, so an unchanged file keeps its
    stamp and its ETag. Refused records (digest ``""``) remove the file.

    Nothing is recorded here, after the pickle: the digest is only ever set
    by :func:`on_env_updated`, from the same records and encoder as the
    bytes derived here. The digest names the bytes of the encoder that
    recorded it, so an encoder or classifier change that alters the bytes
    must bump ``READING_HINTS_SCHEMA_VERSION``: the bump makes every
    environment derive and record again. Without a bump, an unchanged
    environment keeps trusting the file its old encoder wrote until its
    records next change (and a file it no longer matches is re-derived on
    every build). ``test_the_encoding_of_this_schema_is_frozen`` fails on
    any byte change until the schema is bumped.
    """
    path = _reading_hints_path(app)
    recorded = _recorded_hints_digest(app.env)
    if recorded == _REFUSED_DIGEST:
        path.unlink(missing_ok=True)
        return
    if recorded is not None and _file_digest(path) == recorded:
        return
    state = _state(app)
    data = state.hints if state.hints is not None else _derive_reading_hints(app, store)
    if data is None:
        path.unlink(missing_ok=True)
        return
    if replace_if_changed(path, data, mode=OPEN_FILE_MODE):
        logger.info("%s wrote %s (%d bytes)", _LOG_PREFIX, READING_HINTS_FILENAME, len(data))


def _file_digest(path: Path) -> "str | None":
    """The SHA-256 hex digest of *path*'s bytes; ``None`` when it is missing or unreadable.

    A missing file is ``None``, never the digest of no bytes.
    """
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _remove_artifacts(app) -> None:
    """Remove the catalogue and the QA report, which describe records this build changed."""
    for file in RepeatableFile:
        _file_path(app, file).unlink(missing_ok=True)


def _prune_absent_docs(store: dict, found_docs) -> bool:
    """Remove records for docs no longer present in the project; whether any were."""
    absent = [name for name in store if name not in found_docs]
    for docname in absent:
        del store[docname]
    return bool(absent)


# ---------------------------------------------------------------------------
# Artifact writing (atomic)
# ---------------------------------------------------------------------------


def _write_artifacts(app, records_by_doc: dict, revision: "str | None" = None,
                     revision_time: "float | None" = None) -> None:
    """Write the PO catalogue and the reading-hint QA report atomically.

    :param app: the Sphinx application of the translated HTML build.
    :param records_by_doc: the stored records, grouped by document.
    :param revision: the REPEAT revision the catalogue's header names, or ``None``.
    :param revision_time: when that revision was made (seconds since the epoch),
        written as ``POT-Creation-Date`` so that regenerating the catalogue from
        the same records gives the same bytes; ``None`` stamps the current time.
    """
    language = app.config.language
    po_path = _file_path(app, RepeatableFile.PO)

    creation_date = (None if revision_time is None
                     else datetime.fromtimestamp(revision_time, timezone.utc))
    catalog, conflicts = build_catalog(
        records_by_doc, language, app.config.project, app.config.version, creation_date
    )
    for conflict in conflicts:
        logger.warning(
            "%s msgid %r has conflicting translations %r; "
            "kept the first",
            _LOG_PREFIX,
            conflict.msgid,
            conflict.values,
        )

    _report_hint_mismatches(app, records_by_doc)
    if revision:
        catalog.header_comment = catalog.header_comment.rstrip("\n") + "\n" + _REVISION_COMMENT + revision
    # Last, so a catalogue that names the revision is never older than its report.
    # Not flushed: a lost write leaves a catalogue that does not name the
    # revision, which the next build regenerates (owner 00:54 §B).
    write_po_atomic(po_path, catalog, durable=False, sort_output=True)

    total_records = sum(len(records) for records in records_by_doc.values())
    logger.info(
        "%s wrote %d records across %d docs → %s",
        _LOG_PREFIX,
        total_records,
        len(records_by_doc),
        po_path.name,
    )


def _report_hint_mismatches(app, records_by_doc: dict) -> None:
    """Warn per misaligned reading-hint and write the collected text report.

    A misaligned hint is one pilled "as written" via the near-miss path: the
    bracket text is close to the English source but not an exact match (usually a
    translator typo). Each is logged so it shows in the build, and all are
    written to the report file so the translator has a worklist. When there are
    none, any stale report is removed so its absence means "all clean".
    """
    report_path = _file_path(app, RepeatableFile.MISMATCH)
    pairs = collect_hint_mismatches(records_by_doc)
    if not pairs:
        report_path.unlink(missing_ok=True)
        return

    for record, mismatch in pairs:
        logger.warning(
            "%s reading-hint mismatch: wrote %r but the English "
            "source is %r; pilled as-written — please fix the bracket",
            _LOG_PREFIX,
            mismatch.observed,
            mismatch.msgid,
            location=(record.docname, record.source_line),
        )

    report = format_mismatch_report(pairs, app.config.language)
    _write_text_atomic(report, report_path)
    logger.info(
        "%s %d misaligned reading-hint(s) → %s",
        _LOG_PREFIX,
        len(pairs),
        report_path.name,
    )


def _write_text_atomic(text: str, path: Path) -> None:
    """Write *text* to *path* through a uniquely named temporary sibling (not durable: a QA report).

    The language's build is the report's only writer (one Sphinx build per
    output directory: Sphinx cannot share an outdir), so a temporary that a
    killed render left in the served output is removed at the next write.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    replace_file(path, text.encode(FILE_ENCODING), durable=False, mode=OPEN_FILE_MODE, remove_stale=True)


# ---------------------------------------------------------------------------
# Sphinx registration
# ---------------------------------------------------------------------------


def setup(app):
    """Register config values, the legacy hint nodes, and the lifecycle handlers.

    The config values (``is_check_repeatable`` and the artifact file names)
    have rebuild scope "", so changing them never re-reads or re-writes a page.
    The legacy hint nodes keep doctrees of the former pill renderer loadable.
    ``doctree-read`` runs at priority 350, before handlers at the default 500.

    :param app: the Sphinx application.
    :returns: the extension metadata; ``env_version`` invalidates environments
        whose records predate the current record shape. Parallel read and
        write are safe: records are merged at ``env-merge-info``.
    """
    app.add_config_value(RepeatableConf.IS_CHECK.value, True, _CONFIG_REBUILD_SCOPE, [bool])
    for file, conf in REPEATABLE_FILE_CONF.items():
        app.add_config_value(conf.value, file.value, _CONFIG_REBUILD_SCOPE, [str])
    app.add_node(i18n_en_hint, html=(visit_legacy_hint, depart_legacy_hint))
    app.add_node(i18n_native_hint, html=(visit_legacy_hint, depart_legacy_hint))
    app.connect(SphinxEvent.BUILDER_INITED, on_builder_inited)
    app.connect(SphinxEvent.DOCTREE_READ, on_doctree_read, priority=_DOCTREE_READ_PRIORITY)
    app.connect(SphinxEvent.ENV_PURGE_DOC, on_env_purge_doc)
    app.connect(SphinxEvent.ENV_MERGE_INFO, on_env_merge_info)
    app.connect(SphinxEvent.DOCTREE_RESOLVED, on_doctree_resolved)
    app.connect(SphinxEvent.ENV_UPDATED, on_env_updated)
    app.connect(SphinxEvent.BUILD_FINISHED, on_build_finished)
    return {
        "version": "1.2",
        "env_version": 5,  # Refresh cached records: a generated title records the text the page shows.
        "parallel_read_safe": True,
        "parallel_write_safe": True,
    }
