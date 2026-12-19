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
   missing. With environment Git on, the records are also stored as JSON in
   each environment commit (``repeatable_json``, ``REPEAT-JSON.md``).

It is a no-op for the English/source build and for non-HTML builders.  Why the
read/write split (and why ``rawsource`` still yields the source msgid on a
translated build) is documented in
``tests/20260622_141959_repeatable-record-sphinx-extension-plan.md``.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from docutils import nodes
from sphinx.util import logging
from sphinx_intl.catalog import dump_po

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
from repeatable_extract import (  # noqa: E402
    ExtractionContext,
    build_catalog,
    collect_hint_mismatches,
    extract_repeatable_records,
    format_mismatch_report,
    group_records_by_doc,
)
from reading_hint_metadata import (  # noqa: E402
    install_navigation,
    mark_document,
    mark_navigation,
    navigation_hints,
)

from common.constants import (  # type: ignore[import-not-found]  # noqa: E402
    CONF_IS_CHECK_REPEATABLE,
    CONF_IS_PILLING_REPEATABLE,
    CONF_REPEATABLE_MISMATCH_FILENAME,
    CONF_REPEATABLE_PO_FILENAME,
    FILE_ENCODING,
    HTML_SUFFIX,
    PO_WIDTH_UNWRAPPED,
    REPEATABLE_MISMATCH_FILENAME,
    REPEATABLE_PO_FILENAME,
    TEMP_SUFFIX,
)

logger = logging.getLogger(__name__)

# Attribute under which per-document records hang off the Sphinx env (so they
# are pickled with environment.pickle across incremental rebuilds).
_ENV_ATTR = "repeatable_records"

# Rebuild scope for this extension's config values. Everything it registers is
# post-build behaviour: the artifact filenames only name the files written at
# ``build-finished`` and ``is_check_repeatable`` only gates that write. None of
# them changes how a source is read or how a page is rendered, so the scope is
# "" -- Sphinx must not re-read 2295 documents (scope "env") or re-write every
# page (scope "html") because a translator toggled the QA inventory. A missing
# catalogue is simply rewritten (``on_build_finished``).
_CONFIG_REBUILD_SCOPE = ""

# Set on the application when this build changed the records: a document
# re-read or merged from a worker with records that differ from the ones it
# had, a document removed while it had records, or one pruned. Only then is
# the derived catalogue rewritten. A re-read that yields the same records
# (an edit with no REPEAT effect) leaves the catalogue alone.
_CHANGED_ATTR = "_repeatable_records_changed"

# Records a purged document had, kept on the application for this build
# until the document is read again (or merged from a worker) and compared.
_PURGED_ATTR = "_repeatable_purged_records"


def _mark_changed(app) -> None:
    setattr(app, _CHANGED_ATTR, True)


def _purged(app) -> dict:
    purged = getattr(app, _PURGED_ATTR, None)
    if purged is None:
        purged = {}
        setattr(app, _PURGED_ATTR, purged)
    return purged


def _settle(app, docname: str, records) -> None:
    """Mark the build changed when *docname*'s new records differ from those it had."""
    if tuple(_purged(app).pop(docname, ())) != tuple(records):
        _mark_changed(app)


# ---------------------------------------------------------------------------
# Legacy pickle names for caches created by the former pill renderer.
class i18n_en_hint(nodes.inline):
    pass


class i18n_native_hint(nodes.inline):
    pass


def visit_legacy_hint(translator, node):
    translator.body.append(translator.starttag(node, "span", "", **{
        "data-reading-hint": f"[{node.astext()}]",
        "data-reading-hint-offset": "0",
        "data-reading-hint-side": "native" if isinstance(node, i18n_native_hint) else "english",
        "data-reading-hint-source": node.get("msgid", ""),
    }))
    translator.body.append("[")


def depart_legacy_hint(translator, node):
    translator.body.append("]</span>")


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
    store = getattr(env, _ENV_ATTR, None)
    if store is None:
        store = {}
        setattr(env, _ENV_ATTR, store)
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
    _settle(app, docname, records)
    app._navigation_reading_hints = None
    mark_document(doctree)


def on_env_purge_doc(app, env, docname) -> None:
    """Drop a document's records before it is re-read (clears stale entries).

    The records are kept for this build so the re-read can be compared with
    them; a document that is not read again was removed (``build-finished``).
    """
    store = getattr(env, _ENV_ATTR, None)
    if store is not None and docname in store:
        _purged(app)[docname] = store.pop(docname)
    app._navigation_reading_hints = None


def on_env_merge_info(app, env, docnames, other) -> None:
    """Fold per-worker records back into the main env under ``-j auto``."""
    destination = _records_store(env)
    source = getattr(other, _ENV_ATTR, None) or {}
    for docname in docnames:
        if docname in source:
            destination[docname] = source[docname]
            _settle(app, docname, source[docname])
    app._navigation_reading_hints = None


def on_doctree_resolved(app, doctree, docname):
    if not _is_translated_html_build(app):
        return
    if not doctree.get("manual_reading_hint_metadata"):
        mark_document(doctree)
    sources = navigation_hints(app)
    mark_navigation(doctree, sources)


def on_builder_inited(app):
    if _is_translated_html_build(app):
        install_navigation(app)


def on_build_finished(app, exception) -> None:
    """Write the derived catalogue and QA report when the records changed.

    Records are extracted per document at ``doctree-read`` and persist in
    ``environment.pickle``, so a build that re-read nothing keeps the
    catalogue it already has: the write is proportional to the change. It
    is rewritten when this build changed the record store or the catalogue
    is missing. The translator's catalogues are never read or rewritten to
    find this out.

    A build that changed the records and failed, or that does not write the
    inventory (``is_check_repeatable`` off), removes the catalogue instead:
    one left behind would describe records the environment no longer holds,
    and its absence makes the next writing build produce it again.
    """
    if not _is_translated_html_build(app):
        return
    env = app.env
    store = getattr(env, _ENV_ATTR, None)
    if store is None:
        return
    if _prune_absent_docs(store, env.found_docs):
        _mark_changed(app)
    if any(_purged(app).values()):  # purged with records and not read again: removed
        _mark_changed(app)
    changed = getattr(app, _CHANGED_ATTR, False)
    po_path = Path(app.outdir) / app.config.repeatable_po_filename
    if exception is not None or not app.config.is_check_repeatable:
        if changed:
            _remove_artifacts(app)
        return
    if not changed and po_path.is_file():
        return
    all_records = [record for records in store.values() for record in records]
    _write_artifacts(app, group_records_by_doc(all_records))


def _remove_artifacts(app) -> None:
    """Remove the catalogue and the QA report, which describe records this build changed."""
    outdir = Path(app.outdir)
    for name in (app.config.repeatable_po_filename, app.config.repeatable_mismatch_filename):
        (outdir / name).unlink(missing_ok=True)


def _prune_absent_docs(store: dict, found_docs) -> bool:
    """Remove records for docs no longer present in the project; whether any were."""
    absent = [name for name in store if name not in found_docs]
    for docname in absent:
        del store[docname]
    return bool(absent)


# ---------------------------------------------------------------------------
# Artifact writing (atomic)
# ---------------------------------------------------------------------------


def _write_artifacts(app, records_by_doc: dict) -> None:
    """Write the PO catalogue and the reading-hint QA report atomically."""
    language = app.config.language
    po_path = Path(app.outdir) / app.config.repeatable_po_filename

    catalog, conflicts = build_catalog(
        records_by_doc, language, app.config.project, app.config.version
    )
    for conflict in conflicts:
        logger.warning(
            "[repeatable_builder] msgid %r has conflicting translations %r; "
            "kept the first",
            conflict.msgid,
            conflict.values,
        )

    _write_catalog_atomic(catalog, po_path)
    _report_hint_mismatches(app, records_by_doc)

    total_records = sum(len(records) for records in records_by_doc.values())
    logger.info(
        "[repeatable_builder] wrote %d records across %d docs → %s",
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
    report_path = Path(app.outdir) / app.config.repeatable_mismatch_filename
    pairs = collect_hint_mismatches(records_by_doc)
    if not pairs:
        report_path.unlink(missing_ok=True)
        return

    for record, mismatch in pairs:
        logger.warning(
            "[repeatable_builder] reading-hint mismatch: wrote %r but the English "
            "source is %r; pilled as-written — please fix the bracket",
            mismatch.observed,
            mismatch.msgid,
            location=(record.docname, record.source_line),
        )

    report = format_mismatch_report(pairs, app.config.language)
    _write_text_atomic(report, report_path)
    logger.info(
        "[repeatable_builder] %d misaligned reading-hint(s) → %s",
        len(pairs),
        report_path.name,
    )


def _write_text_atomic(text: str, path: Path) -> None:
    """Write *text* to *path* via a temp sibling + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.parent / (path.name + TEMP_SUFFIX)
    try:
        tmp_path.write_text(text, encoding=FILE_ENCODING)
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def _write_catalog_atomic(catalog, po_path: Path) -> None:
    """Write *catalog* to *po_path* via a temp sibling + os.replace."""
    po_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = po_path.parent / (po_path.name + TEMP_SUFFIX)
    try:
        dump_po(str(tmp_path), catalog, width=PO_WIDTH_UNWRAPPED, sort_output=True)
        os.replace(tmp_path, po_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


# ---------------------------------------------------------------------------
# Sphinx registration
# ---------------------------------------------------------------------------


def setup(app):
    """Register config values, the pill node, and the lifecycle handlers."""
    app.add_config_value(
        CONF_IS_CHECK_REPEATABLE,
        True,
        _CONFIG_REBUILD_SCOPE,
        [bool],
    )
    # Retain the old configuration key for callers. Presentation is client-side.
    app.add_config_value(CONF_IS_PILLING_REPEATABLE, False, "", [bool])
    app.add_config_value(
        CONF_REPEATABLE_PO_FILENAME,
        REPEATABLE_PO_FILENAME,
        _CONFIG_REBUILD_SCOPE,
        [str],
    )
    app.add_config_value(
        CONF_REPEATABLE_MISMATCH_FILENAME,
        REPEATABLE_MISMATCH_FILENAME,
        _CONFIG_REBUILD_SCOPE,
        [str],
    )
    app.add_node(i18n_en_hint, html=(visit_legacy_hint, depart_legacy_hint))
    app.add_node(i18n_native_hint, html=(visit_legacy_hint, depart_legacy_hint))
    app.connect("builder-inited", on_builder_inited)
    app.connect("doctree-read", on_doctree_read, priority=350)
    app.connect("env-purge-doc", on_env_purge_doc)
    app.connect("env-merge-info", on_env_merge_info)
    app.connect("doctree-resolved", on_doctree_resolved)
    app.connect("build-finished", on_build_finished)
    return {
        "version": "1.2",
        "env_version": 5,  # Refresh cached records: a generated title records the text the page shows.
        "parallel_read_safe": True,
        "parallel_write_safe": True,
    }
