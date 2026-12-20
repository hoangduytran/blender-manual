"""What a killed save leaves in the private MIHR home is removed at startup, by ownership and liveness (CP8 C5 L3).

Staging refs and pack-edge folders live only inside the shared repository lock, so the exclusive lock proves
them abandoned. Git lock files also need the age rule (an orphaned Git child may hold one). Index copies outlive
every lock, so their creator's process id decides.
"""

import json
import multiprocessing
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import threading
import time

import pytest

from translations.environment_git import ENVIRONMENT_PACK_PREFIX, STAGING
from translations.git_commands import GIT_TIMEOUT_SECONDS
from test_environment_git import workspace
from test_environment_git_retention import _history, _pin_refs


pytestmark = pytest.mark.skipif(shutil.which('git') is None, reason='Git is required for the private store')

_OLD = GIT_TIMEOUT_SECONDS + 60

# A save killed after fast-import wrote its staging ref, before the save's own clean-up.
_KILL_SAVE = '''
import json, os, signal, sys
from pathlib import Path
sys.path[:0] = sys.argv[1:3]
from test_environment_git import workspace
store, native = workspace(Path(sys.argv[3]))
def killed(*args, **kwargs):
    os.kill(os.getpid(), signal.SIGKILL)
store._publish = killed
store.commit_authoritative(json.loads(sys.argv[4]), None, {'one': 99}, compiler={'generation': 99}, serving=None)
'''


def _staging(store):
    listed = store._git('for-each-ref', '--format=%(refname)', store.ref_prefix).stdout.decode().split()
    return [name for name in listed if name.startswith(store.ref_prefix + STAGING)]


def _aged(path, age):
    stamp = time.time() - age
    os.utime(path, (stamp, stamp))
    return path


def _killed_save(tmp_path, pin):
    tests = Path(__file__).resolve().parents[1]
    paths = [str(tests / 'translations'), str(tests.parent / 'tools')]
    process = subprocess.run([sys.executable, '-B', '-c', _KILL_SAVE, *paths, str(tmp_path), json.dumps(pin)],
                             capture_output=True, text=True, timeout=60)
    assert process.returncode == -signal.SIGKILL, process.stdout + process.stderr


def test_a_save_killed_mid_commit_leaves_state_that_the_next_startup_removes(tmp_path):
    store, native = workspace(tmp_path)
    pins = _history(store, native, 2)
    _killed_save(tmp_path, pins[-1])
    assert len(_staging(store)) == 1 and list(store.build_dir.glob(ENVIRONMENT_PACK_PREFIX + '*'))
    report = store.retain({pins[0]['revision']}, minimum_packs=100)
    assert report['abandoned_removed'] == 2
    assert not _staging(store) and not list(store.build_dir.glob(ENVIRONMENT_PACK_PREFIX + '*'))
    assert {pin['revision'] for pin in pins} <= _pin_refs(store)
    for pin in pins:
        store.verify_authoritative(pin)
    store._git('fsck', '--full', '--no-dangling')
    assert store.retain({pins[0]['revision']}, minimum_packs=100) is None


def test_a_packed_staging_ref_is_removed_too(tmp_path):
    """L1 packs every ref at startup, so a staging ref may already be in packed-refs."""
    store, native = workspace(tmp_path)
    pins = _history(store, native, 2)
    store._git('update-ref', store.ref_prefix + STAGING + 'x', pins[0]['revision'])
    store.store._git('pack-refs', '--all')
    assert store.retain({pins[0]['revision']}, minimum_packs=100)['abandoned_removed'] == 1
    assert not _staging(store)


def test_removal_waits_for_a_running_save_of_another_language(tmp_path):
    """A save holds the shared repository lock while its pack-edge folder exists. The folder is in the
    build's folder that every language shares, so startup waits for the exclusive lock and then finds nothing."""
    store, native = workspace(tmp_path)
    pins = _history(store, native, 2)
    other, _ = workspace(tmp_path, language='fr')
    done = {}
    with other._locked():   # fr is saving
        live = other.build_dir / (ENVIRONMENT_PACK_PREFIX + 'live')
        live.mkdir()
        worker = threading.Thread(target=lambda: done.update(report=store.retain({pins[0]['revision']})))
        worker.start()
        worker.join(1.0)
        assert worker.is_alive() and live.is_dir()
        live.rmdir()   # the save completes
    worker.join(30)
    assert not worker.is_alive() and done['report']['abandoned_removed'] == 0


def test_ref_lock_files_follow_the_age_rule(tmp_path):
    store, native = workspace(tmp_path)
    pins = _history(store, native, 2)
    folder = store.repo / store.ref_prefix
    old = folder / 'HEAD.lock'   # left by a killed update-ref of this language's HEAD
    old.write_text('')
    _aged(old, _OLD)
    young = folder / 'other.lock'
    young.write_text('')
    report = store.retain({pins[0]['revision']}, minimum_packs=100)
    assert report['temporary_files_removed'] == 1
    assert not old.exists() and young.exists()
    # Counted also when the startup rewrites the packs (which reports its own temporaries).
    old.write_text('')
    _aged(old, _OLD)
    assert store.retain({pins[0]['revision']}, minimum_packs=1)['temporary_files_removed'] == 1
    assert not old.exists() and young.exists()


def test_index_copies_of_dead_processes_are_removed_and_others_kept(tmp_path):
    store, native = workspace(tmp_path)
    pins = _history(store, native, 2)
    repo = store.store
    child = subprocess.Popen([sys.executable, '-c', 'pass'])
    child.wait()
    dead = repo.indexes / f'.vi.{child.pid}-abc.idx'
    live = repo.indexes / f'.vi.{os.getpid()}-abc.idx'
    legacy = repo.indexes / '.vi.abc123.idx'
    unknowable = repo.indexes / f'.vi.{2**63}-abc.idx'   # too large for kill: kept, and the sweep goes on (PE-1)
    for path in (dead, live, legacy, unknowable):
        path.write_bytes(b'DIRC')
    staged = repo._index_copy(b'DIRC', 'vi')
    assert f'.vi.{os.getpid()}-' in staged.name
    report = store.retain({pins[0]['revision']}, minimum_packs=100)
    assert report['temporary_files_removed'] == 1
    assert not dead.exists() and live.exists() and legacy.exists() and staged.exists() and unknowable.exists()


def test_a_killed_repository_creation_stage_is_removed(tmp_path):
    store, native = workspace(tmp_path)
    pins = _history(store, native, 2)
    stage = store.store.home / '.mihr-init-x'
    (stage / 'mihr.git').mkdir(parents=True)
    assert store.retain({pins[0]['revision']}, minimum_packs=100)['temporary_files_removed'] == 1
    assert not stage.exists()


def _retain(args):
    """One language's startup retention, in its own process."""
    tmp, language, protected = args
    sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).resolve().parents[2] / 'tools')]
    from test_environment_git import workspace as open_workspace
    store, _ = open_workspace(Path(tmp), language=language)
    return (store.retain({protected} if protected else ()) or {}).get('abandoned_removed', 0)


def test_two_languages_starting_together_remove_each_abandoned_item_once(tmp_path):
    """vi's staging ref is vi's; the save's pack-edge folder is in the build's folder shared by both."""
    store, native = workspace(tmp_path)
    pins = _history(store, native, 2)
    _killed_save(tmp_path, pins[-1])
    with multiprocessing.get_context('spawn').Pool(2) as pool:
        removed = pool.map(_retain, [(str(tmp_path), 'vi', pins[0]['revision']), (str(tmp_path), 'fr', None)])
    assert sum(removed) == 2 and removed[0] >= 1
    assert not _staging(store) and not list(store.build_dir.glob(ENVIRONMENT_PACK_PREFIX + '*'))
    assert {pin['revision'] for pin in pins} <= _pin_refs(store)
    store._git('fsck', '--full', '--no-dangling')


def test_only_regular_files_are_git_temporaries(tmp_path):
    """Git's temporary packs and lock files are regular files (L3 review N5): an old folder named like a
    temporary pack, and an old link named like a ref lock, are not removed (nor is what the link names)."""
    store, native = workspace(tmp_path)
    pins = _history(store, native, 2)
    folder = store.store.packs / 'tmp_folder'
    folder.mkdir()
    (folder / 'inside').write_text('')
    _aged(folder, _OLD)
    target = tmp_path / 'outside'
    target.write_text('kept')
    _aged(target, _OLD)
    link = store.repo / store.ref_prefix / 'link.lock'
    link.symlink_to(target)
    stamp = time.time() - _OLD
    os.utime(link, (stamp, stamp), follow_symlinks=False)
    assert not {folder, link} & set(store.store.stale_temporaries())
    assert store.retain({pins[0]['revision']}, minimum_packs=100)['temporary_files_removed'] == 0
    assert (folder / 'inside').is_file() and link.is_symlink() and target.read_text() == 'kept'


def test_a_failed_removal_never_fails_startup_retention(tmp_path, monkeypatch, capsys):
    """Removal errors are reported and the item is kept for the next startup (L3 review S3);
    an item removed meanwhile by its own process is skipped, not counted."""
    from translations import environment_git, mihr_repository

    store, native = workspace(tmp_path)
    pins = _history(store, native, 2)
    _killed_save(tmp_path, pins[-1])
    folder = store.repo / store.ref_prefix
    stuck = folder / 'HEAD.lock'
    stuck.write_text('')
    _aged(stuck, _OLD)
    gone = folder / 'gone.lock'
    gone.write_text('')
    _aged(gone, _OLD)
    edge = next(store.build_dir.glob(ENVIRONMENT_PACK_PREFIX + '*'))
    real_unlink, real_rmtree = Path.unlink, shutil.rmtree

    def unlink(self, missing_ok=False):
        if self == stuck:
            raise PermissionError(13, 'Permission denied', str(self))
        if self == gone:
            real_unlink(self)
            raise FileNotFoundError(2, 'No such file or directory', str(self))
        return real_unlink(self, missing_ok=missing_ok)

    def rmtree(path, *args, **kwargs):
        if Path(path) == edge:
            raise PermissionError(13, 'Permission denied', str(path))
        return real_rmtree(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'unlink', unlink)
    monkeypatch.setattr(mihr_repository.shutil, 'rmtree', rmtree)
    monkeypatch.setattr(environment_git.shutil, 'rmtree', rmtree)
    report = store.retain({pins[0]['revision']}, minimum_packs=100)
    assert report['temporary_files_removed'] == 0 and report['abandoned_removed'] == 1   # the staging ref
    output = capsys.readouterr().out
    assert str(stuck) in output and str(edge) in output and str(gone) not in output
    assert stuck.is_file() and edge.is_dir() and not gone.exists()
    monkeypatch.undo()
    report = store.retain({pins[0]['revision']}, minimum_packs=100)
    assert report['temporary_files_removed'] == 1 and report['abandoned_removed'] == 1
    assert not stuck.exists() and not edge.exists()
    for pin in pins:
        store.verify_authoritative(pin)
