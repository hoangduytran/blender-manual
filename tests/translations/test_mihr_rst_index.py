"""Source-line index of English paragraphs from the doctree (owner 16:33 UTC, English RST)."""

from pathlib import Path
import sys

from docutils.core import publish_doctree
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))

from translations.mihr_rst_index import ParagraphIndex, resolve  # noqa: E402

SOURCE = '''\
*****
Title
*****

First paragraph of the section,
over two lines.

- A list item
  that wraps.
- Another item.

:Field: Field body text.

Term
   Definition text.

+-------+-------+
| cell  | other |
+-------+-------+

Last paragraph.
'''


@pytest.fixture
def page():
    data = SOURCE.encode('utf-8')
    document = publish_doctree(SOURCE, source_path='page.rst', settings_overrides={'report_level': 5})
    return data, document, ParagraphIndex.build(document, data, 'page.rst')


def text_at(document, entry):
    return resolve(document, entry.path).astext()


def test_every_plain_paragraph_is_located_on_its_own_lines(page):
    data, document, index = page
    lines = SOURCE.splitlines()
    located = {text_at(document, entry): (entry.first, entry.last) for entry in index.entries}
    assert located['First paragraph of the section,\nover two lines.'] == (4, 5)
    assert located['Last paragraph.'] == (lines.index('Last paragraph.'),) * 2
    assert located['Definition text.'] == (lines.index('   Definition text.'),) * 2


def test_marker_lines_are_validated_with_the_marker(page):
    data, document, index = page
    lines = SOURCE.splitlines()
    marked = {text_at(document, entry): entry for entry in index.entries if entry.marker}
    item = marked['A list item\nthat wraps.']
    assert (item.first, item.last) == (lines.index('- A list item'), lines.index('  that wraps.'))
    assert marked['Field body text.'].first == lines.index(':Field: Field body text.')


def test_a_table_cell_is_not_indexed_so_its_edit_renders_natively(page):
    data, document, index = page
    cell = SOURCE.splitlines().index('| cell  | other |')
    assert 'cell' not in [text_at(document, entry) for entry in index.entries]
    assert index.covering(data, [(cell, cell)]) is None


def test_an_edit_inside_one_paragraph_is_covered_by_it(page):
    data, document, index = page
    found = index.covering(data, [(5, 5)])
    assert [text_at(document, entry) for entry in found] == ['First paragraph of the section,\nover two lines.']


def test_an_edit_across_a_paragraph_boundary_or_a_heading_is_not_covered(page):
    data, document, index = page
    assert index.covering(data, [(5, 6)]) is None  # into the blank line after it
    assert index.covering(data, [(1, 1)]) is None  # the title


def test_the_index_refuses_another_revision(page):
    data, document, index = page
    with pytest.raises(ValueError):
        index.covering(data + b'\n', [(4, 4)])


def test_included_content_is_not_indexed():
    data = b'Para.\n'
    document = publish_doctree('Para.\n', source_path='other.rst', settings_overrides={'report_level': 5})
    assert ParagraphIndex.build(document, data, 'page.rst').entries == []
