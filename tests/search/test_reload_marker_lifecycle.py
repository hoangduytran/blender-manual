"""A reload marker left by a killed listener is removed by the next listener, by ownership and liveness (CP8 C5 L3c).

``serve_docs`` advertises in-place reload with ``<build>/.serve_docs_reload.<port>``,
which holds the listener's process id. A SIGKILL skips the ``finally`` that
removes it, and listeners on other ports never replace it (inventory row 9,
FS-1). The next reload-capable listener removes the markers whose process no
longer exists, before it publishes its own marker atomically.
"""
from __future__ import annotations

import os
from pathlib import Path
import signal
import subprocess
import sys
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))

import serve_docs  # type: ignore[import-not-found]  # noqa: E402
from serve_docs import RELOAD_MARKER_PREFIX, discard_stale_reload_markers  # type: ignore[import-not-found]  # noqa: E402


# A replace_file staged-name suffix (durability.TEMPORARY_SUFFIX: 16 hex digits).
HEX16 = '0123456789abcdef'

def _dead_pid() -> int:
    """The id of a process that has exited and been reaped."""
    child = subprocess.Popen([sys.executable, '-c', 'pass'])
    child.wait()
    return child.pid


def _marker(directory: Path, port: int, content: str) -> Path:
    path = directory / f'{RELOAD_MARKER_PREFIX}{port}'
    path.write_text(content, encoding='ascii')
    return path


class _StoppedServer:
    """Stands in for the HTTP server: the serving loop sees the markers, then stops as on Ctrl-C."""

    def __init__(self, marker: Path):
        self.marker = marker
        self.seen: dict[str, str] = {}

    def serve_forever(self):
        self.seen = {p.name: p.read_text(encoding='ascii') for p in self.marker.parent.iterdir()}
        raise KeyboardInterrupt

    def server_close(self):
        pass


@pytest.mark.skipif(not hasattr(signal, 'SIGHUP'), reason='reload markers need SIGHUP')
def test_t1_a_dead_listeners_marker_is_removed_when_the_next_listener_starts(tmp_path, monkeypatch):
    monkeypatch.setattr(serve_docs, '_SEARCH_AVAILABLE', False)
    stale = _marker(tmp_path, 8001, str(_dead_pid()))
    own = tmp_path / f'{RELOAD_MARKER_PREFIX}8002'
    published = []
    write = serve_docs._write_reload_marker
    monkeypatch.setattr(serve_docs, '_write_reload_marker', lambda marker: (published.append(marker), write(marker)))
    server = _StoppedServer(own)
    serve_docs._serve_until_stopped(server, own, True)
    assert published == [own], 'the listener did not publish its marker atomically (_write_reload_marker)'
    assert server.seen == {own.name: str(os.getpid())}, 'the stale marker survived, or ours was not published'
    assert not stale.exists()
    assert not own.exists(), 'a stopped listener removes its own marker'


def test_t2_a_live_listeners_marker_is_kept(tmp_path):
    live = _marker(tmp_path, 8001, str(os.getpid()))
    assert discard_stale_reload_markers(tmp_path) == []
    assert live.read_text(encoding='ascii') == str(os.getpid())


@pytest.mark.parametrize('content', ['', 'not-a-pid', '12 34'])
def test_t3_a_marker_without_a_process_id_is_kept_and_reported(tmp_path, monkeypatch, content):
    logger = mock.Mock()
    monkeypatch.setattr(serve_docs, '_logger', logger)
    odd = _marker(tmp_path, 8001, content)
    assert discard_stale_reload_markers(tmp_path) == []
    assert odd.exists()
    logger.warning.assert_called_once()
    assert odd in logger.warning.call_args.args


def test_t4_only_regular_files_named_as_markers_are_considered(tmp_path):
    target = tmp_path / 'elsewhere'
    target.write_text(str(_dead_pid()), encoding='ascii')
    link = tmp_path / f'{RELOAD_MARKER_PREFIX}8001'
    link.symlink_to(target)
    other = _marker(tmp_path, 0, str(_dead_pid()))
    other.rename(tmp_path / f'{RELOAD_MARKER_PREFIX}opts')   # not a port: not a marker name
    assert discard_stale_reload_markers(tmp_path) == []
    assert link.is_symlink() and target.exists()
    assert (tmp_path / f'{RELOAD_MARKER_PREFIX}opts').exists()


def test_t5_a_staged_write_is_removed_only_when_its_writer_is_gone(tmp_path):
    dead = tmp_path / f'{RELOAD_MARKER_PREFIX}8001.{_dead_pid()}.{HEX16}'
    live = tmp_path / f'{RELOAD_MARKER_PREFIX}8001.{os.getpid()}.{HEX16}'
    dead.write_text('', encoding='ascii')
    live.write_text('', encoding='ascii')
    assert discard_stale_reload_markers(tmp_path) == [dead]
    assert live.exists()


def test_t5_the_marker_is_published_whole_by_a_rename(tmp_path, monkeypatch):
    """The marker is never seen without its full id: the staged file carries it and the rename publishes it."""
    marker = tmp_path / f'{RELOAD_MARKER_PREFIX}8001'
    renames = []
    real_replace = os.replace

    def watching_replace(source, destination):
        renames.append((Path(source).name, Path(source).read_text(encoding='ascii'), Path(destination).exists()))
        real_replace(source, destination)

    monkeypatch.setattr(os, 'replace', watching_replace)
    serve_docs._write_reload_marker(marker)
    assert len(renames) == 1, 'the marker was not published by a rename'
    staged, content, existed = renames[0]
    assert staged.startswith(f'{marker.name}.{os.getpid()}.'), staged
    assert (content, existed) == (str(os.getpid()), False)
    assert marker.read_text(encoding='ascii') == str(os.getpid())
    assert [p.name for p in tmp_path.iterdir()] == [marker.name]


def test_t6_a_marker_replaced_after_it_was_read_is_kept(tmp_path, monkeypatch):
    """A new listener on that port publishes between the read and the removal: its marker stays."""
    marker = _marker(tmp_path, 8001, str(_dead_pid()))

    def replaced_meanwhile(pid):
        serve_docs._write_reload_marker(marker)   # a new inode with this live process's id
        return False

    monkeypatch.setattr(serve_docs, 'process_exists', replaced_meanwhile)
    assert discard_stale_reload_markers(tmp_path) == []
    assert marker.read_text(encoding='ascii') == str(os.getpid())


def _old_int_parse(monkeypatch):
    """The parse before review-l3c1 R-1/R-2: anything ``int`` accepts is a process id."""
    monkeypatch.setattr(serve_docs, 'parse_process_id', int)


def _kept_and_reported(directory: Path, path: Path, monkeypatch) -> bool:
    """Run the sweep; True when *path* is kept, reported, and the sweep did not fail."""
    logger = mock.Mock()
    monkeypatch.setattr(serve_docs, '_logger', logger)
    try:
        removed = discard_stale_reload_markers(directory)
    except (OverflowError, ValueError):
        return False
    return removed == [] and path.exists() and logger.warning.call_count == 1 and path in logger.warning.call_args.args


_NOT_A_PROCESS_ID = {
    'huge': lambda dead: '9' * 30,
    'negative': lambda dead: f'-{dead}',
    'plus-sign': lambda dead: f'+{dead}',
    'whitespace': lambda dead: f' {dead} \n',
    'underscore': lambda dead: f'{str(dead)[:1]}_{str(dead)[1:]}',
    'zero': lambda dead: '0',
}


@pytest.mark.parametrize('protected', [True, False], ids=['fix', 'negative-control'])
@pytest.mark.parametrize('case', sorted(_NOT_A_PROCESS_ID))
def test_t7_a_marker_whose_content_is_no_process_id_is_kept_and_reported(tmp_path, monkeypatch, case, protected):
    """Review-l3c1 R-1/R-2: only ASCII digits in 1..pid_t max are a process id.

    ``int`` accepts a sign, spaces and underscores; ``os.kill`` probes a process
    group for a negative id and every process for 0, and overflows beyond a C
    int (the listener failed to start). The negative control restores ``int``:
    the marker is removed, unreported, or the sweep fails.
    """
    if not protected:
        _old_int_parse(monkeypatch)
    odd = _marker(tmp_path, 8001, _NOT_A_PROCESS_ID[case](_dead_pid()))
    assert _kept_and_reported(tmp_path, odd, monkeypatch) is protected


@pytest.mark.parametrize('protected', [True, False], ids=['fix', 'negative-control'])
@pytest.mark.parametrize('writer', ['0', '9' * 30])
def test_t8_a_staged_name_whose_writer_is_no_process_id_is_kept_and_reported(tmp_path, monkeypatch, writer, protected):
    """The writer field of a staged name obeys the same rule (a sign, space or underscore never matches the name)."""
    if not protected:
        _old_int_parse(monkeypatch)
    staged = tmp_path / f'{RELOAD_MARKER_PREFIX}8001.{writer}.{HEX16}'
    staged.write_text('', encoding='ascii')
    assert _kept_and_reported(tmp_path, staged, monkeypatch) is protected


@pytest.mark.parametrize('suffix', ['0123abcd', HEX16 + '0', 'ABCDEF0123456789'])
def test_t9_only_replace_files_own_suffix_is_a_staged_marker(tmp_path, suffix):
    """Review-l3c1 R-4: the sweep owns exactly the names its producer makes (durability.TEMPORARY_SUFFIX)."""
    dead = _dead_pid()
    foreign = tmp_path / f'{RELOAD_MARKER_PREFIX}8001.{dead}.{suffix}'
    own = tmp_path / f'{RELOAD_MARKER_PREFIX}8001.{dead}.{HEX16}'
    foreign.write_text('', encoding='ascii')
    own.write_text('', encoding='ascii')
    assert discard_stale_reload_markers(tmp_path) == [own]
    assert foreign.exists()


def test_t10_another_users_marker_is_kept(tmp_path, monkeypatch):
    """Review-l3c1 R-3a: ownership is this user's files only; a dead listener of another user is not ours."""
    stale = _marker(tmp_path, 8001, str(_dead_pid()))
    monkeypatch.setattr(serve_docs.os, 'getuid', lambda: stale.lstat().st_uid + 1)
    assert discard_stale_reload_markers(tmp_path) == []
    assert stale.exists()


class _RestartedServer(_StoppedServer):
    """Restarts the serving loop in place once (a resident reload), then stops as on Ctrl-C."""

    def __init__(self, marker: Path):
        super().__init__(marker)
        self.runs = 0

    def serve_forever(self):
        self.runs += 1
        if self.runs == 1:
            self.marker.unlink()          # so the restart must publish it again
            raise serve_docs._ReloadServer
        super().serve_forever()


@pytest.mark.skipif(not hasattr(signal, 'SIGHUP'), reason='reload markers need SIGHUP')
def test_t11_a_resident_restart_republishes_the_marker_atomically(tmp_path, monkeypatch):
    """Review-l3c1 R-3b: the in-place restart publishes through ``_write_reload_marker`` as the start does."""
    monkeypatch.setattr(serve_docs, '_SEARCH_AVAILABLE', False)
    own = tmp_path / f'{RELOAD_MARKER_PREFIX}8002'
    published = []
    write = serve_docs._write_reload_marker
    monkeypatch.setattr(serve_docs, '_write_reload_marker', lambda marker: (published.append(marker), write(marker)))
    server = _RestartedServer(own)
    serve_docs._serve_until_stopped(server, own, True, resident=True)
    assert server.runs == 2
    assert published == [own, own], 'the resident restart did not republish through _write_reload_marker'
    assert server.seen == {own.name: str(os.getpid())}
    assert not own.exists()


_ARABIC_INDIC = str.maketrans('0123456789', '٠١٢٣٤٥٦٧٨٩')


def test_t12_a_marker_name_with_non_ascii_digits_is_not_a_marker(tmp_path):
    """The name pattern takes ASCII digits only (``[0-9]``; ``\\d`` matches any Unicode digit)."""
    foreign = _marker(tmp_path, 8001, str(_dead_pid()))
    foreign = foreign.rename(tmp_path / (RELOAD_MARKER_PREFIX + '8001'.translate(_ARABIC_INDIC)))
    assert discard_stale_reload_markers(tmp_path) == []
    assert foreign.exists()


@pytest.mark.parametrize('content', ['\u0663', ' 3 ', '+3', '3_0', '0', '-3'])
def test_t13_a_reload_signals_only_a_marker_that_spells_a_process_id(tmp_path, monkeypatch, content):
    """review-c5e1 S1: the reload reader and the stale-marker sweep parse the marker alike
    (``common.scratch.parse_process_id``). ``int`` reads ' 3 ', '+3', '3_0', '0' and '-3' as ids that are
    in the listener list here; '\u0663' is refused already by the ASCII decoding of the marker."""
    marker = tmp_path / f'{RELOAD_MARKER_PREFIX}8000'
    marker.write_bytes(content.encode('utf-8'))
    signals = []
    monkeypatch.setattr(serve_docs.os, 'kill', lambda pid, sig: signals.append((pid, sig)))
    with pytest.raises(SystemExit):
        serve_docs._reload_listener(marker, 8000, [3, 30, 0, -3])
    assert signals == []


def test_t13_a_marker_of_a_listener_is_signalled(tmp_path, monkeypatch):
    marker = _marker(tmp_path, 8000, '3')
    signals = []
    monkeypatch.setattr(serve_docs.os, 'kill', lambda pid, sig: signals.append((pid, sig)))
    serve_docs._reload_listener(marker, 8000, [3])
    assert signals == [(3, signal.SIGHUP)]


def test_t14_a_listener_list_keeps_every_process_id_lsof_prints(monkeypatch):
    """review-c5e1 S1: a field that is no process id is skipped, not a reason to report no listener."""
    listing = subprocess.CompletedProcess([], 0, stdout='12\n\u00b2\n34\n\u0663\n0\n', stderr='')
    monkeypatch.setattr(serve_docs.subprocess, 'run', lambda *args, **kwargs: listing)
    assert serve_docs._find_pids(8000) == [12, 34]
