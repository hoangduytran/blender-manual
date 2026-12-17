"""Translated plain paragraphs as Sphinx itself produces them (CP-3 correction).

MIHR treats message text as opaque Unicode. It never decides by character
class whether a msgstr is safe, and it never reproduces a typographic rule.
Instead it asks Sphinx's own machinery:

* ``_publish_msgstr`` - the parse the Locale transform performs - decides
  whether the msgstr is one plain paragraph with a single Text node that
  reproduces the msgstr exactly (no markup, no escapes, no substitutions);
* ``SphinxSmartQuotes`` - the reader transform that runs after Locale and
  rewrites a translated paragraph's text - is applied, unchanged, to that
  parsed paragraph, with the project's configuration and language, so its
  availability rules and conversions stay Sphinx's.

Anything else returns ``None`` and the caller falls back to a larger
boundary or to native Sphinx.
"""

from contextlib import contextmanager

from docutils import nodes
from sphinx.transforms import SphinxSmartQuotes
from sphinx.transforms.i18n import _publish_msgstr
from sphinx.util.docutils import sphinx_domains


@contextmanager
def translating(app, doc):
    """The environment state the native reader has while translating *doc*."""
    env = app.env
    current = env.current_document
    env.prepare_settings(doc)
    try:
        with sphinx_domains(env):
            yield
    finally:
        env.current_document = current


def translated_paragraph(app, doctree, node, source, translation):
    """The paragraph native Sphinx puts in place of *node* for *translation*, or None.

    Call inside ``translating(app, doc)``.
    """
    patch = _publish_msgstr(
        translation, str(source), node.line, config=app.config, env=app.env,
        registry=app.registry, settings=doctree.settings.copy(),
    )
    # The native parser appends the project's RST epilog. It can emit an
    # informational message when a directive uses the English fallback.
    if (type(patch) is not nodes.paragraph or len(patch) != 1
            or type(patch[0]) is not nodes.Text or patch.astext() != translation
            or any(child is not patch and type(child) is not nodes.substitution_definition
                   and not (type(child) is nodes.system_message and child['level'] == 1)
                   for child in patch.parent)):
        return None
    document = patch.parent
    document.settings.env = app.env
    SphinxSmartQuotes(document, startnode=None).apply()
    if len(patch) != 1 or type(patch[0]) is not nodes.Text:
        return None
    # Nodes the transform created point at the scratch document, whose
    # settings hold the environment. Inside the real doctree they must
    # resolve their document through their parent, as native nodes do;
    # otherwise pickling the doctree would serialize that scratch document
    # and the whole environment with it.
    return _detached(patch)


def _detached(patch):
    for child in patch.findall():
        child._document = None
    return patch


def occurrence_copy(patch):
    """A copy of *patch* for one more occurrence (deepcopy re-links the scratch document)."""
    return _detached(patch.deepcopy())


def translated_text(app, doctree, node, source, translation):
    """The text native Sphinx gives *node* for *translation*, or None."""
    patch = translated_paragraph(app, doctree, node, source, translation)
    return None if patch is None else patch.astext()


def parsed_once(app, doc, doctree, node, source, translation):
    """Parse once inside ``translating``; the caller reuses the patch for every occurrence."""
    with translating(app, doc):
        return translated_paragraph(app, doctree, node, source, translation)
