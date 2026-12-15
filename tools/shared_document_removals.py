"""Retire only managed HTML artifacts owned by removed Sphinx documents."""
import errno
import json
import os
import stat
from pathlib import Path, PurePosixPath

from translations.compiler_receipt import durable_json


JOURNAL = ".pending-document-removals.json"


def read(app):
    path = Path(app.doctreedir) / JOURNAL
    if path.is_symlink() or path.parent.resolve() != path.parent:
        raise ValueError(f"Unsafe document removal journal: {path}")
    try:
        pending = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(pending, dict):
        raise ValueError(f"Invalid document removal journal: {path}")
    for doc, parents in pending.items():
        safe_parts(doc)
        if not isinstance(parents, list):
            raise ValueError(f"Invalid document removal journal: {path}")
        for parent in parents:
            safe_parts(parent)
    return pending


def safe_parts(name):
    path = PurePosixPath(name)
    if (not path.parts or path.is_absolute() or path.as_posix() != name
            or any(part.startswith(".") for part in path.parts)
            or "\\" in name or "\x00" in name):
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
        try:
            os.fsync(fd)
        except OSError as exc:
            if exc.errno not in (errno.EINVAL, errno.ENOTSUP):
                raise
        return True
    except FileNotFoundError:
        return False
    finally:
        os.close(fd)


def source_path(app, env, doc):
    return Path(app.srcdir) / env.doc2path(doc, base=False)


def collect(app, env, added, changed, removed):
    """Save a retry record before Sphinx forgets its former owners."""
    previous = read(app)
    # Sphinx forgets documents that it excludes as well as documents whose
    # source was removed. Keep ownership of an excluded document until its
    # source disappears or Sphinx finds it again.
    owners = {doc: parents for doc, parents in previous.items() if doc not in env.found_docs}
    for doc in removed:
        safe_parts(doc)
        owners[doc] = sorted(env.files_to_rebuild.get(doc, set()) | set(owners.get(doc, ())))
    pending = {}
    for doc, parents in owners.items():
        source = source_path(app, env, doc)
        if not source.exists() and not source.is_symlink():
            pending[doc] = parents
    if previous != owners:
        durable_json(Path(app.doctreedir) / JOURNAL, owners)
    app._managed_document_owners = owners
    app._managed_document_removals = pending
    reread = {parent for doc, parents in pending.items() if doc not in env.found_docs
              for parent in parents if parent in env.found_docs}
    if pending and not (added or changed or reread or (removed and env.glob_toctrees & env.found_docs)):
        # Sphinx saves its environment only after a read. An orphan deletion
        # must persist even when nothing else depends on that document.
        reread.add(app.config.root_doc)
    return reread


def finish(app, exception):
    pending = getattr(app, "_managed_document_removals", {})
    if exception is not None or not pending:
        return
    from shared_stage5d_guard_preview import scope
    from sphinx.domains.std import StandardDomain

    out = scope(app)
    doctrees = Path(app.doctreedir)
    if doctrees != out.parent / ".doctrees" / out.name or doctrees.resolve() != doctrees:
        raise ValueError(f"Unsafe managed doctree directory: {doctrees}")
    retired = set()
    for doc in sorted(pending.keys() - app.env.found_docs):
        source = source_path(app, app.env, doc)
        if source.exists() or source.is_symlink():
            raise RuntimeError(f"Document changed during removal; retry the build: {doc}")
        if doc not in StandardDomain._virtual_doc_names and doc not in app.config.html_additional_pages:
            unlink_artifact(out, doc + app.builder.out_suffix)
        unlink_artifact(doctrees, doc + ".doctree")
        # The managed Manual currently disables source copying.
        if app.builder.copysource:
            suffix = source.suffix
            if suffix != app.config.html_sourcelink_suffix:
                suffix += app.config.html_sourcelink_suffix
            unlink_artifact(out, "_sources/" + doc + suffix)
        retired.add(doc)
    if retired:
        owners = app._managed_document_owners
        durable_json(doctrees / JOURNAL, {doc: parents for doc, parents in owners.items()
                                           if doc not in retired})
        print("MANAGED retired documents " + json.dumps(sorted(retired)), flush=True)
