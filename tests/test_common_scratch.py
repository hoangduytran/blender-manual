"""Abandoned temporary folders are removed by ownership and liveness, never by age or name (CP8 C5 L3)."""

import fcntl
import logging
import os
from pathlib import Path
import signal
import subprocess
import sys
import textwrap
import threading

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from common import scratch  # noqa: E402
from common.scratch import (  # noqa: E402
    SCRATCH_OWNER, OwnedScratch, discard_abandoned_scratch, parse_process_id, process_exists,
)

PREFIX = 'manual-view-'
# A child that makes an owned folder, passes its owner descriptor to a grandchild
# that sleeps, reports the folder, then waits.
_OWNER = textwrap.dedent('''
    import subprocess, sys, time
    sys.path.insert(0, sys.argv[1])
    from common.scratch import OwnedScratch
    folder = OwnedScratch(sys.argv[2], sys.argv[3])
    (folder.path / 'control').write_bytes(b'')
    if sys.argv[4] == 'pass':
        subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], pass_fds=(folder.owner,))
    print(folder.path, flush=True)
    time.sleep(60)
''')


def _owner_process(tmp_path, *, pass_to_child=False):
    process = subprocess.Popen(
        [sys.executable, '-c', _OWNER, str(ROOT / 'tools'), str(tmp_path), PREFIX, 'pass' if pass_to_child else '-'],
        stdout=subprocess.PIPE, text=True, start_new_session=True)
    return process, Path(process.stdout.readline().strip())


def _stop(process, sig):
    os.killpg(process.pid, sig)
    process.wait(timeout=10)


def test_a_folder_is_kept_while_its_owner_runs_and_removed_after_a_normal_exit(tmp_path):
    with OwnedScratch(tmp_path, PREFIX) as folder:
        (folder.path / 'control').write_bytes(b'')
        assert discard_abandoned_scratch(tmp_path, PREFIX) == []
        assert folder.path.is_dir()
    assert not folder.path.exists()


@pytest.mark.parametrize('sig', [signal.SIGTERM, signal.SIGKILL])
def test_a_folder_of_a_killed_owner_is_removed_at_the_next_sweep(tmp_path, sig):
    process, folder = _owner_process(tmp_path)
    try:
        assert discard_abandoned_scratch(tmp_path, PREFIX) == []
    finally:
        _stop(process, sig)
    assert folder.is_dir()   # nothing unwound: the kill left it
    assert discard_abandoned_scratch(tmp_path, PREFIX) == [folder]
    assert not folder.exists()


def test_a_child_holding_the_owner_descriptor_keeps_the_folder_alive(tmp_path):
    process, folder = _owner_process(tmp_path, pass_to_child=True)
    os.kill(process.pid, signal.SIGKILL)   # the owner only: its child still holds the lock
    process.wait(timeout=10)
    try:
        assert discard_abandoned_scratch(tmp_path, PREFIX) == []
        assert folder.is_dir()
    finally:
        os.killpg(process.pid, signal.SIGKILL)
    for _ in range(200):
        if discard_abandoned_scratch(tmp_path, PREFIX):
            break
        threading.Event().wait(0.05)
    assert not folder.exists()


def test_a_held_lock_keeps_the_folder(tmp_path):
    folder = tmp_path / (PREFIX + 'held')
    folder.mkdir(mode=0o700)
    owner = os.open(folder / SCRATCH_OWNER, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(owner, fcntl.LOCK_EX)
        assert discard_abandoned_scratch(tmp_path, PREFIX) == []
        assert folder.is_dir()
    finally:
        os.close(owner)
    assert discard_abandoned_scratch(tmp_path, PREFIX) == [folder]


def test_a_folder_without_an_owner_file_is_left_alone(tmp_path):
    """A legacy control-socket folder (no owner file): ownership is unproven."""
    legacy = tmp_path / (PREFIX + 'legacy')
    legacy.mkdir(mode=0o700)
    (legacy / 'control').write_bytes(b'')
    assert discard_abandoned_scratch(tmp_path, PREFIX) == []
    assert (legacy / 'control').exists()


def test_links_are_never_followed_or_removed(tmp_path):
    target = tmp_path / 'elsewhere'
    target.mkdir(mode=0o700)
    (target / SCRATCH_OWNER).write_bytes(b'')
    (target / 'keep').write_bytes(b'data')
    linked_folder = tmp_path / (PREFIX + 'link')
    linked_folder.symlink_to(target)
    folder = tmp_path / (PREFIX + 'linked-owner')
    folder.mkdir(mode=0o700)
    (folder / SCRATCH_OWNER).symlink_to(target / SCRATCH_OWNER)
    assert discard_abandoned_scratch(tmp_path, PREFIX) == []
    assert (target / 'keep').read_bytes() == b'data'
    assert linked_folder.is_symlink() and folder.is_dir()


def test_a_shared_or_foreign_folder_is_left_alone(tmp_path):
    folder = tmp_path / (PREFIX + 'shared')
    folder.mkdir(mode=0o700)
    (folder / SCRATCH_OWNER).write_bytes(b'')
    folder.chmod(0o755)
    assert discard_abandoned_scratch(tmp_path, PREFIX) == []
    assert folder.is_dir()


def test_a_folder_swapped_while_its_lock_is_probed_is_left_alone(tmp_path, monkeypatch):
    """The folder checked is the one removed: an inode swap after the check keeps the new folder."""
    folder = tmp_path / (PREFIX + 'swap')
    folder.mkdir(mode=0o700)
    (folder / SCRATCH_OWNER).write_bytes(b'')
    real_flock = fcntl.flock

    def swap_then_lock(fd, operation):
        real_flock(fd, operation)
        folder.rename(tmp_path / 'moved')
        folder.mkdir(mode=0o700)
        (folder / 'new').write_bytes(b'new')

    monkeypatch.setattr(scratch.fcntl, 'flock', swap_then_lock)
    assert discard_abandoned_scratch(tmp_path, PREFIX) == []
    assert (folder / 'new').read_bytes() == b'new'


def test_a_creator_that_loses_the_race_to_a_sweeper_starts_again(tmp_path, monkeypatch):
    """A sweeper that locks a new owner file first removes the folder; the creator makes another."""
    real_flock = fcntl.flock
    lost = []

    def sweep_first(fd, operation):
        if not lost:
            lost.append(sorted(tmp_path.glob(PREFIX + '*')))
            monkeypatch.setattr(scratch.fcntl, 'flock', real_flock)
            assert discard_abandoned_scratch(tmp_path, PREFIX) == lost[0]
        real_flock(fd, operation)

    monkeypatch.setattr(scratch.fcntl, 'flock', sweep_first)
    with OwnedScratch(tmp_path, PREFIX) as folder:
        assert folder.path not in lost[0] and folder.path.is_dir()
        assert discard_abandoned_scratch(tmp_path, PREFIX) == []


def test_an_interrupted_sweep_is_finished_by_the_next_one(tmp_path, monkeypatch):
    """The owner file goes last: a sweep killed while removing the contents leaves it for the next sweep."""
    folder = tmp_path / (PREFIX + 'partial')
    folder.mkdir(mode=0o700)
    (folder / SCRATCH_OWNER).write_bytes(b'')
    (folder / 'a').write_bytes(b'')
    real_unlink = Path.unlink

    def interrupted(self, missing_ok=False):
        if self.name == 'a':
            raise KeyboardInterrupt
        real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, 'unlink', interrupted)
    with pytest.raises(KeyboardInterrupt):
        discard_abandoned_scratch(tmp_path, PREFIX)
    monkeypatch.setattr(Path, 'unlink', real_unlink)
    assert (folder / SCRATCH_OWNER).is_file()
    assert discard_abandoned_scratch(tmp_path, PREFIX) == [folder]
    assert not folder.exists()


def test_process_exists():
    assert process_exists(os.getpid())
    child = subprocess.Popen([sys.executable, '-c', 'pass'])
    child.wait()
    assert not process_exists(child.pid)


@pytest.mark.parametrize('text, pid', [('1', 1), ('2147483647', 2**31 - 1), ('2147483648', None), ('0', None),
                                       ('\u0663', None), ('\u00b2', None), ('\u0661\u0662\u0663', None),
                                       ('', None), ('-1', None), ('+1', None), (' 1', None), ('1_0', None)])
def test_a_process_id_is_ascii_digits_within_pid_t(text, pid):
    """The one parse (R71-1): ``int`` takes ARABIC-INDIC THREE, signs, spaces and underscores, and ``str.isdigit``
    also takes SUPERSCRIPT TWO, which ``int`` refuses; only ASCII digits in 1..2**31-1 name a process."""
    assert parse_process_id(text) == pid


@pytest.mark.parametrize('pid', [0, -1, -2_000_000_000])
def test_an_id_of_zero_or_below_counts_as_running(pid):
    """``kill`` reads 0 and below as process groups; a missing group says nothing about one process (PE-1)."""
    assert process_exists(pid)


@pytest.mark.parametrize('pid', [2**31, 2**63, 10**30])
def test_an_id_too_large_for_kill_counts_as_running(pid):
    """An id ``kill`` cannot take is kept, not an exception that stops the caller's sweep (PE-1)."""
    assert process_exists(pid)


def test_a_process_of_another_user_counts_as_running():
    """``kill(pid, 0)`` refused (EPERM) is a process that exists (L3 review S6): launchd, pid 1."""
    assert os.getuid() != 0
    assert process_exists(1)


def test_a_folder_of_another_user_is_left_alone(tmp_path, monkeypatch):
    """Ownership is the owner's uid (L3 review S6): a private folder of another uid is not ours."""
    folder = tmp_path / (PREFIX + 'foreign')
    folder.mkdir(mode=0o700)
    (folder / SCRATCH_OWNER).write_bytes(b'')
    uid = os.getuid()
    monkeypatch.setattr(scratch.os, 'getuid', lambda: uid + 1)
    assert discard_abandoned_scratch(tmp_path, PREFIX) == []
    monkeypatch.setattr(scratch.os, 'getuid', lambda: uid)
    assert discard_abandoned_scratch(tmp_path, PREFIX) == [folder]


def _abandoned(tmp_path, name):
    folder = tmp_path / (PREFIX + name)
    folder.mkdir(mode=0o700)
    (folder / SCRATCH_OWNER).write_bytes(b'')
    (folder / 'a').write_bytes(b'')
    return folder


def test_a_failed_removal_is_reported_kept_and_the_sweep_goes_on(tmp_path, monkeypatch, caplog):
    """A removal error never fails the sweep's caller (L3 review S3); the folder waits for the next sweep.

    The report is two INFO records on the Sphinx-namespace logger (logging L3a, R1 dual-use rule; INFO by the
    Conductor's ruling on review S1), the first with the exception attached (owner 03:06: complete exception
    information).
    """
    stuck, other = _abandoned(tmp_path, '1-stuck'), _abandoned(tmp_path, '2-other')
    real_unlink = Path.unlink

    def refused(self, missing_ok=False):
        if self.parent == stuck and self.name == 'a':
            raise PermissionError(13, 'Permission denied', str(self))
        real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, 'unlink', refused)
    with caplog.at_level(logging.INFO, logger='sphinx.common.scratch'):
        assert discard_abandoned_scratch(tmp_path, PREFIX) == [other]
    records = [r for r in caplog.records if r.name == 'sphinx.common.scratch']
    assert [r.levelno for r in records] == [logging.INFO, logging.INFO], caplog.text
    kept, summary = records
    # The raw message, not getMessage(): once a Sphinx application has run in this worker, Sphinx's record
    # translator prefixes 'WARNING: ' to records of the sphinx namespace (its own semantics, kept by LR-1).
    assert str(stuck) in kept.msg % kept.args and isinstance(kept.exc_info[1], PermissionError)
    assert summary.msg % summary.args == '1 abandoned temporary folder(s) could not be removed'
    assert (stuck / SCRATCH_OWNER).is_file() and not other.exists()
    monkeypatch.setattr(Path, 'unlink', real_unlink)
    assert discard_abandoned_scratch(tmp_path, PREFIX) == [stuck]


def test_entries_removed_meanwhile_do_not_stop_the_sweep(tmp_path, monkeypatch):
    """An entry another process removed first (``FileNotFoundError``) is simply gone (L3 review S3)."""
    folder = _abandoned(tmp_path, 'raced')
    real_unlink = Path.unlink

    def raced(self, missing_ok=False):
        real_unlink(self, missing_ok=missing_ok)
        if self.name == 'a':
            raise FileNotFoundError(2, 'No such file or directory', str(self))

    monkeypatch.setattr(Path, 'unlink', raced)
    assert discard_abandoned_scratch(tmp_path, PREFIX) == [folder]
    assert not folder.exists()


_CONFIGURED_SWEEP = '''
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from common.process_logging import configure_process_logging
from common.scratch import SCRATCH_OWNER, discard_abandoned_scratch
configure_process_logging()
folder = Path(sys.argv[2]) / "{prefix}stuck"
folder.mkdir(mode=0o700)
(folder / SCRATCH_OWNER).write_bytes(b"")
(folder / "a").write_bytes(b"")
real_unlink = Path.unlink
def refused(self, missing_ok=False):
    if self.parent == folder and self.name == "a":
        raise PermissionError(13, "Permission denied", str(self))
    real_unlink(self, missing_ok=missing_ok)
Path.unlink = refused
assert discard_abandoned_scratch(sys.argv[2], "{prefix}") == []
'''


def test_in_a_configured_process_the_report_is_a_process_log_record_with_its_traceback(tmp_path):
    """Logging L3a: in a project process the Sphinx-namespace INFO records reach the process log (stderr) at the
    default level, with the exception's traceback, and stdout stays free for contract lines."""
    tools = ROOT / 'tools'
    result = subprocess.run([sys.executable, '-c', _CONFIGURED_SWEEP.format(prefix=PREFIX), str(tools), str(tmp_path)],
                            capture_output=True, text=True, timeout=60, check=False,
                            env={k: v for k, v in os.environ.items() if k != 'BF_VERBOSE'})
    assert result.returncode == 0, result.stderr
    assert result.stdout == ''
    lines = result.stderr.splitlines()
    reports = [line for line in lines if ' INFO MainProcess[' in line and ' sphinx.common.scratch: ' in line]
    assert len(reports) == 2, result.stderr
    assert 'Abandoned temporary folder kept, removal failed: ' in reports[0]
    assert reports[1].endswith('1 abandoned temporary folder(s) could not be removed')
    assert 'Traceback (most recent call last):' in lines and any(l.startswith('PermissionError: ') for l in lines)


_BUILD_FINISHED_SWEEP = '''
import os
from pathlib import Path

from common.scratch import SCRATCH_OWNER, discard_abandoned_scratch


def _sweep(app, exc):
    base = Path(os.environ['SWEEP_DIR'])
    folder = base / '{prefix}stuck'
    folder.mkdir(mode=0o700)
    (folder / SCRATCH_OWNER).write_bytes(b'')
    (folder / 'a').write_bytes(b'')
    os.chmod(folder, 0o500)   # the removal of 'a' fails with PermissionError
    try:
        assert discard_abandoned_scratch(base, '{prefix}') == []
    finally:
        os.chmod(folder, 0o700)


def setup(app):
    app.connect('build-finished', _sweep)
    return {{'parallel_read_safe': True}}
'''


def test_a_sweep_failure_inside_a_sphinx_build_never_fails_dash_w(tmp_path):
    """Review S1 (Conductor ruling): the report of a kept folder is INFO, so a sweep inside a Sphinx build (L3c-2 puts
    one in build-finished and in the search-index build) shows it at default verbosity and never fails ``-W``."""
    source, sweep = tmp_path / 'src', tmp_path / 'sweep'
    source.mkdir()
    sweep.mkdir()
    (source / 'conf.py').write_text(f'import sys\nsys.path[:0] = [{str(source)!r}, {str(ROOT / "tools")!r}]\n'
                                    "extensions = ['sweep_ext']\n", encoding='utf-8')
    (source / 'index.rst').write_text('Probe\n=====\n', encoding='utf-8')
    (source / 'sweep_ext.py').write_text(_BUILD_FINISHED_SWEEP.format(prefix=PREFIX), encoding='utf-8')
    result = subprocess.run([sys.executable, '-m', 'sphinx', '-W', '-b', 'html', str(source), str(tmp_path / 'out')],
                            capture_output=True, text=True, timeout=120, check=False,
                            env={**os.environ, 'SWEEP_DIR': str(sweep)})
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'Abandoned temporary folder kept, removal failed: ' in result.stdout, result.stdout
    assert '1 abandoned temporary folder(s) could not be removed' in result.stdout
    assert 'PermissionError' in result.stdout and 'WARNING' not in result.stdout + result.stderr
