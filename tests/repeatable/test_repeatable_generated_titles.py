"""A title Sphinx generates in the target language keeps its English msgid (REPEAT-JSON.md §4)."""

from __future__ import annotations

from repeatable_project import fresh_records, write_project

from repeatable_json import encode_document
from sphinx.application import Sphinx


def test_a_todo_title_is_the_same_english_occurrence_in_every_language(tmp_path):
    write_project(tmp_path)
    conf = tmp_path / "conf.py"
    conf.write_text(conf.read_text().replace('extensions = ["repeatable_builder"]',
                                             'extensions = ["repeatable_builder", "sphinx.ext.todo"]')
                    + "todo_include_todos = True\n")
    (tmp_path / "child.rst").write_text("Child Page\n==========\n\n.. todo:: Write this page.\n")
    po = tmp_path / "locale" / "vi" / "LC_MESSAGES" / "messages.po"
    po.write_text(po.read_text() + '\nmsgid "Todo"\nmsgstr "Todo [Việc cần làm]"\n')
    vi, fr = fresh_records(tmp_path, "vi"), fresh_records(tmp_path, "fr")
    vi_todo = [record for record in vi["child"] if record.msgid == "Todo"]
    fr_todo = [record for record in fr["child"] if record.msgid == "Todo"]
    assert len(vi_todo) == len(fr_todo) == 1
    assert vi_todo[0].msgstr == "Todo [Việc cần làm]"
    # The text the page shows: Sphinx's own localization, so the fr export
    # lists the label as translated, not as a message to translate.
    assert fr_todo[0].msgstr == "À faire"
    assert not any(record.msgid == "À faire" for record in fr["child"])
    # So the page's English occurrence file is shared by both languages.
    assert encode_document("child", "vi", vi["child"])[0] == encode_document("child", "fr", fr["child"])[0]


def test_a_todo_title_does_not_depend_on_an_earlier_build_language(tmp_path):
    """An earlier in-process French build must not change the label the vi build shows.

    Reproduces the intermittent failure of 2026-12-19
    (``docs/incremental-compiler-recovery/conductor/cp8-analysis/intermittent/``):
    without the translator reset in ``repeatable_project.build_app`` the vi record reads "À faire".
    """
    earlier = tmp_path / "earlier"
    earlier.mkdir()
    (earlier / "conf.py").write_text("language = 'fr'\n")
    (earlier / "index.rst").write_text("Title\n=====\n")
    Sphinx(str(earlier), str(earlier), str(earlier / "out"), str(earlier / "doctrees"), "html",
           status=None, warning=None, freshenv=True).build()
    project = tmp_path / "project"
    project.mkdir()
    test_a_todo_title_is_the_same_english_occurrence_in_every_language(project)


def test_a_generated_field_label_keeps_its_english_msgid(tmp_path):
    """The labels Sphinx writes for ``:arg:`` and ``:returns:`` are localized, never a source message."""
    write_project(tmp_path)
    (tmp_path / "child.rst").write_text(
        "Child Page\n==========\n\n.. py:function:: noise(p, q)\n\n"
        "   :arg p: Point.\n   :arg q: Other point.\n   :returns: Value.\n\n:Tham số: Written by the author.\n")
    vi = fresh_records(tmp_path, "vi")["child"]
    fields = [(record.msgid, record.msgstr) for record in vi if record.node_tagname == "field_name"]
    assert ("Parameters", "Tham số") in fields
    assert "Returns" in [msgid for msgid, _msgstr in fields]
    assert [msgid for msgid, _msgstr in fields].count("Tham số") == 1   # the author's own field
    english = fresh_records(tmp_path, "en-gb")["child"]
    assert encode_document("child", "vi", vi)[0] == encode_document("child", "en-gb", english)[0]
