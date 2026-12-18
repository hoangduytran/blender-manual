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


def translated_paragraph(app, doctree, node, source, translation, *, inline=False):
    """The paragraph native Sphinx puts in place of *node* for *translation*, or None.

    Call inside ``translating(app, doc)``. With *inline* (CP-3 M3, marker
    path) the paragraph may hold element-local inline markup
    (``mihr_paragraph_group.local_inline``); otherwise one Text node that
    reproduces the msgstr exactly.
    """
    from translations.mihr_paragraph_group import local_inline

    patch = _publish_msgstr(
        translation, str(source), node.line, config=app.config, env=app.env,
        registry=app.registry, settings=doctree.settings.copy(),
    )
    plain = type(patch) is nodes.paragraph and len(patch) == 1 and type(patch[0]) is nodes.Text
    # The native parser appends the project's RST epilog. It can emit an
    # informational message when a directive uses the English fallback.
    if (type(patch) is not nodes.paragraph
            or not (plain and patch.astext() == translation or inline and local_inline(patch))
            or any(child is not patch and type(child) is not nodes.substitution_definition
                   and not (type(child) is nodes.system_message and child['level'] == 1)
                   for child in patch.parent)):
        return None
    document = patch.parent
    document.settings.env = app.env
    SphinxSmartQuotes(document, startnode=None).apply()
    if not (len(patch) == 1 and type(patch[0]) is nodes.Text or inline and local_inline(patch)):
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


def parsed_once(app, doc, doctree, node, source, translation, *, inline=False):
    """Parse once inside ``translating``; the caller reuses the patch for every occurrence."""
    with translating(app, doc):
        patch = translated_paragraph(app, doctree, node, source, translation, inline=inline)
        if patch is not None and inline and not _same_references(node, patch, doctree):
            return None
        return patch


def _xref_keys(node):
    from sphinx import addnodes

    return sorted((xref.get('refdomain'), xref.get('reftype'), xref.get('reftarget'))
                  for xref in node.findall(addnodes.pending_xref))


def _same_references(node, patch, doctree):
    """Native Locale's cross-reference update, applied to the patch.

    Native Sphinx copies each original reference's attributes onto the
    translated one with the same (domain, type, target). The old node here
    is the previous translation, whose references already carry the
    original's attributes; the copy is the same only if the sets of
    references are identical, which is required.
    """
    from sphinx.transforms.i18n import _NodeUpdater

    if _xref_keys(node) != _xref_keys(patch):
        return False
    if _xref_keys(patch):
        _NodeUpdater(node, patch, doctree, noqa=False).update_pending_xrefs()
    return True
