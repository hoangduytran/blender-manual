"""Filesystem primitives: link a file to the shared copy, remove, walk."""

from __future__ import annotations

import os
import shutil
from pathlib import Path


def link_or_copy(src: Path, dst: Path, mode: str = "auto") -> str:
    """Point *dst* at *src* as cheaply as the platform allows.

    Returns the mechanism actually used: ``"symlink"``, ``"hardlink"`` or
    ``"copy"``. *dst* must not already exist (callers unlink first).
    """
    if mode in ("auto", "symlink"):
        try:
            os.symlink(os.path.relpath(src, dst.parent), dst)
            return "symlink"
        except (OSError, NotImplementedError):
            if mode == "symlink":
                raise
    if mode in ("auto", "hardlink"):
        try:
            os.link(src, dst)
            return "hardlink"
        except OSError:
            if mode == "hardlink":
                raise
    shutil.copy2(src, dst)
    return "copy"


def link_whole_dir(target_dir: Path, link: Path, mode: str = "auto") -> bool:
    """Make *link* one relative directory symlink to *target_dir*; False when the mode or the
    platform does not allow a directory symlink (the caller then keeps a real directory)."""
    if mode not in ("auto", "symlink"):
        return False
    try:
        os.symlink(os.path.relpath(target_dir, link.parent), link, target_is_directory=True)
        return True
    except (OSError, NotImplementedError):
        if mode == "symlink":
            raise
        return False


def remove(path: Path) -> None:
    """Remove *path* whether it is a symlink, file or directory."""
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def iter_files(root: Path):
    """Yield ``(absolute_path, relative_path)`` for every file under *root*."""
    if not root.is_dir():
        return
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            abs_path = Path(dirpath) / name
            yield abs_path, abs_path.relative_to(root)
