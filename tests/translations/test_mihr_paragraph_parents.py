"""CP-3: which gettext occurrences MIHR proves and binds (``capture_occurrences``, ``is_message``, ``mihr_parse``)."""
from pathlib import Path

from docutils import nodes
from docutils.core import publish_doctree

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


def test_paragraphs_under_any_parent_are_eligible_and_their_source_is_checked(tmp_path):
    """CP8 C3f transfer of the paragraph table's parent tests: with markers the parent does not matter.

    Body, definition, list-item and admonition paragraphs are all eligible
    (``is_marked_paragraph``); a compact list item that writes no ``<p>`` of
    its own is refused later, when it is bound (``test_mihr_markers_native``).
    A paragraph from another source is never eligible.
    """
    from translations.mihr_paragraph_group import is_marked_paragraph  # pyright: ignore

    source = tmp_path / 'x.rst'
    found = _paragraphs(source)
    assert set(found) == {'Body sentence.', 'Definition sentence.', 'Second definition sentence.',
                          'Item sentence.', 'Note sentence.'}
    assert all(is_marked_paragraph(node, Path(source)) for node in found.values())
    assert not any(is_marked_paragraph(node, tmp_path / 'other.rst') for node in found.values())


def test_multi_line_source_paragraph_proves_its_occurrences(tmp_path):
    """CP8 C3b port of the ``capture_source`` test to the multi lane's ``capture_occurrences``.

    A paragraph written over several source lines is proved by its gettext
    message; the definition term is captured too (CP-3 M2b, markers).
    """
    from translations.mihr_multi_occurrences import capture_occurrences

    source = tmp_path / 'x.rst'
    text = "Title\n=====\n\nFirst line of one\nparagraph continues here.\n\nTerm\n   Wrapped definition\n   sentence.\n"
    tree = publish_doctree(text, source_path=str(source), settings_overrides={'report_level': 5})
    captured = capture_occurrences(tree, tmp_path, {'x.rst'})
    assert set(captured) == {'First line of one paragraph continues here.', 'Term', 'Wrapped definition sentence.'}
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
    # Element-local markup and escapes are what Sphinx parsed (CP-3 M3, the
    # marker path, MIHR's only one since CP8 C3f); a named reference (a
    # document-wide name) and a list are not one element-local paragraph.
    assert [fr[m] for m in messages[1:]] == ['Un mot ici.', None, None, 'Échappé * ici.']
    vi = _translated(tmp_path, 'vi', messages[:1])
    assert vi[messages[0]] == messages[0]  # docutils has no Vietnamese quotes
