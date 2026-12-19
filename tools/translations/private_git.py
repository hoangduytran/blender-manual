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
import json
import os
from pathlib import Path
import re
import stat
import time
import typing

from common.durability import sync_directory, sync_fd


ZERO = '0' * 40
OID = re.compile(r'[0-9a-f]{40}')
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


def canonical_json(value: object) -> bytes:
    """Deterministic JSON bytes (sorted keys, ASCII) for hashing and manifests."""
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':')).encode()


def file_identity(folder: Path) -> list:
    """Path, device and inode of *folder*: a moved or replaced folder gets a new identity."""
    info = folder.stat()
    return [str(folder), info.st_dev, info.st_ino]


def fsync_path(path: Path | int | typing.IO, *, directory: bool = False) -> None:
    """Sync a file or directory without following a symbolic link (directories: ``durability.sync_directory``)."""
    if directory:
        sync_directory(path, nofollow=True)
        return
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        sync_fd(fd)
    finally:
        os.close(fd)


def owned_directory(path: Path, *, create: bool = False, private: bool = False) -> None:
    """Require (or create) a real directory owned by this user, not writable by others."""
    if create:
        try:
            path.mkdir(mode=PRIVATE_DIRECTORY_MODE)
        except FileExistsError:
            pass
    info = path.lstat()
    forbidden = PRIVATE_BITS if private else OTHERS_WRITE_BITS
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & forbidden:
        raise ValueError(f'Expected an owned, protected directory: {path}')


def create_owned_parents(path: Path) -> None:
    """Create the missing folders above *path*, each owned and synced into its parent."""
    missing = []
    while not path.exists() and not path.is_symlink():
        missing.append(path)
        path = path.parent
    for folder in reversed(missing):
        owned_directory(folder, create=True)
        fsync_path(folder.parent, directory=True)


def timed_flock(handle: int | typing.IO, mode: int, label: str) -> float:
    """``flock`` *handle*; log the wait when it reaches :data:`LOCK_WAIT_REPORT_MS`."""
    started = time.perf_counter()
    fcntl.flock(handle, mode)
    waited = (time.perf_counter() - started) * 1000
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
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & PRIVATE_BITS:
            raise ValueError(f'Unsafe MIHR lock file: {path}')
        timed_flock(handle, mode, label or Path(path).name)
        yield
