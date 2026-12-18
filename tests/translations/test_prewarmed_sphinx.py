"""Recovery and publication checks for the private Sphinx renderer."""

import os
from pathlib import Path
import pickle
import socket
import subprocess
import sys
from types import SimpleNamespace

import pytest

import sphinx.builders as native
from sphinx.application import ENV_PICKLE_FILENAME

TOOLS = str(Path(__file__).resolve().parents[2] / 'tools')
sys.path.insert(0, TOOLS)
from translations.prewarmed_sphinx import _atomic_target_page, _environment_snapshot


def test_translated_page_is_replaced_only_after_native_write_proof(tmp_path):
    target = tmp_path/'page.html'
    target.write_text('previous complete page')
    proof = tmp_path/'proof'
    proof.mkdir()
    complete = False

    def handle_page(*args, outfilename, event_arg):
        outfilename.write_text('next page' if complete else 'partial page')
        assert target.read_text() == 'previous complete page'
        if complete:
            (proof/'0').touch()

    builder = SimpleNamespace(outdir=tmp_path, get_output_path=lambda name: target,
                              handle_page=handle_page)
    published = []
    _atomic_target_page(builder, 'page', proof, lambda: published.append(target.read_text()))
    with pytest.raises(RuntimeError, match='did not finish'):
        builder.handle_page('page', {}, event_arg=object())
    assert target.read_text() == 'previous complete page'
    complete = True
    builder.handle_page('page', {}, event_arg=object())
    assert target.read_text() == 'next page'
    assert published == ['next page']
    assert not list(tmp_path.glob('.page.html.*'))


def test_environment_publish_waits_for_success(tmp_path, monkeypatch):
    # The pytest host may have native threads. The crash test below uses
    # the forked serializer in a dedicated single-threaded process.
    monkeypatch.setattr('translations.prewarmed_sphinx.threading.active_count', lambda: 2)
    target = tmp_path / ENV_PICKLE_FILENAME
    target.write_bytes(pickle.dumps({'previous': True}))
    app = SimpleNamespace(doctreedir=tmp_path, env={'next': True})
    stage = tmp_path / '.prewarmed-environment-test'
    stage.mkdir()

    with _environment_snapshot(app, stage):
        with native.open(target, 'wb') as stream:
            native.pickle.dump(app.env, stream, pickle.HIGHEST_PROTOCOL)
        assert pickle.loads(target.read_bytes()) == {'previous': True}

    assert pickle.loads(target.read_bytes()) == {'next': True}
    assert list(stage.iterdir()) == []


@pytest.mark.parametrize('interrupted', (False, True))
def test_forked_serializer_waits_for_publication(tmp_path, interrupted):
    target = tmp_path / ENV_PICKLE_FILENAME
    original = pickle.dumps({'before': True})
    target.write_bytes(original)
    stage = tmp_path / '.prewarmed-environment-test'
    stage.mkdir()
    source = (
        'import os, sys\n'
        'from pathlib import Path\n'
        'from types import SimpleNamespace\n'
        'sys.path.insert(0, sys.argv[1])\n'
        'import sphinx.builders as native\n'
        'from translations.prewarmed_sphinx import _environment_snapshot\n'
        'target = Path(sys.argv[2])\n'
        'app = SimpleNamespace(doctreedir=target.parent, env={"new": True})\n'
        'stage = Path(sys.argv[3])\n'
        'with _environment_snapshot(app, stage) as publish:\n'
        '    with native.open(target, "wb") as stream:\n'
        '        native.pickle.dump(app.env, stream)\n'
        '    assert not list(stage.iterdir())\n'
        '    if sys.argv[4] == "True":\n'
        '        os._exit(77)\n'
        '    app.env["after_fork"] = "excluded from the native snapshot"\n'
        '    publish()\n'
    )
    proc = subprocess.run([sys.executable, '-B', '-c', source, TOOLS,
                           str(target), str(stage), str(interrupted)], capture_output=True, timeout=10)
    assert proc.returncode == (77 if interrupted else 0), proc.stderr.decode()
    assert pickle.loads(target.read_bytes()) == ({'before': True} if interrupted else {'new': True})
    assert list(stage.iterdir()) == []


@pytest.mark.skipif(not hasattr(os, 'fork'), reason='requires POSIX process groups')
def test_worker_reaps_renderer_when_owner_closes_connection():
    source = (
        'import os, socket, sys, time\n'
        'sys.path.insert(0, sys.argv[1])\n'
        'from translations.prewarmed_sphinx import _wait_with_owner\n'
        'with socket.socket(fileno=int(sys.argv[2])) as worker:\n'
        '    child = os.fork()\n'
        '    if child == 0:\n'
        '        time.sleep(90)\n'
        '        os._exit(0)\n'
        '    worker.sendall(f"{child}\\n".encode())\n'
        '    sys.exit(_wait_with_owner(worker, child))\n'
    )
    caller, worker = socket.socketpair()
    with caller, worker:
        with subprocess.Popen([sys.executable, '-B', '-c', source, TOOLS, str(worker.fileno())],
                              start_new_session=True, pass_fds=(worker.fileno(),)) as process:
            worker.close()
            caller.settimeout(10)
            with caller.makefile('rb') as stream:
                child = int(stream.readline())
            caller.close()
            assert process.wait(timeout=5) == 1
    with pytest.raises(ProcessLookupError):
        os.kill(child, 0)


def test_a_stale_english_edit_stage_is_removed_and_nothing_else(tmp_path):
    """A watcher killed during an English publication leaves its stage; the next renderer removes it."""
    from translations.prewarmed_sphinx import ENGLISH_STAGE_PREFIX, discard_stale_stages

    import subprocess
    import sys

    gone = subprocess.Popen([sys.executable, '-c', 'pass'])
    gone.wait()  # a process id that no longer exists
    dead = f'{ENGLISH_STAGE_PREFIX}{gone.pid}-'
    stale = tmp_path / (dead + 'killed')
    stale.mkdir()
    for name in ('tree', 'page', 'environment', '.find.abc123'):
        (stale / name).write_bytes(b'staged')
    empty = tmp_path / (dead + 'empty')
    empty.mkdir()
    # Another LiveHTML on the same build folder, still running: its stage stays.
    live = tmp_path / (f'{ENGLISH_STAGE_PREFIX}{os.getpid()}-busy')
    live.mkdir()
    (live / 'page').write_bytes(b'in progress')
    unnamed = tmp_path / (ENGLISH_STAGE_PREFIX + 'noowner')
    unnamed.mkdir()
    foreign = tmp_path / (dead + 'foreign')
    foreign.mkdir()
    (foreign / 'notes.txt').write_text('not a stage')
    elsewhere = tmp_path / 'other'
    elsewhere.mkdir()
    linked = tmp_path / (dead + 'link')
    linked.symlink_to(elsewhere)
    keep = tmp_path / 'page.doctree'
    keep.write_bytes(b'doctree')

    assert discard_stale_stages(tmp_path) == sorted([empty, stale])
    assert not stale.exists() and not empty.exists()
    assert foreign.is_dir() and linked.is_symlink() and elsewhere.is_dir() and keep.is_file()
    assert live.is_dir() and unnamed.is_dir()
