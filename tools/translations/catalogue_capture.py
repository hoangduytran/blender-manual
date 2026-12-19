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

The same stable read captures a saved English source (CP8 C4d): the
watcher reads each changed source once (``SourceInventory.classify``) and
every language's English edit shares that capture
(``watcher.LanguageRenders.rendered_sources``).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum, StrEnum
import os
from pathlib import Path
import stat
from threading import Lock
import time

from common.durability import file_stamp

STABLE_READ_ATTEMPTS = 3
# Racy-timestamp guard, as Git's index does: a rewrite of the same size
# within one tick of the file system's timestamp resolution keeps the
# identity. A capture is reused only when its file's modification and change
# times are both visibly older than the read by more than their tick. The
# tick is inferred from each time: one stored as whole seconds may come from
# a 1 s (HFS+) or 2 s (FAT) file system, so its tick is COARSE_TICK_NS; one
# with a sub-second part has the resolution its trailing zero digits allow
# (10 ms on exFAT, 1 µs on some network volumes, 1 ns on APFS and ext4).
#
# A time's digits show the resolution it is stored with, not the clock that
# set it: Linux stamps files from the coarse kernel clock, which advances
# once per jiffy (1-10 ms) while its values look nanosecond-fine. So no tick
# is taken below CLOCK_TICK_FLOOR_NS. LiveHTML reads a save after its 300 ms
# debounce, so the floor never delays a reuse there.
COARSE_TICK_NS = 2_000_000_000
CLOCK_TICK_FLOOR_NS = 20_000_000
SECOND_NS = 1_000_000_000
# Each trailing zero digit of a stored time coarsens its resolution tenfold.
DECIMAL_BASE = 10


class IdentityField(IntEnum):
    """Position of each value in a file identity tuple (:func:`signature`).

    The identity stays a plain tuple: captures are pickled across processes
    and checkouts, so it must not reference a class of this module.
    """

    DEVICE = 0
    INODE = 1
    SIZE = 2
    MODIFIED_NS = 3
    CHANGED_NS = 4


class CaptureCount(StrEnum):
    """Keys of :func:`counts`: reads from disk and reuses of a capture."""

    READS = 'reads'
    REUSED = 'reused'


def timestamp_tick(time_ns: int) -> int:
    """The coarsest stored resolution *time_ns* (nanoseconds) is consistent with (before the clock floor)."""
    if time_ns % SECOND_NS == 0:
        return COARSE_TICK_NS
    tick = 1
    while time_ns % (tick * DECIMAL_BASE) == 0:
        tick *= DECIMAL_BASE
    return tick


@dataclass(frozen=True)
class Capture:
    """A catalogue's exact bytes and the file identity that held for the whole read."""

    data: bytes
    signature: tuple[int, ...]
    read_ns: int

    def racy(self) -> bool:
        """The file may have changed since the read without changing its identity."""
        return self.ambiguous_at(self.read_ns)

    def ambiguous_at(self, read_ns: int, *, change_time: bool = True, clock_floor: bool = True) -> bool:
        """A read of the file at *read_ns* (nanoseconds) may predate these bytes.

        A save in the same tick as that read can keep a modification time,
        and a change time, that are not later than the read. Both times are
        checked, since either may be the coarser one. *change_time* false
        checks the modification time only, for a read time that Sphinx
        compares with the modification time alone (``env.all_docs``).
        *clock_floor* false uses the stored resolution only: for that same
        comparison, which Sphinx's own outdated check makes with no floor
        either (and which, after a MIHR publication, compares the capture's
        own time with itself).
        """
        last_stamp = IdentityField.CHANGED_NS if change_time else IdentityField.MODIFIED_NS
        stamps = self.signature[IdentityField.MODIFIED_NS:last_stamp + 1]
        floor = CLOCK_TICK_FLOOR_NS if clock_floor else 1
        return any(read_ns - stamp < max(timestamp_tick(stamp), floor) for stamp in stamps)


_LOCK = Lock()
_LATEST: dict[str, Capture] = {}
# Reads from disk and reuses, for measurement (``counts``).
_COUNTS = {CaptureCount.READS: 0, CaptureCount.REUSED: 0}


def signature(path: Path) -> tuple[int, ...]:
    """The identity of a regular file, without following a symbolic link."""
    info = Path(path).lstat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f'Linked or non-regular file: {path}')
    return file_stamp(info)


def _key(path: Path) -> str:
    return os.path.abspath(path)


def read(path: Path) -> Capture:
    """Read *path* under an identity that held for the whole read, and keep it as the latest capture."""
    path = Path(path)
    for _ in range(STABLE_READ_ATTEMPTS):
        before = signature(path)
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), 'rb') as stream:
            # The opened descriptor must be the file the path named (no
            # replacement between the lstat and the open) and stay so while
            # it is read.
            opened = file_stamp(os.fstat(stream.fileno()))
            data = stream.read()
            held = file_stamp(os.fstat(stream.fileno()))
        kept_identity = opened == before == held == signature(path)
        read_whole_file = len(data) == before[IdentityField.SIZE]
        if kept_identity and read_whole_file:
            capture = Capture(data, before, time.time_ns())
            with _LOCK:
                _LATEST[_key(path)] = capture
                _COUNTS[CaptureCount.READS] += 1
            return capture
    raise RuntimeError(f'File kept changing while it was read: {path}')


def shared(path: Path) -> Capture:
    """The latest capture of *path* if the file is still the one it was read from, else a new read."""
    with _LOCK:
        capture = _LATEST.get(_key(path))
    is_reusable = capture is not None and not capture.racy() and signature(path) == capture.signature
    if is_reusable:
        with _LOCK:
            _COUNTS[CaptureCount.REUSED] += 1
        return capture
    return read(path)


def counts() -> dict[str, int]:
    with _LOCK:
        return {key.value: count for key, count in _COUNTS.items()}
