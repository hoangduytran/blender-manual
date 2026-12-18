"""One shared catalogue capture per save (owner 16:36 UTC, point 6)."""

import os
from pathlib import Path
import sys
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))

from livehtml.source_snapshots import read_stable  # noqa: E402
from translations import catalogue_capture  # noqa: E402
from translations.incremental_compiler import _read_source  # noqa: E402
from translations.po_delta import Unsupported  # noqa: E402


@pytest.fixture
def catalogue(tmp_path):
    path = tmp_path / 'blender_manual.po'
    path.write_bytes(b'msgid "a"\nmsgstr "b"\n')
    return path


def test_the_compiler_reuses_the_snapshot_read_of_an_unchanged_catalogue(catalogue):
    before = catalogue_capture.counts()
    data, signature = read_stable(catalogue)
    assert _read_source(catalogue) == (data, list(signature))
    after = catalogue_capture.counts()
    assert after['reads'] - before['reads'] == 1 and after['reused'] - before['reused'] == 1


def test_a_changed_catalogue_is_read_again_even_with_the_same_size_and_time(catalogue):
    read_stable(catalogue)
    stamp = catalogue.stat()
    catalogue.write_bytes(b'msgid "a"\nmsgstr "c"\n')  # same size
    os.utime(catalogue, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))  # same modification time
    before = catalogue_capture.counts()
    data, _ = _read_source(catalogue)
    assert data == b'msgid "a"\nmsgstr "c"\n'
    assert catalogue_capture.counts()['reads'] - before['reads'] == 1


def test_a_linked_catalogue_is_refused(catalogue, tmp_path):
    link = tmp_path / 'linked.po'
    link.symlink_to(catalogue)
    with pytest.raises(ValueError):
        read_stable(link)
    with pytest.raises(Unsupported):
        _read_source(link)


def test_the_capture_is_never_written(catalogue):
    original = catalogue.read_bytes()
    stamp = catalogue.stat().st_mtime_ns
    read_stable(catalogue)
    _read_source(catalogue)
    assert catalogue.read_bytes() == original and catalogue.stat().st_mtime_ns == stamp


def test_a_capture_with_a_whole_second_time_inside_the_coarse_tick_is_read_again(catalogue):
    """Racy-timestamp guard: a coarse file system keeps the identity of a same-second rewrite."""
    now = time.time_ns()
    whole = now - now % 1_000_000_000
    os.utime(catalogue, ns=(whole, whole))
    read_stable(catalogue)
    before = catalogue_capture.counts()
    _read_source(catalogue)
    assert catalogue_capture.counts()['reads'] - before['reads'] == 1


def test_an_old_whole_second_time_is_not_racy(catalogue):
    old = (int(time.time()) - 10) * 1_000_000_000
    os.utime(catalogue, ns=(old, old))
    read_stable(catalogue)
    before = catalogue_capture.counts()
    _read_source(catalogue)
    assert catalogue_capture.counts()['reused'] - before['reused'] == 1
