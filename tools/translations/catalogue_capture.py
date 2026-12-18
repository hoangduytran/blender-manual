"""One immutable capture of a translator catalogue, shared by its readers in one process.

Owner 16:36 UTC, point 6: LiveHTML read each saved catalogue twice per save,
once for the repository snapshot (``LiveSnapshots``) and once for the
incremental compiler, about 19 MB each time for the Reduced Manual
(``BENCHMARKS.md``, P58). This module owns the stable read of a catalogue
and keeps the latest capture of each path. A later reader reuses it only
while the file still has the identity the capture was read under (device,
inode, size, modification and change times, as ``compiler_receipt``
compares them); otherwise it reads the file again. The bytes are never
modified and the file is never written here.

This is a cache of one read, not a second store: nothing is persisted, and
the identity check is the same one the compiler already relied on after its
own read.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import stat
from threading import Lock
import time

STABLE_READ_ATTEMPTS = 3
# Racy-timestamp guard, as Git's index does: on a file system that stores
# whole seconds (HFS+ 1 s, FAT 2 s, some network volumes) a same-size
# rewrite within the same tick keeps the identity. A capture is reused only
# when its file's modification time is visibly older than the read by more
# than the coarsest such tick. Times with a sub-second part come from a
# file system with fine timestamps (APFS, ext4: nanoseconds), where the
# identity already changes.
COARSE_TICK_NS = 2_000_000_000


@dataclass(frozen=True)
class Capture:
    """A catalogue's exact bytes and the file identity that held for the whole read."""

    data: bytes
    signature: tuple[int, ...]
    read_ns: int

    def racy(self) -> bool:
        """The file may have changed since the read without changing its identity."""
        return self.ambiguous_at(self.read_ns)

    def ambiguous_at(self, read_ns: int) -> bool:
        """A read of the file at *read_ns* (nanoseconds) may predate these bytes.

        On a whole-second file system a save in the same tick as that read
        keeps a modification time that is not later than the read.
        """
        modified = self.signature[3]
        return modified % 1_000_000_000 == 0 and read_ns - modified < COARSE_TICK_NS


_LOCK = Lock()
_LATEST: dict[str, Capture] = {}
# Reads from disk and reuses, for measurement (``counts``).
_COUNTS = {'reads': 0, 'reused': 0}


def signature(path: Path) -> tuple[int, ...]:
    """The identity of a regular file, without following a symbolic link."""
    info = Path(path).lstat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f'Linked or non-regular catalogue: {path}')
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _key(path: Path) -> str:
    return os.path.abspath(path)


def read(path: Path) -> Capture:
    """Read *path* under an identity that held for the whole read, and keep it as the latest capture."""
    path = Path(path)
    for _ in range(STABLE_READ_ATTEMPTS):
        before = signature(path)
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), 'rb') as stream:
            data = stream.read()
        if signature(path) == before and len(data) == before[2]:
            capture = Capture(data, before, time.time_ns())
            with _LOCK:
                _LATEST[_key(path)] = capture
                _COUNTS['reads'] += 1
            return capture
    raise RuntimeError(f'Catalogue kept changing while it was read: {path}')


def shared(path: Path) -> Capture:
    """The latest capture of *path* if the file is still the one it was read from, else a new read."""
    with _LOCK:
        capture = _LATEST.get(_key(path))
    if capture is not None and not capture.racy() and signature(path) == capture.signature:
        with _LOCK:
            _COUNTS['reused'] += 1
        return capture
    return read(path)


def counts() -> dict[str, int]:
    with _LOCK:
        return dict(_COUNTS)
