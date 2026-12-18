import json
import os
from pathlib import Path
import pickle
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from common.build_config import BuildConfigError, MultiLanguageBuildConfig
from translations.environment_git import EnvironmentGit, _stamp


pytestmark = pytest.mark.skipif(shutil.which('git') is None, reason='Git is required for the private store')


def test_configuration_is_checkout_relative_and_round_trips(tmp_path, monkeypatch):
    checkout = tmp_path / 'manual'
    checkout.mkdir()
    monkeypatch.chdir(tmp_path.parent)
    config = MultiLanguageBuildConfig.from_environment({'BF_LIVEHTML_ENVIRONMENT_GIT': '1'}, checkout, live=True)
    assert config.path_for_private_git_livehtml == tmp_path / 'livehtml_git_repo'
    target = tmp_path / 'explicit' / 'private'
    custom = MultiLanguageBuildConfig.from_environment({
        'BF_LIVEHTML_ENVIRONMENT_GIT': '1',
        'BF_PATH_FOR_PRIVATE_GIT_LIVEHTML': str(target),
    }, checkout, live=True)
    assert custom.path_for_private_git_livehtml == target
    assert config.sphinx_env_fingerprint('en') == custom.sphinx_env_fingerprint('en')
    assert config.runtime_fingerprint() != custom.runtime_fingerprint()
    assert MultiLanguageBuildConfig.from_json(custom.to_json(tmp_path / 'snapshot.json')) == custom
    with pytest.raises(BuildConfigError, match='separate'):
        MultiLanguageBuildConfig.from_inputs(checkout, environment_git=True, live=True,
                                            path_for_private_git_livehtml='inside-checkout')


@pytest.mark.parametrize('live', [False, True])
def test_git_persistence_is_off_unless_explicitly_requested(tmp_path, live):
    """Git persistence is opt-in: no variable, or an explicit 0, keeps the native pickle."""
    checkout = tmp_path / 'manual'
    checkout.mkdir()
    for environ in ({}, {'BF_LIVEHTML_ENVIRONMENT_GIT': '0', 'BF_LIVEHTML_ENVIRONMENT_GIT_AUTHORITATIVE': '0'}):
        config = MultiLanguageBuildConfig.from_environment(environ, checkout, live=live)
        assert config.environment_git is False and config.environment_git_authoritative is False


def workspace(tmp_path, *, checkout='checkout', build='build', language='vi'):
    source = tmp_path / checkout
    output = source / build
    output.mkdir(parents=True, exist_ok=True)
    native = output / f'{language}.pickle'
    native.write_bytes(pickle.dumps(SimpleNamespace(all_docs={'one': 1, 'two': 2},
                                                     dependencies={'one': {'include.rst'}})))
    return EnvironmentGit(tmp_path / 'external', source, output, language), native


def advance(store, native, generation=3):
    stamp = _stamp(native)
    return store.update(stamp, [*stamp[:3], stamp[-2] + generation, stamp[-1]],
                        {'one': generation}, compiler={'generation': generation}, serving='shared-token')


def test_bare_commit_records_only_changed_document_and_manifest(tmp_path):
    store, native = workspace(tmp_path)
    first, size = store.bootstrap(native)
    assert size > 0 and store.bootstrap(native) == (first, 0)
    assert store._git('rev-parse', '--is-bare-repository').stdout.strip() == b'true'
    second, _ = advance(store, native)
    changed = store._git('diff-tree', '--no-commit-id', '-r', '--name-only', first, second).stdout.splitlines()
    assert len(changed) == 2 and changed[0].startswith(b'documents/') and changed[1] == b'manifest.json'
    manifest = store._manifest(second)
    assert manifest['generation'] == 1 and manifest['serving'] == 'shared-token'
    assert manifest['compiler']['generation'] == 3
    recovered = tmp_path / 'recovered.pickle'
    for revision, timestamp in ((second, 3), (first, 1)):
        store.materialize(revision, recovered)
        state = pickle.loads(recovered.read_bytes())
        assert state.all_docs == {'one': timestamp, 'two': 2}
        assert state.dependencies == {'one': {'include.rst'}}
    assert store.maintain(minimum_packs=2)
    assert not store.maintain(minimum_packs=2)
    store._git('fsck', '--full', '--no-dangling')


def test_stale_and_missing_store_uses_native_baseline(tmp_path):
    store, native = workspace(tmp_path)
    first, _ = store.bootstrap(native)
    original = native.read_bytes()
    native.write_bytes(pickle.dumps(SimpleNamespace(all_docs={'one': 5, 'three': 4})))
    with pytest.raises(ValueError, match='outside'):
        store.update([0] * 5, _stamp(native), {'one': 6}, compiler={'generation': 1})
    refreshed, _ = store.bootstrap(native)
    assert store._manifest(refreshed)['generation'] == 1
    assert store.recover(first).all_docs == pickle.loads(original).all_docs
    assert store.recover(refreshed).all_docs == {'one': 5, 'three': 4}
    with pytest.raises(ValueError, match='Missing environment record'):
        store.update(_stamp(native), [0] * 5, {'two': 3}, compiler={'generation': 1})
    assert store._head() == refreshed and pickle.loads(native.read_bytes()).all_docs['one'] == 5

    # A new repository can be seeded from native after loss. A damaged
    # existing repository remains available for diagnostics.
    store.repo.rename(store.repo.with_suffix('.saved'))
    assert store.bootstrap(native)[1] > 0
    (store.repo / store.head_ref).write_text('corrupt\n')
    with pytest.raises(RuntimeError, match='Cannot read'):
        store.bootstrap(native)
    assert pickle.loads(native.read_bytes()).all_docs['three'] == 4


def test_isolation_and_path_ownership(tmp_path):
    entries = [workspace(tmp_path, **options) for options in (
        {}, {'language': 'fr'}, {'build': 'another'}, {'checkout': 'copy'},
    )]
    with ThreadPoolExecutor() as pool:
        revisions = list(pool.map(lambda entry: entry[0].bootstrap(entry[1])[0], entries))
    # One repository per installation (checkout); separate histories per
    # language and build root inside it.
    assert len({store.repo for store, _ in entries}) == 2 and len(set(revisions)) == 4
    assert len({(store.repo, store.head_ref) for store, _ in entries}) == 4
    first, native = entries[0]
    later, _ = advance(first, native)
    assert first._head() == later
    assert all(store._head() == original for (store, _), original in zip(entries[1:], revisions[1:]))
    git_parent = first.parent
    git_parent.chmod(0o777)
    with pytest.raises(ValueError, match='owned, protected'):
        first.bootstrap(native)


@pytest.mark.parametrize('after_publication', [False, True])
def test_process_exit_recovers_exact_committed_revision(tmp_path, after_publication):
    store, native = workspace(tmp_path)
    first, _ = store.bootstrap(native)
    opts = store.identity
    script = '''
import os, sys
from pathlib import Path
from translations.environment_git import EnvironmentGit, _stamp

class Interrupted(EnvironmentGit):
    def _publish(self, revision, parent):
        if sys.argv[6] == "1":
            super()._publish(revision, parent)
        os._exit(73)

store = Interrupted(*sys.argv[1:5])
stamp = _stamp(Path(sys.argv[5]))
store.update(stamp, stamp, {"one": 3}, compiler={"generation": 1})
'''
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[2] / 'tools'))
    exit_status = subprocess.run([
        sys.executable, '-B', '-c', script, str(store.parent), opts['checkout'][0], opts['build'][0],
        opts['language'], str(native), str(int(after_publication)),
    ], env=env, check=False)
    assert exit_status.returncode == 73
    head = store._head()
    assert (head != first) is after_publication
    assert store.recover(first).all_docs == {'one': 1, 'two': 2}
    assert store.recover(head).all_docs['one'] == (3 if after_publication else 1)
    assert pickle.loads(native.read_bytes()).all_docs['one'] == 1
    assert json.loads(store._git('show', f'{head}:manifest.json').stdout)['generation'] == int(after_publication)
    store._git('fsck', '--full', '--no-dangling')


def test_native_sphinx_reuses_materialized_environment(tmp_path):
    pytest.importorskip('sphinx')
    checkout = tmp_path / 'checkout'
    manual = checkout / 'manual'
    build = checkout / 'build'
    doctrees = build / 'doctrees'
    manual.mkdir(parents=True)
    extensions = checkout / 'build_files' / 'extensions'
    extensions.mkdir(parents=True)
    (extensions / 'snapshot_fixture_ext.py').write_text(
        "class Record:\n    text = 'Native extension object'\n\n"
        "def collect(app, env, docs):\n    env.snapshot_record = Record()\n\n"
        "def setup(app):\n    app.connect('env-before-read-docs', collect)\n")
    (manual / 'conf.py').write_text(
        f"import sys\nsys.path.insert(0, {str(extensions)!r})\n"
        "extensions = ['snapshot_fixture_ext']\nproject = 'Snapshot recovery'\n")
    (manual / 'index.rst').write_text("Index\n=====\n\n.. _item:\n\nEntry\n-----\n\n.. include:: sample.inc\n")
    (manual / 'sample.inc').write_text('Native dependency. See :ref:`item`.\n')
    command = [sys.executable, '-B', '-m', 'sphinx', '-b', 'html', '-d', str(doctrees),
               str(manual), str(build / 'html')]
    subprocess.run(command, check=True, capture_output=True)
    native = doctrees / 'environment.pickle'
    store = EnvironmentGit(tmp_path / 'private', checkout, build, 'en')
    first, _ = store.bootstrap(native)
    stamp = _stamp(native)
    initial = store.recover(first)
    assert initial.snapshot_record.text == 'Native extension object'
    revision, _ = store.update(stamp, stamp, {'index': initial.all_docs['index'] + 1},
                               compiler={'generation': 1}, serving='shared')
    store.materialize(revision, native)
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    assert '0 added, 0 changed, 0 removed' in result.stdout
    assert 'no targets are out of date' in result.stdout
    assert 'Native dependency' in (build / 'html' / 'index.html').read_text()

    # Rotating the ordinary build output preserves private history and
    # gives the new build identity a separate namespace.
    build.rename(checkout / 'retained-output')
    build.mkdir()
    replacement = EnvironmentGit(tmp_path / 'private', checkout, build, 'en')
    assert replacement.repo == store.repo and replacement.head_ref != store.head_ref
    assert store.recover(revision).all_docs['index'] > initial.all_docs['index']


def test_parent_build_root_language_and_lock_file_are_validated(tmp_path):
    """The repository checks the parent against the checkout; the store adds its own build root."""
    checkout, build = tmp_path / 'checkout', tmp_path / 'build'
    checkout.mkdir()
    build.mkdir()
    with pytest.raises(ValueError, match='separate from the checkout'):
        EnvironmentGit(checkout / 'git', checkout, build, 'vi')
    with pytest.raises(ValueError, match='separate from the build root'):
        EnvironmentGit(build / 'git', checkout, build, 'vi')
    with pytest.raises(ValueError, match='Invalid language code'):
        EnvironmentGit(tmp_path / 'git', checkout, build, 'VI')
    store = EnvironmentGit(tmp_path / 'git', checkout, build, 'vi')
    native = build / 'vi.pickle'
    native.write_bytes(pickle.dumps(SimpleNamespace(all_docs={'one': 1}, dependencies={})))
    store.bootstrap(native)
    # A lock file replaced by a link is refused, never followed.
    store.lock_file.unlink()
    store.lock_file.symlink_to(tmp_path / 'elsewhere')
    with pytest.raises(OSError):
        store.bootstrap(native)
    assert not (tmp_path / 'elsewhere').exists()
