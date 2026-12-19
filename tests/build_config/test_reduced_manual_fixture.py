"""Reduced Manual fixture: selection, toctree pruning, catalogue copies, sync."""

import json
from pathlib import Path

import pytest

from reduced_manual import fixture


def _production(root: Path) -> Path:
    manual = root / "manual"
    (manual / "addons").mkdir(parents=True)
    (manual / "editors" / "preferences").mkdir(parents=True)
    (manual / "glossary").mkdir()
    (manual / "images").mkdir()
    (manual / "conf.py").write_text("# conf\n")
    (manual / "index.rst").write_text("Root\n====\n")
    (manual / "copyright.rst").write_text("C\n=\n")
    (manual / "versions.rst").write_text("V\n=\n")
    (manual / "glossary" / "index.rst").write_text("G\n=\n")
    (manual / "images" / "a.png").write_bytes(b"png")
    (manual / "images" / "unused.png").write_bytes(b"png")
    (manual / "addons" / "index.rst").write_text(
        "Add-ons\n=======\n\n.. toctree::\n\n   node.rst\n\nSee :doc:`/editors/preferences/addons`.\n")
    (manual / "addons" / "node.rst").write_text(
        "Node\n====\n\n.. _node-label:\n\n.. list-table::\n\n   * - .. figure:: /images/a.png\n\n"
        "Uses :ref:`prefs <prefs-label>` and :doc:`/editors/preferences/index`.\n")
    (manual / "editors" / "preferences" / "index.rst").write_text(
        "Prefs\n=====\n\n.. toctree::\n   :maxdepth: 1\n\n   addons.rst\n   themes.rst\n   input.rst\n")
    (manual / "editors" / "preferences" / "addons.rst").write_text(
        ".. _prefs-label:\n\nAddons\n======\n\n:doc:`index` and :doc:`/editors/preferences/themes`.\n")
    for name in ("Makefile", "pyproject.toml", "requirements.txt"):
        (root / name).write_text(name)
    (root / "tools" / "common").mkdir(parents=True)
    (root / "tools" / "common" / "build_config.py").write_text("# resolver\n")
    (root / "build_files" / "theme").mkdir(parents=True)
    (root / "build_files" / "theme" / "x.css").write_text("css")
    lc = root / "locale" / "vi" / "LC_MESSAGES"
    lc.mkdir(parents=True)
    (lc / "blender_manual.po").write_text('msgid ""\nmsgstr ""\n\n#: ../../manual/addons/node.rst:3\nmsgid "A"\nmsgstr "B"\n')
    return root


def test_selection_follows_direct_references_and_figures_in_tables(tmp_path):
    root = _production(tmp_path / "p")
    selection = fixture.select(root / "manual")
    assert selection["selected"] == ["addons/index", "addons/node"]
    assert "editors/preferences/addons" in selection["supporting"]
    assert "images/a.png" in selection["images"] and "images/unused.png" not in selection["images"]
    assert "editors/preferences/index" in selection["out_of_scope_references"] or \
        "editors/preferences/themes" in selection["out_of_scope_references"]


def test_toctree_entries_outside_the_reduced_manual_are_pruned():
    text = "T\n=\n\n.. toctree::\n   :maxdepth: 1\n\n   addons.rst\n   themes.rst\n\nAfter.\n"
    pruned, removed = fixture.prune_toctrees(text, "editors/preferences/index", {"editors/preferences/addons"})
    assert removed == ["editors/preferences/themes"]
    assert "addons.rst" in pruned and "themes.rst" not in pruned and "After." in pruned


def test_prepare_copies_complete_catalogues_and_sync_never_touches_them(tmp_path):
    root = _production(tmp_path / "p")
    target = tmp_path / "t"
    result = fixture.main(["prepare", "--production", str(root), "--target", str(target), "--languages", "vi"])
    assert result == 0
    manifest = json.loads((target / fixture.MANIFEST).read_text())
    po = target / "tests" / "locale" / "vi" / "LC_MESSAGES" / "blender_manual.po"
    assert po.read_bytes() == (root / "locale" / "vi" / "LC_MESSAGES" / "blender_manual.po").read_bytes()
    assert not po.is_symlink() and po.stat().st_ino != (root / "locale/vi/LC_MESSAGES/blender_manual.po").stat().st_ino
    assert manifest["catalogues"]["vi"]["entries"] == 1
    assert "TEST_MODE = True" in (target / "config.py").read_text()
    assert manifest["selection"]["pruned_toctree_entries"]
    inventory = json.loads((target / "tests" / "full_source_inventory.json").read_text())
    assert "editors/preferences/index.rst" in inventory["files"] and "addons/node.rst" in inventory["files"]
    # A test edit to the catalogue survives a sync; an implementation change arrives.
    po.write_text(po.read_text() + "\n# test edit\n")
    (root / "tools" / "common" / "build_config.py").write_text("# resolver v2\n")
    stale = target / "tools" / "obsolete.py"
    stale.write_text("old")
    assert fixture.main(["sync", "--target", str(target)]) == 0
    assert (target / "tools" / "common" / "build_config.py").read_text() == "# resolver v2\n"
    assert po.read_text().endswith("# test edit\n")
    assert not stale.exists() and list((target / ".sync-removed").rglob("obsolete.py"))
    assert fixture.main(["verify", "--target", str(target)]) == 0


def test_prepare_refuses_a_target_inside_production(tmp_path):
    root = _production(tmp_path / "p")
    with pytest.raises(SystemExit):
        fixture.main(["prepare", "--production", str(root), "--target", str(root / "inside")])


def test_added_documents_join_the_selection_and_survive_a_sync(tmp_path):
    root = _production(tmp_path / "p")
    target = tmp_path / "t"
    assert fixture.main(["prepare", "--production", str(root), "--target", str(target), "--languages", "vi",
                         "--add-document", "editors/preferences/addons"]) == 0
    manifest = json.loads((target / fixture.MANIFEST).read_text())
    assert "editors/preferences/addons" in manifest["selection"]["selected"]
    assert manifest["documents"] == ["editors/preferences/addons"]
    assert fixture.main(["sync", "--target", str(target)]) == 0
    manifest = json.loads((target / fixture.MANIFEST).read_text())
    assert "editors/preferences/addons" in manifest["selection"]["selected"]
    with pytest.raises(SystemExit):
        fixture.main(["sync", "--target", str(target), "--add-document", "no/such/page"])


def test_selection_documents_are_the_requested_documents_not_a_supporting_pages_references(tmp_path):
    """D1 fix: ``documents`` is the caller's list; the root index lists only copied documents."""
    root = _production(tmp_path / "p")
    selection = fixture.select(root / "manual", documents=("editors/preferences/addons",))
    assert selection["documents"] == ["editors/preferences/addons"]
    index = fixture.root_index(selection)
    copied = set(selection["selected"]) | set(selection["supporting"])
    hidden = [line.strip().removesuffix(".rst") for line in index.split(":hidden:", 1)[1].splitlines() if line.strip()]
    assert set(hidden) <= copied


def test_sync_dry_run_reports_exactly_what_a_sync_would_change(tmp_path):
    """D1 fix: a dry run compares bytes, top-level files and trees alike, and writes nothing."""
    root = _production(tmp_path / "p")
    target = tmp_path / "t"
    assert fixture.main(["prepare", "--production", str(root), "--target", str(target), "--languages", "vi"]) == 0
    assert fixture._sync_implementation(root, target, dry_run=True) == dict(changed=[], moved_aside=[])
    (root / "Makefile").write_text("Makefile v2")
    (root / "tools" / "common" / "build_config.py").write_text("# resolver v2\n")
    result = fixture._sync_implementation(root, target, dry_run=True)
    assert result == dict(changed=["Makefile", "tools/common/build_config.py"], moved_aside=[])
    assert (target / "Makefile").read_text() == "Makefile"
    assert (target / "tools" / "common" / "build_config.py").read_text() == "# resolver\n"
    assert fixture._sync_implementation(root, target)["changed"] == result["changed"]
