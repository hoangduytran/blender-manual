"""CP-3 investigation: element byte ranges from generic HTML parsers, compared with Sphinx markers.

* ``htmlparser_ranges(html)``: the standard library's event parser, with
  ``getpos()`` turned into offsets; returns {start offset: end offset} for
  every element (end = after its end tag; void/self-closing: after the tag).
* ``lxml_roundtrip(html)``: whether lxml.html can parse and re-serialize the
  body without changing a byte, and the elements it builds.
"""

from html.parser import HTMLParser

VOID = frozenset({'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta',
                  'source', 'track', 'wbr'})


class _Ranges(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=False)
        self.text = text
        self.lines = [0]
        for index, char in enumerate(text):
            if char == '\n':
                self.lines.append(index + 1)
        self.stack, self.ranges, self.unmatched = [], {}, 0

    def position(self):
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def handle_starttag(self, tag, attrs):
        start = self.position()
        if tag in VOID:
            self.ranges[start] = start + len(self.get_starttag_text())
        else:
            self.stack.append((tag, start))

    def handle_startendtag(self, tag, attrs):
        start = self.position()
        self.ranges[start] = start + len(self.get_starttag_text())

    def handle_endtag(self, tag):
        here = self.position()
        end = self.text.index('>', here) + 1
        for depth in range(len(self.stack) - 1, -1, -1):
            if self.stack[depth][0] == tag:
                for _ in range(len(self.stack) - depth - 1):
                    self.unmatched += 1
                    self.stack.pop()
                self.ranges[self.stack.pop()[1]] = end
                return
        self.unmatched += 1


def htmlparser_ranges(text):
    parser = _Ranges(text)
    parser.feed(text)
    parser.close()
    return parser.ranges, parser.unmatched + len(parser.stack)


def lxml_roundtrip(text):
    from lxml import html
    fragments = html.fragments_fromstring(text)
    parts = []
    for item in fragments:
        parts.append(item if isinstance(item, str) else html.tostring(item, encoding='unicode'))
    elements = sum(1 for item in fragments if not isinstance(item, str) for _ in item.iter())
    return ''.join(parts) == text, elements


def text_index(text):
    """lxml elements keyed by (tag, normalized text content): the text-match locator."""
    from collections import Counter
    from lxml import html
    index = Counter()
    for item in html.fragments_fromstring(text):
        if isinstance(item, str):
            continue
        for element in item.iter():
            if isinstance(element.tag, str):
                index[(element.tag, ' '.join(element.text_content().split()))] += 1
    return index
