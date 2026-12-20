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
from pathlib import Path, PurePosixPath
import re
import secrets
import stat
import tempfile
import time
import traceback
from enum import StrEnum
from typing import IO, NamedTuple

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
# The random part of a :func:`_create_temporary` name: two hex digits per byte. Public for
# the owners that recognise their own staged names (serve_docs reload markers).
TEMPORARY_SUFFIX = f'[0-9a-f]{{{2 * _TEMPORARY_NAME_BYTES}}}'
# Characters a relative artifact name (a Sphinx document name, a shard file name) never contains.
_FORBIDDEN_NAME_CHARACTERS = ('\\', '\x00')
# The permission bits a staged file takes from the file it replaces (stage_file; prewarmed_sphinx's page).
PERMISSION_BITS = stat.S_IRWXU | stat.S_IRWXG | stat.S_IRWXO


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
    """The selected policy; an unknown value is an error, never a silent default.

    Read from ``BF_DURABILITY`` at each call; unset or empty means ``standard``.

    Returns:
        A :class:`DurabilityPolicy` value.

    Raises:
        ValueError: the variable holds another value.
    """
    value = os.environ.get(ENV_DURABILITY, DurabilityPolicy.STANDARD.value) or DurabilityPolicy.STANDARD.value
    if value not in POLICIES:
        raise ValueError(f'{ENV_DURABILITY} must be one of {POLICIES}, not {value!r}')
    return value


def sync_fd(fd: int) -> None:
    """Force the written data of the open file or directory *fd* to storage under :func:`policy`.

    With ``BF_DURABILITY_TRACE`` set, one line (time, process, policy,
    elapsed milliseconds and call site) is appended to that file after the
    sync; a trace file that cannot be opened is ignored.

    Raises:
        ValueError: from :func:`policy`.
        OSError: the sync failed (``F_FULLFSYNC`` errors other than a declined
            request, or ``fsync``'s).
    """
    trace = os.environ.get(ENV_DURABILITY_TRACE)
    started = time.perf_counter_ns() if trace else 0
    selected = policy()
    _sync(fd, selected)
    if trace:
        elapsed_ms = (time.perf_counter_ns() - started) / NS_PER_MS
        _trace(trace, f'{time.time_ns()} {os.getpid()} {selected} {elapsed_ms:.3f} '
                      f'{_call_site()}\n')


def _call_site(depth: int = _CALL_SITE_DEPTH) -> str:
    """The nearest callers outside this module, as ``file:line`` joined by ``<`` (diagnostics only)."""
    frames = [frame for frame in traceback.extract_stack()[:-1] if frame.filename != __file__]
    return '<'.join(f'{os.path.basename(frame.filename)}:{frame.lineno}' for frame in reversed(frames[-depth:]))


def _trace(path: str, line: str) -> None:
    """Append one diagnostic line; never change what the caller does.

    A process that forbids writes outside its own scratch folder (resource
    generation installs such an audit hook) refuses the open; its syncs are
    then not counted, and the sync itself has already happened. A failed
    write or close (a full disk, for example) loses the line the same way.
    """
    try:
        handle = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, _TRACE_FILE_MODE)
    except Exception:  # noqa: BLE001 - an audit hook may raise any exception type
        return
    try:
        with suppress(OSError):
            os.write(handle, line.encode())
    finally:
        with suppress(OSError):
            os.close(handle)


def _sync(fd: int, selected: str) -> None:
    """Sync *fd* under the *selected* policy.

    ``strict`` on a platform with ``F_FULLFSYNC`` asks the drive to empty
    its cache; a file system or file type that declines the request
    (``EINVAL``, ``ENOTSUP``, ``ENOTTY``) falls back to ``os.fsync``, as
    Git does. Every other case is ``os.fsync``.
    """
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


def safe_parts(name):
    """The parts of *name*, a plain relative POSIX path with no hidden part; ``ValueError`` otherwise."""
    path = PurePosixPath(name)
    is_plain_relative = bool(path.parts) and not path.is_absolute() and path.as_posix() == name
    has_hidden_part = any(part.startswith(".") for part in path.parts)
    has_forbidden_character = any(character in name for character in _FORBIDDEN_NAME_CHARACTERS)
    if not is_plain_relative or has_hidden_part or has_forbidden_character:
        raise ValueError(f"Unsafe Sphinx document path: {name!r}")
    return path.parts


def unlink_artifact(root, relative):
    """Walk real directories using descriptors. Never follow an output symlink."""
    parts = safe_parts(relative)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(root, flags)
    try:
        for part in parts[:-1]:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        if not stat.S_ISREG(os.stat(parts[-1], dir_fd=fd, follow_symlinks=False).st_mode):
            raise ValueError(f"Unsafe generated document artifact: {root / relative}")
        os.unlink(parts[-1], dir_fd=fd)
        sync_directory(fd)
        return True
    except FileNotFoundError:
        return False
    finally:
        os.close(fd)


def _sync_directory_fd(fd: int) -> None:
    """Sync the open directory *fd*; a file system that cannot sync directories (``EINVAL``, ``ENOTSUP``) is skipped."""
    try:
        sync_fd(fd)
    except OSError as exc:
        if exc.errno not in _DIRECTORY_SYNC_UNSUPPORTED:
            raise


def replace_file(path: str | os.PathLike[str], data: bytes | Callable[[IO[bytes]], object], *,
                 durable: bool = True, sync_parent: bool = True, mode: int | None = None,
                 permissions: int | None = None, prefix: str | None = None,
                 before_replace: Callable[[], bool] | None = None, remove_stale: bool = False,
                 nofollow: bool = False) -> bool:
    """Replace *path* atomically: a uniquely named temporary sibling, then ``os.replace``.

    The one atomic file replacement of the project. Writers that keep their
    own rename are recorded, each with its reason, in the one rename catalogue,
    ``RENAMES`` of ``tests/architecture/test_architecture.py`` (a writer
    by path such as ``dump_po`` or Sphinx, a publication inside a caller's
    lock, a rename-only publication of staged files, a directory rename).

    Parameters:
        path: the file to replace. Its directory must exist.
        data: the new content, or a function that writes it to the open binary stream.
        durable: sync the data (:func:`sync_fd`) before the rename.
        sync_parent: with *durable*, also sync the directory after the rename
            (a caller that syncs its directories itself passes ``False``).
        mode: create the temporary file with this mode, the umask applied, as
            ``open()`` does (:data:`OPEN_FILE_MODE`); ``None``: ``mkstemp``'s private 0o600.
        permissions: set exactly these permission bits on the temporary file
            (``fchmod``, the umask not applied), for example those of the file it replaces.
        prefix: the start of the temporary name, followed by a random suffix
            (default ``<name>.``).
        before_replace: called after the data is written (and synced) and
            before the rename; ``False`` cancels the replacement.
        remove_stale: after the rename, remove the temporaries an earlier
            write of *path* left when its process was killed: names of this
            call's own pattern (*prefix* and a :func:`_create_temporary`
            suffix) in the same directory. Only for a target with a single
            writer (another writer's temporary would be removed); needs *mode*.
        nofollow: the directory sync refuses a symbolic link in place of
            *path*'s directory (:func:`sync_directory`); the refusal comes
            after the rename.

    Returns:
        ``True`` when *path* was replaced, ``False`` when *before_replace* cancelled it.

    Raises:
        FileNotFoundError: the directory does not exist.
        ValueError: *remove_stale* without *mode*.
        Any exception of *data*, *before_replace*, the write, the syncs or the
        rename propagates unchanged, after the temporary file is removed.

    Side effects:
        Creates and removes a temporary sibling; the temporary never survives a
        failure that reaches Python (a killed process leaves it: *remove_stale*).
    """
    if remove_stale and mode is None:
        raise ValueError('remove_stale needs mode: only _create_temporary names are recognized')
    path = Path(path)
    prefix = path.name + '.' if prefix is None else prefix
    fd, name = (tempfile.mkstemp(prefix=prefix, dir=path.parent) if mode is None
                else _create_temporary(path.parent, prefix, mode))
    try:
        with os.fdopen(fd, 'wb') as stream:
            if permissions is not None:
                os.fchmod(stream.fileno(), permissions)
            if callable(data):
                data(stream)
            else:
                stream.write(data)
            if durable:
                stream.flush()
                sync_fd(stream.fileno())
        if before_replace is not None and not before_replace():
            os.unlink(name)
            return False
        os.replace(name, path)
        if durable and sync_parent:
            sync_directory(path.parent, nofollow=nofollow)
    except BaseException:
        with suppress(OSError):
            os.unlink(name)
        raise
    if remove_stale:
        _remove_stale_temporaries(path.parent, prefix)
    return True


def _create_temporary(directory: Path, prefix: str, mode: int) -> tuple[int, str]:
    """Create and open (write-only) a new file *prefix* plus random hex in *directory*, with *mode*.

    ``mkstemp`` always creates 0o600; this creates the file as ``open()``
    does, so the umask decides its permissions. ``O_EXCL|O_NOFOLLOW``: an
    existing name or a symbolic link is never opened; a taken name is retried.

    Parameters:
        directory: the existing directory of the target.
        prefix: the start of the name; :data:`TEMPORARY_SUFFIX` matches the rest.
        mode: the creation mode, the umask applied.

    Returns:
        The open descriptor and the file's path.

    Raises:
        FileNotFoundError: *directory* does not exist.
        OSError: the file cannot be created (for example a permission error).
    """
    while True:
        name = os.path.join(directory, prefix + secrets.token_hex(_TEMPORARY_NAME_BYTES))
        try:
            return os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode), name
        except FileExistsError:
            continue


def _remove_stale_temporaries(directory: Path, prefix: str) -> None:
    """Remove the files of *directory* named *prefix* plus a :func:`_create_temporary` suffix."""
    stale = re.compile(re.escape(prefix) + TEMPORARY_SUFFIX)
    with os.scandir(directory) as entries:
        for entry in entries:
            if stale.fullmatch(entry.name) and entry.is_file(follow_symlinks=False):
                with suppress(FileNotFoundError):
                    os.unlink(entry.path)


def replace_if_changed(path: str | os.PathLike[str], data: bytes, *, mode: int | None = None) -> bool:
    """Durably replace *path* by *data* unless it already holds exactly these bytes.

    A file left unchanged keeps its inode, times and version stamp
    (:func:`file_stamp`), so a derived export whose content is the same
    keeps the ETag it is served with. No lock is taken: a caller with
    concurrent writers serializes them itself; the last rename wins.

    Parameters:
        path: the file.
        data: its complete new content.
        mode: as for :func:`replace_file`: :data:`OPEN_FILE_MODE` for a file
            others read (served output); ``None`` keeps it private (0o600).

    Returns:
        Whether the file was written.

    Raises:
        RuntimeError: *path* is a symbolic link.
        OSError: from reading, creating the directory or :func:`replace_file`.

    Side effects:
        Creates the parent directory; writes, syncs and renames through
        :func:`replace_file` (data and directory synced) unless the file
        already holds *data*.
    """
    path = Path(path)
    if path.is_symlink():
        raise RuntimeError(f'Linked record refused: {path}')
    is_unchanged = path.is_file() and path.read_bytes() == data
    if is_unchanged:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    replace_file(path, data, mode=mode)
    return True


def durable_json(path: str | os.PathLike[str], value: object, *, mode: int | None = None) -> None:
    """Durably replace *path* by the canonical JSON of *value* (one line); identical bytes are kept.

    Receipts, journals, derived exports and other records whose content later
    runs trust, written by :func:`replace_if_changed`.

    Parameters:
        path: the record file.
        value: a JSON-serializable value (``common.utils.canonical_json``).
        mode: as for :func:`replace_if_changed` (default private).

    Raises:
        RuntimeError: *path* is a symbolic link.
        OSError: from reading, creating the directory or :func:`replace_file`.
    """
    replace_if_changed(path, canonical_json(value) + JSON_LINE_END.encode(), mode=mode)


class FileVersion(NamedTuple):
    """Named view of a file stamp (:func:`file_stamp`).

    A stored stamp stays a list, because it is stored in JSON and compared
    with stored lists; this view only names its positions.
    """

    device: int
    inode: int
    size: int
    mtime_ns: int
    ctime_ns: int


# The value :func:`file_stamp` returns (:class:`FileVersion` names its positions).
FileStamp = tuple[int, int, int, int, int]


def file_stamp(info: os.stat_result) -> FileStamp:
    """The identity of one version of a file: device, inode, size, modification and change times (ns).

    The one stat stamp of the project (:class:`FileVersion` names its
    fields). Callers that store it as JSON keep a list (``list(...)``): a
    stored list never equals a tuple.
    """
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _regular_stamp(info: os.stat_result) -> list[int]:
    """:func:`file_stamp` of *info* as a list; ``RuntimeError`` when it does not describe a regular file."""
    if not stat.S_ISREG(info.st_mode):
        raise RuntimeError('Expected a regular MIHR file')
    return list(file_stamp(info))


def file_version(path: Path) -> list[int]:
    """The stamp of the regular file *path*, as stored in proofs (a list).

    Parameters:
        path: the file; it must be its own resolved path.

    Returns:
        :func:`file_stamp` of *path* as a list.

    Raises:
        FileNotFoundError: *path* does not exist.
        RuntimeError: *path* is not a regular file, or it or a parent is a symbolic link.
    """
    version = _regular_stamp(path.lstat())
    if path.resolve(strict=True) != path:
        raise RuntimeError(f'Linked render artifact: {path}')
    return version


def previous_version(path: Path) -> list[int] | None:
    """:func:`file_version` of *path*, or ``None`` when it does not exist.

    Raises:
        RuntimeError: as :func:`file_version`, for a file that exists.
    """
    try:
        return file_version(path)
    except FileNotFoundError:
        return None


def stage_file(path: Path, destination: Path, writer: Callable[[IO], object], *, text: bool = False) -> None:
    """Write the staged file *path* that :func:`publish_staged` will rename onto *destination*.

    The one staged write of the batch publishers (MIHR English and
    multi-document): *path* is created exclusively (an existing name or a
    link is not opened), takes *destination*'s permission bits when it
    exists (otherwise the umask's), receives *writer*'s output and has its
    data synced (:func:`sync_fd`). Its directory is not synced: the stage is
    only renamed from.

    Parameters:
        path: the staged file to create, on *destination*'s device.
        destination: the file it will replace.
        writer: writes the content to the open stream.
        text: open in UTF-8 text mode instead of binary.

    Raises:
        FileExistsError: *path* exists. Any exception of *writer* or the sync
        propagates; the partial staged file stays for the stage's owner.
    """
    with path.open('x', encoding='utf-8') if text else path.open('xb') as stream:
        with suppress(FileNotFoundError):
            os.fchmod(stream.fileno(), destination.stat().st_mode & PERMISSION_BITS)
        writer(stream)
        stream.flush()
        sync_fd(stream.fileno())


def publish_staged(stage: Path, target: Path, before: list[int] | None) -> list[int]:
    """Rename the staged file *stage* onto *target*, only over the version it was staged against.

    The one version-checked rename of the batch publishers. *before* is
    :func:`previous_version` of *target* when it was staged (``None``: it
    must still be absent). The target must still be that version, and the
    stage on its device (the device of *before*, or of *target*'s directory
    when absent), so the rename is atomic. An absent target's directory
    must be its own resolved path, so nothing is renamed through a linked
    parent (review-c5h SF-1). The stage itself is only ``lstat``-ed: it may
    be reached through a link (C5h D3).

    The directory is **not** synced here: each caller syncs every parent once
    after its batch of renames, before it records the publication.

    Returns:
        :func:`file_version` of *target* after the rename.

    Raises:
        RuntimeError: *target* changed, is linked or not a regular file, or
            *stage* is on another device. Nothing is renamed.
    """
    if before is None:
        parent = target.parent
        if parent.resolve(strict=True) != parent:
            raise RuntimeError(f'Linked render artifact: {target}')
        device = parent.lstat().st_dev
    else:
        device = FileVersion(*before).device
    if previous_version(target) != before or stage.lstat().st_dev != device:
        raise RuntimeError(f'Unexpected destination revision for {target}')
    os.replace(stage, target)
    return file_version(target)


def durable_version(path: Path, *, digest: bytes | None = None) -> list[int]:
    """Sync a written file and confirm the path still names that file (and, with *digest*, those bytes).

    Parameters:
        path: a file a caller has just written.
        digest: the expected SHA-256 of its bytes; ``None``: not checked (the file is then not read).

    Returns:
        The file's :func:`file_version`, unchanged across the sync.

    Raises:
        FileNotFoundError: *path* does not exist.
        RuntimeError: *path* is a link or not a regular file, is empty, changed
            before the sync (another file, or other bytes than *digest*) or during it.

    Side effects:
        Syncs the file's data (:func:`sync_fd`).
    """
    version = file_version(path)
    if not FileVersion(*version).size:
        raise RuntimeError(f'Empty rendered artifact: {path}')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as stream:
        is_same_file = version == _regular_stamp(os.fstat(stream.fileno()))
        # The bytes are read only for the same file and only when a digest is expected.
        has_expected_bytes = is_same_file and (digest is None or hashlib.sha256(stream.read()).digest() == digest)
        if not has_expected_bytes:
            raise RuntimeError(f'Render artifact changed before reconciliation: {path}')
        sync_fd(stream.fileno())
    if version != file_version(path):
        raise RuntimeError(f'Render artifact changed during reconciliation: {path}')
    return version
