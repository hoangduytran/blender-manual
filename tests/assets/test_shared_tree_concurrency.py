"""Two writers publishing the same build/shared file at once (B5 under the single-writer rule).

Under exclusive English ownership only English writes build/shared, but two English builds can
still overlap: two launchers on one build root, or a live rebuilder next to a one-shot build. Every
shared write goes through ``common.shared_resources.atomic_copy``. Both writers are held by a
barrier after their temporary copies are written and before either replaces the target, which is
the exact overlap. Neither may fail, the target must stay present for readers throughout, and the
final bytes are one writer's complete copy.
"""
from __future__ import annotations

import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

from common import shared_resources  # noqa: E402


def test_two_writers_of_one_shared_file_neither_fail_nor_expose_a_gap(tmp_path, monkeypatch) -> None:
    shared = tmp_path / "shared" / "_static"
    shared.mkdir(parents=True)
    target = shared / "theme.css"
    target.write_bytes(b"/* before the edit */\n")
    sources = []
    for n in range(2):
        source = tmp_path / f"theme{n}.css"
        source.write_bytes(f"/* edited by writer {n} */\n".encode() * 100)
        sources.append(source)

    both_copied = threading.Barrier(2, timeout=5)
    present_during_overlap: list[bool] = []
    original_copy2 = shared_resources.shutil.copy2

    def copy_then_wait(src, dst, *args, **kwargs):
        result = original_copy2(src, dst, *args, **kwargs)
        both_copied.wait()
        present_during_overlap.append(target.is_file())
        return result
    monkeypatch.setattr(shared_resources.shutil, "copy2", copy_then_wait)

    errors: list[str] = []

    def write(source: Path) -> None:
        try:
            shared_resources.atomic_copy(source, target)
        except Exception as err:  # noqa: BLE001 - the observation is the exception
            errors.append(f"{type(err).__name__}: {err}")
    threads = [threading.Thread(target=write, args=(source,)) for source in sources]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)

    assert not any(thread.is_alive() for thread in threads)
    assert errors == []
    assert present_during_overlap == [True, True]
    assert target.read_bytes() in {source.read_bytes() for source in sources}
    assert [p.name for p in shared.iterdir()] == ["theme.css"]   # no temporary left behind


def test_failed_copy_leaves_target_and_no_temporary(tmp_path, monkeypatch) -> None:
    target = tmp_path / "theme.css"
    target.write_bytes(b"old")

    def broken(src, dst, *args, **kwargs):
        Path(dst).write_bytes(b"partial")
        raise OSError("disk full")
    monkeypatch.setattr(shared_resources.shutil, "copy2", broken)
    with pytest.raises(OSError):
        shared_resources.atomic_copy(tmp_path / "missing.css", target)
    assert target.read_bytes() == b"old"
    assert [p.name for p in tmp_path.iterdir()] == ["theme.css"]
