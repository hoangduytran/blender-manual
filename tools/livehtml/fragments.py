"""Browser occurrence proofs for Sphinx's already-rendered plain paragraphs."""

from collections import deque
from dataclasses import dataclass
from html import unescape
import re

_ARTICLE = b'<article role="main" id="furo-main-content">'
_PARAGRAPH_OPEN = re.compile(rb"<p(?=[\s>])[^>]*>")
_PLAIN_PARAGRAPH = re.compile(rb"<p>([^<>]*)</p>\n?")
MAX_TRANSITIONS = 8
MAX_PROOF_BYTES = 256 * 1024


def native_patches(page, table, updated, fragments):
    """Identify the proven old byte ranges by paragraph ordinal in Furo's article."""
    if page.count(_ARTICLE) != 1:
        return None
    start = page.index(_ARTICLE) + len(_ARTICLE)
    stop = page.find(b"</article>", start)
    if stop < start:
        return None
    offsets = {match.start(): ordinal for ordinal, match in
               enumerate(_PARAGRAPH_OPEN.finditer(page, start, stop))}
    patches = []
    for identity, (_, old, new) in fragments.items():
        old_text = _PLAIN_PARAGRAPH.fullmatch(old)
        if old_text is None or _PLAIN_PARAGRAPH.fullmatch(new) is None:
            return None
        for previous, current in zip(table[identity], updated[identity], strict=True):
            ordinal = offsets.get(previous[3])
            if ordinal is None or previous[4] > stop:
                return None
            patches.append({
                "ordinal": ordinal,
                "before": unescape(old_text.group(1).decode("utf-8")),
                "html": new.decode("utf-8"),
                "offset": current[3],
            })
    return {"count": len(offsets), "patches": patches}


def verified_patches(proof, body):
    """Check every advertised replacement against the committed page bytes."""
    if not isinstance(proof, dict):
        return None
    count, patches = proof.get("count"), proof.get("patches")
    if type(count) is not int or not isinstance(patches, list) or not 0 < len(patches) <= count:
        return None
    checked = {}
    for patch in patches:
        if not isinstance(patch, dict):
            return None
        ordinal, offset = patch.get("ordinal"), patch.get("offset")
        original, html = patch.get("before"), patch.get("html")
        if (type(ordinal) is not int or not 0 <= ordinal < count or ordinal in checked
                or type(offset) is not int or offset < 0
                or not isinstance(original, str) or not isinstance(html, str)):
            return None
        fragment = html.encode("utf-8")
        plain = _PLAIN_PARAGRAPH.fullmatch(fragment)
        if plain is None or body[offset:offset + len(fragment)] != fragment:
            return None
        checked[ordinal] = (original, html, unescape(plain.group(1).decode("utf-8")))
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
                if count is not None and size != count:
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
                return {"count": count, "patches": [
                    {"ordinal": ordinal, "before": before, "html": html}
                    for ordinal, (before, html, _) in sorted(selected.items())
                ]}
        return None
