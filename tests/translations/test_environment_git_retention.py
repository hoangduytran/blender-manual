"""Bounded retention of receipt pins and packs in the private environment store."""

from pathlib import Path
import shutil
import signal
import subprocess
import sys

import pytest

from translations.environment_git import LEGACY_HEAD, LEGACY_PIN, EnvironmentGit, _stamp
from test_environment_git import workspace


pytestmark = pytest.mark.skipif(shutil.which('git') is None, reason='Git is required for the private store')


def _history(store, native, saves):
    """Bootstrap, then commit *saves* authoritative generations; return their pins."""
    store.bootstrap(native)
    pins, pin = [], None
    for generation in range(1, saves + 1):
        compiler = {'generation': generation}
        revision, _ = store.commit_authoritative(pin, _stamp(native) if pin is None else None,
                                                 {'one': generation + 1}, compiler=compiler, serving=None)
        pin = dict(revision=revision, compiler=compiler)
        pins.append(pin)
    return pins


def _pin_refs(store):
    listed = store._git('for-each-ref', '--format=%(objectname)', 'refs/mihr/').stdout.decode().split()
    return set(listed)


def _exists(store, revision):
    return store._git('cat-file', '-e', revision + '^{commit}', check=False).returncode == 0


def test_nothing_happens_below_the_thresholds(tmp_path):
    store, native = workspace(tmp_path)
    pins = _history(store, native, 3)
    packs = sorted((store.repo / 'objects' / 'pack').glob('pack-*.pack'))
    assert store.retain({pins[0]['revision']}, keep=8, minimum_packs=100) is None
    assert sorted((store.repo / 'objects' / 'pack').glob('pack-*.pack')) == packs
    assert _pin_refs(store) == {pin['revision'] for pin in pins}


def test_keeps_newest_pins_protected_receipt_and_head(tmp_path):
    store, native = workspace(tmp_path)
    pins = _history(store, native, 6)
    protected = pins[1]
    report = store.retain({protected['revision']}, keep=2, minimum_packs=1000)
    assert report == dict(pins_before=6, pins_dropped=3, packs_before=7, packs_after=1, damaged_copies=0,
                       temporary_files_removed=0)
    kept = {protected['revision'], pins[-1]['revision'], pins[-2]['revision']}
    assert _pin_refs(store) == kept
    for pin in pins:
        if pin['revision'] in kept:
            store.verify_authoritative(pin)
            assert store.recover(pin['revision']).all_docs['one'] == pin['compiler']['generation'] + 1
        else:
            with pytest.raises(RuntimeError):
                store.verify_authoritative(pin)
    # Dropped commits that are still ancestors of kept pins stay readable;
    # the oldest dropped one is reachable only through history.
    assert all(_exists(store, pin['revision']) for pin in pins)
    store._git('fsck', '--full', '--no-dangling')
    # The maintenance owner rewrites the pack index with the packs (never a stale one).
    store._git('multi-pack-index', 'verify')


def test_unreachable_side_commits_are_removed(tmp_path):
    store, native = workspace(tmp_path)
    pins = _history(store, native, 2)
    receipt = pins[1]
    # A transaction that committed but never reached the receipt leaves a
    # pinned commit; the next save again starts from the receipt pin.
    side, _ = store.commit_authoritative(receipt, None, {'one': 9}, compiler={'generation': 9}, serving=None)
    head, _ = store.commit_authoritative(receipt, None, {'one': 10}, compiler={'generation': 10}, serving=None)
    assert store._head() == head and side != head
    report = store.retain({receipt['revision']}, keep=0, minimum_packs=1)
    assert report['pins_before'] == 4 and report['pins_dropped'] == 3
    assert _pin_refs(store) == {receipt['revision']}
    assert _exists(store, head) and _exists(store, receipt['revision']) and _exists(store, pins[0]['revision'])
    assert not _exists(store, side)
    store._git('fsck', '--full', '--no-dangling')


def test_refuses_to_drop_an_unretained_protected_commit(tmp_path):
    store, native = workspace(tmp_path)
    pins = _history(store, native, 2)
    store._git('update-ref', '-d', store.ref_prefix + 'pin-' + pins[0]['revision'])
    with pytest.raises(ValueError, match='not retained'):
        store.retain({pins[0]['revision']}, keep=0, minimum_packs=1)


_KILL = '''
import os, signal, sys
from pathlib import Path
sys.path[:0] = sys.argv[1:3]
from test_environment_git import workspace
from translations import environment_git
store, native = workspace(Path(sys.argv[3]))
boundary, protected = sys.argv[4], sys.argv[5]
def git_of(run, *args, **kwargs):
    selected = (boundary == 'before-repack' and args[0] == 'repack'
                or boundary == 'after-ref-delete' and args[0] == 'update-ref' and '-d' in args)
    if selected and boundary == 'before-repack':
        os.kill(os.getpid(), signal.SIGKILL)
    value = run(*args, **kwargs)
    if selected or (boundary == 'after-repack' and args[0] == 'repack'):
        os.kill(os.getpid(), signal.SIGKILL)
    return value
run = store._git
def git(*args, **kwargs):
    return git_of(run, *args, **kwargs)
# Retention retires the refs; the repository's maintenance owner repacks.
store._git = git
owner_run = store.store._git
store.store._git = lambda *args, **kwargs: git_of(owner_run, *args, **kwargs)
store.retain({protected}, keep=1, minimum_packs=1)
'''


@pytest.mark.parametrize('boundary', ['after-ref-delete', 'before-repack', 'after-repack'])
def test_interrupted_retention_keeps_the_protected_and_newest_commits(tmp_path, boundary):
    store, native = workspace(tmp_path)
    pins = _history(store, native, 4)
    tests = Path(__file__).resolve().parents[1]
    paths = [str(tests / 'translations'), str(tests.parent / 'tools')]
    process = subprocess.run([sys.executable, '-B', '-c', _KILL, *paths, str(tmp_path), boundary,
                              pins[0]['revision']], capture_output=True, text=True, timeout=60)
    assert process.returncode == -signal.SIGKILL, process.stdout + process.stderr
    for pin in (pins[0], pins[-1]):
        store.verify_authoritative(pin)
        assert store.recover(pin['revision']).all_docs['one'] == pin['compiler']['generation'] + 1
    store._git('fsck', '--full', '--no-dangling')
    # A later startup completes the interrupted retention.
    assert store.retain({pins[0]['revision']}, keep=1, minimum_packs=1)['packs_after'] == 1
    assert _pin_refs(store) == {pins[0]['revision'], pins[-1]['revision']}


def test_temporary_pack_files_of_an_interrupted_repack_are_removed(tmp_path):
    """A repack killed while writing leaves a tmp_pack_* as large as the new pack;
    the next retention removes it (the soak measured up to 35 MB per store)."""
    store, native = workspace(tmp_path)
    pins = _history(store, native, 3)
    packs = store.repo / 'objects' / 'pack'
    pack = next(packs.glob('pack-*.pack'))
    (packs / 'tmp_pack_X1').write_bytes(pack.read_bytes())
    (packs / 'tmp_idx_X1').write_bytes(b'partial')
    report = store.retain({pins[0]['revision']}, keep=8, minimum_packs=1)
    assert report['temporary_files_removed'] == 2
    assert not list(packs.glob('tmp_*'))
    for pin in pins:
        store.verify_authoritative(pin)
    store._git('fsck', '--full', '--no-dangling')
    # Below the thresholds retention still removes them and retires no pin.
    (packs / 'tmp_pack_X2').write_bytes(b'partial')
    report = store.retain({pins[0]['revision']}, keep=8, minimum_packs=100)
    assert report['temporary_files_removed'] == 1 and report['pins_dropped'] == 0
    assert not list(packs.glob('tmp_*')) and _pin_refs(store) == {pin['revision'] for pin in pins}


def _make_legacy_store(store):
    """Move *store*'s history into the earlier per-language layout (``<build dir>/<lang>.git``)."""
    legacy = store.legacy
    subprocess.run(['git', 'init', '-q', '--bare', '--template=', str(legacy)], check=True)
    refs = store._git('for-each-ref', '--format=%(refname)', store.ref_prefix, store.head_ref).stdout.decode().split()
    mapping = [f'{ref}:{LEGACY_HEAD}' if ref == store.head_ref
               else f'{ref}:{LEGACY_PIN.removesuffix("pin-")}{ref[len(store.ref_prefix):]}' for ref in refs]
    subprocess.run(['git', '--git-dir', str(legacy), '-c', 'protocol.file.allow=always', 'fetch', '-q',
                    str(store.repo), *mapping], check=True)
    for ref in refs:
        store._git('update-ref', '-d', ref)
    return legacy


def test_a_per_language_store_migrates_into_the_single_repository(tmp_path):
    store, native = workspace(tmp_path)
    pins = _history(store, native, 3)
    head = store._head()
    legacy = _make_legacy_store(store)
    assert store._git('show-ref', '--exists', store.head_ref, check=False).returncode == 2
    # A new process opens the store: the history moves in, the old store is kept aside.
    reopened = EnvironmentGit(store.parent, tmp_path / 'checkout', tmp_path / 'checkout' / 'build', 'vi')
    reopened.verify_authoritative(pins[-1])
    assert reopened._head() == head
    assert _pin_refs(reopened) == {pin['revision'] for pin in pins}
    assert not legacy.exists() and len(list(legacy.parent.glob('.vi.git.migrated-*'))) == 1
    # Receipts keep naming the same commits; a second open does nothing.
    reopened.verify_authoritative(pins[0])
    assert EnvironmentGit(store.parent, tmp_path / 'checkout', tmp_path / 'checkout' / 'build', 'vi')._head() == head


def test_migration_refuses_two_histories_for_one_store(tmp_path):
    store, native = workspace(tmp_path)
    _history(store, native, 1)
    legacy = _make_legacy_store(store)
    store.bootstrap(native)  # migrates
    subprocess.run(['git', 'init', '-q', '--bare', '--template=', str(legacy)], check=True)
    with pytest.raises(ValueError, match='Both'):
        store.bootstrap(native)
