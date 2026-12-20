"""Startup maintenance of the private environment store: every pin kept, refs packed, packs rewritten."""

import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import threading
import time

import pytest

from translations.environment_git import LEGACY_HEAD, LEGACY_PIN, EnvironmentGit, _stamp
from translations.git_commands import GIT_TIMEOUT_SECONDS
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


def _loose_pins(store):
    """Pin refs stored as loose files (one file each) rather than in ``packed-refs``."""
    folder = store.repo / store.ref_prefix
    return sorted(path.name for path in folder.glob('pin-*')) if folder.is_dir() else []


def _packed(store):
    """Refs listed in Git's ``packed-refs`` file."""
    packed = store.repo / 'packed-refs'
    lines = packed.read_text().splitlines() if packed.is_file() else []
    return {line.split()[1] for line in lines if line and line[0] not in '#^'}


def test_nothing_happens_below_the_thresholds(tmp_path):
    store, native = workspace(tmp_path)
    pins = _history(store, native, 3)
    packs = sorted((store.repo / 'objects' / 'pack').glob('pack-*.pack'))
    # The first startup packs the loose refs; it rewrites no pack below the pack threshold.
    report = store.retain({pins[0]['revision']}, minimum_packs=100)
    assert report['loose_refs_packed'] >= 3 and 'packs_after' not in report
    assert sorted((store.repo / 'objects' / 'pack').glob('pack-*.pack')) == packs
    # With every ref packed and few packs there is nothing to do.
    assert store.retain({pins[0]['revision']}, minimum_packs=100) is None
    assert _pin_refs(store) == {pin['revision'] for pin in pins}


def test_maintenance_keeps_every_pin_packs_refs_and_repacks(tmp_path):
    store, native = workspace(tmp_path)
    pins = _history(store, native, 6)
    protected = pins[1]
    report = store.retain({protected['revision']}, minimum_packs=1)
    assert report['pins'] == 6 and report['packs_before'] == 7 and report['packs_after'] == 1
    assert report['loose_refs_packed'] >= 6 and report['damaged_copies'] == 0
    assert report['temporary_files_removed'] == 0 and 'pins_dropped' not in report
    assert _pin_refs(store) == {pin['revision'] for pin in pins}
    # Every pin is in packed-refs, none is a loose file any longer, and each still verifies exactly.
    assert not _loose_pins(store)
    assert {store.ref_prefix + 'pin-' + pin['revision'] for pin in pins} <= _packed(store)
    for pin in pins:
        store.verify_authoritative(pin)
        assert store.recover(pin['revision']).all_docs['one'] == pin['compiler']['generation'] + 1
    store._git('fsck', '--full', '--no-dangling')
    # The maintenance owner rewrites the pack index with the packs (never a stale one).
    store._git('multi-pack-index', 'verify')
    # Saves continue on packed refs: a new pin is loose again until the next startup packs it.
    revision, _ = store.commit_authoritative(pins[-1], None, {'one': 30}, compiler={'generation': 29}, serving=None)
    assert _loose_pins(store) == ['pin-' + revision]
    assert store.retain({revision}, minimum_packs=100)['loose_refs_packed'] >= 1
    assert not _loose_pins(store)
    store.verify_authoritative(dict(revision=revision, compiler={'generation': 29}))


def test_unreachable_objects_are_removed(tmp_path):
    """Only objects no ref reaches are collected: a commit written by an interrupted transaction before
    any ref named it. A pinned side commit (a transaction whose receipt was never written) keeps its pin."""
    store, native = workspace(tmp_path)
    pins = _history(store, native, 2)
    receipt = pins[1]
    side, _ = store.commit_authoritative(receipt, None, {'one': 9}, compiler={'generation': 9}, serving=None)
    head, _ = store.commit_authoritative(receipt, None, {'one': 10}, compiler={'generation': 10}, serving=None)
    tree = store._git('rev-parse', head + '^{tree}').stdout.decode().strip()
    orphan = store._git('commit-tree', tree, '-p', head, '-m', 'interrupted').stdout.decode().strip()
    # Packed, as an interrupted save's own pack is (loose objects are left to Git's prune).
    store._git('pack-objects', '-q', str(store.repo / 'objects' / 'pack' / 'pack'), data=f'{orphan}\n'.encode())
    store._git('prune-packed', '-q')
    assert store._head() == head and side != head and _exists(store, orphan)
    report = store.retain({receipt['revision']}, minimum_packs=1)
    assert report['pins'] == 4
    assert _pin_refs(store) == {pins[0]['revision'], receipt['revision'], side, head}
    assert all(_exists(store, commit) for commit in (head, side, receipt['revision'], pins[0]['revision']))
    assert not _exists(store, orphan)
    store._git('fsck', '--full', '--no-dangling')


def test_completed_pins_off_head_survive_maintenance_after_a_receipt_rollback(tmp_path):
    """C5 inventory ``non-ancestor.md``: completed pins p1 -> p2 -> p3; the receipt is rolled back to p1
    (a restored build-root snapshot) and the next save commits from p1. p2 and p3 then leave HEAD's history
    and only their own pin refs keep them; startup maintenance and a forced repack must keep both."""
    store, native = workspace(tmp_path)
    p1, p2, p3 = _history(store, native, 3)
    after, _ = store.commit_authoritative(p1, None, {'one': 20}, compiler={'generation': 20}, serving=None)
    for pin in (p2, p3):
        is_ancestor = store._git('merge-base', '--is-ancestor', pin['revision'], after, check=False).returncode == 0
        assert not is_ancestor
    from translations import environment_authority
    environment_authority.retain(store, 'vi', {after})
    report = store.retain({after}, minimum_packs=1)
    assert report['packs_after'] == 1
    assert _pin_refs(store) >= {p1['revision'], p2['revision'], p3['revision'], after}
    for pin in (p1, p2, p3):
        assert _exists(store, pin['revision'])
        store.verify_authoritative(pin)
        assert store.recover(pin['revision']).all_docs['one'] == pin['compiler']['generation'] + 1
    store._git('fsck', '--full', '--no-dangling')


def test_refuses_to_maintain_with_an_unretained_protected_commit(tmp_path):
    store, native = workspace(tmp_path)
    pins = _history(store, native, 2)
    store._git('update-ref', '-d', store.ref_prefix + 'pin-' + pins[0]['revision'])
    loose = _loose_pins(store)
    with pytest.raises(ValueError, match='not retained'):
        store.retain({pins[0]['revision']}, minimum_packs=1)
    assert _loose_pins(store) == loose  # refused before any maintenance


_KILL = """
import os, signal, sys
from pathlib import Path
sys.path[:0] = sys.argv[1:3]
from test_environment_git import workspace
store, native = workspace(Path(sys.argv[3]))
boundary, protected = sys.argv[4], sys.argv[5]
def git_of(run, *args, **kwargs):
    step = ' '.join(args if args[0] == 'pack-refs' else args[:1])
    if boundary == 'before ' + step:
        os.kill(os.getpid(), signal.SIGKILL)
    value = run(*args, **kwargs)
    if boundary == 'after ' + step:
        os.kill(os.getpid(), signal.SIGKILL)
    return value
# The repository's maintenance owner packs the refs and repacks.
owner_run = store.store._git
store.store._git = lambda *args, **kwargs: git_of(owner_run, *args, **kwargs)
store.retain({protected}, minimum_packs=1)
"""


@pytest.mark.parametrize('boundary', ['after pack-refs --all --no-prune', 'before pack-refs --all',
                                      'after pack-refs --all', 'before repack', 'after repack'])
def test_interrupted_maintenance_keeps_every_pin(tmp_path, boundary):
    store, native = workspace(tmp_path)
    pins = _history(store, native, 4)
    tests = Path(__file__).resolve().parents[1]
    paths = [str(tests / 'translations'), str(tests.parent / 'tools')]
    process = subprocess.run([sys.executable, '-B', '-c', _KILL, *paths, str(tmp_path), boundary,
                              pins[0]['revision']], capture_output=True, text=True, timeout=60)
    assert process.returncode == -signal.SIGKILL, process.stdout + process.stderr
    assert _pin_refs(store) == {pin['revision'] for pin in pins}
    for pin in pins:
        store.verify_authoritative(pin)
        assert store.recover(pin['revision']).all_docs['one'] == pin['compiler']['generation'] + 1
    store._git('fsck', '--full', '--no-dangling')
    # A later startup completes the interrupted maintenance.
    assert store.retain({pins[0]['revision']}, minimum_packs=1)['packs_after'] == 1
    assert _pin_refs(store) == {pin['revision'] for pin in pins} and not _loose_pins(store)


def _left_lock(store, *, age):
    """A ``packed-refs.lock`` last written *age* seconds ago, as a killed Git process leaves it."""
    held = store.repo / 'packed-refs.lock'
    held.write_text('')
    stamp = time.time() - age
    os.utime(held, (stamp, stamp))
    return held


def test_a_packed_refs_lock_left_by_a_killed_process_is_removed(tmp_path):
    """Git refuses ``pack-refs`` and every deletion of a packed ref while ``packed-refs.lock`` exists. Under the
    exclusive repository lock, one older than any Git command of ours may run is debris. Since C5 L3 the one
    sweeper (``remove_stale_temporaries``, run first by ``retain``) removes it; ``pack_refs`` itself only skips
    while any lock is present (R49-1)."""
    store, native = workspace(tmp_path)
    pins = _history(store, native, 2)
    held = _left_lock(store, age=GIT_TIMEOUT_SECONDS + 60)
    loose = _loose_pins(store)
    assert store.store.pack_refs() == 0 and held.exists() and _loose_pins(store) == loose
    report = store.retain({pins[0]['revision']}, minimum_packs=100)
    assert report['loose_refs_packed'] >= 2 and report['temporary_files_removed'] == 1 and not held.exists()
    assert not _loose_pins(store) and _pin_refs(store) == {pin['revision'] for pin in pins}


def test_a_young_packed_refs_lock_skips_packing_without_failing(tmp_path):
    """A younger ``packed-refs.lock`` may belong to a live Git process (a Git child orphaned when only its
    Python parent was killed, or an outside command): it is left alone, and this start does not pack."""
    store, native = workspace(tmp_path)
    pins = _history(store, native, 2)
    held = _left_lock(store, age=5)
    loose = _loose_pins(store)
    assert store.store.remove_stale_temporaries() == 0 and store.store.pack_refs() == 0
    assert store.retain({pins[0]['revision']}, minimum_packs=100) is None
    assert held.exists() and _loose_pins(store) == loose
    for pin in pins:
        store.verify_authoritative(pin)


def test_packing_waits_for_writers_and_leaves_their_lock_alone(tmp_path):
    """Review L1-S1: removing a left ``packed-refs.lock`` is safe only under the exclusive repository lock.
    While a writer holds the shared lock (and Git's ``packed-refs.lock``, old as it may look), packing waits;
    when the writer has released both, packing proceeds."""
    store, native = workspace(tmp_path)
    pins = _history(store, native, 2)
    done = {}
    with store.store.locked():  # a writer of another language or session
        held = _left_lock(store, age=GIT_TIMEOUT_SECONDS + 60)
        worker = threading.Thread(target=lambda: done.update(packed=store.store.pack_refs()))
        worker.start()
        worker.join(1.0)
        assert worker.is_alive() and held.exists() and 'packed' not in done
        held.unlink()  # the writer's Git command finishes
    worker.join(30)
    assert not worker.is_alive() and done['packed'] >= 2
    assert not _loose_pins(store) and _pin_refs(store) == {pin['revision'] for pin in pins}


def test_files_that_are_not_refs_do_not_force_packing(tmp_path):
    """Review L1-N3: a stray file under ``refs/`` (``.DS_Store``) or a ref Git does not pack (symbolic) stays
    loose; it must not make every start take the exclusive lock and run ``pack-refs``."""
    store, native = workspace(tmp_path)
    pins = _history(store, native, 2)
    assert store.retain({pins[0]['revision']}, minimum_packs=100)['loose_refs_packed'] >= 2
    (store.repo / 'refs' / '.DS_Store').write_bytes(b'\0\1finder')
    (store.repo / 'refs' / 'heads' / 'pointer').write_text('ref: refs/heads/sources\n')
    assert store.retain({pins[0]['revision']}, minimum_packs=100) is None
    assert store.retain({pins[0]['revision']}, minimum_packs=100) is None


def test_temporary_pack_files_of_an_interrupted_repack_are_removed(tmp_path):
    """A repack killed while writing leaves a tmp_pack_* as large as the new pack;
    the next retention removes it (the soak measured up to 35 MB per store), by the
    one sweeper's age rule (C5 L3 review S5): a young one may be an orphaned Git
    child's, still writing, and is kept, also when the packs are rewritten."""
    store, native = workspace(tmp_path)
    pins = _history(store, native, 3)
    packs = store.repo / 'objects' / 'pack'
    pack = next(packs.glob('pack-*.pack'))
    old = time.time() - GIT_TIMEOUT_SECONDS - 60
    (packs / 'tmp_pack_X1').write_bytes(pack.read_bytes())
    (packs / 'tmp_idx_X1').write_bytes(b'partial')
    for name in ('tmp_pack_X1', 'tmp_idx_X1'):
        os.utime(packs / name, (old, old))
    young = packs / 'tmp_pack_Y1'
    young.write_bytes(b'still being written')
    report = store.retain({pins[0]['revision']}, minimum_packs=1)
    assert report['temporary_files_removed'] == 2 and report['packs_after'] == 1
    assert [path.name for path in packs.glob('tmp_*')] == [young.name]
    for pin in pins:
        store.verify_authoritative(pin)
    store._git('fsck', '--full', '--no-dangling')
    # Below the pack threshold retention still removes an old one and deletes no pin.
    (packs / 'tmp_pack_X2').write_bytes(b'partial')
    os.utime(packs / 'tmp_pack_X2', (old, old))
    report = store.retain({pins[0]['revision']}, minimum_packs=100)
    assert report['temporary_files_removed'] == 1 and report['pins'] == len(pins)
    assert [path.name for path in packs.glob('tmp_*')] == [young.name]
    assert _pin_refs(store) == {pin['revision'] for pin in pins}
    # A young one alone is no work: nothing is rewritten for it.
    assert store.retain({pins[0]['revision']}, minimum_packs=100) is None and young.exists()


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


def _fetch_legacy_without_rename(store, legacy):
    """Do the migration's fetch and stop before the rename (an interrupted migration)."""
    expected = store._migrated_names(store._refs(legacy, LEGACY_HEAD, LEGACY_PIN))
    for name, commit in expected.items():
        store._git('fetch', '--quiet', '--no-tags', str(legacy), commit, config=('protocol.file.allow=always',),
                   env={'GIT_ALLOW_PROTOCOL': 'file'})
        store._git('update-ref', name, commit)
    return expected


def test_an_interrupted_migration_resumes_when_both_histories_match(tmp_path):
    store, native = workspace(tmp_path)
    pins = _history(store, native, 3)
    head = store._head()
    legacy = _make_legacy_store(store)
    expected = _fetch_legacy_without_rename(store, legacy)
    assert legacy.is_dir() and store._refs(store.repo, store.head_ref, store.ref_prefix) == expected
    reopened = EnvironmentGit(store.parent, tmp_path / 'checkout', tmp_path / 'checkout' / 'build', 'vi')
    reopened.verify_authoritative(pins[-1])  # opening the store resumes the migration
    assert reopened._head() == head and _pin_refs(reopened) == {pin['revision'] for pin in pins}
    assert not legacy.exists() and len(list(legacy.parent.glob('.vi.git.migrated-*'))) == 1


def test_an_interrupted_migration_with_differing_histories_is_refused(tmp_path):
    store, native = workspace(tmp_path)
    pins = _history(store, native, 3)
    legacy = _make_legacy_store(store)
    _fetch_legacy_without_rename(store, legacy)
    # The single repository's HEAD moved on after the interruption: never choose one.
    store._git('update-ref', store.head_ref, pins[0]['revision'])
    with pytest.raises(ValueError, match='differ'):
        store.bootstrap(native)
    assert legacy.is_dir() and not list(legacy.parent.glob('.vi.git.migrated-*'))


def _two_languages(tmp_path):
    """French then Vietnamese environment histories and a source snapshot in one repository."""
    french, french_native = workspace(tmp_path, language='fr')
    french_native.write_bytes(french_native.read_bytes() + b'fr')
    french_pins = _history(french, french_native, 2)
    (tmp_path / 'checkout' / 'page.rst').write_text('Page\n', encoding='utf-8')
    source, _ = french.store.record('fr', ['page.rst'])
    store, native = workspace(tmp_path)
    packs = store.repo / 'objects' / 'pack'
    before = set(packs.glob('pack-*.pack'))
    _history(store, native, 2)
    return store, native, french, french_pins, source, set(packs.glob('pack-*.pack')) - before


def test_corruption_in_one_language_keeps_the_other_histories(tmp_path):
    store, native, french, french_pins, source, vietnamese_packs = _two_languages(tmp_path)
    french_head = french._head()
    for pack in vietnamese_packs:
        pack.chmod(0o600)
        with pack.open('r+b') as stream:
            stream.truncate(17)
    reopened = EnvironmentGit(store.parent, tmp_path / 'checkout', tmp_path / 'checkout' / 'build', 'vi')
    baseline, size = reopened.bootstrap(native, repair=True)
    assert size and reopened._head() == baseline
    # The damaged repository is kept aside; the French history and the source snapshot validated and remain.
    assert len(list(store.checkout_dir.glob('.mihr.git.damaged-*'))) == 1
    french = EnvironmentGit(store.parent, tmp_path / 'checkout', tmp_path / 'checkout' / 'build', 'fr')
    assert french._head() == french_head
    french.verify_authoritative(french_pins[-1])
    assert french.store.state('fr')[0] == source
    assert french._git('fsck', '--full', '--no-dangling', check=False).returncode == 0


def test_an_unreadable_language_history_is_set_aside_without_touching_the_repository(tmp_path):
    store, native, french, french_pins, source, _ = _two_languages(tmp_path)
    french_head = french._head()
    # A valid object that is not an environment commit: the repository validates, the history does not.
    store._git('update-ref', store.head_ref, source)
    baseline, _ = store.bootstrap(native, repair=True)
    assert store._head() == baseline and baseline != source
    assert not list(store.checkout_dir.glob('.mihr.git.damaged-*'))
    aside = store._git('for-each-ref', '--format=%(objectname)', 'refs/damaged/').stdout.decode().split()
    assert source in aside
    assert french._head() == french_head
    french.verify_authoritative(french_pins[-1])


def test_startup_retention_keeps_every_completed_pin(tmp_path):
    """Owner 2026-12-19 23:25: a LiveHTML start deletes no completed receipt pin, however many there are.

    More pins than the former 64-pin window all survive the startup path
    (``environment_authority.retain``), which packs their refs, and a forced
    repack, and stay readable.
    """
    from translations import environment_authority
    store, native = workspace(tmp_path)
    pins = _history(store, native, 70)
    environment_authority.retain(store, 'vi', {pins[-1]['revision']})
    assert _pin_refs(store) == {pin['revision'] for pin in pins}
    assert not _loose_pins(store)  # the startup packed every pin ref
    report = store.retain({pins[-1]['revision']}, minimum_packs=1)
    assert report['pins'] == 70 and report['packs_after'] == 1
    assert _pin_refs(store) == {pin['revision'] for pin in pins}
    for pin in (pins[0], pins[35], pins[-1]):
        store.verify_authoritative(pin)
