"""Native-owned paragraph occurrences for a multi-document render ticket."""

from collections import defaultdict
from dataclasses import dataclass
from gettext import GNUTranslations
import os
import re

from docutils import nodes
from sphinx.util.nodes import extract_messages

from common.constants import ENV_FLAG_ON, ENV_MIHR_MARKERS
from translations.mihr_keys import TRANSLATED_ATTRIBUTE
from translations.mihr_parse import occurrence_copy, parsed_once
from translations.mihr_paragraph_group import (
    MAX_BASELINE_CHARACTERS, MAX_PARAGRAPHS, has_inline, is_marked_paragraph, is_plain_paragraph,
    is_message, node_source,
    render_paragraph, source_message,
)


# Safe fragments contain one Text node. Native HTML escapes literal angle brackets.
_PARAGRAPH = re.compile(rb'<p>[^<>]*</p>')
# Source files whose paragraphs a translation may change in place.
_PARAGRAPH_SOURCE_SUFFIXES = ('.rst', '.frag', '.inc', '.txt')
# A stored occurrence row: [source, line, before_text, start, end].
_OCCURRENCE_ROW_FIELDS = 5


@dataclass(frozen=True)
class FragmentUpdate:
    """One document's prepared direct publication (:func:`prepare_document`).

    Attributes:
        doctree: the stored doctree with the translated nodes replaced.
        body: the complete new HTML page.
        replacements: each replaced node with its new node.
        paragraphs: the document's occurrence table moved to the new page offsets.
        browser: the live-DOM patch of the page, or ``None`` when none was asked for.
    """

    doctree: nodes.document
    body: bytes
    replacements: tuple[tuple[nodes.paragraph, nodes.paragraph], ...]
    paragraphs: dict | None = None
    browser: dict | None = None


def _markers():
    return os.environ.get(ENV_MIHR_MARKERS) == ENV_FLAG_ON


def _eligible(node, source):
    # CP-3 M2: with markers any plain-text paragraph is eligible; without, the
    # standalone-paragraph parents of the fragment path.
    return is_marked_paragraph(node, source) if _markers() else is_plain_paragraph(node, source)


def _occurrences(tree, source_root, sources, identities=None):
    """Index complete message occurrence sets in native document order."""
    found = defaultdict(list)
    rejected = set()
    for node, identity in extract_messages(tree):
        if (identities is not None and identity not in identities) or not is_message(identity):
            continue
        source = node_source(node)
        if source is None or not source.is_relative_to(source_root):
            rejected.add(identity)
            continue
        relative = source.relative_to(source_root).as_posix()
        if (relative not in sources or not relative.endswith(_PARAGRAPH_SOURCE_SUFFIXES)
                or not _eligible(node, source)):
            rejected.add(identity)
            continue
        found[identity].append((relative, node.line, node))
    return {identity: rows for identity, rows in found.items() if identity not in rejected}


def capture_occurrences(tree, source_root, sources):
    """Record the original native gettext occurrences before translation."""
    return {identity: [[source, line] for source, line, _ in rows]
            for identity, rows in _occurrences(tree, source_root, sources).items()
            if all(source_message(node) == identity or _markers() and has_inline(node)
                   and node.get(TRANSLATED_ATTRIBUTE) is not True
                   and node.rawsource.replace('\n', ' ').strip() == identity for _, _, node in rows)}


def _native_positions(page, body):
    if not isinstance(body, str) or not body:
        return None
    body = body.encode('utf-8')
    if page.count(body) != 1:
        return None
    start = page.index(body)
    end = start + len(body)
    matched, outside = defaultdict(list), set()
    for item in _PARAGRAPH.finditer(page):
        if start <= item.start() and item.end() <= end:
            matched[item.group()].append(item.start())
        else:
            outside.add(item.group())
    return {markup: positions for markup, positions in matched.items() if markup not in outside}


def native_occurrences(builder, tree, source_root, sources, captured, body, page):
    """Bind all proven occurrences of an identity to ordered native HTML ranges."""
    if not captured or next(tree.findall(nodes.raw), None) is not None:
        return None
    positions = _native_positions(page, body)
    if positions is None:
        return None
    # The native visitor and extract_messages walk the same source order.
    # Rendered text alone cannot distinguish repeats, so require the complete
    # occurrence set, native source locations, and exact paragraph counts.
    occurrences = _occurrences(tree, source_root, sources, captured)
    eligible = {identity for identity, rows in occurrences.items()
                if [[source, line] for source, line, _ in rows] == captured[identity]
                and all(node.get(TRANSLATED_ATTRIBUTE) is True and is_message(node.astext())
                        for _, _, node in rows)}
    by_node = {id(node): (source, line) for identity in eligible
               for source, line, node in occurrences[identity]}
    fragments, matching = {}, defaultdict(list)
    for node, identity in extract_messages(tree):
        location = by_node.get(id(node))
        if location is None or identity not in eligible:
            continue
        value = node.astext()
        if value not in fragments:
            fragments[value] = render_paragraph(builder, value)
        fragment = fragments[value]
        matching[fragment.rstrip(b'\n')].append((identity, location, value, fragment))

    result = defaultdict(list)
    for markup, rows in matching.items():
        offsets = positions.get(markup, ())
        if len(offsets) != len(rows):
            continue
        candidate = []
        for start, (identity, (source, line), value, fragment) in zip(offsets, rows, strict=True):
            end = start + len(fragment)
            if page[start:end] != fragment:
                break
            candidate.append((identity, [source, line, value, start, end]))
        else:
            for identity, row in candidate:
                result[identity].append(row)

    bounded = {}
    count = characters = 0
    for identity, rows in result.items():
        if len(rows) != len(captured[identity]):
            continue
        size = len(identity) + sum(len(row[0]) + len(row[2]) for row in rows)
        if count + len(rows) <= MAX_PARAGRAPHS and characters + size <= MAX_BASELINE_CHARACTERS:
            bounded[identity] = rows
            count += len(rows)
            characters += size
    return bounded or None


def marker_occurrences(builder, doc, source_root, sources, captured, body, page, prefer=()):
    """CP-3 M2: bind every proven occurrence to the element Sphinx wrote for it, by marker.

    Called right after the native writer published *page* (whose rendered body
    is *body*). A fresh resolved copy of the document is rendered with a marker
    on each candidate occurrence; the render without markers must equal *body*,
    which must occur once in *page*. Rows are the exact element byte ranges.
    An identity is bound only if all its occurrences have their own element.
    """
    from translations.mihr_marker_render import _render
    from translations.mihr_markers import MarkerError, Occurrence, Transaction, extract

    if not captured or (body is not None and (not isinstance(body, str) or not body)):
        return None
    if body is not None:
        encoded = body.encode('utf-8')
        if page.count(encoded) != 1:
            return None
    # Occurrences and their stored text come from the read form (references
    # unresolved, as the live path finds them); the render is of the same
    # tree once Sphinx has resolved it.
    tree = builder.env.get_doctree(doc)
    occurrences = _occurrences(tree, source_root, sources, captured)
    read = {id(node): node.astext() for rows in occurrences.values() for _, _, node in rows}
    builder.env.get_and_resolve_doctree(doc, builder, tags=builder.tags, doctree=tree)
    if next(tree.findall(nodes.raw), None) is not None:
        return None
    language = builder.config.language
    transaction, tokens = Transaction(language, doc, 'bind'), {}
    for identity, found in occurrences.items():
        rows = [(source, line, node, read[id(node)]) for source, line, node in found]
        if ([[source, line] for source, line, _, _ in rows] != captured[identity]
                or not all(node.get(TRANSLATED_ATTRIBUTE) is True and is_message(text) for _, _, node, text in rows)):
            continue
        tokens[identity] = [(source, line, text,
                             transaction.mark(node, Occurrence(language, doc, identity, ordinal)))
                            for ordinal, (source, line, node, text) in enumerate(rows)]
    if not tokens:
        return None
    try:
        rendered, spans = extract(_render(builder, doc, tree, transaction.marks))
    except MarkerError:
        return None
    if body is None:
        # CP-4: binding a published page on demand. What Sphinx writes for the
        # current state must be the page's body, exactly once.
        body = rendered
        encoded = body.encode('utf-8')
        if not body or page.count(encoded) != 1:
            return None
    elif rendered != body:
        return None
    offset = page.index(encoded)
    result = {}
    for identity, rows in tokens.items():
        if not all(token in spans for *_, token in rows):
            continue                             # an occurrence without an element of its own
        bound = []
        for source, line, value, token in rows:
            start, end, html = spans[token]
            first = offset + len(body[:start].encode('utf-8'))
            last = first + len(html.encode('utf-8'))
            if page[first:last] != html.encode('utf-8'):
                return None
            bound.append([source, line, value, first, last])
        result[identity] = bound

    # An element that contains another bound element (Sphinx writes a figure's
    # legend inside the caption's <figcaption>) cannot be spliced on its own:
    # the outer message is left to native processing, the inner one is kept.
    spans = sorted((row[3], row[4], identity) for identity, rows in result.items() for row in rows)
    outer = {identity for index, (start, end, identity) in enumerate(spans)
             for other_start, other_end, other in spans[index + 1:index + 2]
             if other_start < end}
    for identity in outer:
        del result[identity]

    bounded = {}
    count = characters = 0
    # Bounded in page order; *prefer* (the messages being changed) first.
    for identity, rows in sorted(result.items(), key=lambda item: (item[0] not in prefer, item[1][0][3])):
        size = len(identity) + sum(len(row[0]) + len(row[2]) for row in rows)
        if count + len(rows) <= MAX_PARAGRAPHS and characters + size <= MAX_BASELINE_CHARACTERS:
            bounded[identity] = rows
            count += len(rows)
            characters += size
    return bounded or None


def bind_published(builder, doc, source_root, sources, page, prefer=()):
    """CP-4: bind a page that no native render in this pool has bound.

    The occurrences come from the current read form (a translated node keeps
    its English ``rawsource``, which is its gettext identity); the binding is
    proven against the published bytes by ``marker_occurrences``: Sphinx's
    render of the current state must be the page's body, once, and each bound
    element is checked byte for byte in *page*. Returns the table or None.
    """
    tree = builder.env.get_doctree(doc)
    captured = {identity: [[source, line] for source, line, _ in rows]
                for identity, rows in _occurrences(tree, source_root, sources).items()
                if all(node.get(TRANSLATED_ATTRIBUTE) is True for _, _, node in rows)}
    return marker_occurrences(builder, doc, source_root, sources, captured, None, page, prefer)


def _valid_table(table, sources):
    if not isinstance(table, dict) or not 0 < len(table) <= MAX_PARAGRAPHS:
        return False
    count = characters = 0
    for identity, rows in table.items():
        if not is_message(identity) or not isinstance(rows, list) or not rows:
            return False
        count += len(rows)
        if count > MAX_PARAGRAPHS:
            return False
        if not all(isinstance(row, list) and len(row) == _OCCURRENCE_ROW_FIELDS and isinstance(row[0], str)
                   and row[0] in sources and type(row[1]) is int and is_message(row[2])
                   and type(row[3]) is int and type(row[4]) is int for row in rows):
            return False
        characters += len(identity) + sum(len(row[0]) + len(row[2]) for row in rows)
        if characters > MAX_BASELINE_CHARACTERS:
            return False
    return True


def _splice(page, table, replacements):
    updated, parts = defaultdict(list), []
    cursor = delta = previous = count = size = 0
    spans = sorted((row[3], row[4], identity, row) for identity, rows in table.items() for row in rows)
    for start, end, identity, (source, line, value, _, _) in spans:
        if not previous <= start < end <= len(page):
            return None
        previous = end
        new_start = start + delta
        if identity in replacements:
            value, original, fragment = replacements[identity]
            if page[start:end] != original:
                return None
            parts.extend((page[cursor:start], fragment))
            cursor = end
            delta += len(fragment) - len(original)
        updated[identity].append([source, line, value, new_start, end + delta])
        count += 1
        size += len(source) + len(value)
    updated = dict(updated)
    # CP-4: a growing translation can push a full table past its bounds. The
    # changed messages stay bound; unchanged ones are released from the end
    # of the page (a later edit of one of them binds the page again).
    for identity in reversed(tuple(updated)):
        if count <= MAX_PARAGRAPHS and size + sum(map(len, updated)) <= MAX_BASELINE_CHARACTERS:
            break
        if identity not in replacements:
            rows = updated.pop(identity)
            count -= len(rows)
            size -= sum(len(row[0]) + len(row[2]) for row in rows)
    if count > MAX_PARAGRAPHS or size + sum(map(len, updated)) > MAX_BASELINE_CHARACTERS:
        return None
    parts.append(page[cursor:])
    return b''.join(parts), updated


def _marker_fragments(app, doc, source_root, sources, table, changes, patches, page):
    """CP-3 M1: new elements from Sphinx's whole-document render, located by markers.

    The old element of each occurrence is its bound byte range (the element
    plus the whitespace Sphinx wrote after it). Every occurrence of a message
    must render to the same new element (the table splices per message), and
    the spliced page must contain exactly the body Sphinx writes for the new
    doctree.
    """
    from translations.mihr_marker_render import marked_elements

    def locate(tree):
        return {identity: [node for _, _, node in rows]
                for identity, rows in _occurrences(tree, source_root, sources, changes).items()}

    def refuse(reason):
        # CP-4: say why the node boundary was refused (the save goes native).
        print(f'MIHR marker boundary refused in {doc}: {reason}', flush=True)

    rendered = marked_elements(app, doc, app.config.language, 'prepare', locate, patches)
    if rendered is None:
        return refuse('no element of its own for an occurrence')
    body, elements = rendered
    fragments = {}
    for identity, new in elements.items():
        rows = table[identity]
        if len(set(new)) != 1 or len(new) != len(rows):
            return refuse('occurrences of one message render differently')
        olds = {page[row[3]:row[4]] for row in rows}
        if len(olds) != 1:
            return refuse('bound occurrences of one message differ in the page')
        old, = olds
        element = old.rstrip(b' \n')
        tail = old[len(element):]
        new = new[0].encode('utf-8') + tail
        if new == old:
            return refuse('the new element is the old one')
        fragments[identity] = (patches[identity].astext(), old, new)
    spliced = _splice(page, table, fragments)
    if spliced is None:
        return refuse('splice bounds exceeded')
    if spliced[0].count(body.encode('utf-8')) != 1:
        return refuse('the spliced page is not the body Sphinx writes for the new doctree')
    return fragments

def prepare_document(app, doc, source_root, sources, page_path, mo_path, table, changes, *, browser, profile):
    """Check the whole document and prepare a single page and tree in memory."""
    with profile.span('validate_paragraph_table', doc=doc):
        if not _valid_table(table, sources) or not changes.keys() <= table.keys():
            return None
    with profile.span('load_mo', doc=doc), mo_path.open('rb') as stream:
        catalogue = GNUTranslations(stream)._catalog
    with profile.span('load_doctree', doc=doc, byte_cache=doc in app.env._pickled_doctree_cache):
        tree = app.env.get_doctree(doc)
    with profile.span('discover_occurrences', doc=doc):
        found = _occurrences(tree, source_root, sources, changes)
    if found.keys() != changes.keys():
        return None
    replacements, fragments, patches = [], {}, {}
    markers = _markers()
    with profile.span('validate_and_render_fragments', doc=doc, messages=len(changes)):
        for identity, (before, after) in changes.items():
            occurrences = found[identity]
            expected = table[identity]
            if catalogue.get(identity) != after or len(occurrences) != len(expected) or not occurrences:
                return None
            # Sphinx's own parse and transforms give the text of both messages.
            # One parse by Sphinx per changed message, reused (as copies) for
            # every occurrence; the stored rows and doctree must agree.
            patch = parsed_once(app, doc, tree, occurrences[0][2], app.env.doc2path(doc), after,
                                inline=markers)
            before_text = expected[0][2] if expected and isinstance(expected[0], list) else None
            if (patch is None or before_text is None
                    or any([source, line, before_text] != row[:3] or node.astext() != before_text
                           or node.get(TRANSLATED_ATTRIBUTE) is not True
                           for (source, line, node), row in zip(occurrences, expected, strict=True))):
                return None
            patches[identity] = patch
            replacements.extend((node, occurrence_copy(patch)) for _, _, node in occurrences)
            if markers:
                continue
            old = render_paragraph(app.builder, before_text)
            new = render_paragraph(app.builder, patch.astext())
            if old == new or not (old.startswith(b'<p>') and new.startswith(b'<p>')):
                return None
            fragments[identity] = (patch.astext(), old, new)
    with profile.span('read_html', doc=doc) as observed:
        page = page_path.read_bytes()
        observed['bytes'] = len(page)
    if markers:
        with profile.span('marker_render', doc=doc, messages=len(changes)):
            fragments = _marker_fragments(app, doc, source_root, sources, table, changes, patches, page)
        if fragments is None:
            return None
    with profile.span('splice_html', doc=doc):
        assembled = _splice(page, table, fragments)
    if assembled is None:
        return None
    body, updated = assembled
    patch = None
    if browser:
        from livehtml.fragments import native_patches

        with profile.span('build_dom_patches', doc=doc):
            patch = native_patches(page, table, updated, fragments)
    return FragmentUpdate(tree, body, tuple(replacements), updated, patch)
