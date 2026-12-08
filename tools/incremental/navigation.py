"""Keep every page's navigation current after a structural change.

Sphinx's incremental build re-reads only the changed documents and writes
only those (plus the pages whose toctree names them). Every other page keeps
the sidebar, prev/next links and titles it was written with, and the HTML of
a deleted document stays in the output. A clean build has neither problem.

The rule (registered by the ``i18n_shards`` extension):

``env-get-outdated``  (:func:`remember_navigation`)
    Before anything is re-read, record the navigation signature of every
    known document (:func:`navigation_signature`) and the documents Sphinx
    reports removed.

``env-updated``  (:func:`pages_to_rewrite`)
    After the read, if a document was added or removed, or any signature
    changed (a title, a section heading, a toctree entry, caption or option),
    return every document: Sphinx then writes all pages again from their
    doctrees. Nothing extra is re-read, so this costs the write phase only.
    Any other edit, including an ordinary translation of body text, returns
    nothing and the build stays as narrow as before.

``build-finished``  (:func:`remove_deleted_pages`)
    Only after a successful build, delete the HTML (and ``_sources`` copy) of
    each removed document whose source file no longer exists under any
    ``source_suffix``. A page is never deleted because a PO entry or a shard
    disappeared: the source file decides.

Interrupted builds
    Sphinx saves the environment before writing, so a build stopped during
    the write would leave the signatures equal on the next run and the old
    pages stale. The decision is therefore written to
    ``<doctreedir>/incremental_navigation_pending.json`` before the write and
    removed after a successful build; while it exists every build rewrites all
    pages and retries the removals.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from sphinx.util import logging

logger = logging.getLogger(__name__)

PENDING_NAME = "incremental_navigation_pending.json"
_STATE_ATTR = "_incremental_navigation"
_SIGNATURE_COMPONENTS = ("title", "toc", "toctree includes")


def navigation_signature(env) -> dict[str, tuple[str, ...]]:
    """Record separate component digests so a rewrite can explain its cause."""
    signature = {}
    for docname in env.all_docs:
        title = env.titles.get(docname)
        toc = env.tocs.get(docname)
        parts = (title.astext() if title is not None else "",
                 toc.pformat() if toc is not None else "",
                 "\n".join(env.toctree_includes.get(docname, ())))
        signature[docname] = tuple(hashlib.sha1(part.encode("utf-8")).hexdigest() for part in parts)
    return signature


def _pending_path(app) -> Path:
    return Path(app.doctreedir) / PENDING_NAME


def _read_pending(app) -> list[str] | None:
    path = _pending_path(app)
    if not path.is_file():
        return None
    try:
        return list(json.loads(path.read_text(encoding="utf-8")).get("removed", []))
    except (OSError, ValueError):
        return []          # unreadable marker: still rewrite everything


def remember_navigation(app, env, added, changed, removed) -> list[str]:
    """``env-get-outdated``: snapshot before the read; adds no documents."""
    setattr(app, _STATE_ATTR, {"before": navigation_signature(env), "removed": sorted(removed),
                               "added": bool(added)})
    return []


def pages_to_rewrite(app, env) -> list[str]:
    """``env-updated``: every document when navigation changed, else none."""
    state = getattr(app, _STATE_ATTR, None)
    if state is None or not _is_html(app):
        return []
    pending = _read_pending(app)
    removed = sorted(set(state["removed"]) | set(pending or ()))
    current = navigation_signature(env)
    before = state["before"]
    changed = sorted(doc for doc in before.keys() & current.keys() if before[doc] != current[doc])
    structural = state["added"] or bool(state["removed"]) or current != before
    if not structural and pending is None:
        logger.info("incremental: navigation unchanged; no global rewrite scheduled")
        return []
    state["removed"] = removed
    path = _pending_path(app)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"removed": removed}), encoding="utf-8")
    reason = "navigation changed" if structural else "pending navigation recovery"
    logger.info("incremental: %s; rewriting all %d pages from their doctrees",
                reason, len(env.found_docs))
    if structural:
        components = {doc: [name for name, old, new in zip(_SIGNATURE_COMPONENTS, before[doc], current[doc])
                            if old != new] for doc in changed}
        logger.info("incremental: navigation details: added=%s removed=%s changed components=%s",
                    sorted(current.keys() - before.keys()), state["removed"], components)
    if pending is not None:
        logger.info("incremental: navigation recovery marker: %s", path)
    return sorted(env.found_docs)


def remove_deleted_pages(app, exception) -> None:
    """``build-finished``: after success, drop the output of documents whose source is gone."""
    state = getattr(app, _STATE_ATTR, None)
    if exception is not None or state is None or not _is_html(app) or not _pending_path(app).exists():
        return
    srcdir, outdir = Path(app.srcdir), Path(app.outdir)
    suffixes = list(app.config.source_suffix)
    for docname in state["removed"]:
        if docname in app.env.found_docs or any((srcdir / (docname + s)).exists() for s in suffixes):
            continue
        targets = [Path(app.builder.get_outfilename(docname))]
        targets += [outdir / "_sources" / (docname + s + app.config.html_sourcelink_suffix) for s in suffixes]
        for target in targets:
            if target.is_file():
                target.unlink()
                logger.info("incremental: removed %s (source %s deleted)", target.relative_to(outdir), docname)
    _pending_path(app).unlink()


def _is_html(app) -> bool:
    return getattr(app.builder, "format", "") == "html" and hasattr(app.builder, "get_outfilename")
