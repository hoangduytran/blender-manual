"""CP-3 M1: old and new elements from Sphinx's own whole-document render, located by markers.

Replaces ``render_paragraph`` (a lone-node ``render_partial``) where MIHR
prepares a page: the affected document is resolved and rendered exactly as
``write_doc`` renders it (``get_and_resolve_doctree``, image post-processing,
the builder's own translator), once, with the new translations applied and a
marker on every changed occurrence. The marked elements are what Sphinx itself
wrote for those nodes, in their real context; the old elements are the bound
byte ranges of the published page.

Authority check: after the marked elements are spliced into the published page,
its body must be exactly what Sphinx writes for the new doctree (the render
without markers), once; otherwise the caller falls back.

Switch: ``BF_LIVEHTML_MIHR_MARKERS=1``.
"""

from weakref import WeakKeyDictionary

from sphinx.util.docutils import _get_settings
from sphinx.util.osutil import relative_uri
from sphinx.writers.html import HTMLWriter

from translations.mihr_markers import MarkerError, Occurrence, Transaction, extract, marking
from translations.mihr_parse import occurrence_copy

_STATE = ('current_docname', 'secnumbers', 'fignumbers', 'imgpath', 'dlpath')
_SETTINGS = WeakKeyDictionary()


def _docsettings(builder):
    """The settings ``write_doc`` uses; a process that has not written yet builds them like ``prepare_writing``."""
    settings = getattr(builder, 'docsettings', None)
    if settings is None:
        settings = _SETTINGS.get(builder)
        if settings is None:
            settings = _get_settings(HTMLWriter, defaults=builder.env.settings, read_config_files=True)
            settings.compact_lists = bool(builder.config.html_compact_lists)
            _SETTINGS[builder] = settings
    return settings


def _render(builder, doc, tree, marks):
    """The body ``write_doc`` would write for *tree* (a resolved, private copy)."""
    saved = {name: getattr(builder, name, None) for name in _STATE}
    try:
        # write_doc_serialized, then write_doc, as Sphinx's serial writer does.
        builder.current_docname = doc
        builder.imgpath = relative_uri(builder.get_target_uri(doc), builder.imagedir)
        builder.post_process_images(tree)
        tree.settings = _docsettings(builder)
        builder.secnumbers = builder.env.toc_secnumbers.get(doc, {})
        builder.fignumbers = builder.env.toc_fignumbers.get(doc, {})
        builder.imgpath = relative_uri(builder.get_target_uri(doc), '_images')
        builder.dlpath = relative_uri(builder.get_target_uri(doc), '_downloads')
        with marking(builder, marks):
            visitor = builder.create_translator(tree, builder)
            tree.walkabout(visitor)
        return ''.join(visitor.fragment)
    finally:
        for name, value in saved.items():
            setattr(builder, name, value)


def marked_elements(app, doc, language, generation, locate, patches):
    """Render the document with the new translations applied; return (body, {identity: [element, ...]}) or None.

    *locate(tree)* returns {identity: [node, ...]} for the changed occurrences
    of a tree; *patches* maps identity -> the paragraph Sphinx produced for the
    new translation (applied as a copy to every occurrence). One resolution and
    one render, exactly as ``write_doc`` would produce the new page body.
    """
    builder, env = app.builder, app.env
    # Patch the read form, then resolve, as native Sphinx does: references in
    # a new translation are resolved by Sphinx's own post-transforms.
    tree = env.get_doctree(doc)
    found = locate(tree)
    if found.keys() != patches.keys():
        return None
    transaction = Transaction(language, doc, generation)
    tokens = {}
    for identity, occurrences in found.items():
        for ordinal, node in enumerate(occurrences):
            copy = occurrence_copy(patches[identity])
            node.children = []
            node.extend(copy.children)
            tokens.setdefault(identity, []).append(transaction.mark(node, Occurrence(language, doc, identity, ordinal)))
    env.get_and_resolve_doctree(doc, builder, tags=builder.tags, doctree=tree)
    try:
        body, spans = extract(_render(builder, doc, tree, transaction.marks))
        if transaction.verify(spans):
            return None                          # an occurrence wrote no tag of its own
    except MarkerError:
        return None
    return body, {identity: [spans[token][2] for token in row] for identity, row in tokens.items()}


# Lexers whose first use compiles many regexes; the manual's default first.
_WARM_LEXERS = ('default', 'none', 'python', 'pycon', 'console', 'text', 'rst', 'bash', 'json', 'xml')


def warm(app):
    """Pay one-time render costs in the prewarmed parent so forked workers inherit them.

    A forked worker otherwise compiles Pygments lexer regexes and reads the
    mimetypes tables on its first render (measured 35-65 ms on a Reduced Manual
    page against about 11 ms warm). Performance only: no document is resolved
    or rendered here (resolution hooks need the per-request state the child
    sets up), and any failure only means less warming.
    """
    import mimetypes

    try:
        mimetypes.init()
        _docsettings(app.builder)
        highlighter = getattr(app.builder, 'highlighter', None)
        if highlighter is None:
            return
        for language in dict.fromkeys((app.config.highlight_language, *_WARM_LEXERS)):
            try:
                highlighter.highlight_block('x = 1\n', language, force=True)
            except Exception:  # noqa: BLE001 - a missing lexer only means less warming
                pass
    except Exception:  # noqa: BLE001 - warming must never stop the renderer
        return
