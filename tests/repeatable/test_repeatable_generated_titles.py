"""A title Sphinx generates in the target language keeps its English msgid (REPEAT-JSON.md §4)."""

from __future__ import annotations

import gzip
import pickle

from test_repeatable_sphinx_build import _build, _write_project

from repeatable_json import encode_document


def _records(root, language):
    outdir = _build(root, language, language)
    with gzip.open(outdir / "repeatable.pkl.gz", "rb") as stream:
        return pickle.load(stream)["records_by_doc"]


def test_a_todo_title_is_the_same_english_occurrence_in_every_language(tmp_path):
    _write_project(tmp_path)
    conf = tmp_path / "conf.py"
    conf.write_text(conf.read_text().replace('extensions = ["repeatable_builder"]',
                                             'extensions = ["repeatable_builder", "sphinx.ext.todo"]')
                    + "todo_include_todos = True\n")
    (tmp_path / "child.rst").write_text("Child Page\n==========\n\n.. todo:: Write this page.\n")
    po = tmp_path / "locale" / "vi" / "LC_MESSAGES" / "messages.po"
    po.write_text(po.read_text() + '\nmsgid "Todo"\nmsgstr "Todo [Việc cần làm]"\n')
    vi, fr = _records(tmp_path, "vi"), _records(tmp_path, "fr")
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
