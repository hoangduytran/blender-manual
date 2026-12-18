"""English RST input adapter of MIHR: a writer's save as paragraph patches (owner 16:33 UTC).

A save of an English page is accepted only when every changed line lies
inside one validated paragraph (``mihr_rst_index``) and the changed
paragraph is still one paragraph, parsed by the same Sphinx machinery MIHR
already uses for translations (``mihr_parse.parsed_once``). The result is,
per changed paragraph, its path in the cached doctree and the node native
Sphinx would put there. Everything else returns a refusal reason and the
page renders natively:

- lines inserted or removed outside a paragraph, a heading, a directive,
  a table, a blank line added inside a paragraph (it would split it);
- a change of indentation (it changes the structure: block quote,
  definition, list continuation);
- a paragraph that ends, or would end, with ``::`` (it owns the literal
  block after it);
- a paragraph carrying ``ids`` or ``names`` (a preceding ``.. _label:``
  target moved them there; the parse alone cannot reproduce that);
- a parse that is not one paragraph of plain text or element-local inline
  markup, or whose cross-references differ from the old paragraph's (the
  rule MIHR applies to translations; a new reference renders natively).

No RST is parsed here and no text is inspected for its language: the
structure comes from the cached doctree and Sphinx's own parser.
"""

from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from translations.mihr_parse import parsed_once
from translations.mihr_rst_index import Entry, ParagraphIndex, resolve


@dataclass(frozen=True)
class Patch:
    """One changed paragraph: where it is and what native Sphinx puts there."""

    path: tuple[int, ...]
    old_lines: tuple[int, int]
    new_lines: tuple[int, int]
    node: object


class Refused(Exception):
    """The save is not a paragraph-text edit; native Sphinx renders the page."""


def _indent(line: str) -> str:
    return line[:len(line) - len(line.lstrip())]


def _changed_paragraphs(index: ParagraphIndex, old: list[str], new: list[str], source: bytes):
    """Old paragraph → its new line range, for every paragraph a change touches."""
    matcher = SequenceMatcher(a=old, b=new, autojunk=False)
    entries: dict[Entry, list[int]] = {}
    for tag, a0, a1, b0, b1 in matcher.get_opcodes():
        if tag == 'equal':
            continue
        if tag == 'insert':
            # Lines added between a0 - 1 and a0: both must be one paragraph's.
            if a0 == 0:
                raise Refused('Lines added before the first paragraph')
            span = [(a0 - 1, a0)]
        else:
            span = [(a0, a1 - 1)]
        found = index.covering(source, span)
        if not found or len(found) != 1:
            raise Refused(f'Changed lines {a0 + 1}-{max(a0, a1)} are outside one validated paragraph')
        entries.setdefault(found[0], [])
    # Map each touched paragraph's old range to the new file through the
    # unchanged lines around it (the lines just before and after it are
    # outside every paragraph's text, so they are unchanged anchors).
    mapping = {}
    for tag, a0, a1, b0, b1 in matcher.get_opcodes():
        if tag == 'equal':
            for offset in range(a1 - a0):
                mapping[a0 + offset] = b0 + offset
    result = []
    for entry in sorted(entries, key=lambda item: item.first):
        before, after = entry.first - 1, entry.last + 1
        if before >= 0 and before not in mapping or after < len(old) and after not in mapping:
            raise Refused(f'The lines around paragraph {entry.first + 1} changed')
        first = mapping[before] + 1 if before >= 0 else 0
        last = mapping[after] - 1 if after < len(old) else len(new) - 1
        if last < first:
            raise Refused(f'Paragraph at line {entry.first + 1} was removed')
        result.append((entry, first, last))
    return result


def _paragraph_text(entry: Entry, node, old: list[str], new: list[str], first: int, last: int) -> str:
    old_block, new_block = old[entry.first:entry.last + 1], new[first:last + 1]
    if any(not line.strip() for line in new_block):
        raise Refused(f'A blank line inside paragraph {entry.first + 1} would split it')
    if old_block[-1].rstrip().endswith('::') or new_block[-1].rstrip().endswith('::'):
        raise Refused(f'Paragraph {entry.first + 1} owns a literal block (::)')
    head = old_block[0]
    if entry.marker:
        # The marker (list bullet, field name) shares the first line and must
        # stay byte for byte; only the text after it may change.
        # End-anchored, as ``mihr_rst_index._locate`` matched it: the text can
        # also occur inside the marker (``:Open: Open``).
        text_start = len(head.rstrip()) - len(node.rawsource.splitlines()[0].strip())
        if new_block[0][:text_start] != head[:text_start]:
            raise Refused(f'The marker of paragraph {entry.first + 1} changed')
        first_text = new_block[0][text_start:]
    else:
        if _indent(new_block[0]) != _indent(head):
            raise Refused(f'The indentation of paragraph {entry.first + 1} changed')
        first_text = new_block[0]
    continuation = _indent(old_block[1]) if len(old_block) > 1 else (
        ' ' * text_start if entry.marker else _indent(head))
    for line in new_block[1:]:
        if _indent(line) != continuation:
            raise Refused(f'The indentation of paragraph {entry.first + 1} changed')
    return '\n'.join([first_text.strip()] + [line.strip() for line in new_block[1:]])


def paragraph_patches(app, doc: str, doctree, old_source: bytes, new_source: bytes) -> list[Patch]:
    """The paragraph patches that turn *doctree* (read from *old_source*) into *new_source*'s.

    *doctree* is the cached doctree of *doc*, read from exactly
    *old_source*; it is not modified. Raises :class:`Refused` when the save
    is not a paragraph-text edit.
    """
    if old_source == new_source:
        raise Refused('The page did not change')
    path = Path(app.env.doc2path(doc))
    index = ParagraphIndex.build(doctree, old_source, str(path))
    old = old_source.decode('utf-8').splitlines()
    try:
        new = new_source.decode('utf-8').splitlines()
    except UnicodeDecodeError as exc:
        raise Refused('The page is not UTF-8') from exc
    patches = []
    for entry, first, last in _changed_paragraphs(index, old, new, old_source):
        node = resolve(doctree, entry.path)
        if node.get('ids') or node.get('names'):
            raise Refused(f'Paragraph {entry.first + 1} carries a target')
        text = _paragraph_text(entry, node, old, new, first, last)
        patch = parsed_once(app, doc, doctree, node, path, text, inline=True)
        if patch is None:
            raise Refused(f'Paragraph {entry.first + 1} is no longer one plain or inline paragraph '
                          'with the same cross-references')
        # The source position native Sphinx records, so the published doctree
        # indexes the next save (``mihr_rst_index`` validates against it).
        patch.source = node.source
        patch.line = None if node.line is None else node.line + first - entry.first
        patch.rawsource = text
        patches.append(Patch(entry.path, (entry.first, entry.last), (first, last), patch))
    return patches
