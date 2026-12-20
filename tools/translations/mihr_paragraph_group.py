"""Marker eligibility: which gettext occurrences MIHR may change in place, and the bounds of its occurrence tables.

The module keeps its historical name; since CP8 C3f (the paragraph table
retired) it holds only what the marker locator uses: ``is_marked_paragraph``
and its inline and label rules, ``source_message``, ``node_source``,
``is_message`` and the ``MAX_*`` bounds.
"""

import os
from pathlib import Path

from docutils import nodes


MAX_PARAGRAPHS = 256
MAX_BASELINE_CHARACTERS = 48_000


# MIHR treats message text as opaque Unicode (CP-3 architectural correction,
# 2026-12-17). Whether a msgstr is an element-local paragraph is decided by Sphinx's own
# parse and typographic transforms (mihr_parse); this only bounds the size of
# the strings MIHR keeps in its tables and proofs.
MAX_MESSAGE_CHARACTERS = 768


def node_source(node: nodes.Node) -> Path | None:
    """The absolute source file of *node*, or ``None``.

    Docutils records the content of an ``include`` relative to the process's
    working directory (and absolute only when the two paths share nothing but
    the root), so a relative ``node.source`` is resolved against it. Comparing
    the raw value made included occurrences depend on where the process ran.

    The path is resolved against the comparing process's working directory,
    which is right when the document was parsed from the same directory: every
    LiveHTML renderer and MIHR process starts in the project root
    (``launcher.run``). A doctree parsed elsewhere resolves to a path that
    names no source of the page, so its included occurrences are refused and
    rendered natively (slower, never attributed to the wrong source).
    """
    return Path(os.path.abspath(node.source)) if node.source else None


def is_message(text):
    """A non-empty, bounded message string. No linguistic or typographic test."""
    return isinstance(text, str) and 0 < len(text) <= MAX_MESSAGE_CHARACTERS


def _unreferenced_caption(node):
    """CP-3 M2b: a figure caption nothing else can show.

    A labelled or named figure can be the target of ``:ref:``/``:numref:``,
    whose link text elsewhere is the caption; such captions stay native.
    An unnamed figure's automatic id (``id1``...) cannot be referenced, and
    neither it nor the numbering ("Fig. N") depends on the caption text.
    """
    figure = node.parent
    return (type(node) is nodes.caption and type(figure) is nodes.figure
            and not figure['names'])


def _plain_label(node):
    """CP-3 M2b: a definition-list term nothing else can show.

    A term with ids (a glossary entry, an explicit target) is an anchor and
    can be link text elsewhere; it stays native. Section titles stay native
    too: they feed other pages' navigation (M4). Field names are not
    eligible: docutils records no source line for them, so an occurrence
    cannot be matched to its catalogue reference.
    """
    return type(node) is nodes.term and not node['ids'] and not node['names']


def is_marked_paragraph(node, source):
    """CP-3 M2: a paragraph of local inline markup under any parent (list item, table cell, field body, ...).

    The rendering boundary is the element Sphinx itself writes for the node
    (markers, MIHR's only locator since CP8 C3f), so the parent does not
    matter; a paragraph whose visitor writes no tag of its own (compact
    lists) is refused when it is bound.
    """
    return ((type(node) is nodes.paragraph or _unreferenced_caption(node) or _plain_label(node))
            and local_inline(node)
            and node_source(node) == source and node.line and not any(
                value for key, value in node.attributes.items() if key != 'translated'
            ))


# CP-3 M3: inline nodes whose effect stays inside the element. Text is opaque;
# this is a structural test of what Sphinx's parse produced. Cross-references
# are resolved by Sphinx at write time; anything that creates a name, an id,
# an index entry, a footnote, a substitution or a target changes the document
# (or other pages) and stays native.
_LOCAL_INLINE = (nodes.Text, nodes.emphasis, nodes.strong, nodes.literal, nodes.inline,
                 nodes.abbreviation, nodes.title_reference)


def local_inline(node):
    """Whether every descendant of *node* is plain text or element-local inline markup."""
    from sphinx import addnodes

    if not len(node):
        return False
    for child in node.findall(include_self=False):
        if isinstance(child, nodes.Text):
            continue
        if child.get('ids') or child.get('names') or child.get('refname') or child.get('refid'):
            return False
        if type(child) in _LOCAL_INLINE:
            continue
        if type(child) is addnodes.pending_xref and child.get('refdomain') is not None:
            continue
        if type(child) is nodes.reference and child.get('refuri'):
            # An external link. A named one (``text <url>`_``) also creates a
            # ``target`` node, which is refused above (its name is document-wide).
            continue
        return False
    return True


def has_inline(node):
    return not (len(node) == 1 and type(node[0]) is nodes.Text)


def source_message(node):
    """The gettext message of an untranslated paragraph's text.

    A paragraph written over several source lines keeps its line breaks in
    the doctree; gettext joins them with spaces (``extract_messages``). CP-3
    step 2 compares the English text the same way, so a multi-line source
    paragraph proves its msgid like a single-line one. Every other rule
    (``is_marked_paragraph``, the element bound by its marker) is unchanged.
    """
    return node.astext().replace('\n', ' ').strip()
