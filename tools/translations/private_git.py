"""Plumbing shared by the private MIHR Git stores (one repository per installation).

Ownership checks, durable syncs and the sanitized Git environment used by
:mod:`translations.mihr_repository` and :mod:`translations.environment_git`.
"""

import fcntl
import json
import os
import re
import stat
import time
import typing


ZERO = '0' * 40
OID = re.compile(r'[0-9a-f]{40}')
# Lock waits at least this long are logged (lock contention evidence).
LOCK_WAIT_REPORT_MS = 10


def _json(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':')).encode()


def _identity(folder):
    info = folder.stat()
    return [str(folder), info.st_dev, info.st_ino]


def _sync(path, *, directory=False):
    flags = os.O_RDONLY | os.O_NOFOLLOW
    if directory:
        flags |= os.O_DIRECTORY
    fd = os.open(path, flags)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _owned_directory(path, *, create=False, private=False):
    if create:
        try:
            path.mkdir(mode=0o700)
        except FileExistsError:
            pass
    info = path.lstat()
    forbidden = 0o077 if private else 0o022
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & forbidden:
        raise ValueError(f'Expected an owned, protected directory: {path}')


def _create_parents(path):
    missing = []
    while not path.exists() and not path.is_symlink():
        missing.append(path)
        path = path.parent
    for folder in reversed(missing):
        _owned_directory(folder, create=True)
        _sync(folder.parent, directory=True)


def _git_env():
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
