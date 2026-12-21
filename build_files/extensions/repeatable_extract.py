"""Pure extraction, validation and PO assembly for repeatable records.

This module holds the framework-free core of the repeatable-record extension:
message filtering, English-hint validation, record construction, and the
Babel catalogue builder.  Everything here is a pure function (or operates
only on docutils nodes passed in), so it is unit-testable without a running
Sphinx application.  The Sphinx event wiring and DOM mutation
live in ``repeatable_builder``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import datetime
from difflib import SequenceMatcher
from typing import Iterable, Iterator

from babel.messages.catalog import Catalog
from docutils import nodes
from docutils.utils import unescape
from sphinx import addnodes
from sphinx.domains.python import PyFunction
from sphinx.ext.todo import todo_node
from sphinx.util.nodes import extract_messages

from _doctree_extract import RelSource, nearest_section_id
from repeatable_record import RepeatableRecord  # type: ignore[import-not-found]

from common.constants import (  # type: ignore[import-not-found]
    ELLIPSIS_TERMINATOR,
    EMPTY_STRING,
    HINT_BRACKET_PAIRS,
    HINT_NEAR_MISS_RATIO,
    HintSide,
    REPEATABLE_NODE_TAGNAMES,
    REPEATABLE_PO_FORMAT,
    RepeatableTag,
    SENTENCE_TERMINATOR,
    SOURCE_LINE_UNKNOWN,
    ToctreeKey,
)

# docutils marks a translated node with node['translated'] == True.
TRANSLATED_FLAG = "translated"

# A bracket shorter than this (normalised) is too short to stand for part of a msgid.
_MIN_FRAGMENT_CHARS = 4


# Babel Catalog.add() uses None for "no message context".
NO_MSGCTXT = None

_EXPLICIT_REFERENCE_RE = re.compile(
    r"^`(?P<label>[^`<>]+?)\s*<[^<>]+>`_{1,2}$",
    re.DOTALL,
)


@dataclass(frozen=True)
class ExtractionContext:
    """Per-document inputs needed to build records, injected at the boundary.

    Attributes:
        docname: Sphinx docname of the document being extracted.
        html_page: Served URL of the document, e.g. ``"/vi/addons/x.html"``.
        rel_source: Maps a node's absolute source path to a repo-relative
            RST path (see :func:`_doctree_extract.make_rel_source`).
    """

    docname: str
    html_page: str
    rel_source: RelSource


@dataclass(frozen=True)
class TerminalHint:
    """A validated ``<lead> [<bracket>] <trailing>`` split of node text.

    The bracket is always the pilled secondary reading; ``side`` records which
    side carried the source msgid, so the renderer can pick the pill class.
    """

    lead: str  # text before the opening bracket
    bracket: str  # the bracketed secondary reading (always pilled)
    side: HintSide  # which side equals the source msgid
    trailing: str = EMPTY_STRING  # text after the closing bracket
    source: str = EMPTY_STRING  # source text matched by the carrying side
    exact: bool = True  # false only for accepted near-miss hints


@dataclass(frozen=True)
class _HintGroup:
    """One non-empty, non-nested delimited group found in text."""

    lead: str
    bracket: str
    trailing: str
    start: int
    end: int


# ---------------------------------------------------------------------------
# Text predicates
# ---------------------------------------------------------------------------


def normalized(text: str) -> str:
    """Collapse all runs of whitespace to single spaces and strip the ends."""
    return " ".join(text.split())


def _explicit_reference_label(msgid: str) -> "str | None":
    """Return the visible source label from one explicit RST link msgid."""
    match = _EXPLICIT_REFERENCE_RE.fullmatch(msgid.strip())
    if match is None:
        return None
    label = unescape(match.group("label")).strip()
    return label or None


def matches_msgid(part: str, msgid: str) -> bool:
    """True when *part* equals *msgid* ignoring whitespace runs and case.

    Case is folded so translator capitalisation drift (e.g. ``Metallic And
    Roughness`` vs the source ``Metallic and Roughness``) still matches; the
    pill text itself is rendered as the translator wrote it.
    """
    # Docutils renders escaped ellipses as plain dots in node.astext().
    return normalized(part).casefold() == normalized(
        msgid.replace(r"\.\.\.", "...")
    ).casefold()


def similarity(part: str, msgid: str) -> float:
    """Similarity ratio of *part* to *msgid* in ``[0.0, 1.0]``.

    Compares whitespace-normalised, case-folded text with
    :class:`difflib.SequenceMatcher` so a near-miss reading-hint (a dropped
    article, a stray space, minor punctuation drift) scores close to 1.0 while
    genuinely different text scores low.  Used as the near-miss gate; an exact
    match (see :func:`matches_msgid`) is handled separately and always wins.
    """
    return SequenceMatcher(
        None, normalized(part).casefold(), normalized(msgid).casefold()
    ).ratio()


def is_repeatable_tag(tagname: str) -> bool:
    """True when *tagname* is in the repeatable allowlist."""
    return tagname in REPEATABLE_NODE_TAGNAMES


def _is_sentence_like(msgid: str) -> bool:
    """True when *msgid* reads as a sentence (ends with a period).

    An ellipsis terminator (``...``) marks an operator/menu label such as
    "Move..." and is *not* sentence-like, so it is retained.
    """
    stripped = msgid.rstrip()
    if stripped.endswith(ELLIPSIS_TERMINATOR):
        return False
    return stripped.endswith(SENTENCE_TERMINATOR)


def is_repeatable_message(node: nodes.Element, msgid: str) -> bool:
    """True when (node, msgid) is an eligible repeatable occurrence."""
    has_text = bool(msgid and msgid.strip())
    is_allowed_tag = is_repeatable_tag(node.tagname)
    return has_text and is_allowed_tag and not _is_sentence_like(msgid)


# ---------------------------------------------------------------------------
# Translation state and hint validation
# ---------------------------------------------------------------------------


def node_msgstr(node: nodes.Element, msgid: str) -> str:
    """Return the resolved translated text of *node*, or ``""`` if untranslated.

    The i18n transform sets ``node['translated']`` and leaves ``node.rawsource``
    (the source *msgid*) intact while ``node.astext()`` yields the translation.
    A node flagged translated but whose text equals the source is treated as
    untranslated (empty msgstr).
    """
    is_translated = node.get(TRANSLATED_FLAG) is True
    if not is_translated:
        return EMPTY_STRING
    text = node.astext()
    is_identical_to_source = normalized(text) == normalized(msgid)
    if is_identical_to_source:
        return EMPTY_STRING
    return text


def split_terminal_group(text: str) -> "tuple[str, str] | None":
    """Split *text* into ``(lead, bracket)`` at its terminal delimiter group.

    Tries each pair in :data:`HINT_BRACKET_PAIRS` (``[]`` then ``()``).  The
    terminal group is the last ``<open>...<close>`` run at the end of the text
    (ignoring trailing whitespace); its content must be non-nested (contain
    neither delimiter of that pair) and both lead and bracket must be non-empty.
    """
    stripped = text.rstrip()
    for open_char, close_char in HINT_BRACKET_PAIRS:
        if not stripped.endswith(close_char):
            continue
        open_index = stripped.rfind(open_char)
        if open_index == -1:
            continue
        bracket = stripped[open_index + 1 : -1]
        is_nested = open_char in bracket or close_char in bracket
        lead = text[:open_index]
        has_valid_parts = bool(bracket.strip()) and bool(lead.strip())
        if is_nested or not has_valid_parts:
            continue
        return lead, bracket
    return None


def _matched_delimiter_spans(text: str) -> tuple[tuple[int, int], ...]:
    """Return the ``(start, end)`` span of every matched hint delimiter pair in *text*.

    Each pair of :data:`HINT_BRACKET_PAIRS` is matched on its own stack: a
    closing delimiter closes the innermost still-open delimiter of the same
    pair, so ``(x) y [z] (w)`` yields three separate spans and ``(a (b) c)``
    yields ``(b)`` inside ``(a ... c)``. ``end`` is one past the closing
    delimiter, so ``text[start:end]`` is the whole group.

    Malformed text is handled conservatively, by structure alone:

    * an unmatched delimiter (``(x``, ``x)``, the first ``(`` of ``((x)``)
      forms no span and therefore encloses nothing;
    * pairs of different kinds that cross (``(x [y) z]``) are both spans,
      but neither contains the other.

    This is the pairing :func:`_iter_hint_groups` already uses for one
    group (an opener with the next closer of its pair, nothing of that pair
    between), extended to the whole text, so a group and the pairs that may
    enclose it are delimited by the same rule.
    """
    spans: list[tuple[int, int]] = []
    for open_char, close_char in HINT_BRACKET_PAIRS:
        open_indices: list[int] = []
        for index, char in enumerate(text):
            if char == open_char:
                open_indices.append(index)
            elif char == close_char and open_indices:
                spans.append((open_indices.pop(), index + 1))
    return tuple(spans)


def _is_inside_outer_group(
    spans: tuple[tuple[int, int], ...], start: int, end: int
) -> bool:
    """True when a matched delimiter pair strictly contains ``text[start:end]``.

    *spans* are the matched pairs of the text (:func:`_matched_delimiter_spans`).
    The group's own pair is not an enclosure, and neither is an independent
    or adjacent pair: in ``(x) y [z] (w)`` the ``(`` of ``(x)`` and the ``)``
    of ``(w)`` belong to different pairs, so ``[z]`` is not enclosed.
    """
    return any(
        outer_start < start and end < outer_end for outer_start, outer_end in spans
    )


def _iter_hint_groups(text: str) -> Iterator[_HintGroup]:
    """Yield every valid ``<lead><open><bracket><close><trailing>`` group, in text order.

    Scans *text* for each delimiter pair of :data:`HINT_BRACKET_PAIRS`,
    pairing each opening delimiter with the next closing one. A group is
    kept when its bracket holds neither delimiter of its pair, no matched
    delimiter pair strictly contains it (:func:`_is_inside_outer_group`),
    and both its lead (all text before it) and its bracket are non-blank.
    """
    groups: list[_HintGroup] = []
    spans = _matched_delimiter_spans(text)
    for open_char, close_char in HINT_BRACKET_PAIRS:
        search_from = 0
        while True:
            open_index = text.find(open_char, search_from)
            if open_index == -1:
                break
            close_index = text.find(close_char, open_index + 1)
            if close_index == -1:
                break
            bracket = text[open_index + 1 : close_index]
            is_nested = open_char in bracket or close_char in bracket
            is_enclosed = _is_inside_outer_group(spans, open_index, close_index + 1)
            lead = text[:open_index]
            has_valid_parts = bool(bracket.strip()) and bool(lead.strip())
            is_terminal_group = not is_nested and not is_enclosed and has_valid_parts
            if is_terminal_group:
                groups.append(
                    _HintGroup(
                        lead=lead,
                        bracket=bracket,
                        trailing=text[close_index + 1 :],
                        start=open_index,
                        end=close_index + 1,
                    )
                )
            search_from = close_index + 1
    yield from sorted(groups, key=lambda group: group.start)


# Every delimiter character across all recognised bracket pairs.
_HINT_DELIMITER_CHARS = frozenset(
    char for pair in HINT_BRACKET_PAIRS for char in pair
)


def _contains_delimiter(text: str) -> bool:
    """True when *text* contains any recognised bracket delimiter character."""
    return any(char in text for char in _HINT_DELIMITER_CHARS)


def _msgid_fragment(part: str, msgid: str) -> "str | None":
    """Return the source fragment matched by *part*, or ``None``.

    This supports mixed-content headings such as ``User Preferences and
    __package__`` where the translation repeats only the natural-language part
    as ``[User Preferences]`` before another inline node.
    """
    part_norm = normalized(part)
    if len(part_norm) < _MIN_FRAGMENT_CHARS:
        return None
    msgid_norm = normalized(msgid)
    words = part_norm.split()
    pattern = r"(?<!\w)" + r"\s+".join(re.escape(word) for word in words) + r"(?!\w)"
    match = re.search(pattern, msgid_norm, re.IGNORECASE)
    if match is None:
        return None
    fragment = msgid_norm[match.start() : match.end()]
    return fragment if normalized(fragment) != normalized(msgid) else None


def _terminal_group(text: str) -> "_HintGroup | None":
    """Return the terminal group as a rich object, preserving trailing space."""
    split = split_terminal_group(text)
    if split is None:
        return None
    lead, bracket = split
    trailing = text[len(text.rstrip()) :]
    return _HintGroup(
        lead=lead,
        bracket=bracket,
        trailing=trailing,
        start=len(lead),
        end=len(text) - len(trailing),
    )


def _exact_group_hint(group: _HintGroup, msgid: str) -> "TerminalHint | None":
    """Classify exact full-source or source-fragment matches for one group.

    In order: the bracket equals *msgid* (English bracket), the lead equals
    *msgid* (English lead, as in a glossary term), or the bracket equals a
    word-bounded fragment of *msgid* (English bracket whose source is that
    fragment). Comparison is :func:`matches_msgid`.

    :returns: an exact :class:`TerminalHint`, or ``None``.
    """
    if matches_msgid(group.bracket, msgid):
        return TerminalHint(
            lead=group.lead,
            bracket=group.bracket,
            trailing=group.trailing,
            side=HintSide.ENGLISH_BRACKET,
            source=msgid,
        )
    if matches_msgid(group.lead, msgid):
        return TerminalHint(
            lead=group.lead,
            bracket=group.bracket,
            trailing=group.trailing,
            side=HintSide.ENGLISH_LEAD,
            source=msgid,
        )
    source_fragment = _msgid_fragment(group.bracket, msgid)
    is_fragment_match = source_fragment is not None and matches_msgid(group.bracket, source_fragment)
    if is_fragment_match:
        return TerminalHint(
            lead=group.lead,
            bracket=group.bracket,
            trailing=group.trailing,
            side=HintSide.ENGLISH_BRACKET,
            source=source_fragment,
        )
    return None


def _near_miss_group_hint(
    group: _HintGroup, msgid: str, near_miss_ratio: float
) -> "TerminalHint | None":
    """Classify the accepted near-miss path for one group.

    Scores the bracket and the lead against *msgid* with :func:`similarity`;
    a side that contains a delimiter scores 0. The bracket wins ties. The
    better side is accepted when its ratio reaches *near_miss_ratio*.

    :returns: a :class:`TerminalHint` with ``exact=False`` and *msgid* as its
        source, or ``None`` when neither side comes close.
    """
    bracket_ratio = (
        0.0 if _contains_delimiter(group.bracket) else similarity(group.bracket, msgid)
    )
    lead_ratio = (
        0.0 if _contains_delimiter(group.lead) else similarity(group.lead, msgid)
    )
    is_bracket_near_miss = bracket_ratio >= lead_ratio and bracket_ratio >= near_miss_ratio
    if is_bracket_near_miss:
        return TerminalHint(
            lead=group.lead,
            bracket=group.bracket,
            trailing=group.trailing,
            side=HintSide.ENGLISH_BRACKET,
            source=msgid,
            exact=False,
        )
    is_lead_near_miss = lead_ratio > bracket_ratio and lead_ratio >= near_miss_ratio
    if is_lead_near_miss:
        return TerminalHint(
            lead=group.lead,
            bracket=group.bracket,
            trailing=group.trailing,
            side=HintSide.ENGLISH_LEAD,
            source=msgid,
            exact=False,
        )
    return None


def classify_terminal_hint(
    text: str, msgid: str, near_miss_ratio: float = HINT_NEAR_MISS_RATIO
) -> "TerminalHint | None":
    """Classify a ``<lead> <open><bracket><close>`` hint against *msgid*.

    The text must contain a delimiter group (``[]`` or ``()``) whose content and
    lead are non-empty.  The bracket is the pilled secondary reading; the *side*
    is decided by which part carries *msgid* (whitespace- and case-insensitive,
    see :func:`matches_msgid`):

    * bracket == msgid  -> :attr:`HintSide.ENGLISH_BRACKET` (body content).
    * lead == msgid     -> :attr:`HintSide.ENGLISH_LEAD` (glossary term).

    The bracket may also match a source fragment inside a mixed-content msgid,
    for example ``User Preferences`` inside ``User Preferences and __package__``.
    Exact matches win.  Failing that, a *near-miss* — a side whose similarity to
    *msgid* is at least ``near_miss_ratio`` (see :func:`similarity`) — is still
    accepted so a typo'd reading-hint (e.g. a dropped article) is pilled "as
    written"; :func:`classify_hint_mismatch` reports these for the translator.
    Near-miss matching remains terminal-only to avoid surprising middle-of-text
    pills.

    Returns ``None`` for nested/empty/compound groups, or when neither side
    matches or comes close to the source msgid.
    """
    for group in _iter_hint_groups(text):
        hint = _exact_group_hint(group, msgid)
        if hint is not None:
            return hint

    # Near-miss fallback: keep this limited to the terminal group, preserving the
    # original false-positive boundary for typo tolerance.
    terminal = _terminal_group(text)
    if terminal is not None:
        return _near_miss_group_hint(terminal, msgid, near_miss_ratio)
    return None


def terminal_hint_is_exact(text: str, msgid: str) -> bool:
    """True when *text* has an exact hint match for *msgid* or its fragment."""
    hint = classify_terminal_hint(text, msgid)
    return hint is not None and hint.exact


# A msgid holding a ``:kbd:`` role: only the label before it is a hint's source.
_KBD_ROLE_OPEN = ":kbd:`"
_KBD_LABEL_SUFFIX = ":"


def record_reading_hint(msgid: str, msgstr: str) -> "TerminalHint | None":
    """The reading-label hint of a REPEAT record's translation, or ``None``.

    Classifies the whitespace-normalized *msgstr* (the text the page shows)
    against *msgid*. A msgid that contains a ``:kbd:`` role is matched on the
    label before the role only (its trailing colon removed), so key names
    never stand for the label; with no label there is no hint. Otherwise the
    whole msgid is tried, then the visible label of an explicit RST link
    msgid (a record holds no node: such a msgid renders as a reference).

    The hint must read as a label: an English bracket, or a native bracket
    holding letters. An empty *msgstr* (untranslated) has no hint.
    """
    if not msgstr:
        return None
    text = normalized(msgstr)
    label, shortcut, _ = msgid.partition(_KBD_ROLE_OPEN)
    if shortcut:
        # The shortcut has its own semantics. Use only the preceding label
        # as provenance so key names cannot take the label's place.
        label = label.rstrip().removesuffix(_KBD_LABEL_SUFFIX).strip()
        hint = classify_terminal_hint(text, label) if label else None
    else:
        hint = classify_terminal_hint(text, msgid)
        link_label = _explicit_reference_label(msgid) if hint is None else None
        if link_label is not None:
            hint = classify_terminal_hint(text, link_label)
    if hint is None:
        return None
    is_english_bracket = hint.side != HintSide.ENGLISH_LEAD
    has_words_in_bracket = any(char.isalpha() for char in hint.bracket)
    return hint if is_english_bracket or has_words_in_bracket else None


@dataclass(frozen=True)
class HintMismatch:
    """A reading-hint that was pilled as a near-miss, not an exact match.

    Attributes:
        msgid: the faithful English source the hint should have repeated.
        observed: the text the translator actually wrote on the carrying side.
        side: which side carried the (near) match.
        ratio: similarity of *observed* to *msgid* in ``[0.0, 1.0]``.
    """

    msgid: str
    observed: str
    side: HintSide
    ratio: float


def classify_hint_mismatch(
    text: str, msgid: str, near_miss_ratio: float = HINT_NEAR_MISS_RATIO
) -> "HintMismatch | None":
    """Return a :class:`HintMismatch` when *text* pills only via the near-miss path.

    ``None`` when there is no hint, or when the hint is an exact match (nothing
    to report).  Mirrors :func:`classify_terminal_hint` so the report lists
    exactly those hints that were pilled "as written" despite not matching.
    """
    hint = classify_terminal_hint(text, msgid, near_miss_ratio)
    is_misaligned = hint is not None and not hint.exact
    if not is_misaligned:
        return None
    observed = hint.bracket if hint.side == HintSide.ENGLISH_BRACKET else hint.lead
    observed = observed.strip()
    return HintMismatch(
        msgid=hint.source or msgid,
        observed=observed,
        side=hint.side,
        ratio=similarity(observed, hint.source or msgid),
    )


# ---------------------------------------------------------------------------
# Record construction
# ---------------------------------------------------------------------------


def _node_line(node: nodes.Element) -> int:
    """Source line of *node*, or the unknown-line sentinel."""
    return node.line if node.line is not None else SOURCE_LINE_UNKNOWN


def is_in_glossary(node: nodes.Node) -> bool:
    """True when *node* is inside a ``.. glossary::`` directive.

    The directive wraps its definition list in an ``addnodes.glossary`` node, so
    every glossary term has one as an ancestor.
    """
    current: nodes.Node | None = node.parent
    while current is not None:
        if isinstance(current, addnodes.glossary):
            return True
        current = current.parent
    return False


def _make_record(
    node: nodes.Element,
    msgid: str,
    msgstr: str,
    tagname: str,
    context: ExtractionContext,
    is_glossary: bool = False,
) -> RepeatableRecord:
    """Build a single record (ordinal is assigned later by the caller).

    The source path comes from the context's mapper, the line from the node
    (or the unknown-line sentinel), the section id from the nearest
    enclosing identified section, and the page from the context.

    :param node: the doctree node the record describes.
    :param msgid: the source message.
    :param msgstr: the translation, ``""`` when untranslated.
    :param tagname: the record's tag (the node's, or ``toctree``).
    :param context: the document's extraction context.
    :param is_glossary: whether the node is a glossary term.
    :returns: a :class:`RepeatableRecord` with ordinal 0.
    """
    return RepeatableRecord(
        docname=context.docname,
        source_path=context.rel_source(node.source, context.docname),
        source_line=_node_line(node),
        node_tagname=tagname,
        msgid=msgid,
        msgstr=msgstr,
        html_page=context.html_page,
        section_id=nearest_section_id(node),
        ordinal=0,
        is_glossary=is_glossary,
    )


# Titles Sphinx generates in the target language, by their node class: the
# English label each translates (``sphinx.ext.todo``: ``_('Todo')``). Their
# text in a translated build is Sphinx's own localization ("À faire" in fr),
# not a source message, so the record keeps the English label as its msgid
# and every language extracts the same English occurrence (REPEAT-JSON.md §4).
# Its msgstr is the text the page shows: Sphinx's localization, or the
# project catalogue's translation of the label where Sphinx has none (vi).
# The export then lists the label as translated, as the page shows it, not
# as an untranslated message a translator could not change.
_GENERATED_TITLES = ((todo_node, "Todo"),)

# The same for the field labels the Python domain writes in an object
# description, by the name of their ``PyFunction.doc_field_types`` entry. That
# entry holds the text the page shows, whichever language Sphinx bound it to.
_GENERATED_FIELDS = {"parameter": "Parameters", "variable": "Variables", "exceptions": "Raises",
                     "returnvalue": "Returns", "returntype": "Return type"}


def _generated_label(node: nodes.Element) -> str | None:
    """The English label of a title or field Sphinx generated in the target language, or ``None``.

    A generated field name sits directly in an object description and reads as
    Sphinx's own label, so an author's field elsewhere is never taken for one.
    """
    parent = node.parent
    is_first_title = isinstance(node, nodes.title) and parent is not None and parent.index(node) == 0
    if is_first_title:
        for kind, label in _GENERATED_TITLES:
            if isinstance(parent, kind):
                return label
    is_object_field = (isinstance(node, nodes.field_name)
                       and isinstance(node.parent.parent.parent, addnodes.desc_content))
    if is_object_field:
        text = node.astext()
        for field in PyFunction.doc_field_types:
            if text == str(field.label):
                return _GENERATED_FIELDS.get(field.name)
    return None


def _shown_text(node: nodes.Element, label: str) -> str:
    """The text a generated title shows, or ``""`` when it is the English label."""
    text = node.astext()
    return EMPTY_STRING if normalized(text) == normalized(label) else text


def _direct_node_drafts(
    doctree: nodes.document, context: ExtractionContext
) -> Iterator[RepeatableRecord]:
    """Yield records for allowlisted TextElement nodes via extract_messages.

    A label Sphinx generates in the target language (:func:`_generated_label`)
    is recorded under its English label as msgid, with the text the page
    shows as msgstr (``""`` when that is the English label). Other nodes
    keep their source msgid and :func:`node_msgstr`. Only messages
    :func:`is_repeatable_message` accepts are yielded, with ordinal 0.
    """
    for node, msgid in extract_messages(doctree):
        label = _generated_label(node)
        if label is not None:
            msgid = label
        if is_repeatable_message(node, msgid):
            yield _make_record(
                node,
                msgid,
                node_msgstr(node, msgid) if label is None else _shown_text(node, label),
                node.tagname,
                context,
                is_glossary=is_in_glossary(node),
            )


def _toctree_drafts(
    doctree: nodes.document, context: ExtractionContext
) -> Iterator[RepeatableRecord]:
    """Yield records for toctree captions and explicit entry titles.

    Sphinx replaces ``addnodes.toctree`` during the resolve phase, so this must
    run at read time.  Only the unambiguous source strings (``rawcaption`` /
    ``rawentries``) are captured as msgid; the paired translated value, when it
    differs, becomes the msgstr.
    """
    for toctree in doctree.findall(addnodes.toctree):
        yield from _toctree_caption_draft(toctree, context)
        yield from _toctree_entry_drafts(toctree, context)


def _toctree_caption_draft(
    toctree: addnodes.toctree, context: ExtractionContext
) -> Iterator[RepeatableRecord]:
    """Yield the REPEAT record of a toctree's caption, if it is a label.

    :param toctree: the toctree node; its ``ToctreeKey.RAW_CAPTION`` is the
        source caption and ``ToctreeKey.CAPTION`` the (possibly translated) one.
    :param context: the document's extraction context.
    :returns: an iterator of at most one record, tagged ``toctree``; none when
        the caption is empty or reads as a sentence. The msgstr is empty when
        the caption was not translated.
    """
    source = toctree.get(ToctreeKey.RAW_CAPTION)
    is_label = bool(source and source.strip()) and not _is_sentence_like(source)
    if not is_label:
        return
    translated = toctree.get(ToctreeKey.CAPTION) or EMPTY_STRING
    msgstr = (
        translated if normalized(translated) != normalized(source) else EMPTY_STRING
    )
    yield _make_record(toctree, source, msgstr, RepeatableTag.TOCTREE.value, context)


def _toctree_entry_drafts(
    toctree: addnodes.toctree, context: ExtractionContext
) -> Iterator[RepeatableRecord]:
    """Yield a REPEAT record for each explicitly titled toctree entry that is a label.

    :param toctree: the toctree node; ``ToctreeKey.RAW_ENTRIES`` holds the
        source titles and ``ToctreeKey.ENTRIES`` the (title, target) pairs.
    :param context: the document's extraction context.
    :returns: an iterator of records tagged ``toctree``; nothing when the raw
        and resolved titles cannot be paired one to one. Entries whose title
        reads as a sentence are skipped; an untranslated title gets an empty msgstr.
    """
    raw_entries = toctree.get(ToctreeKey.RAW_ENTRIES) or []
    # Sphinx preserves raw titles only for explicitly titled entries.
    titles = [title for title, _target in toctree.get(ToctreeKey.ENTRIES, []) if title]
    if len(raw_entries) != len(titles):
        return
    for raw_title, translated_title in zip(raw_entries, titles, strict=True):
        is_label = bool(raw_title and raw_title.strip()) and not _is_sentence_like(raw_title)
        if not is_label:
            continue
        is_translated = bool(translated_title) and normalized(
            translated_title
        ) != normalized(raw_title)
        msgstr = translated_title if is_translated else EMPTY_STRING
        yield _make_record(
            toctree, raw_title, msgstr, RepeatableTag.TOCTREE.value, context
        )


def extract_repeatable_records(
    doctree: nodes.document, context: ExtractionContext
) -> list[RepeatableRecord]:
    """Extract every repeatable occurrence in *doctree* with stable ordinals.

    Ordinals are a deterministic per-document traversal index (direct nodes
    first, then toctree records) so two occurrences sharing a source line stay
    distinguishable across rebuilds.
    """
    drafts = [
        *_direct_node_drafts(doctree, context),
        *_toctree_drafts(doctree, context),
    ]
    return [replace(draft, ordinal=index) for index, draft in enumerate(drafts)]


# ---------------------------------------------------------------------------
# Grouping and serialisation
# ---------------------------------------------------------------------------


def record_sort_key(record: RepeatableRecord) -> tuple:
    """Deterministic ordering within a document."""
    return (record.source_line, record.node_tagname, record.ordinal, record.msgid)


def group_records_by_doc(
    records: Iterable[RepeatableRecord],
) -> dict[str, tuple[RepeatableRecord, ...]]:
    """Group records by docname, each group sorted deterministically."""
    grouped: dict[str, list[RepeatableRecord]] = {}
    for record in records:
        grouped.setdefault(record.docname, []).append(record)
    return {
        docname: tuple(sorted(grouped[docname], key=record_sort_key))
        for docname in sorted(grouped)
    }


# ---------------------------------------------------------------------------
# PO catalogue assembly
# ---------------------------------------------------------------------------


def _po_location(record: RepeatableRecord) -> tuple[str, int]:
    """PO location tuple ``("../../manual/<docname>.rst", line)``."""
    return (REPEATABLE_PO_FORMAT.location_up_prefix + record.source_path, record.source_line)


def _resolve_msgstr(records: list[RepeatableRecord]) -> tuple[str, list[str]]:
    """Pick the deterministic msgstr for a msgid group; report any conflicts.

    Returns the winning (first sorted) non-empty msgstr and the sorted list of
    all distinct non-empty msgstr values — a length > 1 signals a conflict the
    caller should warn about.
    """
    distinct = sorted({r.msgstr for r in records if r.msgstr})
    winner = distinct[0] if distinct else EMPTY_STRING
    return winner, distinct


def _node_comments(records: list[RepeatableRecord]) -> list[str]:
    """Sorted, de-duplicated ``repeatable-node: <tag>`` automatic comments."""
    tags = sorted({r.node_tagname for r in records})
    return [REPEATABLE_PO_FORMAT.node_comment_prefix + tag for tag in tags]


def _merged_locations(records: list[RepeatableRecord]) -> list[tuple[str, int]]:
    """Sorted, de-duplicated PO locations for a msgid group."""
    return sorted({_po_location(r) for r in records})


@dataclass(frozen=True)
class CatalogConflict:
    """One msgid with more than one distinct non-empty translation."""

    msgid: str
    values: tuple[str, ...]


def build_catalog(
    records_by_doc: dict[str, tuple[RepeatableRecord, ...]],
    language: str,
    project: str,
    version: str,
    creation_date: "datetime | None" = None,
) -> tuple[Catalog, list[CatalogConflict]]:
    """Build a Babel catalogue from the merged record snapshot.

    Groups every record by msgid (v1 uses no msgctxt), merging locations and
    node-tag comments and choosing a deterministic msgstr per msgid.

    Args:
        records_by_doc: the records, by document.
        language: the catalogue's language (Sphinx spelling, e.g. ``zh-hans``).
        project: the ``Project-Id-Version`` project name.
        version: the ``Project-Id-Version`` version.
        creation_date: the ``POT-Creation-Date``; ``None`` lets Babel stamp the
            current time, so the bytes then depend on when the catalogue is built.

    Returns:
        The populated :class:`~babel.messages.catalog.Catalog` and the list of
        detected msgstr conflicts (for the caller to log).
    """
    by_msgid: dict[str, list[RepeatableRecord]] = {}
    for records in records_by_doc.values():
        for record in records:
            by_msgid.setdefault(record.msgid, []).append(record)

    # Babel's Locale.parse() only accepts the underscore form ("zh_Hans"), not
    # the hyphenated BCP-47 form ("zh-hans") that Sphinx/this repo use
    # everywhere else (BF_LANG, locale/<code>/, build/<code>/). Normalise for
    # this one Babel call only -- `language` itself (and every directory name
    # derived from it elsewhere) is left untouched.
    catalog = Catalog(
        locale=language.replace("-", "_"),
        domain=REPEATABLE_PO_FORMAT.domain,
        project=project,
        version=version,
        creation_date=creation_date,
        fuzzy=False,
    )
    conflicts: list[CatalogConflict] = []
    for msgid in sorted(by_msgid):
        group = by_msgid[msgid]
        msgstr, distinct = _resolve_msgstr(group)
        if len(distinct) > 1:
            conflicts.append(CatalogConflict(msgid=msgid, values=tuple(distinct)))
        catalog.add(
            msgid,
            string=msgstr,
            locations=_merged_locations(group),
            auto_comments=_node_comments(group),
            context=NO_MSGCTXT,
        )
    return catalog, conflicts


# ---------------------------------------------------------------------------
# Misaligned reading-hint report
# ---------------------------------------------------------------------------


def collect_hint_mismatches(
    records_by_doc: dict[str, tuple[RepeatableRecord, ...]],
) -> list[tuple[RepeatableRecord, HintMismatch]]:
    """Find every translated record pilled via the near-miss path.

    Returns ``(record, mismatch)`` pairs in deterministic order so the build
    warnings and the text report are stable across runs.
    """
    found: list[tuple[RepeatableRecord, HintMismatch]] = []
    for docname in sorted(records_by_doc):
        for record in records_by_doc[docname]:
            if not record.msgstr:
                continue
            mismatch = classify_hint_mismatch(record.msgstr, record.msgid)
            if mismatch is not None:
                found.append((record, mismatch))
    return found


def format_mismatch_report(
    pairs: list[tuple[RepeatableRecord, HintMismatch]], language: str
) -> str:
    """Render the misaligned-hint pairs as a human-readable text report.

    Grouped by source msgid, each with its merged locations and the distinct
    bracket text the translator wrote, so a translator can find and fix every
    near-miss the build pilled "as written".
    """
    by_msgid: dict[str, list[tuple[RepeatableRecord, HintMismatch]]] = {}
    for record, mismatch in pairs:
        by_msgid.setdefault(mismatch.msgid, []).append((record, mismatch))

    lines = [
        f"# Misaligned reading-hints — {language}",
        "#",
        "# The bracketed reading-hint below does not exactly match its English",
        "# source. It was still pilled using your text, but please correct the",
        "# bracket so it matches the source exactly (whitespace and case aside).",
        "#",
        f"# {len(pairs)} occurrence(s) across {len(by_msgid)} source string(s).",
        "",
    ]
    for msgid in sorted(by_msgid):
        group = by_msgid[msgid]
        wrote = sorted({mismatch.observed for _, mismatch in group})
        locations = sorted(
            {(record.source_path, record.source_line) for record, _ in group}
        )
        lines.append(f"source : {msgid}")
        for observed in wrote:
            lines.append(f"wrote  : {observed}")
        for path, line in locations:
            lines.append(f"  at   : {path}:{line}")
        lines.append("")
    return "\n".join(lines)
