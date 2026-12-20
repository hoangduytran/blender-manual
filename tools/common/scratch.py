"""Temporary state that a killed process leaves behind, and the one rule that removes it (CP8 C5 L3).

A temporary folder or file is removed after a kill only by the owner that
created it, and only when two things are proven: that it is ours (ownership)
and that the process that made it no longer runs (liveness). Age or name alone
never decides.

Two liveness proofs are offered here; each owner uses the one that fits:

* :class:`OwnedScratch` for a folder whose life crosses locks and processes:
  its creator holds a lock on an owner file inside it for the folder's whole
  life and may pass that descriptor to child processes that use the folder.
  :func:`discard_abandoned_scratch` removes a folder only when nobody holds
  that lock any more. First used by Find native snapshots (``.find-native-*``)
  and the synchronized serving control socket (``/tmp/manual-view-*``).
* :func:`process_exists` for a file whose name records the process that made
  it (English edit stages, MIHR index copies).

Owners whose temporaries live only inside one of their own locks (the private
MIHR repository's exclusive lock) need neither: holding that lock proves that
nobody else is using them.
"""

from __future__ import annotations

import fcntl
import os
from pathlib import Path
import shutil
import stat
import tempfile

# common.scratch runs inside Sphinx too (via resources.prepared_tree), so it logs through the Sphinx logger
# (LR-1, Conductor R1 dual-use rule); in a configured project process the record goes to the process log.
from sphinx.util.logging import getLogger as _get_logger

from common.constants import LOCK_FILE_MODE

# The owner file of an owned scratch folder. The name is the one Find native
# snapshots always used, so their earlier leftovers stay recognised.
SCRATCH_OWNER = '.serving-owner'
# A private folder has no group or other permission bits (scratch folders; serving's control socket).
GROUP_OTHER_PERMISSIONS = 0o077
# ``os.kill`` signal 0: does the process exist?
_PROCESS_PROBE = 0
# The largest process id: pid_t is a 32-bit signed int, and os.kill takes a C int.
_PID_MAX = 2**31 - 1

_logger = _get_logger(__name__)


def parse_process_id(text: str) -> int | None:
    """The process id *text* spells, or ``None``: ASCII digits only (no sign, space,
    underscore or other Unicode digit, unlike ``int`` and ``str.isdigit``), in
    ``1.._PID_MAX``. The one parse of a process id recorded in a name or a file
    (serve_docs reload markers and lsof listener lists, prewarmed stages, MIHR
    index copies; review-l3c1 R-1, R-2; auditor R71-1; review-c5e1 S1).

    ``os.kill`` probes a process group for a negative id and every process for 0,
    and raises ``OverflowError`` beyond a C int, so none of those names a process.
    """
    if not (text.isascii() and text.isdigit()):
        return None
    pid = int(text)
    if 0 < pid <= _PID_MAX:
        return pid
    return None


def process_exists(pid: int) -> bool:
    """Whether process *pid* exists; ``True`` when that cannot be told.

    It cannot be told for another user's process, for an id of 0 or below
    (``kill`` reads those as process groups, and a missing group is not a dead
    process) and for an id too large for ``kill``. A reused process id can only
    keep a temporary longer, never remove a live one.
    """
    if pid <= 0:
        return True
    try:
        os.kill(pid, _PROCESS_PROBE)
    except ProcessLookupError:
        return False
    except (PermissionError, OverflowError):
        return True
    return True


class OwnedScratch:
    """A new private temporary folder in *directory* whose owner lock this process holds.

    The folder is visible before its owner file is locked, so a concurrent
    :func:`discard_abandoned_scratch` may take the lock first and remove the
    folder. The creator then finds, once it holds the lock, that its owner
    file is no longer the one in place, and starts again with a new folder;
    it never keeps a folder a sweeper is removing. Pass :attr:`owner` (a
    descriptor) to child processes through ``pass_fds`` to keep the folder
    alive while they run. :meth:`cleanup` (or leaving the ``with`` block)
    removes the folder, then releases the lock.

    Raises:
        OSError: the folder or its owner file cannot be created.
    """

    def __init__(self, directory: str | os.PathLike[str], prefix: str):
        while True:
            path = Path(tempfile.mkdtemp(prefix=prefix, dir=directory))
            try:
                fd = os.open(path / SCRATCH_OWNER, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, LOCK_FILE_MODE)
            except FileNotFoundError:
                continue  # removed by a sweeper before the owner file existed
            except BaseException:
                shutil.rmtree(path, ignore_errors=True)
                raise
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                if _is_same_file(fd, path / SCRATCH_OWNER):
                    break
            except BaseException:
                os.close(fd)
                shutil.rmtree(path, ignore_errors=True)
                raise
            os.close(fd)  # a sweeper locked and removed it first
        self.path = path
        self.owner = fd

    def cleanup(self) -> None:
        """Remove the folder, then release the owner lock."""
        try:
            shutil.rmtree(self.path, ignore_errors=True)
        finally:
            os.close(self.owner)

    def __enter__(self) -> OwnedScratch:
        return self

    def __exit__(self, *exc) -> None:
        self.cleanup()


def _is_same_file(fd: int, path: Path) -> bool:
    """Whether *path* still names the open file *fd*."""
    try:
        current = path.lstat()
    except FileNotFoundError:
        return False
    opened = os.fstat(fd)
    return (current.st_dev, current.st_ino) == (opened.st_dev, opened.st_ino)


def _is_private_folder(info: os.stat_result) -> bool:
    """A real folder owned by this user, with no group or other permission bits."""
    return (stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
            and not info.st_mode & GROUP_OTHER_PERMISSIONS)


def _remove_owner_last(folder: Path) -> None:
    """Remove *folder*'s entries, its owner file last, then *folder*.

    A sweep killed while removing the contents leaves the owner file, so the
    next sweep finishes the folder. Only a kill between the last two calls
    leaves an empty folder without an owner file, which stays.
    """
    for entry in folder.iterdir():
        if entry.name == SCRATCH_OWNER:
            continue
        is_real_folder = entry.is_dir() and not entry.is_symlink()
        try:
            if is_real_folder:
                shutil.rmtree(entry)
            else:
                entry.unlink()
        except FileNotFoundError:
            pass  # removed meanwhile
    (folder / SCRATCH_OWNER).unlink(missing_ok=True)
    try:
        folder.rmdir()
    except FileNotFoundError:
        pass


def own_folders(directory: str | os.PathLike[str], prefix: str) -> list[Path]:
    """The real folders *prefix*``*`` in *directory* that belong to this user, in name order.

    The ownership half of every sweep of temporary folders: a link, a file
    and another user's folder are never returned. A missing *directory*
    holds none. Liveness is the caller's own rule.
    """
    try:
        with os.scandir(directory) as entries:
            names = sorted(entry.name for entry in entries if entry.name.startswith(prefix))
    except FileNotFoundError:
        return []
    found = []
    for name in names:
        path = Path(directory, name)
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid():
            found.append(path)
    return found


def discard_abandoned_scratch(directory: str | os.PathLike[str], prefix: str) -> list[Path]:
    """Remove the :class:`OwnedScratch` folders *prefix*``*`` in *directory* whose owner lock nobody holds.

    Ownership: a real folder (not a link) of this user, private, holding a
    regular owner file opened without following a link. Liveness: a
    nonblocking lock of that owner file succeeds, so its creator and every
    process it passed the descriptor to have exited. The folder is removed
    while that lock is held, and only if it is still the same folder holding
    the same owner file. Anything else (another user's folder, a folder
    without an owner file) is left alone.

    A folder proven abandoned whose removal fails (an ``OSError``) is
    reported as an INFO record, with the exception, and kept for the next
    sweep: cleanup never fails its caller's start. INFO, not WARNING: a
    folder kept for the next sweep is no defect of a build, so the report
    never fails a ``-W`` Sphinx build when the sweep runs inside one
    (Conductor ruling on review S1, logging L3a).

    Returns:
        The removed folders.
    """
    removed, failed = [], []
    for folder in sorted(Path(directory).glob(prefix + '*')):
        try:
            info = folder.lstat()
        except FileNotFoundError:
            continue
        if not _is_private_folder(info):
            continue
        try:
            fd = os.open(folder / SCRATCH_OWNER, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except OSError:
            continue
        with os.fdopen(fd, 'rb') as owner:
            if not stat.S_ISREG(os.fstat(owner.fileno()).st_mode):
                continue
            try:
                fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                continue
            try:
                current = folder.lstat()
            except FileNotFoundError:
                continue
            is_same_folder = (current.st_dev, current.st_ino) == (info.st_dev, info.st_ino)
            is_same_owner = _is_same_file(owner.fileno(), folder / SCRATCH_OWNER)
            if not (is_same_folder and is_same_owner):
                continue
            try:
                _remove_owner_last(folder)
            except OSError as exc:
                failed.append(folder)
                _logger.info('Abandoned temporary folder kept, removal failed: %s: %s', folder, exc, exc_info=exc)
                continue
            removed.append(folder)
    if failed:
        _logger.info('%d abandoned temporary folder(s) could not be removed', len(failed))
    return removed
