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

import errno
import fcntl
import os

ENV_DURABILITY = 'BF_DURABILITY'
STANDARD = 'standard'
STRICT = 'strict'
POLICIES = (STANDARD, STRICT)
# Errors with which a file system or file type declines F_FULLFSYNC; the
# call then falls back to fsync, as Git does.
_DECLINED = {errno.EINVAL, errno.ENOTSUP, errno.ENOTTY}


def policy() -> str:
    """The selected policy; an unknown value is an error, never a silent default."""
    value = os.environ.get(ENV_DURABILITY, STANDARD) or STANDARD
    if value not in POLICIES:
        raise ValueError(f'{ENV_DURABILITY} must be one of {POLICIES}, not {value!r}')
    return value


def sync_fd(fd: int) -> None:
    """Force the written data of the open file or directory *fd* to storage under :func:`policy`."""
    if policy() == STRICT and hasattr(fcntl, 'F_FULLFSYNC'):
        try:
            fcntl.fcntl(fd, fcntl.F_FULLFSYNC)
            return
        except OSError as exc:
            if exc.errno not in _DECLINED:
                raise
    os.fsync(fd)
