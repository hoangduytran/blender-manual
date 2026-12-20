"""Hard exits and torn-storage models for authoritative environment recovery."""

from dataclasses import replace
import pickle
import signal
import subprocess
import sys

import pytest

from common import build_commands
from test_mihr_multidoc_native import DISTINCT, _WORKER, git_workspace, workspace  # noqa: F401  (fixtures)
from translations import environment_authority as authority
from translations.pending_invalidations import ticket
from translations.mihr_reconciliation import MIHR_DURABLE_RENDER
from translations.render_acknowledgement import RENDER_PROOF_ENV


OLDER = 'Une traduction durable de la première génération.'
NEWER = 'Une traduction différente gardant le nouveau document.'


_FAULT = '''
import signal
from translations import environment_git, mihr_multi_render

phase, when = sys.argv[2:4]

def stopped(action, selected, *args, **kwargs):
    if selected and when == 'before':
        os.kill(os.getpid(), signal.SIGKILL)
    value = action(*args, **kwargs)
    if selected and when == 'after':
        os.kill(os.getpid(), signal.SIGKILL)
    return value

sync = environment_git.fsync_path
def sync_git(path, *, directory=False):
    label = None
    if not directory:
        raise AssertionError(f'Git already flushed {path}')
    if path == store.repo / 'objects/pack':
        label = 'pack-directory'
    elif path == (store.repo / store.head_ref).parent:
        label = 'head-directory'
    elif path == store.repo / store.ref_prefix.rstrip('/'):
        label = 'retained-directory'
    return stopped(sync, label == phase, path, directory=directory)
environment_git.fsync_path = sync_git

run_git = store._git
def git(*args, **kwargs):
    is_ref = args[0] == 'update-ref' and '--no-deref' in args
    is_head = is_ref and args[2] == store.head_ref
    is_retained = is_ref and args[2].startswith(store.ref_prefix + 'pin-')
    selected = (phase == 'fast-import' and args[0] == 'fast-import'
                or phase == 'head-ref' and is_head or phase == 'retained-ref' and is_retained)
    return stopped(run_git, selected, *args, **kwargs)
store._git = git

publish = mihr_multi_render.publish_staged
def publish_native(staged, target, version):
    return stopped(publish, target.name == phase, staged, target, version)
mihr_multi_render.publish_staged = publish_native

native_sync = mihr_multi_render.sync_directory
def sync_native(path):
    selected = (phase == 'html-directory' and path == lang.output_dir
                or phase == 'doctree-directory' and path == lang.doctree_dir)
    return stopped(native_sync, selected, path)
mihr_multi_render.sync_directory = sync_native
'''


_RECEIPT_FAULT = '''
import json
import os
from pathlib import Path
import signal
import sys
from common import durability
from common.build_config import MultiLanguageBuildConfig
from translations import compiler_receipt
from translations.mihr_multi_proof import acknowledge_reconciled
from translations.pending_invalidations import RenderTicket
from translations.smart_mo_compile import ShardRunConfig

config, proof, phase = sys.argv[1:]
cfg = ShardRunConfig.from_build_config(MultiLanguageBuildConfig.from_json(config), 'vi')
proof = Path(proof)
fields = json.loads((proof / 'ticket.json').read_bytes())
fields['documents'] = tuple(fields['documents'])
ticket = RenderTicket(**fields)
receipt = compiler_receipt.receipt_path(cfg)
replace = os.replace
sync = durability.sync_directory

def replace_receipt(source, target):
    if target == receipt and phase == 'before-replace':
        os.kill(os.getpid(), signal.SIGKILL)
    replace(source, target)
    if target == receipt and phase == 'after-replace':
        os.kill(os.getpid(), signal.SIGKILL)

def sync_receipt(path, **options):
    sync(path, **options)
    if path == receipt.parent and phase == 'after-directory-sync':
        os.kill(os.getpid(), signal.SIGKILL)

os.replace = replace_receipt
durability.sync_directory = sync_receipt
acknowledge_reconciled(cfg, proof, ticket, ticket.documents)
'''

_MATERIALIZE_FAULT = '''
import os
from pathlib import Path
import signal
import stat
import sys
from common import durability
from common.build_config import MultiLanguageBuildConfig
from translations import environment_git
from translations.environment_authority import read_pin
from translations.smart_mo_compile import ShardRunConfig

config, boundary, when = sys.argv[1:]
cfg = ShardRunConfig.from_build_config(MultiLanguageBuildConfig.from_json(config), 'vi')
store = environment_git.for_language(cfg.build, 'vi')
target = cfg.doctree_dir / 'environment.pickle'
pin = read_pin(cfg)

def stopped(action, selected, *args, **kwargs):
    if selected and when == 'before':
        os.kill(os.getpid(), signal.SIGKILL)
    value = action(*args, **kwargs)
    if selected and when == 'after':
        os.kill(os.getpid(), signal.SIGKILL)
    return value

fsync = os.fsync
def sync_file(fd):
    selected = boundary == 'file-sync' and stat.S_ISREG(os.fstat(fd).st_mode)
    return stopped(fsync, selected, fd)

replace = os.replace
def rename(source, destination):
    return stopped(replace, boundary == 'rename' and Path(destination) == target, source, destination)

# C5h: write_native_environment syncs its directory through replace_file (nofollow=True).
sync = durability.sync_directory
def sync_folder(path, **options):
    return stopped(sync, boundary == 'directory-sync' and Path(path) == target.parent, path, **options)

os.fsync = sync_file
os.replace = rename
durability.sync_directory = sync_folder
store.materialize(pin['revision'], target)
'''


def _apply(workspace, proof, *, fault=None):
    code = _WORKER
    argv = ['git-direct']
    if fault is not None:
        code = code.replace('class FixtureSphinx(Sphinx):', _FAULT + '\nclass FixtureSphinx(Sphinx):', 1)
        argv.extend(fault)
    proof.mkdir()
    env = build_commands.child_environment(workspace.config, 'vi')
    env.update({MIHR_DURABLE_RENDER: '1', RENDER_PROOF_ENV: str(proof)})
    result = subprocess.run([sys.executable, '-B', '-c', code, *argv],
                            env=env, capture_output=True, text=True, timeout=45)
    assert result.returncode == (-signal.SIGKILL if fault else 0), result.stdout + result.stderr


def _acknowledged(workspace):
    store, native = git_workspace(workspace)
    compiled = workspace.change({DISTINCT[0]: OLDER})
    workspace.render('git-direct')
    assert compiled.persist()
    pin = authority.read_pin(workspace.cfg)
    assert pin is not None and not native.exists()
    store.verify_authoritative(pin)
    return store, native, pin


def _recover_natively(workspace, native):
    workspace.config = replace(workspace.config, environment_git=False, environment_git_authoritative=False)
    workspace.cfg = replace(workspace.cfg, build=workspace.config)
    workspace.config.write_snapshots()
    workspace.render()
    assert native.is_file()
    assert not authority.guarded(native.parent)
    assert authority.read_pin(workspace.cfg) is None
    assert ticket(workspace.cfg).documents == ()


# Git flushes the packs and refs it writes (``core.fsync=all``; see
# ``test_durability.test_git_flushes_the_packs_and_refs_it_writes_under_our_config``),
# so environment Git no longer syncs those files again. Their former kill
# points ('pack-file', 'pack-index', 'head-file', 'retained-file') are the
# same moments as after 'fast-import', 'head-ref' and 'retained-ref' below.
@pytest.mark.parametrize('when', ['before', 'after'])
@pytest.mark.parametrize('phase', [
    'fast-import', 'pack-directory', 'head-ref', 'head-directory',
    'retained-ref', 'retained-directory',
    'y.html', 'y.doctree', 'z.html', 'z.doctree', 'searchindex.js', 'html-directory', 'doctree-directory',
])
def test_sigkill_keeps_acknowledged_pin_until_native_recovery(workspace, phase, when):
    store, native, older = _acknowledged(workspace)
    compiled = workspace.change({DISTINCT[0]: 'La première page change de nouveau.', DISTINCT[1]: NEWER})
    expected = ticket(workspace.cfg)
    _apply(workspace, workspace.root / 'abandoned-proof', fault=(phase, when))
    assert ticket(workspace.cfg) == expected
    assert authority.read_pin(workspace.cfg) == older
    store.verify_authoritative(older)
    assert store.recover(older['revision']).all_docs['y'] > 0
    _recover_natively(workspace, native)
    assert NEWER in (workspace.record.output_dir / 'z.html').read_text()
    assert compiled.persist()
    assert store.recover(older['revision']).all_docs['y'] > 0


@pytest.mark.parametrize('phase', ['before-replace', 'after-replace', 'after-directory-sync'])
def test_receipt_rename_and_sync_are_the_generation_boundary(workspace, phase):
    store, native, older = _acknowledged(workspace)
    compiled = workspace.change({DISTINCT[1]: NEWER})
    expected = ticket(workspace.cfg)
    receipt_before = workspace.receipt.read_bytes()
    proof = workspace.root / 'written-proof'
    _apply(workspace, proof)
    newer = store._head()
    assert newer != older['revision']
    env = build_commands.child_environment(workspace.config, 'vi')
    result = subprocess.run([sys.executable, '-B', '-c', _RECEIPT_FAULT,
                             str(workspace.config.invocation_snapshot_path), str(proof), phase],
                            env=env, capture_output=True, text=True, timeout=45)
    assert result.returncode == -signal.SIGKILL, result.stdout + result.stderr
    selected = authority.read_pin(workspace.cfg)
    if phase == 'before-replace':
        assert selected == older and ticket(workspace.cfg) == expected
    else:
        assert selected['revision'] == newer and ticket(workspace.cfg).documents == ()
        store.verify_authoritative(selected)
        assert authority.prepare_native(workspace.cfg)
        assert pickle.loads(native.read_bytes()).all_docs == store.recover(newer).all_docs
        if phase == 'after-replace':
            # Model losing an unsynced directory rename on storage. The old
            # receipt still names the old Git commit even with newer artifacts.
            workspace.receipt.write_bytes(receipt_before)
            assert authority.read_pin(workspace.cfg) == older
            assert authority.prepare_native(workspace.cfg)
            assert pickle.loads(native.read_bytes()).all_docs == store.recover(older['revision']).all_docs
    _recover_natively(workspace, native)
    assert NEWER in (workspace.record.output_dir / 'z.html').read_text()
    assert compiled.persist()


@pytest.mark.parametrize('damage', ['missing-pack', 'short-pack', 'missing-index', 'short-index'])
def test_torn_pinned_storage_refuses_a_stale_pickle_and_reanchors(workspace, damage, capsys):
    store, native = git_workspace(workspace)
    stale = native.read_bytes()
    packs = store.repo / 'objects' / 'pack'
    previous = set(packs.glob('pack-*.pack'))
    compiled = workspace.change({DISTINCT[0]: OLDER})
    workspace.render('git-direct')
    assert compiled.persist()
    packet, = set(packs.glob('pack-*.pack')) - previous
    damaged = packet.with_suffix('.idx') if damage.endswith('index') else packet
    if damage.startswith('missing'):
        damaged.unlink()
    else:
        damaged.chmod(0o600)
        with damaged.open('r+b') as stream:
            stream.truncate(17)
    native.write_bytes(stale)
    _recover_natively(workspace, native)
    assert 'requires a fresh native build' in capsys.readouterr().out
    assert '4 added' in workspace.log
    assert native.read_bytes() != stale
    assert OLDER in (workspace.record.output_dir / 'y.html').read_text()
    baseline, size = store.bootstrap(native, repair=True)
    assert size and store._head() == baseline
    assert any(store.checkout_dir.glob('.mihr.git.damaged-*'))


@pytest.mark.parametrize('when', ['before', 'after'])
@pytest.mark.parametrize('boundary', ['file-sync', 'rename', 'directory-sync'])
def test_materialization_crash_keeps_the_native_guard(workspace, boundary, when):
    store, native, pin = _acknowledged(workspace)
    env = build_commands.child_environment(workspace.config, 'vi')
    process = subprocess.run([sys.executable, '-B', '-c', _MATERIALIZE_FAULT,
                              str(workspace.config.invocation_snapshot_path), boundary, when],
                             env=env, capture_output=True, text=True, timeout=45)
    assert process.returncode == -signal.SIGKILL, process.stdout + process.stderr
    assert authority.guarded(native.parent) and authority.read_pin(workspace.cfg) == pin
    wrote_target = boundary == 'directory-sync' or (boundary == 'rename' and when == 'after')
    assert native.exists() == wrote_target
    store.verify_authoritative(pin)
    assert authority.prepare_native(workspace.cfg)
    assert pickle.loads(native.read_bytes()).all_docs == store.recover(pin['revision']).all_docs
    _recover_natively(workspace, native)
    assert '0 added, 0 changed, 0 removed' in workspace.log


def test_git_replacement_refs_cannot_redirect_the_receipt_commit(workspace):
    store, _, older = _acknowledged(workspace)
    compiled = workspace.change({DISTINCT[0]: NEWER})
    workspace.render('git-direct')
    assert compiled.persist()
    newer = authority.read_pin(workspace.cfg)
    before = store.recover(older['revision']).all_docs
    assert before != store.recover(newer['revision']).all_docs
    store._git('update-ref', 'refs/replace/' + older['revision'], newer['revision'])
    store.verify_authoritative(older)
    assert store.recover(older['revision']).all_docs == before


def test_maintenance_preserves_historical_and_current_receipt_commits(workspace):
    store, native, older = _acknowledged(workspace)
    completed = workspace.change({DISTINCT[1]: 'Une deuxième génération confirmée.'})
    workspace.render('git-direct')
    assert completed.persist()
    current = authority.read_pin(workspace.cfg)
    pending = workspace.change({DISTINCT[0]: NEWER})
    _apply(workspace, workspace.root / 'unacknowledged')
    assert len({older['revision'], current['revision'], store._head()}) == 3
    assert store.maintain(minimum_packs=1)
    for retained in (older, current):
        store.verify_authoritative(retained)
    assert authority.read_pin(workspace.cfg) == current
    assert authority.prepare_native(workspace.cfg)
    assert pickle.loads(native.read_bytes()).all_docs == store.recover(current['revision']).all_docs
    _recover_natively(workspace, native)
    assert NEWER in (workspace.record.output_dir / 'y.html').read_text()
    assert pending.persist()


def test_a_guard_without_a_pin_renders_pending_pages_from_a_fresh_environment(workspace, capsys):
    """A session killed after marking the guard but before pinning (partition-interrupt, partition_decided).

    The fresh native environment cannot prove MIHR document state (it learns
    each document's dependencies only by reading it), so the durable MIHR
    request is dropped and the generation is acknowledged natively.
    """
    store, native = git_workspace(workspace)
    authority.mark(native.parent)
    assert authority.read_pin(workspace.cfg) is None
    workspace.change({DISTINCT[0]: NEWER})
    assert ticket(workspace.cfg).documents
    workspace.render()  # durable=True: the watcher asks for MIHR document state
    assert 'requires a fresh native build' in capsys.readouterr().out
    assert ticket(workspace.cfg).documents == ()
    assert not authority.guarded(native.parent) and native.is_file()
    assert NEWER in (workspace.record.output_dir / 'y.html').read_text()
