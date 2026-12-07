"""The PO change seam: one watcher, independent consumers (Find, MO + HTML).

Polls are driven by hand (``watcher.poll()``); no watcher thread, server or
build is started, and ``subprocess.run`` is replaced where a rebuild would run.

Run: python3 -m pytest tests/build_config/test_po_changes.py -q
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from common.build_config import MultiLanguageBuildConfig  # noqa: E402
from common.page_mapping import CatalogEntries  # noqa: E402
from common.po_changes import PoChange, PoChangeWatcher, diff_entries, start_watcher  # noqa: E402

PO = '''msgid ""
msgstr ""
"Content-Type: text/plain; charset=UTF-8\\n"

#: ../../manual/a.rst:1
msgid "Hello"
msgstr "{hello}"

#: ../../manual/b.rst:2
msgid "World"
msgstr "Thế giới"
'''


class Recorder:
    def __init__(self, name: str, log: list, stale: bool = False) -> None:
        self.name, self.log, self.stale = name, log, stale

    def needs_initial_refresh(self, language: str, po_path: Path) -> bool:
        return self.stale

    def on_po_change(self, change: PoChange) -> None:
        self.log.append((self.name, change))


def _write_po(root: Path, lang: str, hello: str, mtime: int) -> Path:
    po = root / "locale" / lang / "LC_MESSAGES" / "blender_manual.po"
    po.parent.mkdir(parents=True, exist_ok=True)
    po.write_text(PO.format(hello=hello), encoding="utf-8")
    os.utime(po, (mtime, mtime))
    return po


@pytest.fixture
def project(tmp_path: Path) -> Path:
    _write_po(tmp_path, "vi", "Xin chào", 100)
    (tmp_path / "manual").mkdir()
    for page in ("a.rst", "b.rst"):
        (tmp_path / "manual" / page).write_text("x", encoding="utf-8")
    return tmp_path


def _config(root: Path) -> MultiLanguageBuildConfig:
    return MultiLanguageBuildConfig.from_inputs(root, languages=["vi"], _available_languages=("en", "vi"))


def test_diff_reports_changed_added_and_removed_entries_with_their_pages() -> None:
    docs = {"Hello": frozenset({"a"}), "Gone": frozenset({"g"}), "New": frozenset({"n"}), "Same": frozenset({"s"})}
    old = CatalogEntries({"Hello": "A", "Gone": "G", "Same": "S"}, docs)
    new = CatalogEntries({"Hello": "B", "New": "N", "Same": "S"}, docs)
    assert diff_entries(old, new) == (frozenset({"Hello", "Gone", "New"}), frozenset({"a", "g", "n"}))
    assert diff_entries(None, new) == (frozenset(), frozenset())   # no baseline: unknown, full rebuild


def test_an_edit_reaches_every_listener_in_order_with_the_affected_pages(project: Path) -> None:
    log: list = []
    watcher = PoChangeWatcher(project, [Recorder("find", log), Recorder("html", log)], _config(project))
    watcher.poll()
    assert log == []
    _write_po(project, "vi", "Chào", 200)
    watcher.poll()
    assert [name for name, _ in log] == ["find", "html"]
    change = log[0][1]
    assert log[1][1] is change
    assert (change.language, change.changed_entries, change.affected_documents, change.initial) == (
        "vi", frozenset({"Hello"}), frozenset({"a"}), False)
    assert change.build_config is not None and change.build_config.language_codes == ("en", "vi")


def test_startup_refresh_when_any_listener_is_stale_notifies_all(project: Path) -> None:
    log: list = []
    watcher = PoChangeWatcher(project, [Recorder("find", log, stale=True), Recorder("html", log)], _config(project))
    watcher.poll()
    assert [name for name, _ in log] == ["find", "html"]
    assert log[0][1].initial and log[0][1].affected_documents == frozenset()   # full rebuild


def test_language_added_after_startup_is_tracked_without_configuration(project: Path) -> None:
    log: list = []
    watcher = PoChangeWatcher(project, [Recorder("find", log)], _config(project))
    _write_po(project, "ru", "Привет", 100)
    watcher._sync_langs()
    _write_po(project, "ru", "Здравствуйте", 200)
    watcher.poll()
    assert [(c.language, c.build_config) for _, c in log] == [("ru", None)]


def test_no_consumer_means_no_watcher(project: Path) -> None:
    assert start_watcher(project, [], _config(project)) is None


class _Broken(Recorder):
    def on_po_change(self, change: PoChange) -> None:
        raise RuntimeError("listener bug")


def test_a_failing_listener_neither_stops_the_others_nor_the_watcher(project: Path) -> None:
    log: list = []
    watcher = PoChangeWatcher(project, [_Broken("find", log), Recorder("html", log)], _config(project))
    watcher.poll()
    _write_po(project, "vi", "Chào", 200)
    watcher.poll()                                  # must not raise
    _write_po(project, "vi", "Chào bạn", 300)
    watcher.poll()
    assert [name for name, _ in log] == ["html", "html"]


def test_an_idle_po_notifies_nobody_and_a_save_without_rendered_change_says_so(project: Path) -> None:
    log: list = []
    watcher = PoChangeWatcher(project, [Recorder("html", log)], _config(project))
    for _ in range(3):
        watcher.poll()
    assert log == []                                               # unchanged PO: no notification
    _write_po(project, "vi", "Xin chào", 200)                      # saved, same content
    watcher.poll()
    _write_po(project, "vi", "Chào", 300)
    watcher.poll()
    assert [(c.renders_the_same, c.changed_entries) for _, c in log] == [
        (True, frozenset()), (False, frozenset({"Hello"}))]
