"""English RST adapter: a writer's save as paragraph patches, checked against a native Sphinx read.

Oracle: the cached doctree with the patches applied must print (docutils
``pformat``) exactly as the doctree native Sphinx reads from the edited
source. Refusals are checked for the structural edits the adapter must
leave to native Sphinx.
"""

from pathlib import Path
import shutil
import tempfile

import pytest
from sphinx.application import Sphinx

from translations.mihr_rst_edit import Refused, paragraph_patches  # pyright: ignore
from translations.mihr_rst_index import resolve  # pyright: ignore

PAGE = '''\
*****
Title
*****

First paragraph of the section,
over two lines with *emphasis*.

- A list item
  that wraps.
- Another item with ``code``.

:Field: Field body text.

:Open: Open

Term
   Definition text.

.. _a-target:

Targeted paragraph.

Paragraph before code::

   literal

.. note::

   Note text.

Last paragraph.
'''


@pytest.fixture(scope='module')
def project(tmp_path_factory):
    root = tmp_path_factory.mktemp('rst-edit')
    source = root / 'src'
    source.mkdir()
    (source / 'conf.py').write_text("project = 'p'\n", encoding='utf-8')
    (source / 'index.rst').write_text(PAGE, encoding='utf-8')
    app = Sphinx(source, source, root / 'html', root / 'doctrees', 'html', status=None, warning=None,
                 freshenv=True)
    app.build(force_all=True)
    return root, app


def native(root: Path, text: str):
    """The doctree native Sphinx reads from *text* (a fresh project copy)."""
    case = Path(tempfile.mkdtemp(prefix='native-', dir=root))
    shutil.copytree(root / 'src', case / 'src')
    (case / 'src' / 'index.rst').write_text(text, encoding='utf-8')
    app = Sphinx(case / 'src', case / 'src', case / 'html', case / 'doctrees', 'html', status=None,
                 warning=None, freshenv=True)
    app.build(force_all=True)
    return app.env.get_doctree('index')


def body(tree) -> str:
    """The document's content (the root element names the source path, which differs per copy)."""
    return ''.join(child.pformat() for child in tree.children)


def patched(app, text: str):
    tree = app.env.get_doctree('index')
    for patch in paragraph_patches(app, 'index', tree, PAGE.encode(), text.encode()):
        old = resolve(tree, patch.path)
        old.replace_self(patch.node)
    return tree


@pytest.mark.parametrize('old, new', [
    ('over two lines with *emphasis*.', 'over two lines with *emphasis* and more.'),
    ('First paragraph of the section,', 'First paragraph, rewritten,'),
    ('  that wraps.', '  that wraps differently.'),
    ('- Another item with ``code``.', '- Another item with ``other code``.'),
    (':Field: Field body text.', ':Field: New field body.'),
    (':Open: Open', ':Open: Open edited'),  # the text also occurs inside the marker
    ('   Definition text.', '   Definition with ``inline`` and **strong** text.'),
    ('   Note text.', '   Note text, edited.'),
    ('Last paragraph.', 'Last paragraph, "quoted".'),
])
def test_a_paragraph_text_edit_equals_the_native_read(project, old, new):
    root, app = project
    text = PAGE.replace(old, new, 1)
    assert body(patched(app, text)) == body(native(root, text))


@pytest.mark.parametrize('old, new', [
    ('over two lines with *emphasis*.', 'over two lines with *emphasis* and more.'),
    ('  that wraps.', '  that wraps differently.'),
    (':Field: Field body text.', ':Field: New field body.'),
    ('   Note text.', '   Note text, edited.'),
    ('Last paragraph.', 'Last paragraph, "quoted".'),
])
def test_a_patch_records_the_source_position_native_sphinx_records(project, old, new):
    """The published doctree must index the next save: source, line and rawsource as native."""
    from docutils import nodes

    root, app = project
    text = PAGE.replace(old, new, 1)
    tree = app.env.get_doctree('index')
    patches = paragraph_patches(app, 'index', tree, PAGE.encode(), text.encode())
    read = {node.astext(): node for node in native(root, text).findall(nodes.paragraph)}
    for patch in patches:
        expected = read[patch.node.astext()]
        assert (patch.node.line, patch.node.rawsource) == (expected.line, expected.rawsource)
        assert Path(patch.node.source).name == Path(expected.source).name


def test_two_paragraphs_edited_in_one_save(project):
    root, app = project
    text = PAGE.replace('Last paragraph.', 'Final words.').replace('   Note text.', '   A new note.')
    assert body(patched(app, text)) == body(native(root, text))


def test_a_wrapped_line_added_inside_a_paragraph(project):
    root, app = project
    text = PAGE.replace('over two lines with *emphasis*.', 'over three lines\nwith *emphasis*.')
    assert body(patched(app, text)) == body(native(root, text))


@pytest.mark.parametrize('old, new, reason', [
    ('Title\n', 'New title\n', 'outside'),
    ('Last paragraph.', 'Last\n\nparagraph.', 'blank line'),
    ('  that wraps.', '    that wraps.', 'indentation'),
    ('- Another item', '* Another item', 'marker'),
    ('Paragraph before code::', 'Paragraph before code, edited::', 'literal'),
    ('Last paragraph.', 'Last paragraph::', 'literal'),
    ('Targeted paragraph.', 'Targeted paragraph, edited.', 'target'),
    ('Last paragraph.', '- Last paragraph.', 'no longer one'),
    ('   literal', '   changed literal', 'outside'),
    ('   Definition text.', '   Definition with a :ref:`link <a-target>`.', 'cross-references'),
])
def test_a_structural_edit_is_refused(project, old, new, reason):
    _, app = project
    tree = app.env.get_doctree('index')
    with pytest.raises(Refused, match=reason):
        paragraph_patches(app, 'index', tree, PAGE.encode(), PAGE.replace(old, new, 1).encode())


def test_the_cached_doctree_is_not_modified(project):
    _, app = project
    tree = app.env.get_doctree('index')
    before = tree.pformat()
    paragraph_patches(app, 'index', tree, PAGE.encode(), PAGE.replace('Last paragraph.', 'Changed.').encode())
    assert tree.pformat() == before
