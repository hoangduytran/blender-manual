"""DRAFT regression test (proposed for tests/repeatable/test_repeatable_generated_titles.py).

An earlier in-process build in the same process, in a language whose Sphinx catalogue
translates "Todo" (fr), must not change the label the vi build shows.
"""
from sphinx.application import Sphinx

from test_repeatable_generated_titles import (
    test_a_todo_title_is_the_same_english_occurrence_in_every_language as same_occurrence,
)


def test_a_todo_title_does_not_depend_on_an_earlier_build_language(tmp_path):
    earlier = tmp_path / "earlier"
    earlier.mkdir()
    (earlier / "conf.py").write_text("language = 'fr'\n")
    (earlier / "index.rst").write_text("Title\n=====\n")
    Sphinx(earlier, earlier, earlier / "out", earlier / "doctrees", "html",
           status=None, warning=None, freshenv=True).build()
    project = tmp_path / "project"
    project.mkdir()
    same_occurrence(project)
