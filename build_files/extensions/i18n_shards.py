"""Sphinx registration of Incremental LiveHTML's build rules.

The logic is ``incremental.outdated`` (pages whose MO shard changed) and
``incremental.navigation`` (structural changes rewrite every page's
navigation; deleted documents lose their HTML), both in tools/incremental;
this module only connects them, under the extension name manual/conf.py has always listed (a
renamed extension would make Sphinx discard every environment once).
"""

from __future__ import annotations

from incremental.html_pending import (  # type: ignore[import-not-found]
    finish_writes,
    pages_to_recover,
    record_reads,
)
from incremental.navigation import (  # type: ignore[import-not-found]
    pages_to_rewrite,
    remember_navigation,
    remove_deleted_pages,
)
from incremental.outdated import outdated_documents  # type: ignore[import-not-found]


def setup(app):
    app.connect("env-get-outdated", outdated_documents)
    app.connect("env-get-outdated", remember_navigation)
    app.connect("env-before-read-docs", record_reads)
    app.connect("env-updated", pages_to_recover)
    app.connect("env-updated", pages_to_rewrite)
    app.connect("build-finished", remove_deleted_pages)
    app.connect("build-finished", finish_writes)
    return {
        "version": "1.0",
        "parallel_read_safe": True,
        "parallel_write_safe": True,
    }
