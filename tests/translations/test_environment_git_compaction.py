"""In-session compaction keeps the pack count bounded and every pin readable."""

import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

import pytest

from translations.environment_git import SMALL_PACK_BYTES
from translations.git_commands import GIT_TIMEOUT_SECONDS
from test_environment_git import workspace
from test_environment_git_retention import _history, _pin_refs


pytestmark = pytest.mark.skipif(shutil.which('git') is None, reason='Git is required for the private store')


def _packs(store):
    return sorted((store.repo / 'objects' / 'pack').glob('pack-*.pack'))


def _all_pins_recover(store, pins):
    for pin in pins:
        store.verify_authoritative(pin)
        assert store.recover(pin['revision']).all_docs['one'] == pin['compiler']['generation'] + 1


def test_below_threshold_nothing_changes(tmp_path):
    store, native = workspace(tmp_path)
    pins = _history(store, native, 3)
    before = _packs(store)
    assert store.compact(minimum_packs=16) is None
    assert _packs(store) == before and _pin_refs(store) == {pin['revision'] for pin in pins}


def test_compaction_bounds_packs_and_keeps_every_pin(tmp_path):
    store, native = workspace(tmp_path)
    pins = _history(store, native, 20)
    report = store.compact(minimum_packs=16)
    assert report['packs_before'] == 21 and report['packs_after'] < 8
    assert (store.repo / 'objects' / 'pack' / 'multi-pack-index').is_file()
    assert _pin_refs(store) == {pin['revision'] for pin in pins}
    _all_pins_recover(store, pins)
    store._git('fsck', '--full', '--no-dangling')
    # Saves continue on the compacted store; startup retention still works.
    pin = pins[-1]
    for generation in range(21, 24):
        compiler = {'generation': generation}
        revision, _ = store.commit_authoritative(pin, None, {'one': generation + 1}, compiler=compiler, serving=None)
        pin = dict(revision=revision, compiler=compiler)
    store.verify_authoritative(pin)
    assert store.retain({pins[0]['revision']}, minimum_packs=1)['packs_after'] == 1
    store.verify_authoritative(pins[0])
    store.verify_authoritative(pin)


_KILL_GIT = '''
import os, signal, subprocess, sys, threading, time
from pathlib import Path
sys.path[:0] = sys.argv[1:3]
from test_environment_git import workspace
store, native = workspace(Path(sys.argv[3]))
original = subprocess.run
def run(command, *args, **kwargs):
    if 'repack' in command or 'pack-objects' in command:
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   env=kwargs.get('env'))
        pack = store.repo / 'objects' / 'pack'
        deadline = time.monotonic() + 10
        # Kill Git while it writes its temporary pack (or as soon as it starts).
        while time.monotonic() < deadline and not list(pack.glob('tmp_*')) and process.poll() is None:
            time.sleep(0.0005)
        process.send_signal(signal.SIGKILL)
        process.wait()
        os.kill(os.getpid(), signal.SIGKILL)
    return original(command, *args, **kwargs)
subprocess.run = run
store.compact(minimum_packs=1)
'''


def test_compaction_killed_during_git_repack_loses_nothing(tmp_path):
    store, native = workspace(tmp_path)
    pins = _history(store, native, 24)
    tests = Path(__file__).resolve().parents[1]
    paths = [str(tests / 'translations'), str(tests.parent / 'tools')]
    process = subprocess.run([sys.executable, '-B', '-c', _KILL_GIT, *paths, str(tmp_path)],
                             capture_output=True, text=True, timeout=60)
    assert process.returncode == -signal.SIGKILL, process.stdout + process.stderr
    _all_pins_recover(store, pins)
    store._git('fsck', '--full', '--no-dangling')
    # A temporary file as recent as a running writer's is left alone; once
    # older than any of our Git processes, the next compaction removes it.
    temporary = [path for path in (store.repo / 'objects' / 'pack').glob('tmp_*') if path.is_file()]
    old = time.time() - GIT_TIMEOUT_SECONDS - 1
    for path in temporary:
        os.utime(path, (old, old))
    report = store.compact(minimum_packs=1)
    assert report['temporary_files_removed'] == len(temporary)
    assert report['packs_after'] < 8
    assert not list((store.repo / 'objects' / 'pack').glob('tmp_*'))
    _all_pins_recover(store, pins)


def test_compaction_leaves_shared_snapshot_objects_alone(tmp_path):
    """Source and catalogue snapshots share the repository: loose objects and large packs stay as they are."""
    store, native = workspace(tmp_path)
    pins = _history(store, native, 4)
    large = os.urandom(3 << 20)
    packed = store._git('hash-object', '-w', '--stdin', data=large).stdout.decode().strip()
    store._git('repack', '-q', '-d')  # the loose blob above becomes a large pack of its own
    loose = store._git('hash-object', '-w', '--stdin', data=b'catalogue snapshot').stdout.decode().strip()
    big = [pack for pack in _packs(store) if pack.stat().st_size > SMALL_PACK_BYTES]
    for generation in range(5, 22):
        compiler = {'generation': generation}
        revision, _ = store.commit_authoritative(pins[-1], None, {'one': generation + 1}, compiler=compiler,
                                                 serving=None)
        pins.append(dict(revision=revision, compiler=compiler))
    report = store.compact(minimum_packs=16)
    assert report['packs_after'] <= len(big) + 1 and set(big) <= set(_packs(store))
    assert (store.repo / 'objects' / loose[:2] / loose[2:]).is_file()
    assert store._git('cat-file', 'blob', packed).stdout == large
    _all_pins_recover(store, pins)


def test_a_running_writers_temporary_pack_is_left_alone(tmp_path):
    store, native = workspace(tmp_path)
    _history(store, native, 2)
    fresh = store.repo / 'objects' / 'pack' / 'tmp_pack_writer'
    fresh.write_bytes(b'in progress')
    assert store.compact(minimum_packs=16) is None
    assert fresh.read_bytes() == b'in progress'
