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
    unknowable = tmp_path / f'{ENGLISH_STAGE_PREFIX}{2**63}-huge'   # too large for kill: kept (PE-1)
    unknowable.mkdir()
    # Digits int() refuses ('\u00b2', superscript two): no process id, so kept, and the sweep goes on (C5e-1).
    non_ascii = tmp_path / f'{ENGLISH_STAGE_PREFIX}\u00b2-x'
    non_ascii.mkdir()
    # ARABIC-INDIC THREE: int() reads it as 3, a process id it does not name; kept (R71-1).
    arabic_indic = tmp_path / f'{ENGLISH_STAGE_PREFIX}\u0663-x'
    arabic_indic.mkdir()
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
    assert live.is_dir() and unnamed.is_dir() and unknowable.is_dir() and non_ascii.is_dir() and arabic_indic.is_dir()


def test_an_abandoned_environment_stage_is_removed_and_nothing_else(tmp_path):
    """CP8 C5 L3b: a watcher killed during a prewarmed render leaves its environment stage; the next renderer
    removes it. Its orphaned worker cannot still write there: it holds the session lock the new session took
    (in every mode since the L3b review, B2)."""
    from translations.prewarmed_sphinx import (ENGLISH_STAGE_PREFIX, ENVIRONMENT_STAGE_PREFIX,
                                               discard_abandoned_environment_stages, stage_prefix)

    gone = subprocess.Popen([sys.executable, '-c', 'pass'])
    gone.wait()  # a process id that no longer exists
    dead = f'{ENVIRONMENT_STAGE_PREFIX}{gone.pid}-'
    stale = tmp_path / (dead + 'killed')
    (stale / 'index' / 'page').mkdir(parents=True)
    (stale / ENV_PICKLE_FILENAME).write_bytes(b'staged environment')
    (stale / 'index' / 'page' / 'page.html').write_bytes(b'staged page')
    live = tmp_path / (stage_prefix(ENVIRONMENT_STAGE_PREFIX) + 'busy')   # this process: a render in progress
    live.mkdir()
    unnamed = tmp_path / (ENVIRONMENT_STAGE_PREFIX + 'noowner')   # a legacy name: the owner cannot be told
    unnamed.mkdir()
    plain = tmp_path / (dead + 'file')
    plain.write_text('not a stage')
    elsewhere = tmp_path / 'other'
    elsewhere.mkdir()
    (elsewhere / 'kept').write_text('kept')
    linked = tmp_path / (dead + 'link')
    linked.symlink_to(elsewhere, target_is_directory=True)

    assert discard_abandoned_environment_stages(tmp_path) == [stale]
    assert not stale.exists()
    assert live.is_dir() and unnamed.is_dir() and plain.is_file() and linked.is_symlink()
    assert (elsewhere / 'kept').read_text() == 'kept'
    for kind in (ENGLISH_STAGE_PREFIX, ENVIRONMENT_STAGE_PREFIX):   # one prefix rule for both stage kinds
        assert stage_prefix(kind) == f'{kind}{os.getpid()}-'
    assert discard_abandoned_environment_stages(tmp_path / 'missing') == []


def test_a_starting_renderer_removes_abandoned_stages_before_its_worker(tmp_path, monkeypatch):
    """The sweep is the renderer's own: it runs when a renderer starts, before its worker is spawned."""
    import translations.prewarmed_sphinx as prewarmed

    gone = subprocess.Popen([sys.executable, '-c', 'pass'])
    gone.wait()
    stale = tmp_path / f'{prewarmed.ENVIRONMENT_STAGE_PREFIX}{gone.pid}-killed'
    stale.mkdir()
    seen = []

    def no_worker(*args, **kwargs):
        seen.append(stale.exists())
        raise RuntimeError('no worker in this test')

    monkeypatch.setattr(prewarmed.build_commands, 'sphinx_build_argv', lambda *a, **k: [sys.executable])
    monkeypatch.setattr(prewarmed, '_is_local_managed_build', lambda config: True)
    monkeypatch.setattr(prewarmed, '_uses_this_python', lambda executable: True)
    monkeypatch.setattr(prewarmed.subprocess, 'Popen', no_worker)
    language = SimpleNamespace(is_translated=True, doctree_dir=tmp_path)
    config = SimpleNamespace(for_language=lambda code: language, project_root=tmp_path)
    with pytest.raises(RuntimeError, match='no worker'):
        prewarmed.PrewarmedRenderer(config, 'vi', {})
    assert seen == [False]


def test_both_warm_workers_hold_the_descriptors_they_are_given(tmp_path, monkeypatch):
    """The session's lock descriptors reach each worker beside its private channel (L3 review B1, L3b B2)."""
    import translations.prewarmed_sphinx as prewarmed

    given = []

    def worker(argv, **kwargs):
        given.append(kwargs['pass_fds'][1:])
        raise RuntimeError('no worker in this test')

    monkeypatch.setattr(prewarmed.build_commands, 'sphinx_build_argv', lambda *a, **k: [sys.executable])
    monkeypatch.setattr(prewarmed, '_is_local_managed_build', lambda config: True)
    monkeypatch.setattr(prewarmed, '_uses_this_python', lambda executable: True)
    monkeypatch.setattr(prewarmed.subprocess, 'Popen', worker)
    languages = {'vi': SimpleNamespace(is_translated=True, doctree_dir=tmp_path),
                 'en': SimpleNamespace(is_translated=False, doctree_dir=tmp_path)}
    config = SimpleNamespace(for_language=languages.__getitem__, project_root=tmp_path)
    for start in (lambda: prewarmed.PrewarmedRenderer(config, 'vi', {}, pass_fds=(7, 9)),
                  lambda: prewarmed.EnglishRenderer(config, {}, 'en', pass_fds=(7, 9))):
        with pytest.raises(RuntimeError, match='no worker'):
            start()
    assert given == [(7, 9), (7, 9)]


def test_the_benchmark_counts_the_mihr_outcome_lines_the_renderer_prints():
    """Review of CP8 C3 §7: the four MIHR outcome lines are one ``MihrOutcome`` for producer and counter.

    ``_child`` prints each outcome through its member, and
    ``manual_warm_benchmark`` counts each member; neither spells a line out,
    so a change of wording reaches both or neither.
    """
    import ast
    import inspect

    import manual_warm_benchmark as benchmark
    from translations import prewarmed_sphinx
    from translations.mihr_keys import MihrOutcome

    def printed_outcomes(function):
        """The ``MihrOutcome`` members at the head of the f-strings *function* prints."""
        members = []
        for node in ast.walk(ast.parse(inspect.getsource(function))):
            is_print = isinstance(node, ast.Call) and getattr(node.func, 'id', None) == 'print'
            if not (is_print and node.args and isinstance(node.args[0], ast.JoinedStr)):
                continue
            head = node.args[0].values[0]
            if isinstance(head, ast.FormattedValue) and isinstance(head.value, ast.Attribute):
                if getattr(head.value.value, 'id', None) == MihrOutcome.__name__:
                    members.append(MihrOutcome[head.value.attr])
        return members

    produced = printed_outcomes(prewarmed_sphinx._child)
    assert sorted(produced) == sorted(MihrOutcome)
    assert set(benchmark.MIHR_OUTCOME_COUNTERS.values()) == set(MihrOutcome)
    assert len(benchmark.MIHR_OUTCOME_COUNTERS) == len(MihrOutcome)
    for module in (prewarmed_sphinx, benchmark):
        source = inspect.getsource(module)
        assert not any(outcome.value in source for outcome in MihrOutcome), module.__name__
    # Each line as the renderer prints it is counted once, under its own counter.
    for name, outcome in benchmark.MIHR_OUTCOME_COUNTERS.items():
        line = f'{outcome}: injected error\n' if outcome is MihrOutcome.RECOVERY else f'{outcome} vi generation 7\n'
        counts = benchmark.mihr_outcomes('unrelated line\n' + line)
        assert counts == {other: int(other == name) for other in benchmark.MIHR_OUTCOME_COUNTERS}
