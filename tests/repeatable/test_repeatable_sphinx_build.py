"""Integration tests: a real ``sphinx-build -b html`` of a tiny vi/en project.

Builds a minimal multilingual project in a temp dir and asserts the
repeatable_builder extension's end-to-end behaviour:

* vi build keeps its records in the environment and writes the derived PO,
  only when a build changes the records or the PO is missing.
* vi HTML carries semantic provenance while preserving literal hint punctuation.
* the English (source) build writes no catalogue and emits no hint markers.

Run: python3 -m pytest tests/repeatable/test_repeatable_sphinx_build.py -q
"""

from __future__ import annotations

import sys
from pathlib import Path
from textwrap import dedent

import pytest

pytest.importorskip("sphinx.application")
from sphinx.application import Sphinx  # noqa: E402

_REPO_ROOT = Path(__file__).resolve().parents[2]
_EXT_DIR = _REPO_ROOT / "build_files" / "extensions"
_TOOLS_DIR = _REPO_ROOT / "tools"
for _p in (_EXT_DIR, _TOOLS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

_INDEX_RST = dedent("""\
    Node Wrangler
    =============

    Intro paragraph that is left untranslated.

    Mask
        The mask description body.

    .. glossary::

       Materials
          The surface appearance of an object.

    `Stable Release <https://www.blender.org/download/>`__
        A stable package.

    .. container:: toc-cards

       .. container:: card

          :doc:`child`

    .. toctree::

       Child Page <child>
    """)

_CHILD_RST = dedent("""\
    Child Page
    ==========
    """)

_CONF_PY = dedent(f"""\
    import sys
    sys.path.insert(0, {str(_EXT_DIR)!r})
    sys.path.insert(0, {str(_TOOLS_DIR)!r})

    project = "Repeatable Test"
    version = "1.0"
    extensions = ["repeatable_builder"]
    html_theme = "basic"
    locale_dirs = ["locale"]
    gettext_compact = "messages"
    repeatable_po_filename = "repeatable.po"
    is_pilling_repeatable = True
    """)

_PO = dedent("""\
    msgid ""
    msgstr ""
    "Content-Type: text/plain; charset=UTF-8\\n"

    msgid "Node Wrangler"
    msgstr "Trình Thao Tác Nút [Node Wrangler]"

    msgid "Mask"
    msgstr "Màn Chắn Lọc [Mask]"

    msgid "Materials"
    msgstr "Materials [Nguyên Vật Liệu]"

    msgid "`Stable Release <https://www.blender.org/download/>`__"
    msgstr "`Bản Phát Hành Ổn Định (Stable Release) <https://www.blender.org/download/>`__"

    msgid "Child Page"
    msgstr "Trang Con (Child Page)"
    """)


def _write_project(root: Path) -> None:
    """Lay out a minimal Sphinx project with a vi catalogue."""
    (root / "conf.py").write_text(_CONF_PY, encoding="utf-8")
    (root / "index.rst").write_text(_INDEX_RST, encoding="utf-8")
    (root / "child.rst").write_text(_CHILD_RST, encoding="utf-8")
    lc_messages = root / "locale" / "vi" / "LC_MESSAGES"
    lc_messages.mkdir(parents=True, exist_ok=True)
    (lc_messages / "messages.po").write_text(_PO, encoding="utf-8")


def _app(root: Path, out_name: str, language: "str | None", fresh: bool = True, **overrides) -> Sphinx:
    """Run an in-process HTML build; return the application."""
    if language:
        overrides["language"] = language
    app = Sphinx(
        srcdir=str(root),
        confdir=str(root),
        outdir=str(root / out_name),
        doctreedir=str(root / f"{out_name}.doctrees"),
        buildername="html",
        confoverrides=overrides,
        freshenv=fresh,
    )
    app.build()
    return app


def _build(root: Path, out_name: str, language: "str | None") -> Path:
    """Run an in-process HTML build; return the output directory."""
    return Path(_app(root, out_name, language).outdir)


def _records(root: Path, language: str) -> dict:
    """The records a fresh build keeps in its environment, by document."""
    return _app(root, language, language).env.repeatable_records


@pytest.fixture()
def project(tmp_path: Path) -> Path:
    _write_project(tmp_path)
    return tmp_path


# ---------------------------------------------------------------------------
# Translated (vi) build
# ---------------------------------------------------------------------------


def test_vi_build_writes_the_catalogue_and_no_other_inventory(project: Path):
    outdir = _build(project, "vi", "vi")
    assert (outdir / "repeatable.po").is_file()
    assert sorted(path.name for path in outdir.glob("repeatable*")) == ["repeatable.po"]


def _identity(path: Path):
    info = path.stat()
    return info.st_ino, info.st_mtime_ns, info.st_size


def test_a_build_that_reads_nothing_keeps_the_catalogue(project: Path):
    outdir = _build(project, "vi", "vi")
    before = _identity(outdir / "repeatable.po")
    _app(project, "vi", "vi", fresh=False)
    assert _identity(outdir / "repeatable.po") == before


def test_a_build_that_changes_records_rewrites_the_catalogue(project: Path):
    outdir = _build(project, "vi", "vi")
    (project / "child.rst").write_text(_CHILD_RST + "\n.. rubric:: Mask\n", encoding="utf-8")
    _app(project, "vi", "vi", fresh=False)
    from sphinx_intl.catalog import load_po

    catalog = load_po(str(outdir / "repeatable.po"))
    assert any(path.endswith("/child.rst") and line == 4 for path, line in catalog.get("Mask").locations)


def test_a_missing_catalogue_is_written_again(project: Path):
    outdir = _build(project, "vi", "vi")
    expected = (outdir / "repeatable.po").read_bytes()
    (outdir / "repeatable.po").unlink()
    _app(project, "vi", "vi", fresh=False)
    assert (outdir / "repeatable.po").read_bytes() == expected


@pytest.mark.parametrize("failed", [True, False])
def test_a_changed_build_that_writes_no_catalogue_removes_it(project: Path, failed: bool):
    """A failed build, or one with ``is_check_repeatable`` off, that changed the records."""
    import repeatable_builder

    outdir = _build(project, "vi", "vi")
    (project / "child.rst").write_text(_CHILD_RST + "\n.. rubric:: Mask\n", encoding="utf-8")
    if failed:
        original = repeatable_builder._write_artifacts

        def fail(app, records_by_doc):
            raise RuntimeError("a later build-finished step failed")
        repeatable_builder._write_artifacts = fail
        try:
            app = _app(project, "vi", "vi", fresh=False)
        except Exception:
            app = None
        finally:
            repeatable_builder._write_artifacts = original
        assert app is None
        # Sphinx calls build-finished again with the exception.
    else:
        _app(project, "vi", "vi", fresh=False, is_check_repeatable=False)
    assert not (outdir / "repeatable.po").exists()
    _app(project, "vi", "vi", fresh=False)
    assert (outdir / "repeatable.po").is_file()


def test_vi_po_loads_with_sphinx_intl(project: Path):
    outdir = _build(project, "vi", "vi")
    from sphinx_intl.catalog import load_po

    catalog = load_po(str(outdir / "repeatable.po"))
    ids = {message.id for message in catalog if message.id}
    assert {"Node Wrangler", "Mask"} <= ids


def test_vi_html_has_nonvisual_provenance_and_literal_punctuation(project: Path):
    outdir = _build(project, "vi", "vi")
    html = (outdir / "index.html").read_text(encoding="utf-8")
    assert 'data-reading-hint="[Node Wrangler]"' in html
    assert 'data-reading-hint="[Mask]"' in html
    assert "i18n-en-hint" not in html
    assert "Màn Chắn Lọc [Mask]" in html


def test_vi_html_marks_navigation_provenance(project: Path):
    outdir = _build(project, "vi", "vi")
    html = (outdir / "index.html").read_text(encoding="utf-8")
    assert html.count('data-reading-hint="(Child Page)"') >= 2
    assert 'data-reading-hint-source="Child Page"' in html
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    assert soup.select_one('.sphinxsidebar a [data-reading-hint="(Child Page)"]')


def test_vi_html_preserves_external_link(project: Path):
    outdir = _build(project, "vi", "vi")
    html = (outdir / "index.html").read_text(encoding="utf-8")
    assert 'data-reading-hint="(Stable Release)"' in html
    assert 'href="https://www.blender.org/download/"' in html


def test_vi_glossary_metadata_preserves_native_translation(project: Path):
    outdir = _build(project, "vi", "vi")
    html = (outdir / "index.html").read_text(encoding="utf-8")
    assert 'data-reading-hint="[Nguyên Vật Liệu]"' in html
    assert 'data-reading-hint-side="native"' in html
    assert "Materials [Nguyên Vật Liệu]" in html


def test_vi_records_flag_glossary_terms(project: Path):
    records = [rec for recs in _records(project, "vi").values() for rec in recs]
    assert {"Node Wrangler", "Mask"} <= {rec.msgid for rec in records}
    glossary = [r for r in records if r.is_glossary]
    assert glossary and all(r.msgid == "Materials" for r in glossary)
    # Non-glossary records (heading/term) are not flagged.
    assert any(not r.is_glossary for r in records)


# ---------------------------------------------------------------------------
# Source (English) build
# ---------------------------------------------------------------------------


def test_en_build_writes_no_catalogue_and_no_pill(project: Path):
    outdir = _build(project, "en", None)
    assert not list(outdir.glob("repeatable*"))
    html = (outdir / "index.html").read_text(encoding="utf-8")
    assert "i18n-en-hint" not in html
