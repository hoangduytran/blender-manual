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

from pathlib import Path

import pytest

from repeatable_project import CHILD_RST, build_app, build_outdir, fresh_records


# ---------------------------------------------------------------------------
# Translated (vi) build
# ---------------------------------------------------------------------------


def test_vi_build_writes_the_catalogue_and_no_other_inventory(project: Path):
    outdir = build_outdir(project, "vi", "vi")
    assert (outdir / "repeatable.po").is_file()
    assert sorted(path.name for path in outdir.glob("repeatable*")) == ["repeatable.po"]


def _identity(path: Path):
    info = path.stat()
    return info.st_ino, info.st_mtime_ns, info.st_size


def test_a_build_that_reads_nothing_keeps_the_catalogue(project: Path):
    outdir = build_outdir(project, "vi", "vi")
    before = _identity(outdir / "repeatable.po")
    build_app(project, "vi", "vi", fresh=False)
    assert _identity(outdir / "repeatable.po") == before


def test_a_build_that_changes_records_rewrites_the_catalogue(project: Path):
    outdir = build_outdir(project, "vi", "vi")
    (project / "child.rst").write_text(CHILD_RST + "\n.. rubric:: Mask\n", encoding="utf-8")
    build_app(project, "vi", "vi", fresh=False)
    from sphinx_intl.catalog import load_po

    catalog = load_po(str(outdir / "repeatable.po"))
    assert any(path.endswith("/child.rst") and line == 4 for path, line in catalog.get("Mask").locations)


def test_a_missing_catalogue_is_written_again(project: Path):
    outdir = build_outdir(project, "vi", "vi")
    expected = (outdir / "repeatable.po").read_bytes()
    (outdir / "repeatable.po").unlink()
    build_app(project, "vi", "vi", fresh=False)
    assert (outdir / "repeatable.po").read_bytes() == expected


def test_a_catalogue_written_again_later_has_the_same_bytes(project: Path, monkeypatch):
    """Regenerating from the same records gives the same bytes, even minutes later.

    ``POT-Creation-Date`` is the time of the REPEAT revision, not the time of
    writing (intermittent failure of 2026-12-19: the regenerated catalogue
    differed in the minute of its header).
    """
    from datetime import datetime, timedelta, timezone

    import repeatable_extract

    outdir = build_outdir(project, "vi", "vi")
    expected = (outdir / "repeatable.po").read_bytes()
    (outdir / "repeatable.po").unlink()

    def later_catalog(*args, creation_date=None, **kwargs):
        """Babel's Catalog, three minutes later wherever the date is left to Babel."""
        if creation_date is None:
            creation_date = datetime.now(timezone.utc) + timedelta(minutes=3)
        return real_catalog(*args, creation_date=creation_date, **kwargs)

    real_catalog = repeatable_extract.Catalog
    monkeypatch.setattr(repeatable_extract, "Catalog", later_catalog)
    build_app(project, "vi", "vi", fresh=False)
    assert (outdir / "repeatable.po").read_bytes() == expected


def test_a_reread_with_the_same_records_keeps_the_catalogue(project: Path):
    """An edit with no REPEAT effect re-reads the document but changes no record."""
    outdir = build_outdir(project, "vi", "vi")
    before = _identity(outdir / "repeatable.po")
    text = (project / "index.rst").read_text(encoding="utf-8")
    (project / "index.rst").write_text(text.replace("left untranslated", "left alone"), encoding="utf-8")
    app = build_app(project, "vi", "vi", fresh=False)
    assert "index" in app.env.all_docs and _identity(outdir / "repeatable.po") == before
    import repeatable_builder

    assert not repeatable_builder._state(app).change


def test_a_line_only_change_rewrites_the_catalogue(project: Path):
    """Locations are in the catalogue, so records that only moved are a change."""
    outdir = build_outdir(project, "vi", "vi")
    before = _identity(outdir / "repeatable.po")
    (project / "child.rst").write_text("\n\n" + CHILD_RST, encoding="utf-8")
    build_app(project, "vi", "vi", fresh=False)
    assert _identity(outdir / "repeatable.po") != before
    from sphinx_intl.catalog import load_po

    catalog = load_po(str(outdir / "repeatable.po"))
    assert [line for path, line in catalog.get("Child Page").locations if path.endswith("/child.rst")] == [4]  # was 2


def test_a_removed_document_with_records_rewrites_the_catalogue(project: Path):
    outdir = build_outdir(project, "vi", "vi")
    (project / "child.rst").unlink()
    text = (project / "index.rst").read_text(encoding="utf-8")
    (project / "index.rst").write_text(text.replace("       Child Page <child>\n", "").replace(
        "          :doc:`child`\n", "          Card\n"), encoding="utf-8")
    build_app(project, "vi", "vi", fresh=False)
    from sphinx_intl.catalog import load_po

    catalog = load_po(str(outdir / "repeatable.po"))
    assert catalog.get("Child Page") is None


@pytest.mark.parametrize("remove", [True, False], ids=["fix", "negative-control"])
def test_a_failed_build_that_changed_records_removes_the_catalogue_and_report(project: Path, remove: bool):
    """The unlink itself is observed right after the failure, before any later build.

    Sphinx drops ``environment.pickle`` after a failed build, so the build
    after it re-reads everything and would rewrite the catalogue anyway: that
    cannot tell the unlink apart. The stale catalogue is removed before the
    hints are written (review C4p-1 S1), so the failing step writes the QA
    report after that removal; only the failed-build removal can take it
    away. The negative control disables that second removal alone and shows
    the report would stay, describing records that changed.
    """
    import repeatable_builder

    outdir = build_outdir(project, "vi", "vi")
    (project / "child.rst").write_text(CHILD_RST + "\n.. rubric:: Mask\n", encoding="utf-8")
    originals = repeatable_builder._write_artifacts, repeatable_builder._remove_artifacts
    removals = []

    def fail(app, records_by_doc, *_revision):
        (Path(app.outdir) / app.config.repeatable_mismatch_filename).write_text("stale", encoding="utf-8")
        raise RuntimeError("a later build-finished step failed")

    def remove_before_the_hints_only(app):
        """The removal before the hints; the failed-build removal disabled."""
        removals.append(app)
        if len(removals) == 1:
            originals[1](app)
    repeatable_builder._write_artifacts = fail
    if not remove:
        repeatable_builder._remove_artifacts = remove_before_the_hints_only
    try:
        with pytest.raises(Exception):
            build_app(project, "vi", "vi", fresh=False)
    finally:
        repeatable_builder._write_artifacts, repeatable_builder._remove_artifacts = originals
    assert not (outdir / "repeatable.po").exists()
    if remove:
        assert not any(outdir.glob("repeatable_mismatch*"))
    else:
        assert len(removals) == 2
        (report,) = outdir.glob("repeatable_mismatch*")
        assert report.read_text(encoding="utf-8") == "stale"  # what the fix prevents


def test_a_changed_build_with_the_check_off_removes_the_catalogue(project: Path):
    outdir = build_outdir(project, "vi", "vi")
    (project / "child.rst").write_text(CHILD_RST + "\n.. rubric:: Mask\n", encoding="utf-8")
    build_app(project, "vi", "vi", fresh=False, is_check_repeatable=False)
    assert not (outdir / "repeatable.po").exists()
    build_app(project, "vi", "vi", fresh=False)
    assert (outdir / "repeatable.po").is_file()


def test_vi_po_loads_with_sphinx_intl(project: Path):
    outdir = build_outdir(project, "vi", "vi")
    from sphinx_intl.catalog import load_po

    catalog = load_po(str(outdir / "repeatable.po"))
    ids = {message.id for message in catalog if message.id}
    assert {"Node Wrangler", "Mask"} <= ids


def test_vi_html_has_nonvisual_provenance_and_literal_punctuation(project: Path):
    outdir = build_outdir(project, "vi", "vi")
    html = (outdir / "index.html").read_text(encoding="utf-8")
    assert 'data-reading-hint="[Node Wrangler]"' in html
    assert 'data-reading-hint="[Mask]"' in html
    assert "i18n-en-hint" not in html
    assert "Màn Chắn Lọc [Mask]" in html


def test_vi_html_marks_navigation_provenance(project: Path):
    outdir = build_outdir(project, "vi", "vi")
    html = (outdir / "index.html").read_text(encoding="utf-8")
    assert html.count('data-reading-hint="(Child Page)"') >= 2
    assert 'data-reading-hint-source="Child Page"' in html
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    assert soup.select_one('.sphinxsidebar a [data-reading-hint="(Child Page)"]')


def test_vi_html_preserves_external_link(project: Path):
    outdir = build_outdir(project, "vi", "vi")
    html = (outdir / "index.html").read_text(encoding="utf-8")
    assert 'data-reading-hint="(Stable Release)"' in html
    assert 'href="https://www.blender.org/download/"' in html


def test_vi_glossary_metadata_preserves_native_translation(project: Path):
    outdir = build_outdir(project, "vi", "vi")
    html = (outdir / "index.html").read_text(encoding="utf-8")
    assert 'data-reading-hint="[Nguyên Vật Liệu]"' in html
    assert 'data-reading-hint-side="native"' in html
    assert "Materials [Nguyên Vật Liệu]" in html


def test_vi_records_flag_glossary_terms(project: Path):
    records = [rec for recs in fresh_records(project, "vi").values() for rec in recs]
    assert {"Node Wrangler", "Mask"} <= {rec.msgid for rec in records}
    glossary = [r for r in records if r.is_glossary]
    assert glossary and all(r.msgid == "Materials" for r in glossary)
    # Non-glossary records (heading/term) are not flagged.
    assert any(not r.is_glossary for r in records)


# ---------------------------------------------------------------------------
# Source (English) build
# ---------------------------------------------------------------------------


def test_en_build_writes_no_catalogue_and_no_pill(project: Path):
    outdir = build_outdir(project, "en", None)
    assert not list(outdir.glob("repeatable*"))
    html = (outdir / "index.html").read_text(encoding="utf-8")
    assert "i18n-en-hint" not in html
