"""CP-3: which paragraphs MIHR may patch as one standalone ``<p>`` fragment."""
from pathlib import Path

from docutils import nodes
from docutils.core import publish_doctree, publish_parts
import pytest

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


def test_definition_and_admonition_bodies_are_plain_paragraphs_lists_are_not(tmp_path):
    source = tmp_path / 'x.rst'
    found = _paragraphs(source)
    assert nodes.definition in PARAGRAPH_PARENTS
    plain = {text for text, node in found.items() if is_plain_paragraph(node, Path(source))}
    assert plain == {'Body sentence.', 'Definition sentence.', 'Second definition sentence.', 'Note sentence.'}


def test_definition_paragraph_html_is_the_standalone_fragment():
    # The HTML writer Sphinx's translator inherits emits a <dd> paragraph exactly
    # like a standalone one, so the native byte span and the partial render agree.
    body = publish_parts(SOURCE, writer='html5', settings_overrides={'report_level': 5})['body']
    for text in ('Body sentence.', 'Definition sentence.', 'Second definition sentence.', 'Note sentence.'):
        assert body.count(f'<p>{text}</p>\n') == 1
    assert '<p>Item sentence.</p>\n' not in body  # list items are compact: excluded


def test_multi_line_source_paragraph_proves_its_gettext_message(tmp_path):
    from sphinx.util.nodes import extract_messages
    from translations.mihr_paragraph_group import capture_source, source_message  # pyright: ignore
    source = tmp_path / 'x.rst'
    text = "Title\n=====\n\nFirst line of one\nparagraph continues here.\n\nTerm\n   Wrapped definition\n   sentence.\n"
    tree = publish_doctree(text, source_path=str(source), settings_overrides={'report_level': 5})
    messages = {msg: node for node, msg in extract_messages(tree)}
    node = messages['First line of one paragraph continues here.']
    assert node.astext() != 'First line of one paragraph continues here.'  # the doctree keeps the break
    assert source_message(node) == 'First line of one paragraph continues here.'
    captured = capture_source(tree, source)
    assert set(captured) == {'First line of one paragraph continues here.', 'Wrapped definition sentence.'}


@pytest.mark.parametrize('markers, expected', [
    ('0', {'First line of one paragraph continues here.', 'Wrapped definition sentence.'}),
    ('1', {'First line of one paragraph continues here.', 'Term', 'Wrapped definition sentence.'}),
], ids=['paragraph-table', 'markers'])
def test_multi_line_source_paragraph_proves_its_occurrences(tmp_path, monkeypatch, markers, expected):
    """CP8 C3b port of the ``capture_source`` test to the multi lane's ``capture_occurrences``.

    Both locators prove a paragraph written over several source lines by its
    gettext message; the markers also capture the definition term.
    """
    from common.constants import ENV_MIHR_MARKERS
    from translations.mihr_multi_occurrences import capture_occurrences

    monkeypatch.setenv(ENV_MIHR_MARKERS, markers)
    source = tmp_path / 'x.rst'
    text = "Title\n=====\n\nFirst line of one\nparagraph continues here.\n\nTerm\n   Wrapped definition\n   sentence.\n"
    tree = publish_doctree(text, source_path=str(source), settings_overrides={'report_level': 5})
    captured = capture_occurrences(tree, tmp_path, {'x.rst'})
    assert set(captured) == expected
    assert captured['First line of one paragraph continues here.'] == [['x.rst', 4]]
    assert captured['Wrapped definition sentence.'] == [['x.rst', 8]]


def test_message_check_is_opaque_and_only_bounds_size():
    from translations.mihr_paragraph_group import MAX_MESSAGE_CHARACTERS, is_message  # pyright: ignore
    for text in ("L'objet « x » – est prêt…", 'Range 1--2.', 'A [1] note.', '(Bracket.)', 'x', 'Ends'):
        assert is_message(text), text
    for text in ('', None, 3, 'x' * (MAX_MESSAGE_CHARACTERS + 1)):
        assert not is_message(text), text


def _translated(tmp_path, language, messages):
    from sphinx.application import Sphinx
    from translations.mihr_parse import occurrence_copy, translated_paragraph, translating  # pyright: ignore

    source = tmp_path / language
    source.mkdir()
    (source / 'conf.py').write_text(f'language = {language!r}\n')
    (source / 'index.rst').write_text('Title\n=====\n\nPlain English paragraph.\n')
    app = Sphinx(source, source, tmp_path / f'{language}-out', tmp_path / f'{language}-doctrees', 'html',
                 status=None, warning=None, freshenv=True, parallel=1)
    app.build(force_all=True)
    doctree = app.env.get_doctree('index')
    node = next(n for n in doctree.findall(nodes.paragraph))
    with translating(app, 'index'):
        patches = {m: translated_paragraph(app, doctree, node, source / 'index.rst', m) for m in messages}
    for patch in patches.values():
        # No node may keep the scratch parse document (and its environment).
        assert patch is None or all(child._document is None for child in patch.findall())
        assert patch is None or all(child._document is None for child in occurrence_copy(patch).findall())
    return {m: None if p is None else p.astext() for m, p in patches.items()}


def test_translated_text_comes_from_sphinx_parse_and_smartquotes(tmp_path):
    messages = ["L'objet \"x\" -- prêt...", 'Un *mot* ici.', 'Lien_ ici.', '- une liste', 'Échappé \\* ici.']
    fr = _translated(tmp_path, 'fr', messages)
    # Sphinx's own SmartQuotes for French, applied by Sphinx's class (not MIHR rules).
    assert fr[messages[0]] == 'L\u2019objet \u00ab\u00a0x\u00a0\u00bb \u2013 prêt\u2026'
    # Markup, references, lists and escapes are not one plain Text paragraph.
    assert [fr[m] for m in messages[1:]] == [None, None, None, None]
    vi = _translated(tmp_path, 'vi', messages[:1])
    assert vi[messages[0]] == messages[0]  # docutils has no Vietnamese quotes
