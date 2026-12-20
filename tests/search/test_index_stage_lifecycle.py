"""A search-index write stages in an owned folder that a killed writer's successor removes (CP8 C5 L3c-2).

``write_index`` used to stage a loose ``.<index>.XXXX`` temporary beside the
index; a kill left it and nothing removed it (inventory row 35, F-9). It now
stages in an :class:`common.scratch.OwnedScratch` folder beside the index, and
the next write removes the folders whose owner lock nobody holds.
"""
from __future__ import annotations

import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import textwrap

import pytest

TOOLS = Path(__file__).resolve().parents[2] / 'tools'
sys.path.insert(0, str(TOOLS))

from common.scratch import SCRATCH_OWNER, OwnedScratch  # type: ignore[import-not-found]  # noqa: E402
from search import index_builder  # type: ignore[import-not-found]  # noqa: E402
from search.index_builder import SEARCH_INDEX_STAGE_PREFIX, write_index  # type: ignore[import-not-found]  # noqa: E402

INDEX = 'searchindex.pkl.gz'
CHILD_TIMEOUT = 30
# A writer killed after its temporary is durable and before it is published.
_KILLED_WRITER = textwrap.dedent('''
    import os, signal, sys
    from pathlib import Path
    sys.path.insert(0, sys.argv[1])
    from search.index_builder import write_index
    def die():
        print('staged', flush=True)
        os.kill(os.getpid(), signal.SIGKILL)
    write_index([], Path(sys.argv[2]), before_publish=die)
''')


def _stages(directory: Path) -> list[Path]:
    return sorted(directory.glob(SEARCH_INDEX_STAGE_PREFIX + '*'))


def test_a_killed_writers_stage_is_removed_by_the_next_write(tmp_path):
    out = tmp_path / INDEX
    out.write_bytes(b'old')
    child = subprocess.run([sys.executable, '-c', _KILLED_WRITER, str(TOOLS), str(out)],
                           capture_output=True, text=True, timeout=CHILD_TIMEOUT)
    assert child.returncode == -signal.SIGKILL and child.stdout == 'staged\n', child.stderr
    [left] = _stages(tmp_path)
    assert (left / SCRATCH_OWNER).is_file() and out.read_bytes() == b'old'   # the kill left the stage
    assert sorted(os.listdir(tmp_path)) == sorted([INDEX, left.name])   # and nothing loose beside the index

    write_index([], out)
    assert _stages(tmp_path) == [] and out.read_bytes() != b'old'
    assert stat.S_IMODE(out.stat().st_mode) == 0o600   # the published index stays private (review S1)


def test_a_live_writers_stage_and_a_loose_legacy_temporary_are_kept(tmp_path):
    out = tmp_path / INDEX
    legacy = tmp_path / f'.{INDEX}.abc123'   # before L3c-2: no owner, no liveness proof
    legacy.write_bytes(b'partial')
    with OwnedScratch(tmp_path, SEARCH_INDEX_STAGE_PREFIX) as live:   # its owner lock is held
        write_index([], out)
        assert _stages(tmp_path) == [live.path]
    assert legacy.read_bytes() == b'partial' and _stages(tmp_path) == []


def test_the_index_is_renamed_from_a_durable_temporary_in_a_stage_beside_it(tmp_path, monkeypatch):
    """The temporary is synced and in a stage on the same device before it is renamed over the index (the
    survivor of the retired ``publish=`` hook test, CP8 C5g2)."""
    out = tmp_path / 'lang' / INDEX
    synced = []
    real_sync_fd = index_builder.sync_fd
    monkeypatch.setattr(index_builder, 'sync_fd', lambda fd: synced.append(os.fstat(fd).st_ino) or real_sync_fd(fd))
    real_replace = index_builder.os.replace
    seen = {}

    def replace(tmp, target):
        tmp = Path(tmp)
        seen.update(stage=tmp.parent, synced=tmp.stat().st_ino in synced, target=Path(target))
        assert tmp.stat().st_dev == out.parent.stat().st_dev
        real_replace(tmp, target)

    monkeypatch.setattr(index_builder.os, 'replace', replace)
    write_index([], out)
    assert seen['stage'].parent == out.parent and seen['stage'].name.startswith(SEARCH_INDEX_STAGE_PREFIX)
    assert seen['synced'] and seen['target'] == out and out.is_file() and _stages(out.parent) == []


def test_an_abandoned_write_leaves_the_index_and_no_stage(tmp_path):
    out = tmp_path / INDEX
    out.write_bytes(b'old')

    def refuse():
        raise RuntimeError('input changed')

    with pytest.raises(RuntimeError, match='input changed'):
        write_index([], out, before_publish=refuse)
    assert out.read_bytes() == b'old' and sorted(os.listdir(tmp_path)) == [INDEX]
