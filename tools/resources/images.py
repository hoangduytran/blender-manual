#!/usr/bin/env python3
"""File primitives of the managed resource tree: inventory, signatures, atomic copies and links.

No Sphinx, no RST or HTML processing.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import tempfile
from common.constants import FILE_ENCODING
from common.durability import file_stamp, replace_file, sync_fd
from common.scratch import own_folders
from resources.resource_names import JSON_INDENT

_STAGING_LINK_NAME = 'link'
_STAGING_LINK_PREFIX = '.link-'


def is_unsafe_file_entry(path: Path) -> bool:
    """A link, or an existing entry that is not a regular file."""
    return path.is_symlink() or (path.exists() and not path.is_file())


def is_hidden_relative(path: Path, root: Path) -> bool:
    """True when any component of *path* below *root* starts with a dot."""
    return any(part.startswith('.') for part in path.relative_to(root).parts)


_REPOSITORY_DEPTH = 2                  # tools/resources/<module>.py -> the checkout


def repository_of_tools() -> Path:
    """The checkout that holds this tool tree."""
    return Path(__file__).resolve().parents[_REPOSITORY_DEPTH]


def inventory(root: Path, *, flatten: bool) -> dict[str, Path]:
    result = {}
    folded = {}
    if not root.is_dir():
        return result
    for path in sorted(root.rglob('*')):
        if is_hidden_relative(path, root):
            continue
        if path.is_symlink():
            raise ValueError(f'Source symlink requires explicit review: {path}')
        if not path.is_file():
            continue
        rel = path.name if flatten else path.relative_to(root).as_posix()
        key = rel.casefold()
        if key in folded:
            raise ValueError(f'Ambiguous asset name: {folded[key]} and {path}')
        folded[key] = path
        result[rel] = path
    return result


def signature(path: Path) -> list[int]:
    return list(file_stamp(path.stat()))


def atomic_copy(src: Path, dst: Path, *, scratch: Path) -> None:
    """Copy *src* to *dst* atomically, its data durable before the rename.

    The copy is staged in *scratch*, a folder outside the published tree on
    the same file system, so a killed copy never leaves an unmanaged file
    beside the published ones (``prepared_tree.publication_scratch``).

    A copy is reused later by its signature alone (the shared manifest), so
    its bytes must be on storage before the name points at them. The
    directory entry is not synced: every reuse re-verifies the copy's own
    signature against the manifest (``prepared_tree.sync_shared``, and
    ``_verify_shared_files`` for read-only consumers; the actual-static
    worker compares contents), so a rename lost with its unsynced directory
    leaves the previous file or none, which the next preparation copies
    again (``SharedCopyRecoveryTests``).
    """
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=scratch, delete=False) as f:
        tmp = Path(f.name)
    try:
        shutil.copy2(src, tmp)
        fd = os.open(tmp, os.O_RDONLY)
        try:
            sync_fd(fd)
        finally:
            os.close(fd)
        os.replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)


def atomic_json(dst: Path, value: dict) -> None:
    """Write a manifest atomically and durably: the English renderer and later runs trust it."""
    replace_file(dst, json.dumps(value, sort_keys=True, indent=JSON_INDENT).encode(FILE_ENCODING))


def remove_owned(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def link_matches(dst: Path, src: Path) -> bool:
    return dst.is_symlink() and os.readlink(dst) == os.path.relpath(src, dst.parent)


def set_link(dst: Path, src: Path) -> int:
    if link_matches(dst, src):
        return 0
    # A replacement link is published atomically (no unlink/create gap for
    # the HTTP server). Never write through an existing symlink.
    if dst.is_symlink():
        with tempfile.TemporaryDirectory(prefix=_STAGING_LINK_PREFIX, dir=dst.parent) as tmp:
            # Link text is relative to the FINAL directory, not staging.
            link = Path(tmp) / _STAGING_LINK_NAME
            link.symlink_to(os.path.relpath(src, dst.parent), target_is_directory=src.is_dir())
            os.replace(link, dst)
    else:
        remove_owned(dst)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.symlink_to(os.path.relpath(src, dst.parent), target_is_directory=src.is_dir())
    return 1


def discard_link_staging(directory: Path) -> list[Path]:
    """Remove the staging folders a killed :func:`set_link` left in *directory*; return them.

    The caller holds the managed root's ``.lock`` exclusively: every
    :func:`set_link` runs under it (``prepared_tree.prepare``), so no staging
    folder of a live process can exist. Only the shape ``set_link`` creates is
    removed: a real directory of this user holding nothing or one symbolic link
    named ``link``. Anything else under the prefix is left alone.
    """
    removed = []
    for folder in own_folders(directory, _STAGING_LINK_PREFIX):
        content = os.listdir(folder)
        link = folder / _STAGING_LINK_NAME
        is_staging_shape = not content or (content == [_STAGING_LINK_NAME] and link.is_symlink())
        if not is_staging_shape:
            continue
        if content:
            link.unlink()
        folder.rmdir()
        removed.append(folder)
    return removed
