"""The one durability helper (owner 18:52 UTC): policies, F_FULLFSYNC, fallback, single owner."""

import errno
import fcntl
import os
from pathlib import Path
import re
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
from common import durability  # noqa: E402


@pytest.fixture
def calls(monkeypatch, tmp_path):
    made = []
    monkeypatch.setattr(durability.os, 'fsync', lambda fd: made.append('fsync'))
    path = tmp_path / 'file'
    path.write_bytes(b'x')
    fd = os.open(path, os.O_RDONLY)
    yield made, fd
    os.close(fd)


def test_standard_is_the_default_and_uses_fsync(calls, monkeypatch):
    made, fd = calls
    monkeypatch.delenv(durability.ENV_DURABILITY, raising=False)
    monkeypatch.setattr(durability.fcntl, 'fcntl', lambda *a: made.append('full'))
    durability.sync_fd(fd)
    assert durability.policy() == 'standard' and made == ['fsync']


@pytest.mark.skipif(not hasattr(fcntl, 'F_FULLFSYNC'), reason='F_FULLFSYNC is macOS only')
def test_strict_asks_the_drive_to_flush_its_cache(calls, monkeypatch):
    made, fd = calls
    monkeypatch.setenv(durability.ENV_DURABILITY, 'strict')
    monkeypatch.setattr(durability.fcntl, 'fcntl', lambda fd, op: made.append(op))
    durability.sync_fd(fd)
    assert made == [fcntl.F_FULLFSYNC]


@pytest.mark.skipif(not hasattr(fcntl, 'F_FULLFSYNC'), reason='F_FULLFSYNC is macOS only')
def test_strict_really_flushes_a_real_file(tmp_path, monkeypatch):
    monkeypatch.setenv(durability.ENV_DURABILITY, 'strict')
    with open(tmp_path / 'file', 'wb') as stream:
        stream.write(b'data')
        stream.flush()
        durability.sync_fd(stream.fileno())


@pytest.mark.skipif(not hasattr(fcntl, 'F_FULLFSYNC'), reason='F_FULLFSYNC is macOS only')
@pytest.mark.parametrize('code', [errno.EINVAL, errno.ENOTSUP, errno.ENOTTY])
def test_a_declined_full_flush_falls_back_to_fsync(calls, monkeypatch, code):
    made, fd = calls
    monkeypatch.setenv(durability.ENV_DURABILITY, 'strict')

    def declined(*args):
        raise OSError(code, os.strerror(code))

    monkeypatch.setattr(durability.fcntl, 'fcntl', declined)
    durability.sync_fd(fd)
    assert made == ['fsync']


@pytest.mark.skipif(not hasattr(fcntl, 'F_FULLFSYNC'), reason='F_FULLFSYNC is macOS only')
def test_a_failed_full_flush_is_not_hidden(calls, monkeypatch):
    made, fd = calls
    monkeypatch.setenv(durability.ENV_DURABILITY, 'strict')

    def failed(*args):
        raise OSError(errno.EIO, 'I/O error')

    monkeypatch.setattr(durability.fcntl, 'fcntl', failed)
    with pytest.raises(OSError) as raised:
        durability.sync_fd(fd)
    assert raised.value.errno == errno.EIO and made == []


def test_an_unknown_policy_is_an_error(monkeypatch):
    monkeypatch.setenv(durability.ENV_DURABILITY, 'fast')
    with pytest.raises(ValueError):
        durability.policy()


def test_no_other_module_syncs_on_its_own():
    """One owner of the policy: production code calls sync_fd, not os.fsync.

    ``po_shortcuts.py`` is a standalone translator tool that runs without
    ``tools/`` on its path; it is the recorded exception.
    """
    allowed = {ROOT / 'tools/common/durability.py', ROOT / 'tools/translations/po_shortcuts.py'}
    found = [str(path.relative_to(ROOT)) for folder in ('tools', 'build_files')
             for path in (ROOT / folder).rglob('*.py')
             if path not in allowed and re.search(r'\bos\.fsync\(|\bF_FULLFSYNC\b', path.read_text(encoding='utf-8'))]
    assert found == []
