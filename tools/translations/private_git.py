"""Shared interface of the private MIHR Git repository (one repository per installation).

Ownership checks, durable syncs, owned lock files and repository keys used
by :mod:`translations.mihr_repository` (which owns the object store) and
:mod:`translations.environment_git` (environment histories inside it). Git
commands themselves are built only by :mod:`translations.git_commands`.
"""

from collections.abc import Iterator
from contextlib import contextmanager
import fcntl
from hashlib import sha256
import os
from pathlib import Path
import re
import stat
import time
import typing

from common.durability import sync_directory, sync_fd
from common.utils import canonical_json
from common.constants import MS_PER_SECOND


# Hex digits of a Git (SHA-1) object name.
OID_LENGTH = 40
ZERO = '0' * OID_LENGTH
OID = re.compile(rf'[0-9a-f]{{{OID_LENGTH}}}')
# Lock waits at least this long are logged (lock contention evidence).
LOCK_WAIT_REPORT_MS = 10
# Hex digits of the keys naming a checkout's or a build root's place.
KEY_LENGTH = 16
KEY = re.compile(rf'[0-9a-f]{{{KEY_LENGTH}}}')
# Permission bits a private file or directory must not have.
PRIVATE_BITS = 0o077
PRIVATE_FILE_MODE = 0o600
PRIVATE_DIRECTORY_MODE = 0o700
# Permission bits a shared (non-private) owned directory must not have: write by others.
OTHERS_WRITE_BITS = 0o022


def file_identity(folder: Path) -> list:
    """Path, device and inode of *folder*: a moved or replaced folder gets a new identity."""
    info = folder.stat()
    return [str(folder), info.st_dev, info.st_ino]


def fsync_path(path: Path, *, directory: bool = False) -> None:
    """Sync the file or directory at *path* without following a symbolic link.

    A file is opened read-only with ``O_NOFOLLOW`` and synced (``durability.sync_fd``); a
    directory goes to ``durability.sync_directory(nofollow=True)``. Only a path is accepted.
    """
    if directory:
        sync_directory(path, nofollow=True)
        return
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        sync_fd(fd)
    finally:
        os.close(fd)


def _is_owned_and_protected(info: os.stat_result, *, is_expected_kind: bool, forbidden_bits: int) -> bool:
    """Whether a file of the expected kind is owned by this user and has none of *forbidden_bits*."""
    is_owned_by_user = info.st_uid == os.geteuid()
    has_forbidden_bits = bool(info.st_mode & forbidden_bits)
    return is_expected_kind and is_owned_by_user and not has_forbidden_bits


def owned_directory(path: Path, *, create: bool = False, private: bool = False) -> None:
    """Require (or create) a real directory owned by this user, not writable by others.

    With *create* the directory is made with mode 0o700 if it does not exist
    (only the last component; parents must exist). *path* is checked with
    ``lstat``, so a symbolic link is refused. With *private* no group or other
    permission bit may be set; otherwise only group/other write is refused.
    Raises ``ValueError`` when the check fails and ``OSError`` when *path* is missing.
    """
    if create:
        try:
            path.mkdir(mode=PRIVATE_DIRECTORY_MODE)
        except FileExistsError:
            pass
    info = path.lstat()
    forbidden = PRIVATE_BITS if private else OTHERS_WRITE_BITS
    if not _is_owned_and_protected(info, is_expected_kind=stat.S_ISDIR(info.st_mode), forbidden_bits=forbidden):
        raise ValueError(f'Expected an owned, protected directory: {path}')


def create_owned_parents(path: Path) -> None:
    """Create the missing folders above and including *path*, each owned and synced into its parent.

    Walks up from *path* while the entry does not exist (a dangling symbolic link
    counts as existing), then creates the folders top-down with
    :func:`owned_directory` (mode 0o700, checked to be owned and not writable by
    others) and fsyncs each parent directory so the new entry is durable. An
    existing folder is only checked, not recreated. Raises ``ValueError`` when a
    folder is not an owned, protected directory, and ``OSError`` from creation.
    """
    missing = []
    def is_missing(candidate: Path) -> bool:
        """Whether *candidate* does not exist at all (not even as a dangling link)."""
        return not candidate.exists() and not candidate.is_symlink()

    while is_missing(path):
        missing.append(path)
        path = path.parent
    for folder in reversed(missing):
        owned_directory(folder, create=True)
        fsync_path(folder.parent, directory=True)


def timed_flock(handle: int | typing.IO, mode: int, label: str) -> float:
    """``flock`` *handle*; log the wait when it reaches :data:`LOCK_WAIT_REPORT_MS`."""
    started = time.perf_counter()
    fcntl.flock(handle, mode)
    waited = (time.perf_counter() - started) * MS_PER_SECOND
    if waited >= LOCK_WAIT_REPORT_MS:
        kind = 'exclusive' if mode & fcntl.LOCK_EX else 'shared'
        print(f'MIHR repository lock wait {label} {kind} {waited:.1f} ms', flush=True)
    return waited


def short_key(value: object) -> str:
    """The :data:`KEY_LENGTH`-digit key of a JSON value (a checkout's or build root's identity)."""
    return sha256(canonical_json(value)).hexdigest()[:KEY_LENGTH]


@contextmanager
def owned_lock(path: Path, mode: int, label: str | None = None) -> Iterator[None]:
    """Hold an advisory lock on a private lock file of this user (never a link).

    The file is opened without following links and must be a regular file
    owned by this user with no group or other permissions.
    """
    fd = os.open(path, os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, PRIVATE_FILE_MODE)
    with os.fdopen(fd, 'rb') as handle:
        info = os.fstat(handle.fileno())
        is_private_regular_file = _is_owned_and_protected(info, is_expected_kind=stat.S_ISREG(info.st_mode),
                                                          forbidden_bits=PRIVATE_BITS)
        if not is_private_regular_file:
            raise ValueError(f'Unsafe MIHR lock file: {path}')
        timed_flock(handle, mode, label or Path(path).name)
        yield
