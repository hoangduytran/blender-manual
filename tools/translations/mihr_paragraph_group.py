"""Bounded paragraph locations captured from a proven native Sphinx page."""

from collections import Counter
import os
import re
from pathlib import Path

from docutils import nodes
from sphinx.util.nodes import extract_messages


MAX_PARAGRAPHS = 256
MAX_BASELINE_CHARACTERS = 48_000
MAX_CHANGES = 50
# Safe fragments contain one Text node. Native HTML escapes literal angle brackets.
_PARAGRAPH = re.compile(rb'<p>[^<>]*</p>')


# MIHR treats message text as opaque Unicode (CP-3 architectural correction,
# 2026-12-17). Whether a msgstr is a plain paragraph is decided by Sphinx's own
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


# Containers whose paragraphs Sphinx's HTML writer emits as the same standalone
# ``<p>…</p>\n`` a partial render produces (no compact or list-item form).
# CP-3: a definition-list body (``<dd>``) is the first extension; step 6
# adds admonition bodies (every ``nodes.Admonition``: note, warning, tip,
# seealso, …), whose paragraphs follow the admonition title as the same
# ``<p>…</p>\n``. Terms, list items, tables and captions stay excluded. This
# is a structural precondition only: a paragraph is bound only where its
# rendered bytes occur exactly once in the native page.
PARAGRAPH_PARENTS = (nodes.section, nodes.document, nodes.definition)


def _plain_parent(parent):
    return type(parent) in PARAGRAPH_PARENTS or isinstance(parent, nodes.Admonition)


def is_plain_paragraph(node, source):
    """Check a standalone paragraph's shape and owning RST source."""
    return (type(node) is nodes.paragraph and _plain_parent(node.parent)
            and len(node) == 1 and type(node[0]) is nodes.Text
            and node_source(node) == source and node.line and not any(
                value for key, value in node.attributes.items() if key != 'translated'
            ))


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
    """CP-3 M2: a plain-text paragraph under any parent (list item, table cell, field body, ...).

    With markers the rendering boundary is the element Sphinx itself writes
    for the node, so the parent no longer matters; a paragraph whose visitor
    writes no tag of its own (compact lists) is refused when it is bound.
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
    (plain sentence, one Text child, exact native HTML span) is unchanged.
    """
    return node.astext().replace('\n', ' ').strip()


def render_paragraph(builder, text):
    """The native HTML of a plain paragraph holding *text* as the doctree holds it.

    *text* is always doctree text (a native node's, or one produced by
    mihr_parse.translated_paragraph), never a raw msgstr.
    """
    return builder.render_partial(nodes.paragraph('', text))['fragment'].encode('utf-8')


def paragraph_nodes(doctree, source, identities=None):
    """Index unique gettext occurrences, including conflicts in non-paragraph nodes."""
    unique, repeated = {}, set()
    for node, identity in extract_messages(doctree):
        if identity in repeated or (identities is not None and identity not in identities):
            continue
        if identity in unique:
            repeated.add(identity)
            del unique[identity]
        else:
            unique[identity] = node
    return {identity: node for identity, node in unique.items()
            if is_message(identity) and is_plain_paragraph(node, source)}


def capture_source(doctree, source):
    return {identity: node.line for identity, node in paragraph_nodes(doctree, source).items()
            if source_message(node) == identity}


def native_paragraphs(builder, doctree, source, captured, body, page):
    """Bind qualifying source occurrences to byte spans in one native page."""
    if not captured or not isinstance(body, str) or not body or next(doctree.findall(nodes.raw), None):
        return None
    body = body.encode('utf-8')
    if page.count(body) != 1:
        return None
    body_start = page.index(body)
    body_end = body_start + len(body)
    counts, locations = Counter(), {}
    for match in _PARAGRAPH.finditer(page):
        markup = match.group()
        counts[markup] += 1
        if body_start <= match.start() and match.end() <= body_end:
            locations[markup] = match.start()
    result = {}
    characters = 0
    for identity, node in paragraph_nodes(doctree, source, captured).items():
        value = node.astext()
        if node.get('translated') is not True or not is_message(value) or node.line != captured[identity]:
            continue
        size = len(identity) + len(value)
        if characters + size > MAX_BASELINE_CHARACTERS:
            continue
        rendered = render_paragraph(builder, value)
        markup = rendered.rstrip(b'\n')
        start = locations.get(markup)
        if start is None or counts[markup] != 1:
            continue
        end = start + len(rendered)
        if end <= body_end and page[start:end] == rendered:
            result[identity] = [node.line, value, start, end]
            characters += size
            if len(result) == MAX_PARAGRAPHS:
                break
    return result or None


def assemble_page(page, paragraphs, replacements):
    """Replace distinct byte spans once and move all saved offsets with them."""
    if not isinstance(paragraphs, dict) or not 0 < len(paragraphs) <= MAX_PARAGRAPHS:
        return None
    if any(not isinstance(row, list) or len(row) != 4 or type(row[0]) is not int or row[0] < 1
           or not is_message(row[1]) or type(row[2]) is not int or type(row[3]) is not int
           for row in paragraphs.values()):
        return None
    if not replacements.keys() <= paragraphs.keys():
        return None
    pieces, updated = [], {}
    previous_end = cursor = delta = 0
    for identity, (line, value, start, end) in sorted(paragraphs.items(), key=lambda item: item[1][2]):
        if not previous_end <= start < end <= len(page):
            return None
        previous_end = end
        new_start = start + delta
        if identity in replacements:
            value, before, after = replacements[identity]
            if page[start:end] != before:
                return None
            pieces.extend((page[cursor:start], after))
            cursor = end
            delta += len(after) - len(before)
        updated[identity] = [line, value, new_start, end + delta]
    if sum(len(identity) + len(row[1]) for identity, row in updated.items()) > MAX_BASELINE_CHARACTERS:
        return None
    pieces.append(page[cursor:])
    return b''.join(pieces), updated
