"""Browser occurrence proofs for Sphinx's already-rendered plain paragraphs."""

from collections import deque
from dataclasses import dataclass
from enum import StrEnum
from html import unescape
import re

_ARTICLE = b'<article role="main" id="furo-main-content">'
_ARTICLE_CLOSE = b"</article>"
_PARAGRAPH_OPEN = re.compile(rb"<p(?=[\s>])[^>]*>")
_PLAIN_PARAGRAPH = re.compile(rb"<p>([^<>]*)</p>\n?")
_PARAGRAPH_TEXT_GROUP = 1
MAX_TRANSITIONS = 8
BYTES_PER_KIB = 1024
MAX_PROOF_BYTES = 256 * BYTES_PER_KIB
# Positions in an occurrence-table row (translations.mihr_multi_occurrences):
# the occurrence's start and end byte offsets in the page.
ROW_START = 3
ROW_END = 4
PAGE_ENCODING = "utf-8"


class PatchKey(StrEnum):
    """JSON keys of a DOM patch proof, read by ``tools/live_dom.js``."""

    COUNT = "count"
    PATCHES = "patches"
    ORDINAL = "ordinal"
    BEFORE = "before"
    HTML = "html"
    OFFSET = "offset"


def _is_index(value, size):
    """A non-boolean integer in ``range(size)``."""
    return type(value) is int and 0 <= value < size


def _is_offset(value):
    return type(value) is int and value >= 0


def native_patches(page, table, updated, fragments):
    """Identify the proven old byte ranges by paragraph ordinal in Furo's article."""
    if page.count(_ARTICLE) != 1:
        return None
    start = page.index(_ARTICLE) + len(_ARTICLE)
    stop = page.find(_ARTICLE_CLOSE, start)
    if stop < start:
        return None
    offsets = {match.start(): ordinal for ordinal, match in
               enumerate(_PARAGRAPH_OPEN.finditer(page, start, stop))}
    patches = []
    for identity, (_, old, new) in fragments.items():
        old_text = _PLAIN_PARAGRAPH.fullmatch(old)
        are_plain_paragraphs = old_text is not None and _PLAIN_PARAGRAPH.fullmatch(new) is not None
        if not are_plain_paragraphs:
            return None
        for previous, current in zip(table[identity], updated[identity], strict=True):
            ordinal = offsets.get(previous[ROW_START])
            is_inside_article = ordinal is not None and previous[ROW_END] <= stop
            if not is_inside_article:
                return None
            patches.append({
                PatchKey.ORDINAL: ordinal,
                PatchKey.BEFORE: unescape(old_text.group(_PARAGRAPH_TEXT_GROUP).decode(PAGE_ENCODING)),
                PatchKey.HTML: new.decode(PAGE_ENCODING),
                PatchKey.OFFSET: current[ROW_START],
            })
    return {PatchKey.COUNT: len(offsets), PatchKey.PATCHES: patches}


def verified_patches(proof, body):
    """Check every advertised replacement against the committed page bytes."""
    if not isinstance(proof, dict):
        return None
    count, patches = proof.get(PatchKey.COUNT), proof.get(PatchKey.PATCHES)
    is_patch_list = type(count) is int and isinstance(patches, list)
    if not is_patch_list or not 0 < len(patches) <= count:
        return None
    checked = {}
    for patch in patches:
        if not isinstance(patch, dict):
            return None
        ordinal, offset = patch.get(PatchKey.ORDINAL), patch.get(PatchKey.OFFSET)
        original, html = patch.get(PatchKey.BEFORE), patch.get(PatchKey.HTML)
        is_new_ordinal = _is_index(ordinal, count) and ordinal not in checked
        has_texts = isinstance(original, str) and isinstance(html, str)
        is_well_formed = is_new_ordinal and _is_offset(offset) and has_texts
        if not is_well_formed:
            return None
        fragment = html.encode(PAGE_ENCODING)
        plain = _PLAIN_PARAGRAPH.fullmatch(fragment)
        is_at_offset = plain is not None and body[offset:offset + len(fragment)] == fragment
        if not is_at_offset:
            return None
        checked[ordinal] = (original, html, unescape(plain.group(_PARAGRAPH_TEXT_GROUP).decode(PAGE_ENCODING)))
    return count, checked


@dataclass(frozen=True)
class Transition:
    previous: str
    current: str
    pages: dict | None


class FragmentHistory:
    """Bounded in-memory edge journal. Caller holds the serving view lock."""

    def __init__(self):
        self.edges = deque(maxlen=MAX_TRANSITIONS)

    def append(self, previous, current, pages=None):
        self.edges.append(Transition(previous, current, pages))

    def patches(self, previous, current, page):
        """Collapse consecutive changes to the same ordinal before the browser applies them."""
        selected = {}
        count = None
        revision = previous
        for edge in self.edges:
            if edge.previous != revision:
                continue
            revision = edge.current
            if edge.pages is None:
                return None
            if page in edge.pages:
                proof = edge.pages[page]
                if proof is None:
                    return None
                size, patches = proof
                is_other_page_shape = count is not None and size != count
                if is_other_page_shape:
                    return None
                count = size
                for ordinal, (original, html, after) in patches.items():
                    if ordinal in selected:
                        first, _, last = selected[ordinal]
                        if last != original:
                            return None
                        original = first
                    selected[ordinal] = original, html, after
            if revision == current:
                return {PatchKey.COUNT: count, PatchKey.PATCHES: [
                    {PatchKey.ORDINAL: ordinal, PatchKey.BEFORE: before, PatchKey.HTML: html}
                    for ordinal, (before, html, _) in sorted(selected.items())
                ]}
        return None
