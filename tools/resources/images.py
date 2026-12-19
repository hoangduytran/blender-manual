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
from common.durability import sync_directory, sync_fd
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
    s = path.stat()
    return [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns]


def atomic_copy(src: Path, dst: Path, *, scratch: Path | None = None) -> None:
    """Copy *src* to *dst* atomically, its data durable before the rename.

    A copy is reused later by its signature alone (``.images.json``), so its
    bytes must be on storage before the name points at them. The caller
    syncs the directory once for a whole copy pass, before its manifest
    (:func:`prepare`).
    """
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dst.parent if scratch is None else scratch, delete=False) as f:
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
    with tempfile.NamedTemporaryFile(mode='w', encoding=FILE_ENCODING, dir=dst.parent, delete=False) as f:
        tmp = Path(f.name)
        json.dump(value, f, sort_keys=True, indent=JSON_INDENT)
        f.flush()
        sync_fd(f.fileno())
    try:
        os.replace(tmp, dst)
        sync_directory(dst.parent)
    finally:
        tmp.unlink(missing_ok=True)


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

