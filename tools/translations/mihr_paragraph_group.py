"""Bounded paragraph locations captured from a proven native Sphinx page."""

from collections import Counter
import re
from pathlib import Path
from unicodedata import category

from docutils import nodes
from sphinx.util.nodes import extract_messages


MAX_PARAGRAPHS = 256
MAX_BASELINE_CHARACTERS = 48_000
MAX_CHANGES = 50
# Safe fragments contain one Text node. Native HTML escapes literal angle brackets.
_PARAGRAPH = re.compile(rb'<p>[^<>]*</p>')


# Punctuation a plain sentence may hold (CP-3 steps 3 and 4). None of it
# starts reStructuredText markup inside a paragraph that begins with a letter:
# roles need backquotes, references "_", "|" or "[", literal blocks "::", and
# those characters remain excluded. Straight quotes and apostrophes (step 4)
# are rewritten by Sphinx's SmartQuotes after translation in languages
# docutils has quotes for (fr, en, …); shown() reproduces that rewrite, so
# the curled forms it produces (’ ‘ “ ” « » and no-break spaces) are part of
# the class too: they are what the native doctree and table values hold.
# Step 5: "--", "---" and "..." are educated by the same transform (D and e
# of smartquotes_action) into – — …, so they are admitted the same way; a
# paragraph that begins with a letter cannot make them a comment, directive,
# transition or option list.
SENTENCE_PUNCTUATION = ' .,&-()/;:\'"\u2019\u2018\u201c\u201d\u00ab\u00bb\u00a0\u202f\u2013\u2014\u2026'


def is_sentence(text):
    """Restrict grouped and single edits to the same plain sentence class."""
    return (isinstance(text, str) and 1 < len(text) <= 768 and text[0].isalpha()
            and text.endswith(('.', ':', '\u2026')) and '::' not in text
            and '  ' not in text and ' ' in text
            and all(char in SENTENCE_PUNCTUATION or category(char)[0] in 'LMN' for char in text))


# Containers whose paragraphs Sphinx's HTML writer emits as the same standalone
# ``<p>…</p>\n`` a partial render produces (no compact or list-item form).
# CP-3: a definition-list body (``<dd>``) is the first extension; terms,
# list items, admonitions, tables and captions stay excluded.
PARAGRAPH_PARENTS = (nodes.section, nodes.document, nodes.definition)


def is_plain_paragraph(node, source):
    """Check a standalone paragraph's shape and owning RST source."""
    return (type(node) is nodes.paragraph and type(node.parent) in PARAGRAPH_PARENTS
            and len(node) == 1 and type(node[0]) is nodes.Text and node.source
            and Path(node.source) == source and node.line and not any(
                value for key, value in node.attributes.items() if key != 'translated'
            ))


def source_message(node):
    """The gettext message of an untranslated paragraph's text.

    A paragraph written over several source lines keeps its line breaks in
    the doctree; gettext joins them with spaces (``extract_messages``). CP-3
    step 2 compares the English text the same way, so a multi-line source
    paragraph proves its msgid like a single-line one. Every other rule
    (plain sentence, one Text child, exact native HTML span) is unchanged.
    """
    return node.astext().replace('\n', ' ').strip()


def shown(app, text):
    """The text of a translated plain paragraph as the native doctree holds it.

    Sphinx's SmartQuotes transform (priority 750) runs after the Locale
    transform and rewrites the Text node of a translated paragraph whenever
    ``SphinxSmartQuotes.is_available`` holds; MIHR's parse does not run it.
    This mirrors that availability test and the transform for a paragraph
    with a single Text child (one ``plain`` token; is_sentence excludes the
    backslashes that would need escape handling).
    """
    from docutils.utils import normalize_language_tag
    from docutils.utils.smartquotes import educate_tokens, smartchars

    config = getattr(app, 'config', None)
    if config is None or not getattr(config, 'smartquotes', True):
        return text
    excludes = getattr(config, 'smartquotes_excludes', {}) or {}
    builder = getattr(getattr(app, 'builder', None), 'name', None)
    if config.language in excludes.get('languages', ()) or builder in excludes.get('builders', ()):
        return text
    settings = getattr(getattr(app, 'env', None), 'settings', {}) or {}
    if settings.get('smart_quotes') is False:
        return text
    language = settings.get('language_code') or config.language or 'en'
    if not any(tag in smartchars.quotes for tag in normalize_language_tag(language)):
        return text
    action = getattr(config, 'smartquotes_action', 'qDe')
    return ''.join(educate_tokens([('plain', text)], attr=action, language=language))


def render_paragraph(builder, text):
    """The native HTML of a translated plain paragraph (raw msgstr or doctree text).

    Returns b'' when the shown text is not a fixed point of SmartQuotes, so a
    caller can never render a form the native build would not produce.
    """
    app = getattr(builder, 'app', None)
    text = shown(app, text)
    if shown(app, text) != text:
        return b''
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
            if is_sentence(identity) and is_plain_paragraph(node, source)}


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
        if node.get('translated') is not True or not is_sentence(value) or node.line != captured[identity]:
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
           or not is_sentence(row[1]) or type(row[2]) is not int or type(row[3]) is not int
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
