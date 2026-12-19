"""PO watcher and PO parser (CP8 D1 fixes): change detection by gettext identity, serialised
HTML rebuilds, and location paths that keep hidden folder names."""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace

from search import po_watcher

PO = (
    'msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\n'
    '#: ../../manual/a.rst:1\nmsgctxt "Operator"\nmsgid "Add"\nmsgstr "{a}"\n\n'
    '#: ../../manual/b.rst:1\nmsgctxt "Brush"\nmsgid "Add"\nmsgstr "Cộng"\n\n'
    '#: ../../manual/c.rst:1\nmsgid "Other"\nmsgstr "{c}"\n'
)


def test_a_change_to_one_context_rebuilds_that_contexts_page(tmp_path):
    """Messages that differ only in msgctxt are compared separately."""
    po = tmp_path / "blender_manual.po"
    po.write_text(PO.format(a="Thêm", c="Khác"), encoding="utf-8")
    old = po_watcher._load_po_snapshot(po)
    po.write_text(PO.format(a="Bổ sung", c="Khác nữa"), encoding="utf-8")
    new = po_watcher._load_po_snapshot(po)
    assert po_watcher._find_changed_rst_paths(old, new) == {"manual/a.rst", "manual/c.rst"}


def test_html_rebuilds_of_one_language_never_overlap(tmp_path, monkeypatch):
    """Two quick PO changes start two rebuild threads; their sphinx-builds take turns."""
    po = tmp_path / "locale" / "vi" / "LC_MESSAGES" / "blender_manual.po"
    po.parent.mkdir(parents=True)
    po.write_text(PO.format(a="Thêm", c="Khác"), encoding="utf-8")
    running, overlaps, lock = [0], [], threading.Lock()

    def run(cmd, **_kw):
        with lock:
            running[0] += 1
            overlaps.append(running[0])
        time.sleep(0.05)
        with lock:
            running[0] -= 1

    commands = SimpleNamespace(child_environment=lambda cfg, lang: None, smart_mo_argv=lambda cfg, lang: ["mo"],
                               sphinx_build_argv=lambda cfg, lang, **kw: ["sphinx"])
    monkeypatch.setattr(po_watcher, "_commands", commands)
    monkeypatch.setattr(po_watcher, "_config_for", lambda *a, **k: SimpleNamespace(project_root=tmp_path))
    monkeypatch.setattr(po_watcher, "_rebuild_index", lambda *a, **k: None)
    monkeypatch.setattr(po_watcher.subprocess, "run", run)
    watcher = po_watcher.MultiPOWatcher(tmp_path, tmp_path / "build", invalidate=lambda lang: None)
    state = watcher._langs["vi"]
    before = set(threading.enumerate())
    watcher._on_change("vi", state, 1.0)
    watcher._on_change("vi", state, 2.0)
    for thread in set(threading.enumerate()) - before:
        thread.join(5)
    assert len(overlaps) == 4 and max(overlaps) == 1


def test_po_locations_lose_only_whole_relative_segments(tmp_path):
    """D1 fix (search.po_parser): ``../../`` goes, the dot of a hidden folder stays."""
    from search.po_parser import read_po_file

    po = tmp_path / "x.po"
    po.write_text('msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\n'
                  '#: ../../manual/a.rst:3 ../../.hidden/x.rst:4 ./b.rst\nmsgid "A"\nmsgstr "B"\n',
                  encoding="utf-8")
    (entry,) = read_po_file(po)
    assert entry.locations == [("manual/a.rst", 3), (".hidden/x.rst", 4), ("b.rst", 0)]
