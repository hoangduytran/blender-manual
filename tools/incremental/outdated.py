"""Outdated-document detection for generated gettext shard catalogues.

The shard compiler writes one ``.mo`` per document under
``<build_root>/.i18n_shards/locale/<lang>/LC_MESSAGES/``. Sphinx discovers
catalogue dependencies by scanning ``.po`` files, so generated ``.mo``-only
shards are not always registered as dependencies across Sphinx versions. A
document is therefore reported outdated when its shard is newer than the last
time Sphinx read it. Registered on ``env-get-outdated`` by the ``i18n_shards``
extension (build_files/extensions/i18n_shards.py).
"""

from __future__ import annotations

import os
from collections.abc import Iterator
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


def locale_roots(app) -> Iterator[Path]:
    """Absolute locale roots from Sphinx's ``locale_dirs`` setting."""
    for locale_dir in app.config.locale_dirs:
        root = Path(locale_dir)
        if not root.is_absolute():
            root = Path(app.srcdir) / root
        yield root


def mo_paths_for_doc(app, docname: str) -> Iterator[Path]:
    """Possible generated ``.mo`` catalogue paths for *docname*."""
    language = app.config.language
    if not language:
        return
    domain = docname_to_domain(docname, app.config.gettext_compact)
    for locale_root in locale_roots(app):
        yield locale_root / language / "LC_MESSAGES" / (domain + ".mo")


def outdated_documents(app, env, added, changed, removed) -> list[str]:
    """Documents whose generated shard ``.mo`` is newer than their doctree."""
    if not getattr(app.builder, "use_message_catalog", True):
        return []
    if not app.config.language or app.config.language == "en":
        return []

    already_outdated = set(added) | set(changed) | set(removed)
    outdated = []
    for docname in sorted(env.found_docs - already_outdated):
        last_read = env.all_docs.get(docname)
        if last_read is None:
            continue
        for mo_path in mo_paths_for_doc(app, docname):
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
