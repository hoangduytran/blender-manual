"""Marker-based fragment identification for MIHR (CP-3 investigation prototype).

Idea (Hoang, 2026-12-17): mark what has changed instead of teaching MIHR how
every document structure renders. Sphinx renders; MIHR identifies, transports
and replaces.

Rendering
    ``marking()`` wraps the builder's own translator for one render: when the
    translator opens the first tag of a marked node, ``data-mihr-id`` is added
    to that tag. Nothing is stored on the node, Sphinx is not modified, no
    existing id/class/anchor is touched, and the marker exists only in the
    string this render produces. A node whose visitor writes no tag of its own
    gets no marker; the caller widens the boundary to an ancestor.

Identity (permanent requirement, Hoang 2026-12-17)
    Tokens follow the contract of the hex-mnemonic generator
    ``mint_unique_token`` in the find-replace project
    (``src/repl/refs/handler_base.py``): the first 8 upper-case hex digits of
    a SHA-1, between a prefix and ``_QXZ``, and uniqueness enforced by checking
    the set already allocated, appending ``_1``, ``_2`` ... on a clash. The
    function is reproduced here (blender-manual must not import find-replace,
    whose module pulls in its GUI and pattern packages); the test suite pins it
    to the original. MIHR hashes the *occurrence* (language, document, message
    identity, ordinal of that message in the document), not the text, so the
    token of an occurrence is stable across renders and restarts, repeated
    translations get distinct tokens, and two languages never share one. The
    generation travels beside the token, in the binding.

Uniqueness is enforced, never assumed: allocation detects and counts hash
collisions; extraction rejects duplicate, unknown or malformed markers;
every allocated marker must be found exactly once or is reported missing;
a binding refuses a page or generation it was not made for; published HTML
is checked for leaked markers.
"""

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import re

from common.constants import COMPACT_JSON_SEPARATORS

MARK_ATTRIBUTE = 'data-mihr-id'
TOKEN_PREFIX = 'ZXMIHR_'
TOKEN_SUFFIX = '_QXZ'
# Upper-case SHA-1 hex digits kept in a token (find-replace ``_make_token``).
TOKEN_HEX_DIGITS = 8
TOKEN = re.compile(re.escape(TOKEN_PREFIX) + f'[0-9A-F]{{{TOKEN_HEX_DIGITS}}}'
                   + re.escape(TOKEN_SUFFIX) + r'(?:_[1-9][0-9]*)?')
_MARKER = re.compile(r' data-mihr-id="([^"]*)"')
_TAG = re.compile(r'<(/?)([a-zA-Z][a-zA-Z0-9]*)\b[^>]*?(/?)>')
_VOID = frozenset({'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta',
                   'source', 'track', 'wbr'})


class MarkerError(ValueError):
    """Identity cannot be established: reject the patch or widen the boundary."""


class DuplicateMarker(MarkerError):
    pass


class UnknownMarker(MarkerError):
    pass


class MarkerLeak(MarkerError):
    pass


def make_token(payload):
    """Return the base token of *payload*: find-replace ``_make_token`` with the MIHR prefix.

    :param payload: the occurrence identity to hash (any string).
    :returns: ``TOKEN_PREFIX`` + the first ``TOKEN_HEX_DIGITS`` upper-case hex
        digits of the payload's SHA-1 + ``TOKEN_SUFFIX``; it matches ``TOKEN``.
    """
    digest = hashlib.sha1(payload.encode()).hexdigest()[:TOKEN_HEX_DIGITS].upper()
    return f'{TOKEN_PREFIX}{digest}{TOKEN_SUFFIX}'


def mint_unique_token(payload, existing_tokens):
    """find-replace ``mint_unique_token``: unique within *existing_tokens* (``_1``, ``_2`` ... on a clash)."""
    base = make_token(payload)
    existing = set(existing_tokens)
    if base not in existing:
        return base
    suffix = 1
    while f'{base}_{suffix}' in existing:
        suffix += 1
    return f'{base}_{suffix}'


@dataclass(frozen=True)
class Occurrence:
    """Persistent identity of one rendered occurrence of a message."""
    language: str
    document: str
    message: str      # message identity (``common.semantic_identity.message_key``)
    ordinal: int      # n-th occurrence of that message in the document, doctree order

    def payload(self):
        return json.dumps([self.language, self.document, self.message, self.ordinal],
                          ensure_ascii=True, separators=COMPACT_JSON_SEPARATORS)


class Transaction:
    """Marker allocation for one render of one document in one language."""

    def __init__(self, language, document, generation):
        self.language, self.document, self.generation = language, document, generation
        self.occurrences = {}   # token -> Occurrence
        self.marks = {}         # id(node) -> token, for marking()
        self._nodes = []        # keeps marked nodes alive so no id() is reused mid-render
        self.collisions = 0

    def mark(self, node, occurrence):
        if (occurrence.language, occurrence.document) != (self.language, self.document):
            raise MarkerError(f'{occurrence} does not belong to {self.language}/{self.document}')
        if occurrence in self.occurrences.values() or id(node) in self.marks:
            raise DuplicateMarker(f'{occurrence} marked twice')
        token = mint_unique_token(occurrence.payload(), self.occurrences)
        if token != make_token(occurrence.payload()):
            self.collisions += 1          # a different occurrence hashed to the same base
        self.occurrences[token] = occurrence
        self.marks[id(node)] = token
        self._nodes.append(node)
        return token

    def verify(self, spans):
        """Every found marker is ours; returns the allocated tokens that were not found."""
        unknown = set(spans) - set(self.occurrences)
        if unknown:
            raise UnknownMarker(f'markers not allocated by this transaction: {sorted(unknown)}')
        return sorted(set(self.occurrences) - set(spans))


@contextmanager
def marking(builder, marks):
    """Within the block, translators the builder creates tag nodes in *marks* (``id(node)`` -> token)."""
    create = builder.create_translator

    def create_marking(*args, **kwargs):
        visitor = create(*args, **kwargs)
        starttag, emitted = visitor.starttag, set()

        def marked_starttag(node, tagname, suffix='\n', empty=False, **attributes):
            token = marks.get(id(node))
            if token is not None and token not in emitted:
                emitted.add(token)
                attributes[MARK_ATTRIBUTE] = token
            return starttag(node, tagname, suffix, empty, **attributes)

        visitor.starttag = marked_starttag
        return visitor

    builder.create_translator = create_marking
    try:
        yield
    finally:
        del builder.create_translator


def assert_unmarked(html):
    if MARK_ATTRIBUTE in html:
        raise MarkerLeak('a MIHR marker would be published')


def extract(html):
    """Return (html without markers, {token: (start, end, element)}) in the unmarked coordinates.

    Raises DuplicateMarker, UnknownMarker (malformed token) or MarkerError
    (an element that cannot be closed unambiguously).
    """
    stripped, opened = [], []
    cursor = removed = 0
    for match in _MARKER.finditer(html):
        token = match.group(1)
        if not TOKEN.fullmatch(token):
            raise UnknownMarker(f'malformed marker {token!r}')
        stripped.append(html[cursor:match.start()])
        cursor = match.end()
        start = html.rfind('<', 0, match.start()) - removed
        removed += match.end() - match.start()
        opened.append((token, start))
    stripped.append(html[cursor:])
    text = ''.join(stripped)
    assert_unmarked(text)
    spans = {}
    for token, start in opened:
        if token in spans:
            raise DuplicateMarker(f'{token} occurs more than once')
        tag = _TAG.match(text, start)
        if tag is None or tag.group(1):
            raise MarkerError(f'{token}: no start tag')
        name = tag.group(2).lower()
        if name in _VOID or tag.group(3):
            end = tag.end()
        else:
            depth, end = 0, None
            for item in _TAG.finditer(text, start):
                if item.group(2).lower() != name or item.group(3):
                    continue
                depth += -1 if item.group(1) else 1
                if depth == 0:
                    end = item.end()
                    break
            if end is None:
                raise MarkerError(f'{token}: unclosed <{name}>')
        spans[token] = (start, end, text[start:end])
    return text, spans


def splice(page, spans, replacements):
    """Replace non-overlapping marked spans of *page* with *replacements* (token -> html)."""
    chosen = sorted((spans[token][0], spans[token][1], token) for token in replacements)
    parts, cursor = [], 0
    for start, end, token in chosen:
        if start < cursor:
            raise MarkerError(f'{token}: overlapping spans')
        parts.extend((page[cursor:start], replacements[token]))
        cursor = end
    parts.append(page[cursor:])
    return ''.join(parts)
