"""Interruption and recovery of benchmark transactions on a small disposable fixture.

The fake ``matrix.sh`` reproduces what the real harness does to its fixture:
it prints its run directory, moves the warm root aside, backs up and overlays
runtime files, records a created directory, does its work, then restores.
Runs are interrupted with SIGTERM, SIGKILL and a crash before restore.
"""

import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bench_txn  # noqa: E402


FAKE_MATRIX = r'''#!/bin/bash
set -euo pipefail
lab="$(cd "$(dirname "$0")" && pwd)"
fixture="REPLACED"
root="$fixture/author-preview"
cd "$fixture"
run="$(mktemp -d "$lab/full-manual.XXXXXX")"
echo "$run"
mkdir "$run/original-code"
printf 'tools/runtime.py\ntools/newpkg/added.py\n' > "$run/overlay-files.txt"
mkdir -p "$run/original-code/tools"
cp -p tools/runtime.py "$run/original-code/tools/runtime.py"
: > "$run/created-directories.txt"
restore() {
    rc=$?
    if [[ -d "$run/original-warm-root" ]]; then
        [[ -d "$root" ]] && mv "$root" "$run/retained-root"
        mv "$run/original-warm-root" "$root"
    fi
    cp -p "$run/original-code/tools/runtime.py" tools/runtime.py
    rm -f tools/newpkg/added.py
    rmdir tools/newpkg 2>/dev/null || true
    exit "$rc"
}
if [[ "${FAKE_NO_TRAP:-0}" != 1 ]]; then trap restore EXIT; fi
mv "$root" "$run/original-warm-root"
cp -c -R -P "$run/original-warm-root" "$root"
echo candidate > tools/runtime.py
mkdir tools/newpkg && echo tools/newpkg >> "$run/created-directories.txt"
echo added > tools/newpkg/added.py
echo "lane ${MIHR_TIMED_LANGUAGES}" > "$root/lane-marker"
touch "$lab/started-${MIHR_TIMED_LANGUAGES}"
/bin/sleep "${FAKE_LANE_SECONDS:-0.2}"
if [[ "${FAKE_CRASH:-0}" == 1 ]]; then exit 3; fi
'''


@pytest.fixture
def workspace(tmp_path):
    original = tmp_path / 'shared-fixture'
    (original / 'author-preview' / 'vi').mkdir(parents=True)
    (original / 'author-preview' / '.resource-only-v1').write_text('')
    (original / 'author-preview' / 'vi' / 'page.html').write_text('warm page')
    os.symlink('../shared/x.png', original / 'author-preview' / 'vi' / 'x.png')
    (original / 'locale' / 'vi' / 'LC_MESSAGES').mkdir(parents=True)
    (original / 'locale' / 'vi' / 'LC_MESSAGES' / 'blender_manual.po').write_text('msgid ""\n')
    (original / 'manual').mkdir()
    (original / 'manual' / 'index.rst').write_text('Title\n=====\n')
    (original / 'tools').mkdir()
    (original / 'tools' / 'runtime.py').write_text('original\n')
    harness = tmp_path / 'harness'
    harness.mkdir()
    (harness / 'matrix.sh').write_text(FAKE_MATRIX.replace('REPLACED', 'never-used'))
    clone = tmp_path / 'clone'
    bench_txn.prepare_fixture(original, clone)
    origin = json.loads((clone / bench_txn.STATE_DIR / 'origin.json').read_text())
    bench_txn.write_json(clone / bench_txn.STATE_DIR / 'baseline.json',
                         dict(origin, **bench_txn.snapshot(clone), clone=str(clone)))
    return original, clone, harness


def cli(*args, env=None, **kwargs):
    return subprocess.run([sys.executable, '-B', bench_txn.__file__, *map(str, args)],
                          capture_output=True, text=True, env={**os.environ, **(env or {})}, **kwargs)


def manifest(clone):
    paths = bench_txn.Fixture(clone).manifests()
    return json.loads(paths[-1].read_text())


def wait_for(predicate, timeout=20):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(.05)
    raise TimeoutError


def assert_restored(original, clone):
    fixture = bench_txn.Fixture(clone)
    assert fixture.check_startable() == []
    assert (clone / 'tools' / 'runtime.py').read_text() == 'original\n'
    assert not (clone / 'tools' / 'newpkg').exists()
    assert not (clone / 'author-preview' / 'lane-marker').exists()
    assert os.readlink(clone / 'author-preview' / 'vi' / 'x.png') == '../shared/x.png'
    # The shared fixture was never touched.
    assert (original / 'tools' / 'runtime.py').read_text() == 'original\n'
    assert bench_txn.identity(original / 'author-preview') == fixture.baseline()['original_root_identity']


def test_completed_run_leaves_the_clone_at_baseline_and_never_touches_the_original(workspace):
    original, clone, harness = workspace
    result = cli('run', clone, harness, 'HEAD', '--languages', 'vi,fr')
    assert result.returncode == 0, result.stderr
    data = manifest(clone)
    assert data['state'] == 'finished' and [lane['state'] for lane in data['lanes']] == ['done', 'done']
    assert_restored(original, clone)


@pytest.mark.parametrize('sig', [signal.SIGTERM, signal.SIGKILL])
def test_killed_detached_run_is_refused_then_recovered_and_resumed(workspace, sig):
    original, clone, harness = workspace
    started = cli('run', clone, harness, 'HEAD', '--languages', 'vi,fr', '--detach',
                  env={'FAKE_LANE_SECONDS': '30', 'FAKE_NO_TRAP': '1' if sig == signal.SIGKILL else '0'})
    assert started.returncode == 0, started.stderr
    run = Path(json.loads(started.stdout)['run'])
    wait_for(lambda: list((run / 'bench').glob('started-vi')))
    runner = manifest(clone)['runner_pid']
    assert os.getpgid(runner) != os.getpgid(0)  # detached from the agent's process group
    # Kill the whole detached group (runner, matrix.sh and its children), as a teardown would.
    os.killpg(os.getpgid(runner), sig)
    wait_for(lambda: not bench_txn.pid_alive(runner) or _reap(runner))
    refused = cli('run', clone, harness, 'HEAD')
    assert refused.returncode != 0 and 'unfinished run' in refused.stderr
    recovered = cli('recover', clone)
    assert recovered.returncode == 0, recovered.stderr
    report = json.loads(recovered.stdout)
    assert report['verified'] is True
    if sig == signal.SIGKILL:  # no trap ran: recovery itself had to move the root back
        assert any(action.startswith('restored warm root') for action in report['actions'])
        assert any(action.startswith('moved interrupted root') for action in report['actions'])
    assert_restored(original, clone)
    # Interrupted output is kept as evidence, not deleted.
    assert list(run.glob('bench/full-manual.*'))
    again = cli('recover', clone)  # idempotent
    assert again.returncode == 0, again.stderr
    resumed = cli('resume', clone, run.name, env={'FAKE_LANE_SECONDS': '0.1'})
    assert resumed.returncode == 0, resumed.stderr
    data = manifest(clone)
    assert data['state'] == 'finished' and [lane['state'] for lane in data['lanes']] == ['done', 'done']
    assert_restored(original, clone)


def _reap(pid):
    try:
        return os.waitpid(pid, os.WNOHANG)[0] == pid
    except ChildProcessError:
        return True


def test_crash_before_restore_marks_failure_and_recovers(workspace):
    original, clone, harness = workspace
    result = cli('run', clone, harness, 'HEAD', '--languages', 'vi', env={'FAKE_CRASH': '1', 'FAKE_NO_TRAP': '1'})
    assert result.returncode != 0
    assert manifest(clone)['state'] == 'failed'
    assert bench_txn.Fixture(clone).check_startable()
    assert cli('recover', clone).returncode == 0
    assert_restored(original, clone)


def test_recover_refuses_while_the_root_lock_is_held(workspace):
    import fcntl
    clone = workspace[1]
    lock = clone / 'author-preview' / '.stage6-session.lock'
    lock.write_text('')
    with open(lock) as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        result = cli('recover', clone)
    assert result.returncode != 0 and 'still in use' in result.stderr
