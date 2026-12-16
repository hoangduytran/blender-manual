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


# Punctuation that stays one docutils Text node and that no Sphinx or
# Manual transform rewrites after the Locale transform. Excluded on purpose:
# quotes and backquotes (SmartQuotes, roles, literals), brackets and
# parentheses (terminal reading hints and REPEAT records), ``*``, ``_``,
# ``|``, ``\\``, ``<`` and ``>`` (inline markup, references, substitutions).
_SENTENCE_PUNCTUATION = frozenset(' .,&;:!?%+=/#@~^$-\u2013\u2014\u00b7\u00a0')
# SmartQuotes turns these into dashes or an ellipsis, and ``::`` introduces
# a literal block. The fragment renderer does not run those transforms.
_SENTENCE_SEQUENCES = ('..', '--', '::', '  ')
_SENTENCE_ENDINGS = frozenset('.!?:')
# Languages without a docutils quote table never run SmartQuotes. Their
# quotes and double hyphens stay as authored, so they are plain text too.
_QUOTE_NEUTRAL_PUNCTUATION = _SENTENCE_PUNCTUATION | frozenset('\'"')
_QUOTE_NEUTRAL_SEQUENCES = ('..', '::', '  ')
_quote_neutral = False


def smartquotes_available(app):
    """Mirror ``SphinxSmartQuotes.is_available`` for the running builder."""
    from docutils.utils import normalize_language_tag
    from docutils.utils.smartquotes import smartchars

    config, settings = app.config, app.env.settings
    excludes = config.smartquotes_excludes or {}
    if settings.get('smart_quotes') is False or config.smartquotes is False:
        return False
    if app.builder.name in excludes.get('builders', ()) or config.language in excludes.get('languages', ()):
        return False
    language = settings.get('language_code') or config.language or 'en'
    return any(tag in smartchars.quotes for tag in normalize_language_tag(language))


def configure_for(app):
    """Select the punctuation policy for this Sphinx process before MIHR starts."""
    global _quote_neutral
    _quote_neutral = not smartquotes_available(app)
    return _quote_neutral


def is_sentence(text):
    """Restrict grouped and single edits to plain prose that renders as one Text node.

    The parser check in ``mihr_authoritative`` still proves that a new
    translation parses as one paragraph holding exactly this text.
    """
    punctuation = _QUOTE_NEUTRAL_PUNCTUATION if _quote_neutral else _SENTENCE_PUNCTUATION
    sequences = _QUOTE_NEUTRAL_SEQUENCES if _quote_neutral else _SENTENCE_SEQUENCES
    return (isinstance(text, str) and 1 < len(text) <= 768 and text[0].isalpha()
            and (text[-1] in _SENTENCE_ENDINGS or text[-1].isalnum())
            and ' ' in text and not any(sequence in text for sequence in sequences)
            and all(char in punctuation or category(char)[0] in 'LMN' for char in text))


def is_plain_paragraph(node, source):
    """Check a standalone paragraph's shape and owning RST source."""
    return (type(node) is nodes.paragraph and type(node.parent) in (nodes.section, nodes.document)
            and len(node) == 1 and type(node[0]) is nodes.Text and node.source
            and Path(node.source) == source and node.line and not any(
                value for key, value in node.attributes.items() if key != 'translated'
            ))


def render_paragraph(builder, text):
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
            if node.astext() == identity}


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
