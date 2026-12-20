"""Startup policy when the private Git environment store cannot be used, and the store's upkeep."""

import json
from pathlib import Path
import shutil
from types import SimpleNamespace

import pytest

from common.constants import ENVIRONMENT_PICKLE
from translations import environment_authority as authority
from translations.compiler_keys import RECEIPT_PIN
from translations.compiler_receipt import receipt_path
from translations.environment_authority import (
    BOOTSTRAP_REMEDY, EnvironmentGitStartupError, report_bootstrap_failure)
from translations.environment_git import EnvironmentGit, native_signature
from test_environment_git import workspace


def _config(authoritative):
    return SimpleNamespace(environment_git=True, environment_git_authoritative=authoritative)


def test_authoritative_startup_refuses_unusable_storage_with_a_remedy():
    cause = ValueError('missing pinned pack')
    with pytest.raises(EnvironmentGitStartupError) as raised:
        report_bootstrap_failure(_config(True), 'vi', cause, startup=True)
    assert raised.value.__cause__ is cause
    assert 'vi' in str(raised.value) and 'missing pinned pack' in str(raised.value)
    assert BOOTSTRAP_REMEDY in str(raised.value)


# The report is one stdout line, "<LEVEL>: <message>", a contract that tests/conductor/soak.py:431 reads
# ('environment Git unavailable' in the log); there is no stderr copy (C5 logging L3f, ruling (b) on LOG-2).
def test_authoritative_failure_after_startup_is_one_error_line_on_stdout(capsys):
    report_bootstrap_failure(_config(True), 'fr', OSError('disk full'), startup=False)
    out, err = capsys.readouterr()
    assert out == 'ERROR: LiveHTML environment Git unavailable for fr: disk full\n'
    assert err == ''


@pytest.mark.parametrize('startup', [True, False])
def test_mirror_mode_only_warns_in_one_line_on_stdout(capsys, startup):
    report_bootstrap_failure(_config(False), 'vi', RuntimeError('fast-import failed'), startup=startup)
    out, err = capsys.readouterr()
    assert out == 'WARNING: LiveHTML environment Git unavailable for vi: fast-import failed\n'
    assert err == ''
    assert 'environment Git unavailable' in out  # the soak's reading (soak.py:431)


# ---------------------------------------------------------------- upkeep (CP8 C4c, plan §4 test 11)
# environment_authority.bootstrap/retain/compact, moved from the watcher's run_live closures.
_git_required = pytest.mark.skipif(shutil.which('git') is None, reason='Git is required for the private store')
# Receipts written by 5ea90b0e2 (test_mihr_edit_pins test 12): the compiler identity of their generation.
_RECEIPTS = Path(__file__).resolve().parent / 'data' / 'edit_pin_receipts_5ea90b0e2'


def _upkeep_config(tmp_path, *, authoritative):
    """A session configuration whose 'vi' environment store and native pickle live under *tmp_path*."""
    store, native = workspace(tmp_path)  # the checkout and build root workspace() names
    checkout = tmp_path / 'checkout'
    build_root = checkout / 'build'
    doctrees = build_root / 'doctrees' / 'vi'
    doctrees.mkdir(parents=True)
    native.rename(doctrees / ENVIRONMENT_PICKLE)
    record = SimpleNamespace(doctree_dir=doctrees)
    config = SimpleNamespace(path_for_private_git_livehtml=tmp_path / 'external', project_root=checkout,
                             build_root=build_root, environment_git=True,
                             environment_git_authoritative=authoritative, for_language=lambda code: record)
    return config, store, doctrees / ENVIRONMENT_PICKLE


@_git_required
def test_a_baseline_is_prepared_once_then_reused(tmp_path, capsys):
    config, store, _ = _upkeep_config(tmp_path, authoritative=False)
    authority.bootstrap(config, 'vi', None, startup=False)
    authority.bootstrap(config, 'vi', None, startup=False)
    out = capsys.readouterr().out
    first = store._head()
    assert f'LiveHTML environment Git prepared vi {first}' in out
    assert f'LiveHTML environment Git reused vi {first} (0 bytes' in out


@_git_required
@pytest.mark.parametrize('authoritative', [True, False])
def test_only_authoritative_mode_repairs_an_unreadable_store(tmp_path, capsys, authoritative):
    config, store, _ = _upkeep_config(tmp_path, authoritative=authoritative)
    authority.bootstrap(config, 'vi', None, startup=False)
    (store.repo / store.head_ref).write_text('corrupt\n')
    capsys.readouterr()
    authority.bootstrap(config, 'vi', None, startup=False)
    out, err = capsys.readouterr()
    if authoritative:
        assert 'LiveHTML environment Git prepared vi' in out and not err
    else:
        assert out.startswith('WARNING: LiveHTML environment Git unavailable for vi') and not err
        assert (store.repo / store.head_ref).read_text() == 'corrupt\n'


@_git_required
@pytest.mark.parametrize('authoritative, startup', [(True, True), (True, False), (False, True)])
def test_a_failed_bootstrap_stops_only_an_authoritative_startup(tmp_path, capsys, authoritative, startup):
    config, _, native = _upkeep_config(tmp_path, authoritative=authoritative)
    native.unlink()  # neither a baseline nor a repair can be made
    if authoritative and startup:
        with pytest.raises(EnvironmentGitStartupError, match='vi'):
            authority.bootstrap(config, 'vi', None, startup=startup)
        return
    authority.bootstrap(config, 'vi', None, startup=startup)
    level = 'ERROR' if authoritative else 'WARNING'
    out, err = capsys.readouterr()
    assert out.startswith(f'{level}: LiveHTML environment Git unavailable for vi') and not err


@_git_required
def test_startup_retention_keeps_the_base_of_an_edit_pin(tmp_path, monkeypatch, capsys):
    """An edit pin's base is older than the newest pins; startup retention keeps it and every other pin."""
    config, store, native = _upkeep_config(tmp_path, authoritative=True)
    receipt = json.loads((_RECEIPTS / 'after.json').read_bytes())
    identity = receipt[RECEIPT_PIN]['compiler']
    store.bootstrap(native)
    revisions, parent = [], None
    for document in range(3):
        revision, _ = store.commit_authoritative(parent, native_signature(native) if parent is None else None,
                                                 {'one': document + 10}, compiler=identity, serving=None)
        parent = {'revision': revision, 'compiler': identity}
        revisions.append(revision)
    base, middle, edited = revisions
    receipt[RECEIPT_PIN].update(parent=str(store.parent), revision=edited)
    receipt[RECEIPT_PIN]['base'].update(parent=str(store.parent), revision=base)
    shard = SimpleNamespace(language='vi', cache_dir=tmp_path / 'cache',
                            build=SimpleNamespace(project_root=config.project_root, build_root=config.build_root))
    shard.cache_dir.mkdir()
    receipt_path(shard).write_text(json.dumps(receipt))
    authority.mark(config.for_language('vi').doctree_dir)
    retain = EnvironmentGit.retain
    monkeypatch.setattr(EnvironmentGit, 'retain', lambda self, protected: retain(self, protected, minimum_packs=1))
    authority.bootstrap(config, 'vi', shard, startup=True)
    assert 'LiveHTML environment Git retention vi' in capsys.readouterr().out
    pins = set(store._git('for-each-ref', '--format=%(objectname)', 'refs/mihr/').stdout.decode().split())
    assert {base, middle, edited} <= pins


def _compacted(monkeypatch):
    """Record the parent of every store ``compact`` compacts; merge from two small packs on."""
    compacted, compact = [], EnvironmentGit.compact

    def spy(self):
        compacted.append(self.parent)
        return compact(self, minimum_packs=2)

    monkeypatch.setattr(EnvironmentGit, 'compact', spy)
    return compacted


def _saves(store, native, identity, count=3):
    """Bootstrap *store*, then commit *count* authoritative saves (one small pack each); their revisions."""
    store.bootstrap(native)
    revisions, parent = [], None
    for document in range(count):
        revision, _ = store.commit_authoritative(parent, native_signature(native) if parent is None else None,
                                                 {'one': document + 10}, compiler=identity, serving=None)
        parent = {'revision': revision, 'compiler': identity}
        revisions.append(revision)
    return revisions


def _upkeep_shard(config, tmp_path):
    return SimpleNamespace(language='vi', cache_dir=tmp_path / 'cache',
                           build=SimpleNamespace(project_root=config.project_root, build_root=config.build_root))


@_git_required
def test_compaction_without_a_pin_merges_the_language_store(tmp_path, monkeypatch, capsys):
    config, store, native = _upkeep_config(tmp_path, authoritative=False)
    _saves(store, native, {'generation': 1})
    before = len(store.store.pack_files())
    compacted = _compacted(monkeypatch)
    authority.compact(config, {'vi': _upkeep_shard(config, tmp_path)})
    assert compacted == [store.parent]
    assert 'LiveHTML environment Git compaction vi' in capsys.readouterr().out
    assert len(store.store.pack_files()) < before


@_git_required
def test_compaction_with_a_receipt_pin_merges_the_pinned_store(tmp_path, monkeypatch, capsys):
    config, own, native = _upkeep_config(tmp_path, authoritative=True)
    receipt = json.loads((_RECEIPTS / 'before.json').read_bytes())
    pin = receipt[RECEIPT_PIN]
    pinned = EnvironmentGit(tmp_path / 'pinned', config.project_root, config.build_root, 'vi')
    revision = _saves(pinned, native, pin['compiler'])[-1]
    pin.update(parent=str(pinned.parent), revision=revision)
    shard = _upkeep_shard(config, tmp_path)
    shard.cache_dir.mkdir()
    receipt_path(shard).write_text(json.dumps(receipt))
    own.bootstrap(native)
    before = len(pinned.store.pack_files())
    compacted = _compacted(monkeypatch)
    authority.compact(config, {'vi': shard})
    assert compacted == [pinned.parent] != [own.parent]
    assert 'LiveHTML environment Git compaction vi' in capsys.readouterr().out
    assert len(pinned.store.pack_files()) < before


@_git_required
def test_compaction_skips_a_store_that_does_not_exist(tmp_path, monkeypatch, capsys):
    config, store, _ = _upkeep_config(tmp_path, authoritative=False)
    compacted = _compacted(monkeypatch)
    authority.compact(config, {'vi': _upkeep_shard(config, tmp_path)})
    assert compacted == [] and not store.repo.is_dir() and not capsys.readouterr().out
