"""Complete PO catalogue I/O: the one reader and writer (owner standard, 2026-12-19 00:54 §C).

Every tool that reads or rewrites a whole catalogue goes through
``sphinx_intl.catalog.load_po`` and ``dump_po`` (the project's patched
sphinx_intl and Babel). There is no other PO parser or writer. The
serialization policy is the project's: unwrapped lines
(:data:`common.constants.PO_WIDTH_UNWRAPPED`, as ``msgmerge --no-wrap``).
A catalogue is written only when its messages changed, and atomically, so
a reader (LiveHTML, the compiler, a translator's editor) never sees half a
file.
"""

from __future__ import annotations

import io
import os
from pathlib import Path
import tempfile

from babel.messages.pofile import write_po
from sphinx_intl.catalog import dump_po, load_po

from common.constants import PO_WIDTH_UNWRAPPED
from common.durability import sync_directory, sync_fd

__all__ = ("load_po", "serialized", "write_po_atomic")


def serialized(catalog, *, width: int = PO_WIDTH_UNWRAPPED) -> bytes:
    """The bytes :func:`write_po_atomic` writes for *catalog*, without writing them."""
    stream = io.BytesIO()
    write_po(stream, catalog, width=width)
    return stream.getvalue()


def write_po_atomic(path: str | os.PathLike[str], catalog, *, width: int = PO_WIDTH_UNWRAPPED,
                    durable: bool = True, **write_options) -> None:
    """Write *catalog* to *path* through ``dump_po``: a temporary sibling, then ``os.replace``.

    With *durable* the file is flushed before the rename and the directory
    after it (``common.durability``), so the rename is never visible before
    the bytes it names. A derived export that is checked and regenerated
    when it is lost can pass ``durable=False``. *write_options* go to
    Babel's ``write_po`` (``sort_output``, ...).
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, staged = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    os.close(fd)
    try:
        dump_po(staged, catalog, width=width, **write_options)
        if durable:
            with open(staged, "rb") as stream:
                sync_fd(stream.fileno())
        os.replace(staged, path)
        if durable:
            sync_directory(path.parent)
    except BaseException:
        Path(staged).unlink(missing_ok=True)
        raise
