"""Shared interface of the private MIHR Git repository (one repository per installation).

Ownership checks, durable syncs, owned lock files, the sanitized Git
environment and the one Git command builder used by
:mod:`translations.mihr_repository` (which owns the object store) and
:mod:`translations.environment_git` (environment histories inside it).
"""

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import time
import typing


ZERO = '0' * 40
OID = re.compile(r'[0-9a-f]{40}')
# Lock waits at least this long are logged (lock contention evidence).
LOCK_WAIT_REPORT_MS = 10
# Longest time one Git command of ours may run; also the age after which a
# temporary pack file can belong to no running Git process of ours.
GIT_TIMEOUT_SECONDS = 120
# Hex digits of the keys naming a checkout's or a build root's place.
KEY_LENGTH = 16
KEY = re.compile(rf'[0-9a-f]{{{KEY_LENGTH}}}')
# Permission bits a private file or directory must not have.
PRIVATE_BITS = 0o077
PRIVATE_FILE_MODE = 0o600
# Git settings every command of ours uses: durable writes, no hooks, no
# automatic maintenance (the repository has one maintenance owner).
GIT_CONFIG = ('core.fsync=all', 'core.fsyncMethod=fsync', 'core.logAllRefUpdates=false',
              'core.hooksPath=' + os.devnull, 'gc.auto=0', 'maintenance.auto=false')


def canonical_json(value: object) -> bytes:
    """Deterministic JSON bytes (sorted keys, ASCII) for hashing and manifests."""
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':')).encode()


def file_identity(folder: Path) -> list:
    """Path, device and inode of *folder*: a moved or replaced folder gets a new identity."""
    info = folder.stat()
    return [str(folder), info.st_dev, info.st_ino]


def fsync_path(path: Path | int | typing.IO, *, directory: bool = False) -> None:
    """``fsync`` a file or directory without following a symbolic link."""
    flags = os.O_RDONLY | os.O_NOFOLLOW
    if directory:
        flags |= os.O_DIRECTORY
    fd = os.open(path, flags)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def owned_directory(path: Path, *, create: bool = False, private: bool = False) -> None:
    """Require (or create) a real directory owned by this user, not writable by others."""
    if create:
        try:
            path.mkdir(mode=0o700)
        except FileExistsError:
            pass
    info = path.lstat()
    forbidden = PRIVATE_BITS if private else 0o022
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


def sanitized_git_env() -> dict[str, str]:
    """The process environment without any ``GIT_*`` setting of the user, and no global config."""
    env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
    # Receipt revisions identify the stored objects, even if replace refs exist.
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1', GIT_TERMINAL_PROMPT='0',
               GIT_ALLOW_PROTOCOL='', GIT_NO_LAZY_FETCH='1', GIT_NO_REPLACE_OBJECTS='1')
    return env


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


def run_git(git_dir: Path, args: Sequence[str], *, config: Sequence[str] = (), data: bytes | None = None,
            check: bool = True, env: dict[str, str] | None = None,
            cwd: Path | None = None) -> subprocess.CompletedProcess:
    """Run one Git command on *git_dir* with :data:`GIT_CONFIG` plus *config*, bounded by the timeout.

    *args* may start with options that belong before the subcommand (such as
    ``--work-tree``). A failed command raises when *check* is true.
    """
    settings = [item for setting in (*GIT_CONFIG, *config) for item in ('-c', setting)]
    command = ('git', '--git-dir', str(git_dir), *settings, *args)
    result = subprocess.run(command, input=data, capture_output=True, env={**sanitized_git_env(), **(env or {})},
                            timeout=GIT_TIMEOUT_SECONDS, cwd=cwd, check=False)
    if check and result.returncode:
        subcommand = next((arg for arg in args if not arg.startswith('-')), args[0] if args else 'git')
        raise RuntimeError(f'Git {subcommand} failed: {result.stderr.decode(errors="replace").strip()}')
    return result
