"""Remember document reads whose HTML might not survive an interrupted build."""

from __future__ import annotations

import json
from pathlib import Path

from sphinx.util import logging

from .state import atomic_write_bytes

PENDING_NAME = "incremental_html_pending.json"
_STATE_ATTR = "_incremental_pending_html_outputs"
logger = logging.getLogger(__name__)


def _pending_path(app) -> Path:
    return Path(app.doctreedir) / PENDING_NAME


def _output_stamp(app, docname):
    try:
        st = Path(app.builder.get_outfilename(docname)).stat()
    except FileNotFoundError:
        return None
    return st.st_ino, st.st_mtime_ns, st.st_ctime_ns, st.st_size


def _save(path, docnames):
    atomic_write_bytes(path, json.dumps(sorted(docnames)).encode("utf-8"))


def record_reads(app, env, docnames) -> None:
    """Record output obligations before Sphinx can pickle the newly read doctrees."""
    if getattr(app.builder, "format", "") != "html" or not hasattr(app.builder, "get_outfilename"):
        return
    path = _pending_path(app)
    try:
        prior = json.loads(path.read_bytes())
        if not isinstance(prior, list) or any(not isinstance(name, str) for name in prior):
            raise ValueError("invalid pending HTML document list")
    except FileNotFoundError:
        prior = []
    except ValueError:
        logger.warning("incremental: unreadable pending HTML list; recovering all current documents")
        prior = env.found_docs

    recovery = set(prior) & env.found_docs
    pending = recovery | set(docnames)
    if not pending:
        path.unlink(missing_ok=True)
        return
    _save(path, pending)
    setattr(app, _STATE_ATTR, ({doc: _output_stamp(app, doc) for doc in pending}, recovery))


def pages_to_recover(app, env) -> list[str]:
    """Write recovered pages from their doctrees, without rereading them."""
    _, recovery = getattr(app, _STATE_ATTR, ({}, ()))
    if recovery:
        logger.info("incremental: pending HTML recovery; scheduling %d page(s)", len(recovery))
    return sorted(recovery)


def finish_writes(app, exception) -> None:
    """Clear only pages that were actually written, even after a targeted build."""
    if exception is not None:
        return
    before, _ = getattr(app, _STATE_ATTR, ({}, ()))
    if not before:
        return
    remaining = set()
    for doc, old in before.items():
        current = _output_stamp(app, doc)
        if current is None or current == old:
            remaining.add(doc)
    path = _pending_path(app)
    if remaining:
        _save(path, remaining)
    else:
        path.unlink(missing_ok=True)
