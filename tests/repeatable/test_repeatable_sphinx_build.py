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


# Markup the retired server-side pills wrote (CP8 C4p-3): the browser alone presents reading hints.
SERVER_PILL_MARKUP = ("data-reading-hint", "i18n-en-hint", "i18n-native-hint", "reading-hint-delimiter")


def test_vi_html_has_no_server_pill_markup_and_keeps_literal_text(project: Path):
    outdir = build_outdir(project, "vi", "vi")
    for page in ("index.html", "child.html"):
        html = (outdir / page).read_text(encoding="utf-8")
        assert not [markup for markup in SERVER_PILL_MARKUP if markup in html], page
    html = (outdir / "index.html").read_text(encoding="utf-8")
    for text in ("Trình Thao Tác Nút [Node Wrangler]", "Màn Chắn Lọc [Mask]", "Materials [Nguyên Vật Liệu]",
                 "Trang Con (Child Page)"):
        assert text in html
    # An explicit link keeps its target; no wrapper separates the label from its hint.
    assert ('href="https://www.blender.org/download/">Bản Phát Hành Ổn Định (Stable Release)</a>' in html)


@pytest.mark.parametrize("version", [5, 6], ids=["older-env-version", "current-env-version"])
def test_a_cached_environment_holding_a_retired_pill_node_is_read_again(project: Path, version: int):
    """CP8 C4p-3 retired the former pill renderer's ``i18n_*_hint`` nodes (last written at env_version 3).

    An environment pickle that still names one cannot be loaded: Sphinx then
    starts a fresh environment and reads every document again, whatever
    version it records, and the pages carry no pill markup. (MIHR pins that
    fail to materialize go to a fresh native build: environment_authority.)
    """
    import pickle
    import repeatable_builder  # type: ignore[import-not-found]
    from docutils import nodes

    first = build_app(project, "vi", "vi")
    pickle_path = Path(first.doctreedir) / "environment.pickle"
    env = pickle.loads(pickle_path.read_bytes())
    kept = getattr(repeatable_builder, "i18n_en_hint", None)    # None: retired
    retired = type("i18n_en_hint", (nodes.inline,), {"__module__": "repeatable_builder"})
    setattr(repeatable_builder, "i18n_en_hint", retired)   # only to write the old pickle
    try:
        env.tocs["index"][0] += retired("", "Node Wrangler")
        env.version["repeatable_builder"] = version
        pickle_path.write_bytes(pickle.dumps(env, pickle.HIGHEST_PROTOCOL))
    finally:
        if kept is None:
            delattr(repeatable_builder, "i18n_en_hint")
        else:
            setattr(repeatable_builder, "i18n_en_hint", kept)
    again = build_app(project, "vi", "vi", fresh=False)
    assert again.fresh_env_used
    assert set(again.env.all_docs) == {"index", "child"}
    html = (Path(again.outdir) / "index.html").read_text(encoding="utf-8")
    assert not [markup for markup in SERVER_PILL_MARKUP if markup in html]


def test_the_extension_env_version_invalidates_marked_doctrees(project: Path):
    """An environment of env_version 5 holds the retired marker inlines (C4p-3): it is read again.

    Until C4p-3 the doctree-read marking wrapped each hinted label in a plain
    ``nodes.inline`` carrying ``manual_reading_hint``; it loads without the
    retired module, and the native writer would render it as a bare
    ``<span>``. The env_version bump makes Sphinx discard such environments.
    """
    import pickle
    from docutils import nodes

    first = build_app(project, "vi", "vi")
    pickle_path = Path(first.doctreedir) / "environment.pickle"
    env = pickle.loads(pickle_path.read_bytes())
    marker = nodes.inline()
    marker["manual_reading_hint"] = {"data-reading-hint": "[Node Wrangler]"}
    title = next(env.tocs["index"].findall(nodes.reference))
    marker.extend(title.children)
    title.children = []
    title.append(marker)
    env.version["repeatable_builder"] = 5
    pickle_path.write_bytes(pickle.dumps(env, pickle.HIGHEST_PROTOCOL))
    again = build_app(project, "vi", "vi", fresh=False)
    assert again.fresh_env_used
    html = (Path(again.outdir) / "index.html").read_text(encoding="utf-8")
    assert "<span>Trình Thao Tác Nút [Node Wrangler]</span>" not in html


def test_vi_reading_hints_carry_the_labels_the_server_used_to_mark(project: Path):
    """The labels the retired server markers carried are in the built reading_hints.json (C4p-3 transfer)."""
    import json

    outdir = build_outdir(project, "vi", "vi")
    data = json.loads((outdir / "reading_hints.json").read_text(encoding="utf-8"))
    rows = {text: (text[start:end], side) for text, start, end, side in data["hints"]}
    assert rows["Trình Thao Tác Nút [Node Wrangler]"] == ("[Node Wrangler]", "english_bracket")
    assert rows["Màn Chắn Lọc [Mask]"] == ("[Mask]", "english_bracket")
    assert rows["Bản Phát Hành Ổn Định (Stable Release)"] == ("(Stable Release)", "english_bracket")
    assert rows["Materials [Nguyên Vật Liệu]"] == ("[Nguyên Vật Liệu]", "english_lead")   # native bracket
    texts = [row[0] for row in data["hints"]]
    child = texts.index("Trang Con (Child Page)")
    # The navigation label: the child page's title, and the toctree entry the root page owns.
    assert any(entry[2] == child for entries in data["pages"]["child.html"]["body"].values() for entry in entries)
    assert [entry[1] for entry in data["pages"]["index.html"]["toc"]] == [child]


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


# ---------------------------------------------------------------------------
# Untranslated list of a gettext build (GEN_REPEAT=1 make gettext)
# ---------------------------------------------------------------------------


def _template_messages(outdir: Path) -> dict:
    from sphinx_intl.catalog import load_po

    return {message.id: message.string for message in load_po(str(outdir / "repeatable.po")) if message.id}


@pytest.mark.parametrize("language", ["en", "vi"])
def test_a_gettext_build_writes_the_whole_list_untranslated(project: Path, language: str):
    """Every record's msgid, no msgstr, even for a language with translations or when nothing is read."""
    expected = {record.msgid for records in fresh_records(project, "vi").values() for record in records}
    build_app(project, "pot", language, builder="gettext")
    outdir = Path(build_app(project, "pot", language, fresh=False, builder="gettext",
                            is_repeatable_template=True).outdir)
    messages = _template_messages(outdir)
    assert set(messages) == expected
    assert not any(messages.values())


def test_the_untranslated_list_is_off_by_default_and_only_for_gettext(project: Path):
    plain = Path(build_app(project, "pot", "en", builder="gettext").outdir)
    html = Path(build_app(project, "en", "en", is_repeatable_template=True).outdir)
    assert not (plain / "repeatable.po").exists()
    assert not (html / "repeatable.po").exists()
