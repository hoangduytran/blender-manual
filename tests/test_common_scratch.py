"""Abandoned temporary folders are removed by ownership and liveness, never by age or name (CP8 C5 L3)."""

import fcntl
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
from common.scratch import SCRATCH_OWNER, OwnedScratch, discard_abandoned_scratch, process_exists  # noqa: E402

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


def test_a_failed_removal_is_reported_kept_and_the_sweep_goes_on(tmp_path, monkeypatch, capsys):
    """A removal error never fails the sweep's caller (L3 review S3); the folder waits for the next sweep."""
    stuck, other = _abandoned(tmp_path, '1-stuck'), _abandoned(tmp_path, '2-other')
    real_unlink = Path.unlink

    def refused(self, missing_ok=False):
        if self.parent == stuck and self.name == 'a':
            raise PermissionError(13, 'Permission denied', str(self))
        real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, 'unlink', refused)
    assert discard_abandoned_scratch(tmp_path, PREFIX) == [other]
    error = capsys.readouterr().err
    assert str(stuck) in error and '1 abandoned temporary folder(s) could not be removed' in error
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
