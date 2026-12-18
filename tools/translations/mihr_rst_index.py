"""Source-line index of an English page's paragraphs, from Sphinx's cached doctree (owner 16:33 UTC).

The RST input adapter of MIHR needs to know which doctree paragraph a
writer's changed lines belong to. Docutils records ``node.line``, but that
alone is not enough (owner's note): for list items, field bodies and table
cells the marker shares the paragraph's first line, and ``node.line`` may
point after the marker. So every entry is validated against the exact
source lines it claims:

- the paragraph's ``rawsource`` lines, stripped, must equal the source
  lines from its first line on, except that the first source line may also
  carry the marker before the text (``- text``, ``:field: text``);
- the first line is searched only near ``node.line`` (6 lines before,
  2 after), and must be unique there.

A paragraph that cannot be validated is not indexed; an edit touching its
lines is then not covered and renders natively. No RST is parsed here:
the doctree is Sphinx's own interpretation of the source.

The index is bound to the exact source bytes it was built from
(``source_sha256``); looking up changed lines of another revision is
refused.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from hashlib import sha256

# Window around node.line searched for the paragraph's first line.
BEFORE, AFTER = 6, 2


@dataclass(frozen=True)
class Entry:
    """One validated paragraph: 0-based inclusive line range and its path in the doctree."""

    first: int
    last: int
    path: tuple[int, ...]
    marker: bool


def _path(node) -> tuple[int, ...]:
    path = []
    while node.parent is not None:
        path.append(node.parent.index(node))
        node = node.parent
    return tuple(reversed(path))


def resolve(document, path: tuple[int, ...]):
    """The node at *path* (child indices from the document root)."""
    node = document
    for index in path:
        node = node[index]
    return node


def _locate(paragraph, lines: list[str]) -> tuple[int, bool] | None:
    raw = [line.strip() for line in paragraph.rawsource.splitlines()]
    if not raw or not raw[0] or paragraph.line is None:
        return None
    rest = raw[1:]

    def fits(start: int, marker: bool) -> bool:
        if start < 0 or start + len(raw) > len(lines):
            return False
        first = lines[start].strip()
        if first != raw[0] and not (marker and first.endswith(' ' + raw[0])):
            return False
        return [line.strip() for line in lines[start + 1:start + len(raw)]] == rest

    exact = paragraph.line - 1
    if fits(exact, False):
        return exact, False
    candidates = [start for start in range(max(0, exact - BEFORE), min(len(lines), exact + AFTER + 1))
                  if fits(start, True)]
    if len(candidates) != 1:
        return None
    return candidates[0], True


class ParagraphIndex:
    """Validated source-line ranges of a page's own paragraphs."""

    def __init__(self, source: bytes, entries: list[Entry], skipped: int):
        self.source_sha256 = sha256(source).hexdigest()
        self.entries = sorted(entries, key=lambda entry: entry.first)
        self.starts = [entry.first for entry in self.entries]
        self.skipped = skipped

    @classmethod
    def build(cls, document, source: bytes, source_path: str) -> 'ParagraphIndex':
        """Index the paragraphs of *document* whose source is *source_path* (the page's own .rst)."""
        from docutils import nodes

        lines = source.decode('utf-8').splitlines()
        entries, skipped, claimed = [], 0, set()
        for paragraph in document.findall(nodes.paragraph):
            if paragraph.source != source_path:
                continue  # included or generated content: owned by another source
            located = _locate(paragraph, lines)
            if located is None:
                skipped += 1
                continue
            first, marker = located
            last = first + len(paragraph.rawsource.splitlines()) - 1
            span = set(range(first, last + 1))
            if span & claimed:
                skipped += 1  # two paragraphs claim one line: not a validated mapping
                continue
            claimed |= span
            entries.append(Entry(first, last, _path(paragraph), marker))
        return cls(source, entries, skipped)

    def covering(self, source: bytes, changed: list[tuple[int, int]]) -> list[Entry] | None:
        """The paragraphs containing every changed line range of *source*'s revision, or None.

        *changed* holds 0-based inclusive ``(first, last)`` line ranges of the
        old revision (the one this index was built from). None means some
        changed line is outside every validated paragraph: the edit is not a
        paragraph-text edit and must render natively.
        """
        if sha256(source).hexdigest() != self.source_sha256:
            raise ValueError('The index belongs to another revision of this page')
        found = []
        for first, last in changed:
            at = bisect_right(self.starts, first) - 1
            if at < 0:
                return None
            entry = self.entries[at]
            if not entry.first <= first <= last <= entry.last:
                return None
            if entry not in found:
                found.append(entry)
        return found
