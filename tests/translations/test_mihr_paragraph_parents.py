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


def test_sentence_class_admits_plain_punctuation_and_rejects_markup():
    from translations.mihr_paragraph_group import is_sentence  # pyright: ignore
    for text in ('Use the X-axis (local) and/or Y; see below.', 'The options are:', 'Un réglage (local) : oui.', 'Une phrase : oui.', 'Range 1--2.', 'Wait a bit...', 'A dash --- here.'):
        assert is_sentence(text), text
    for text in ('Literal block follows::',
                 'Ends without a stop', '(Starts with a bracket.)', 'Link_ here.', 'Sub |x| here.', 'A [1] note.'):
        assert not is_sentence(text), text


def test_quotes_take_the_form_native_smartquotes_gives_them(tmp_path):
    from types import SimpleNamespace as NS
    from translations.mihr_paragraph_group import is_sentence, render_paragraph, shown  # pyright: ignore

    def app(language, **config):
        options = dict(language=language, smartquotes=True, smartquotes_action='qDe',
                       smartquotes_excludes={'languages': ['ja'], 'builders': ['text']})
        options.update(config)
        return NS(config=NS(**options), builder=NS(name='html'), env=NS(settings={'language_code': language}))

    assert is_sentence("It's the \"best\" one.")
    assert shown(app('vi'), "Đây là 'mẫu' của \"bạn\".") == "Đây là 'mẫu' của \"bạn\"."  # no Vietnamese quotes
    assert shown(app('fr'), "L'objet \"x\" est prêt.") == 'L\u2019objet \u00ab\u00a0x\u00a0\u00bb est prêt.'
    assert is_sentence(shown(app('fr'), "L'objet \"x\" est prêt."))
    assert shown(app('fr', smartquotes=False), "L'objet.") == "L'objet."
    assert shown(app('fr', smartquotes_excludes={'languages': ['fr']}), "L'objet.") == "L'objet."
    fr = app('fr')
    builder = NS(app=fr, render_partial=lambda node: {'fragment': f'<p>{node.astext()}</p>\n'})
    assert render_paragraph(builder, "L'objet est prêt.") == '<p>L\u2019objet est prêt.</p>\n'.encode()
    # The doctree text (already educated) renders the same bytes as its msgstr.
    assert render_paragraph(builder, 'L\u2019objet est prêt.') == render_paragraph(builder, "L'objet est prêt.")


def test_dashes_and_ellipsis_take_the_native_smartquotes_form():
    from types import SimpleNamespace as NS
    from translations.mihr_paragraph_group import is_sentence, shown  # pyright: ignore
    for language in ('fr', 'en'):
        app = NS(config=NS(language=language, smartquotes=True, smartquotes_action='qDe', smartquotes_excludes={}),
                 builder=NS(name='html'), env=NS(settings={'language_code': language}))
        assert shown(app, 'Range 1--2, a --- b, wait...') == 'Range 1\u20132, a \u2014 b, wait\u2026'
        assert is_sentence(shown(app, 'Range 1--2, a --- b, wait...'))
