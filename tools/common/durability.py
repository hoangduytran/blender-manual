"""The one place where written data is forced to storage (owner 18:52 UTC).

Every durable write of the build and of LiveHTML (receipts, catalogue
snapshots, MO shards, environment pins, search indexes, Git staging) calls
:func:`sync_fd` instead of ``os.fsync``, so the durability policy is decided
here and nowhere else.

Policies, selected by ``BF_DURABILITY``:

``standard`` (the default)
    ``os.fsync``. On macOS this hands the data to the drive but does not ask
    the drive to empty its own write cache. A killed or crashed process
    loses nothing that was synced; after a sudden power loss, data still in
    the drive cache may be lost.

``strict``
    ``fcntl(F_FULLFSYNC)`` where the platform has it (macOS): the drive is
    also asked to write its cache to permanent storage. Even this depends on
    the drive honouring the request. Elsewhere ``os.fsync``, which on Linux
    already issues the cache flush the file system requires.

Neither policy is evidence of power-loss durability by itself: the kill
tests of this project establish recovery from process interruption only.

Git: the private MIHR repository's commands use ``core.fsync=all`` with
``core.fsyncMethod=fsync`` (``translations.git_commands``) under both
policies. Git implements that method on macOS with ``F_FULLFSYNC``, so Git's
own writes are already of the strict kind; ``BENCHMARKS.md`` (P80) records
the measurement.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import suppress
import errno
import fcntl
import hashlib
import os
from pathlib import Path
import secrets
import stat
import tempfile
import time
import traceback
from enum import StrEnum
from typing import IO

from common.constants import JSON_LINE_END
from common.utils import canonical_json

ENV_DURABILITY = 'BF_DURABILITY'
# Opt-in diagnostics: a file to which every sync appends one line
# ("<ns> <pid> <policy> <ms> <call site>"), to count syncs per save and find
# where they come from (review of 8cf1ce807).
ENV_DURABILITY_TRACE = 'BF_DURABILITY_TRACE'
NS_PER_MS = 1_000_000
_CALL_SITE_DEPTH = 3          # callers named in one trace line
_TRACE_FILE_MODE = 0o600
# Mode of a temporary file created as ``open()`` creates one: the umask decides
# (``replace_file(mode=...)``); the default is the private 0o600 of ``mkstemp``.
OPEN_FILE_MODE = 0o666
_TEMPORARY_NAME_BYTES = 8
_STAMP_SIZE = 2               # index of the size in a file stamp (``mihr_keys.FileVersion.size``)


class DurabilityPolicy(StrEnum):
    """Values of ``BF_DURABILITY`` (see the module docstring)."""

    STANDARD = 'standard'
    STRICT = 'strict'


POLICIES = tuple(member.value for member in DurabilityPolicy)
# Errors with which a file system or file type declines F_FULLFSYNC; the
# call then falls back to fsync, as Git does.
_DECLINED = {errno.EINVAL, errno.ENOTSUP, errno.ENOTTY}
# Errors with which a file system declines to sync a directory; it is skipped.
_DIRECTORY_SYNC_UNSUPPORTED = (errno.EINVAL, errno.ENOTSUP)


def policy() -> str:
    """The selected policy; an unknown value is an error, never a silent default."""
    value = os.environ.get(ENV_DURABILITY, DurabilityPolicy.STANDARD.value) or DurabilityPolicy.STANDARD.value
    if value not in POLICIES:
        raise ValueError(f'{ENV_DURABILITY} must be one of {POLICIES}, not {value!r}')
    return value


def sync_fd(fd: int) -> None:
    """Force the written data of the open file or directory *fd* to storage under :func:`policy`."""
    trace = os.environ.get(ENV_DURABILITY_TRACE)
    started = time.perf_counter_ns() if trace else 0
    _sync(fd, policy())
    if trace:
        elapsed_ms = (time.perf_counter_ns() - started) / NS_PER_MS
        _trace(trace, f'{time.time_ns()} {os.getpid()} {policy()} {elapsed_ms:.3f} '
                      f'{_call_site()}\n')


def _call_site(depth: int = _CALL_SITE_DEPTH) -> str:
    """The nearest callers outside this module, as ``file:line`` joined by ``<`` (diagnostics only)."""
    frames = [frame for frame in traceback.extract_stack()[:-1] if frame.filename != __file__]
    return '<'.join(f'{os.path.basename(frame.filename)}:{frame.lineno}' for frame in reversed(frames[-depth:]))


def _trace(path: str, line: str) -> None:
    """Append one diagnostic line; never change what the caller does.

    A process that forbids writes outside its own scratch folder (resource
    generation installs such an audit hook) refuses the open; its syncs are
    then not counted, and the sync itself has already happened.
    """
    try:
        handle = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, _TRACE_FILE_MODE)
    except Exception:  # noqa: BLE001 - an audit hook may raise any exception type
        return
    try:
        os.write(handle, line.encode())
    finally:
        os.close(handle)


def _sync(fd: int, selected: str) -> None:
    can_full_sync = selected == DurabilityPolicy.STRICT and hasattr(fcntl, 'F_FULLFSYNC')
    if can_full_sync:
        try:
            fcntl.fcntl(fd, fcntl.F_FULLFSYNC)
            return
        except OSError as exc:
            if exc.errno not in _DECLINED:
                raise
    os.fsync(fd)


def sync_directory(path: str | os.PathLike[str] | int, *, nofollow: bool = False) -> None:
    """Make the entries of a directory (a rename, a new or removed file) durable under :func:`policy`.

    The one directory sync of the project. *path* is a path, or an open
    directory descriptor (left open). *nofollow* refuses a symbolic link in
    place of the directory. A file system that cannot sync a directory
    (``EINVAL``, ``ENOTSUP``) is skipped.
    """
    if isinstance(path, int):
        _sync_directory_fd(path)
        return
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | (os.O_NOFOLLOW if nofollow else 0))
    try:
        _sync_directory_fd(fd)
    finally:
        os.close(fd)


def _sync_directory_fd(fd: int) -> None:
    try:
        sync_fd(fd)
    except OSError as exc:
        if exc.errno not in _DIRECTORY_SYNC_UNSUPPORTED:
            raise


def replace_file(path: str | os.PathLike[str], data: bytes | Callable[[IO[bytes]], object], *,
                 durable: bool = True, sync_parent: bool = True, mode: int | None = None,
                 prefix: str | None = None) -> None:
    """Replace *path* atomically: a uniquely named temporary sibling, then ``os.replace``.

    The one atomic replacement of the project. *data* is the new content, or
    a function that writes it to the open binary stream. With *durable* the
    data is synced before the rename and, with *sync_parent*, the directory
    after it (a caller that syncs its directories itself passes ``False``).
    The temporary file is created with *mode* (``None``: ``mkstemp``'s
    0o600) and named *prefix* plus a random suffix (default ``<name>.``); it
    never survives a failure, whose exception propagates unchanged. The
    directory must exist.
    """
    path = Path(path)
    prefix = path.name + '.' if prefix is None else prefix
    fd, name = (tempfile.mkstemp(prefix=prefix, dir=path.parent) if mode is None
                else _create_temporary(path.parent, prefix, mode))
    try:
        with os.fdopen(fd, 'wb') as stream:
            if callable(data):
                data(stream)
            else:
                stream.write(data)
            if durable:
                stream.flush()
                sync_fd(stream.fileno())
        os.replace(name, path)
        if durable and sync_parent:
            sync_directory(path.parent)
    except BaseException:
        with suppress(OSError):
            os.unlink(name)
        raise


def _create_temporary(directory: Path, prefix: str, mode: int) -> tuple[int, str]:
    while True:
        name = os.path.join(directory, prefix + secrets.token_hex(_TEMPORARY_NAME_BYTES))
        try:
            return os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode), name
        except FileExistsError:
            continue


def durable_json(path: str | os.PathLike[str], value: object) -> None:
    """Durably replace *path* by the canonical JSON of *value* (one line); identical bytes are kept.

    Receipts, journals and other records whose content later runs trust.
    A symbolic link in place of *path* is refused; the parent is created.
    """
    path = Path(path)
    data = canonical_json(value) + JSON_LINE_END.encode()
    if path.is_symlink():
        raise RuntimeError(f'Linked record refused: {path}')
    if path.is_file() and path.read_bytes() == data:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    replace_file(path, data)


def file_stamp(info: os.stat_result) -> tuple[int, int, int, int, int]:
    """The identity of one version of a file: device, inode, size, modification and change times (ns).

    The one stat stamp of the project (``mihr_keys.FileVersion`` names its
    fields). Callers that store it as JSON keep a list (``list(...)``): a
    stored list never equals a tuple.
    """
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _regular_stamp(info: os.stat_result) -> list[int]:
    if not stat.S_ISREG(info.st_mode):
        raise RuntimeError('Expected a regular MIHR file')
    return list(file_stamp(info))


def file_version(path: Path) -> list[int]:
    """The stamp of the regular file *path* (as stored in proofs: a list); a link or another kind is refused."""
    version = _regular_stamp(path.lstat())
    if path.resolve(strict=True) != path:
        raise RuntimeError(f'Linked render artifact: {path}')
    return version


def previous_version(path: Path) -> list[int] | None:
    """:func:`file_version`, or ``None`` when *path* does not exist."""
    try:
        return file_version(path)
    except FileNotFoundError:
        return None


def durable_version(path: Path, *, digest: bytes | None = None) -> list[int]:
    """Sync a written output and confirm the path still names that file (and, with *digest*, those bytes)."""
    version = file_version(path)
    if not version[_STAMP_SIZE]:
        raise RuntimeError(f'Empty rendered artifact: {path}')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as stream:
        is_same_file = version == _regular_stamp(os.fstat(stream.fileno()))
        if not is_same_file or (digest is not None and hashlib.sha256(stream.read()).digest() != digest):
            raise RuntimeError(f'Render artifact changed before reconciliation: {path}')
        sync_fd(stream.fileno())
    if version != file_version(path):
        raise RuntimeError(f'Render artifact changed during reconciliation: {path}')
    return version
