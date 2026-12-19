"""Durable creation and removal of owned Sphinx document outputs."""
import json
import os
import stat
from enum import StrEnum
from pathlib import Path, PurePosixPath

from common.build_commands import ENV_SOURCE_EVENTS
from common.constants import DOCTREES_DIRNAME, DOCTREE_SUFFIX, FILE_ENCODING
from common import durability
from common.durability import durable_version, previous_version, sync_directory


JOURNAL = ".pending-document-removals.json"
ADDITIONS_JOURNAL = ".pending-document-additions.json"
SOURCES_DIR = "_sources"
# Characters a Sphinx document name never contains.
_FORBIDDEN_NAME_CHARACTERS = ("\\", "\x00")
_I18N_SHARDS_MODULE = "i18n_shards"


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


def safe_parts(name):
    path = PurePosixPath(name)
    is_plain_relative = bool(path.parts) and not path.is_absolute() and path.as_posix() == name
    has_hidden_part = any(part.startswith(".") for part in path.parts)
    has_forbidden_character = any(character in name for character in _FORBIDDEN_NAME_CHARACTERS)
    if not is_plain_relative or has_hidden_part or has_forbidden_character:
        raise ValueError(f"Unsafe Sphinx document path: {name!r}")
    return path.parts


def unlink_artifact(root, relative):
    """Walk real directories using descriptors. Never follow an output symlink."""
    parts = safe_parts(relative)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(root, flags)
    try:
        for part in parts[:-1]:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        if not stat.S_ISREG(os.stat(parts[-1], dir_fd=fd, follow_symlinks=False).st_mode):
            raise ValueError(f"Unsafe generated document artifact: {root / relative}")
        os.unlink(parts[-1], dir_fd=fd)
        sync_directory(fd)
        return True
    except FileNotFoundError:
        return False
    finally:
        os.close(fd)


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
    try:
        from i18n_shards import _record_page_writes
    except ModuleNotFoundError as exc:
        if exc.name != _I18N_SHARDS_MODULE:
            raise
        from build_files.extensions.i18n_shards import _record_page_writes

    builder = app.builder
    write = builder.write_documents
    app.parallel = 1
    verified = set()
    setattr(app, LifecycleAppAttr.LIFECYCLE_HTML.value, verified)

    def write_documents(documents):
        original = builder.handle_page
        _record_page_writes(builder, None, sorted(documents), verified=verified)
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
