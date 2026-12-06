"""Sphinx registration of Incremental LiveHTML's outdated-document check.

The logic is ``incremental.outdated`` (tools/incremental); this module only
connects it, under the extension name manual/conf.py has always listed (a
renamed extension would make Sphinx discard every environment once).
"""

from __future__ import annotations

from incremental.outdated import outdated_documents  # type: ignore[import-not-found]


def setup(app):
    app.connect("env-get-outdated", outdated_documents)
    return {
        "version": "1.0",
        "parallel_read_safe": True,
        "parallel_write_safe": True,
    }
