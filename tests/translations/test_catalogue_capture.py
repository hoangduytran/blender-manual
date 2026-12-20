"""One shared catalogue capture per save (owner 16:36 UTC, point 6)."""

import os
from pathlib import Path
import time

import pytest

from translations import catalogue_capture
from translations.catalogue_capture import CaptureCount
from translations.incremental_compiler import _read_source
from translations.po_delta import Unsupported

CLOCK_TICK = catalogue_capture.CLOCK_TICK_FLOOR_NS / 1e9 + 0.005


@pytest.fixture
def catalogue(tmp_path):
    path = tmp_path / 'blender_manual.po'
    path.write_bytes(b'msgid "a"\nmsgstr "b"\n')
    time.sleep(CLOCK_TICK)  # a save LiveHTML reads after its debounce, past the racy window
    return path


def test_the_counts_keep_their_public_spellings():
    """A future caller outside the tests reads counts() by plain key: its spellings are the public contract."""
    counts = catalogue_capture.counts()
    assert set(counts) == {'reads', 'reused'}
    assert all(type(key) is str for key in counts)


def test_the_compiler_reuses_the_snapshot_read_of_an_unchanged_catalogue(catalogue):
    before = catalogue_capture.counts()
    capture = catalogue_capture.read(catalogue)
    assert _read_source(catalogue) == (capture.data, list(capture.signature))
    after = catalogue_capture.counts()
    assert after[CaptureCount.READS] - before[CaptureCount.READS] == 1
    assert after[CaptureCount.REUSED] - before[CaptureCount.REUSED] == 1


def test_a_changed_catalogue_is_read_again_even_with_the_same_size_and_time(catalogue):
    catalogue_capture.read(catalogue)
    stamp = catalogue.stat()
    catalogue.write_bytes(b'msgid "a"\nmsgstr "c"\n')  # same size
    os.utime(catalogue, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))  # same modification time
    before = catalogue_capture.counts()
    data, _ = _read_source(catalogue)
    assert data == b'msgid "a"\nmsgstr "c"\n'
    assert catalogue_capture.counts()[CaptureCount.READS] - before[CaptureCount.READS] == 1


def test_a_linked_catalogue_is_refused(catalogue, tmp_path):
    link = tmp_path / 'linked.po'
    link.symlink_to(catalogue)
    with pytest.raises(ValueError):
        catalogue_capture.read(link)
    with pytest.raises(Unsupported):
        _read_source(link)


def test_the_capture_is_never_written(catalogue):
    original = catalogue.read_bytes()
    stamp = catalogue.stat().st_mtime_ns
    catalogue_capture.read(catalogue)
    _read_source(catalogue)
    assert catalogue.read_bytes() == original and catalogue.stat().st_mtime_ns == stamp


def test_a_capture_with_a_whole_second_time_inside_the_coarse_tick_is_read_again(catalogue):
    """Racy-timestamp guard: a coarse file system keeps the identity of a same-second rewrite."""
    now = time.time_ns()
    whole = now - now % 1_000_000_000
    os.utime(catalogue, ns=(whole, whole))
    catalogue_capture.read(catalogue)
    before = catalogue_capture.counts()
    _read_source(catalogue)
    assert catalogue_capture.counts()[CaptureCount.READS] - before[CaptureCount.READS] == 1


def test_an_old_whole_second_time_is_not_racy(catalogue):
    old = (int(time.time()) - 10) * 1_000_000_000
    os.utime(catalogue, ns=(old, old))
    time.sleep(CLOCK_TICK)  # the change time is the utime call's
    catalogue_capture.read(catalogue)
    before = catalogue_capture.counts()
    _read_source(catalogue)
    assert catalogue_capture.counts()[CaptureCount.REUSED] - before[CaptureCount.REUSED] == 1


@pytest.mark.parametrize('stamp, tick', [
    (1_766_000_000_000_000_000, catalogue_capture.COARSE_TICK_NS),  # whole seconds: HFS+, FAT
    (1_766_000_000_120_000_000, 10_000_000),                        # 10 ms: exFAT
    (1_766_000_000_123_456_000, 1_000),                             # 1 µs
    (1_766_000_000_123_456_789, 1),                                 # 1 ns: APFS, ext4
])
def test_the_tick_follows_the_resolution_a_time_shows(stamp, tick):
    assert catalogue_capture.timestamp_tick(stamp) == tick


@pytest.mark.parametrize('coarse', ['mtime', 'ctime'])
def test_a_recent_coarse_change_time_or_modification_time_is_racy(coarse):
    """Owner 18:52: the guard covers both times; either may carry the coarse resolution."""
    read = 1_766_000_000_500_000_000
    fine, whole = read - 300_000_000 + 7, read - read % 1_000_000_000
    times = (whole, fine) if coarse == 'mtime' else (fine, whole)
    capture = catalogue_capture.Capture(b'', (1, 2, 0, *times), read)
    assert capture.racy()
    later = catalogue_capture.Capture(b'', (1, 2, 0, *times), read + 3_000_000_000)
    assert not later.racy()


@pytest.mark.parametrize('age_ms, racy', [(5, True), (19, True), (30, False)])
def test_a_fine_looking_time_is_racy_within_the_clock_floor(age_ms, racy):
    """Review of 8cf1ce807: a coarse kernel clock (ext4: one jiffy) sets times that look nanosecond-fine."""
    read = 1_766_000_000_500_000_000
    stamp = read - age_ms * 1_000_000 + 123_457  # no trailing zeros: inferred tick 1 ns
    capture = catalogue_capture.Capture(b'', (1, 2, 0, stamp, stamp), read)
    assert catalogue_capture.timestamp_tick(stamp) == 1 and capture.racy() is racy


def test_a_10_ms_time_inside_its_tick_is_racy():
    read = 1_766_000_000_125_000_000
    capture = catalogue_capture.Capture(b'', (1, 2, 0, read - 5_000_000, read - 5_000_000), read)
    assert capture.racy()


def test_bytes_from_another_file_than_the_identity_names_are_read_again(catalogue, tmp_path, monkeypatch):
    """Descriptor-level validation (owner 18:52): the opened file must be the one the path identity named.

    The first open lands on another file (the path pointed elsewhere for
    that instant) while the path's identity before and after the read is
    unchanged; only the descriptor's ``fstat`` tells.
    """
    original = catalogue.read_bytes()
    other = tmp_path / 'other.po'
    other.write_bytes(b'msgid "x"\nmsgstr "y"\n')
    real_open, diverted = os.open, []

    def open_elsewhere_once(path, flags, *args):
        if Path(path) == catalogue and not diverted:
            diverted.append(True)
            return real_open(other, flags, *args)
        return real_open(path, flags, *args)

    monkeypatch.setattr(catalogue_capture.os, 'open', open_elsewhere_once)
    capture = catalogue_capture.read(catalogue)
    assert diverted and capture.data == original
    assert capture.signature == catalogue_capture.signature(catalogue)
