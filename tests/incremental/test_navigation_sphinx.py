"""Focused integration: structural changes leave no stale navigation or removed pages (real Sphinx).

A small Vietnamese fixture Manual (two toctree sections, the ``i18n_shards``
extension, per-page MO shards) is built, changed, built again incrementally,
and compared file by file with a clean build of the same final state.

Without the navigation rule an incremental build re-reads only the changed
documents and writes only those: every other page keeps its old sidebar,
prev/next links and titles, and a deleted document's HTML stays in the output.

Run: python3 -m pytest tests/incremental/test_navigation_sphinx.py -q   (about 15 s)
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from babel.messages.pofile import read_po

from incremental_fixture import REPO_ROOT, Project, entry  # noqa: E402

CONF = """
import sys
sys.path[:0] = [{tools!r}, {extensions!r}, {here!r}]
extensions = ['i18n_shards', 'crash_on_write']
locale_dirs = [{shards!r}]
gettext_compact = False
gettext_auto_build = False
language = 'vi'
html_theme = 'alabaster'
"""
PAGES = {
    "index.rst": "Index\n=====\n\n.. toctree::\n   :caption: First\n\n   a\n   b\n\n"
                 ".. toctree::\n   :caption: Second\n\n   sub/c\n",
    "a.rst": "Page A\n======\n\nText a. See :doc:`b`.\n\nSection A1\n----------\n\nMore a.\n",
    "b.rst": "Page B\n======\n\nText b.\n",
    "sub/c.rst": "Page C\n======\n\nText c.\n",
    "crash_on_write.py": "import os\n\n\ndef _crash(app, pagename, *args):\n"
                         "    if pagename == os.environ.get('CRASH_WRITING'):\n"
                         "        raise RuntimeError('interrupted while writing ' + pagename)\n\n\n"
                         "def setup(app):\n    app.connect('html-page-context', _crash)\n",
}
PO = (entry("Page A", "Trang A", locs=("a.rst",)), entry("Text a. See :doc:`b`.", "Chữ a. Xem :doc:`b`.", locs=("a.rst",)),
      entry("Page B", "Trang B", locs=("b.rst",)), entry("Text b.", "Chữ b.", locs=("b.rst",)))


def _sphinx(project: Project, out: Path, doctrees: Path, crash_on: str = "") -> str:
    r = subprocess.run([sys.executable, "-m", "sphinx", "-b", "html", "-d", str(doctrees),
                        str(project.root / "manual"), str(out)], capture_output=True, text=True,
                       env={**os.environ, "CRASH_WRITING": crash_on})
    assert (r.returncode != 0) == bool(crash_on), r.stderr
    return r.stdout


def _html(out: Path) -> dict[str, bytes]:
    return {str(p.relative_to(out)): p.read_bytes() for p in sorted(out.rglob("*.html"))}


def _mtimes(out: Path) -> dict[str, int]:
    return {str(p.relative_to(out)): p.stat().st_mtime_ns for p in out.rglob("*.html")}


@pytest.fixture
def manual(project: Project) -> Project:
    src = project.root / "manual"
    for rel, text in PAGES.items():
        (src / rel).write_text(text, encoding="utf-8")
    (src / "conf.py").write_text(CONF.format(tools=str(REPO_ROOT / "tools"),
                                             extensions=str(REPO_ROOT / "build_files" / "extensions"),
                                             shards=str(project.record.translation_shard_root),
                                             here=str(src)), encoding="utf-8")
    project.write_po(*PO)
    project.compile()
    return project


def _edit(project: Project, rel: str, old: str, new: str) -> None:
    path = project.root / "manual" / rel
    text = path.read_text(encoding="utf-8")
    assert old in text, (rel, old)
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def remove_from_toctree(p: Project) -> None:
    _edit(p, "index.rst", "   b\n", "")
    (p.root / "manual" / "b.rst").write_text(":orphan:\n\n" + PAGES["b.rst"], encoding="utf-8")


def delete_source(p: Project) -> None:
    _edit(p, "index.rst", "   b\n", "")
    _edit(p, "a.rst", " See :doc:`b`.", "")
    (p.root / "manual" / "b.rst").unlink()


def rename(p: Project) -> None:
    (p.root / "manual" / "b.rst").rename(p.root / "manual" / "b2.rst")
    _edit(p, "index.rst", "   b\n", "   b2\n")
    _edit(p, "a.rst", ":doc:`b`", ":doc:`b2`")


def add(p: Project) -> None:
    (p.root / "manual" / "d.rst").write_text("Page D\n======\n\nText d.\n", encoding="utf-8")
    _edit(p, "index.rst", "   sub/c\n", "   sub/c\n   d\n")


def move_between_sections(p: Project) -> None:
    _edit(p, "index.rst", "   b\n", "")
    _edit(p, "index.rst", "   sub/c\n", "   sub/c\n   b\n")


def english_title(p: Project) -> None:
    _edit(p, "b.rst", "Page B\n======", "Page Bee\n========")


def translated_title(p: Project) -> None:
    p.write_po(PO[0], PO[1], entry("Page B", "Trang Bê", locs=("b.rst",)), PO[3])
    p.compile()


def translated_section_title(p: Project) -> None:
    p.write_po(*PO, entry("Section A1", "Mục A1", locs=("a.rst",)))
    p.compile()


@pytest.mark.parametrize("change", [remove_from_toctree, delete_source, rename, add, move_between_sections,
                                    english_title, translated_title, translated_section_title],
                         ids=lambda f: f.__name__)
def test_incremental_build_after_a_structural_change_equals_a_clean_build(manual: Project, change) -> None:
    out, doctrees = manual.root / "build" / "inc", manual.root / "build" / "inc.doctrees"
    _sphinx(manual, out, doctrees)
    change(manual)
    _sphinx(manual, out, doctrees)
    clean = manual.root / "build" / "clean"
    _sphinx(manual, clean, manual.root / "build" / "clean.doctrees")
    incremental, reference = _html(out), _html(clean)
    assert sorted(incremental) == sorted(reference), "stale or missing pages"
    stale = [name for name in reference if incremental[name] != reference[name]]
    assert stale == [], f"pages differ from a clean build: {stale}"


@pytest.mark.parametrize("change", [delete_source, rename], ids=lambda f: f.__name__)
def test_a_build_interrupted_while_writing_is_completed_by_the_next_build(manual: Project, change) -> None:
    out, doctrees = manual.root / "build" / "inc", manual.root / "build" / "inc.doctrees"
    _sphinx(manual, out, doctrees)
    change(manual)
    _sphinx(manual, out, doctrees, crash_on="sub/c")      # environment saved, pages half written
    _sphinx(manual, out, doctrees)                        # must still finish the job
    clean = manual.root / "build" / "clean"
    _sphinx(manual, clean, manual.root / "build" / "clean.doctrees")
    incremental, reference = _html(out), _html(clean)
    assert sorted(incremental) == sorted(reference), "stale or missing pages"
    assert [name for name in reference if incremental[name] != reference[name]] == []
    assert not (doctrees / "incremental_navigation_pending.json").exists()


def test_pending_marker_without_signature_change_is_logged_as_recovery(manual: Project) -> None:
    out, doctrees = manual.root / "build" / "inc", manual.root / "build" / "inc.doctrees"
    _sphinx(manual, out, doctrees)
    marker = doctrees / "incremental_navigation_pending.json"
    marker.write_text('{"removed": []}', encoding="utf-8")
    log = _sphinx(manual, out, doctrees)
    assert "pending navigation recovery; rewriting all" in log
    assert "navigation changed; rewriting all" not in log
    assert not marker.exists()


def test_a_body_translation_edit_still_rewrites_only_its_page(manual: Project) -> None:
    out, doctrees = manual.root / "build" / "inc", manual.root / "build" / "inc.doctrees"
    _sphinx(manual, out, doctrees)
    before = _mtimes(out)
    manual.write_po(PO[0], PO[1], PO[2], entry("Text b.", "Chữ bê.", locs=("b.rst",)))
    manual.compile()
    log = _sphinx(manual, out, doctrees)
    written = sorted(name for name, mtime in _mtimes(out).items() if before.get(name) != mtime)
    # Sphinx's own rule: genindex/search always, index because its toctree names b.
    assert written == ["b.html", "genindex.html", "index.html", "search.html"], written
    assert "navigation changed" not in log


def test_full_compile_after_po_header_edit_rereads_only_changed_page(manual: Project) -> None:
    out, doctrees = manual.root / "build" / "inc", manual.root / "build" / "inc.doctrees"
    _sphinx(manual, out, doctrees)
    shard_times = manual.shard_mtimes()
    manual.write_po(PO[0], PO[1], PO[2], entry("Text b.", "Updated paragraph.", locs=("b.rst",)))
    text = manual.po.read_text(encoding="utf-8")
    manual.po.write_text(text.replace('"Language: vi', '"PO-Revision-Date: 2026-12-08 03:07+0000\\n"\n"Language: vi'),
                         encoding="utf-8")
    assert manual.compile("--force-rebuild") == 0
    log = _sphinx(manual, out, doctrees)
    assert "0 added, 1 changed, 0 removed" in log
    assert "navigation changed" not in log
    assert {name for name, stamp in manual.shard_mtimes().items() if stamp != shard_times[name]} == {"b.mo"}
    assert b"Updated paragraph." in (out / "b.html").read_bytes()
    clean = manual.root / "build" / "clean"
    _sphinx(manual, clean, manual.root / "build" / "clean.doctrees")
    assert _html(out) == _html(clean)


def test_fragment_translation_and_source_edits_rebuild_includers(manual: Project) -> None:
    src = manual.root / "manual"
    fragment = src / "masking.rst.frag"
    fragment.write_text("Shared mask description.\n", encoding="utf-8")
    wrapper = src / "wrapper.rst.frag"
    wrapper.write_text(".. include:: /masking.rst.frag\n", encoding="utf-8")
    for name, included in (("a.rst", fragment), ("b.rst", wrapper)):
        with (src / name).open("a", encoding="utf-8") as f:
            f.write(f"\n.. include:: {included.name}\n")
    manual.write_po(*PO, entry("Shared mask description.", "Mo ta mat na.", locs=(fragment.name,)))
    manual.compile()
    shards = manual.record.shard_lc_dir
    assert not (shards / "masking.rst.mo").exists()
    out, doctrees = manual.root / "build" / "inc", manual.root / "build" / "inc.doctrees"
    _sphinx(manual, out, doctrees)
    assert all(b"Mo ta mat na." in _html(out)[name] for name in ("a.html", "b.html"))
    for source_edit in (False, True):
        before = _mtimes(out)
        if source_edit:
            fragment.write_text("Shared mask description.\n\nNew source paragraph.\n", encoding="utf-8")
            expected = b"New source paragraph."
        else:
            manual.write_po(*PO, entry("Shared mask description.", "Ban dich moi.", locs=(fragment.name,)))
            expected = b"Ban dich moi."
        manual.compile()
        _sphinx(manual, out, doctrees)
        html = _html(out)
        assert all(expected in html[name] for name in ("a.html", "b.html"))
        assert _mtimes(out)["sub/c.html"] == before["sub/c.html"]

    # A new include edge must refresh shard routing even when the PO is unchanged.
    with (src / "sub/c.rst").open("a", encoding="utf-8") as f:
        f.write("\n.. include:: ../masking.rst.frag\n")
    manual.compile()
    _sphinx(manual, out, doctrees)
    assert b"Ban dich moi." in _html(out)["sub/c.html"]
    renamed = fragment.with_name("renamed.rst.frag")
    fragment.rename(renamed)
    for name in ("a.rst", "sub/c.rst", "wrapper.rst.frag"):
        _edit(manual, name, fragment.name, renamed.name)
    manual.write_po(*PO, entry("Shared mask description.", "Ban dich moi.", locs=(renamed.name,)))
    manual.compile()
    _sphinx(manual, out, doctrees)
    assert all(b"Ban dich moi." in _html(out)[name] for name in ("a.html", "b.html", "sub/c.html"))

    _edit(manual, "sub/c.rst", f".. include:: ../{renamed.name}", "")
    (shards / "a.mo").unlink()
    manual.compile()
    assert manual.shard("a").gettext("Shared mask description.") == "Ban dich moi."
    assert manual.shard("sub/c").gettext("Shared mask description.") == "Shared mask description."
    _sphinx(manual, out, doctrees)
    clean = manual.root / "build" / "clean"
    _sphinx(manual, clean, manual.root / "build" / "clean.doctrees")
    assert _html(out) == _html(clean)


@pytest.mark.parametrize("nested", [False, True], ids=["ordinary", "nested"])
def test_gettext_routes_shared_text_to_each_rendered_domain(manual: Project, nested: bool) -> None:
    src = manual.root / "manual"
    shared = "shared.rst.frag" if nested else "shared.rst"
    (src / shared).write_text("Shared include paragraph.\n", encoding="utf-8")
    if nested:
        (src / "intermediate.rst").write_text(
            f":orphan:\n\nIntermediate\n============\n\n.. include:: {shared}\n",
            encoding="utf-8",
        )
    for name, target in (("a", shared), ("b", "intermediate.rst" if nested else shared)):
        page = src / f"{name}.rst"
        page.write_text(page.read_text(encoding="utf-8") + f"\n.. include:: {target}\n",
                        encoding="utf-8")

    pots = manual.root / "build" / "gettext"
    result = subprocess.run(
        [sys.executable, "-m", "sphinx", "-b", "gettext", "-D", "language=en",
         str(src), str(pots)], capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    references = set()
    for name in ("a", "b"):
        with (pots / f"{name}.pot").open("rb") as pot:
            message = read_po(pot).get("Shared include paragraph.")
        assert message is not None
        assert {Path(filename).name for filename, _ in message.locations} == {shared}
        references.update(filename for filename, _ in message.locations)

    out, doctrees = manual.root / "build" / "inc", manual.root / "build" / "inc.doctrees"
    expected = ("a", "b", "intermediate") if nested else ("a", "b", "shared")
    previous = None
    for translation in ("Ban dich dau.", "Ban dich moi."):
        before_shards = manual.shard_mtimes()
        before_html = _mtimes(out)
        manual.write_po(*PO, entry("Shared include paragraph.", translation,
                                   locs=tuple(sorted(references))))
        assert manual.compile() == 0
        build_log = _sphinx(manual, out, doctrees)
        html = _html(out)
        for name in expected:
            rendered = html[f"{name}.html"]
            assert translation.encode() in rendered, name
            assert b"Shared include paragraph." not in rendered, name
            if previous:
                assert previous.encode() not in rendered, name
            assert manual.shard(name).gettext("Shared include paragraph.") == translation
        assert translation.encode() not in html["sub/c.html"]
        if previous:
            assert f"0 added, {len(expected)} changed, 0 removed" in build_log
            after_shards = manual.shard_mtimes()
            assert {name for name, time in after_shards.items() if before_shards.get(name) != time} == {
                f"{name}.mo" for name in expected
            }
            assert _mtimes(out)["sub/c.html"] == before_html["sub/c.html"]
        previous = translation
    clean = manual.root / "build" / "clean"
    _sphinx(manual, clean, manual.root / "build" / "clean.doctrees")
    assert _html(out) == _html(clean)


@pytest.mark.parametrize(("source", "includers", "msgid", "translation"), [
    ("compositing/types/groups.rst",
     ("editors/texture_node/types/groups.rst", "render/shader_nodes/groups.rst"),
     "Group nodes can simplify a node tree by hiding away complexity and reusing functionality.",
     "Các nút nhóm giúp đơn giản hóa cây nút."),
    ("video_editing/edit/montage/modifiers/_common/masking.rst.frag",
     ("video_editing/edit/montage/modifiers/white_balance.rst",
      "video_editing/edit/montage/modifiers/creative/sepia.rst"),
     "Type of input data used for the mask.", "Loại dữ liệu đầu vào cho màn chắn."),
])
def test_real_manual_shared_sources(manual, source, includers, msgid, translation):
    src = manual.root / "manual"
    for name in (source, *includers):
        dest = src / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes((REPO_ROOT / "manual" / name).read_bytes())
    manual.write_po(*PO, entry(msgid, translation, locs=(source,)))
    assert manual.compile() == 0
    out = manual.root / "build" / "real"
    _sphinx(manual, out, manual.root / "build" / "real.doctrees")
    for name in includers:
        domain = str(Path(name).with_suffix(""))
        html = (out / f"{domain}.html").read_text(encoding="utf-8")
        assert translation in html and msgid not in html
        assert manual.shard(domain).gettext(msgid) == translation
    if source.endswith(".frag"):
        assert not (manual.record.shard_lc_dir / Path(source).with_suffix(".mo")).exists()


def test_ordinary_include_edges_change_without_po_edit(manual):
    src = manual.root / "manual"
    (src / "shared.rst").write_text("Shared include paragraph.\n", encoding="utf-8")
    manual.write_po(*PO, entry("Shared include paragraph.", "Ban dich.", locs=("shared.rst",)))
    assert manual.compile() == 0
    original = (src / "a.rst").read_text(encoding="utf-8")
    for content, expected in (
        (".. include:: shared.rst", "Ban dich."),
        ("Example::\n\n   .. include:: shared.rst", "Shared include paragraph."),
        (".. include:: shared.rst\n   :literal:", "Shared include paragraph."),
        (".. include:: shared.rst", "Ban dich."),
        (".. include:: renamed.rst", "Shared include paragraph."),
    ):
        if "renamed.rst" in content:
            (src / "shared.rst").rename(src / "renamed.rst")
        (src / "a.rst").write_text(f"{original}\n{content}\n", encoding="utf-8")
        assert manual.compile() == 0
        assert manual.shard("a").gettext("Shared include paragraph.") == expected
    assert not (manual.record.shard_lc_dir / "shared.mo").exists()
