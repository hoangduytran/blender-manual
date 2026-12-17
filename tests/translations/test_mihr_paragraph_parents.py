"""CP-3: which paragraphs MIHR may patch as one standalone ``<p>`` fragment."""
from pathlib import Path

from docutils import nodes
from docutils.core import publish_doctree, publish_parts

from translations.mihr_paragraph_group import PARAGRAPH_PARENTS, is_plain_paragraph  # pyright: ignore

SOURCE = """\
Title
=====

Body sentence.

Term
   Definition sentence.

   Second definition sentence.

- Item sentence.

.. note::

   Note sentence.
"""


def _paragraphs(path):
    tree = publish_doctree(SOURCE, source_path=str(path), settings_overrides={'report_level': 5})
    return {node.astext(): node for node in tree.findall(nodes.paragraph)}


def test_definition_bodies_are_plain_paragraphs_lists_and_admonitions_are_not(tmp_path):
    source = tmp_path / 'x.rst'
    found = _paragraphs(source)
    assert nodes.definition in PARAGRAPH_PARENTS
    plain = {text for text, node in found.items() if is_plain_paragraph(node, Path(source))}
    assert plain == {'Body sentence.', 'Definition sentence.', 'Second definition sentence.'}


def test_definition_paragraph_html_is_the_standalone_fragment():
    # The HTML writer Sphinx's translator inherits emits a <dd> paragraph exactly
    # like a standalone one, so the native byte span and the partial render agree.
    body = publish_parts(SOURCE, writer='html5', settings_overrides={'report_level': 5})['body']
    for text in ('Body sentence.', 'Definition sentence.', 'Second definition sentence.'):
        assert body.count(f'<p>{text}</p>\n') == 1
    assert '<p>Item sentence.</p>\n' not in body  # list items are compact: excluded
