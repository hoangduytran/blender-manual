"""Carry translation provenance through the native HTML writer."""

from enum import StrEnum

from docutils import nodes
from sphinx import addnodes
from sphinx.util.nodes import extract_messages

from repeatable_extract import (
    classify_terminal_hint,
    explicit_reference_label,
    is_repeatable_message,
    is_sentence_like,
    normalized,
)
from common.constants import (
    HINT_BRACKET_PAIRS,
    HintSide,
    RepeatableEnv,
    RepeatableTag,
)


class ReadingHintAttr(StrEnum):
    """HTML attributes of a reading-hint marker (read by ``theme/js/reading_hints.js``)."""

    HINT = "data-reading-hint"
    OFFSET = "data-reading-hint-offset"
    SIDE = "data-reading-hint-side"
    SOURCE = "data-reading-hint-source"


class ReadingHintSide(StrEnum):
    """Value of :attr:`ReadingHintAttr.SIDE`: which language the bracket holds."""

    NATIVE = "native"
    ENGLISH = "english"


class NodeKey(StrEnum):
    """Keys this module sets on docutils nodes and on the doctree."""

    HINT = "manual_reading_hint"                     # inline marker: its HTML attributes
    DOCUMENT_MARKED = "manual_reading_hint_metadata"  # doctree: mark_document ran


# Cached navigation labels on the application: (env, {text: msgid}).
_NAVIGATION_CACHE_ATTR = "_navigation_reading_hints"
_INSTALLED_ATTR = "_reading_hint_metadata_installed"
_KBD_ROLE_OPEN = ":kbd:`"
_UTF16 = "utf-16-le"
_UTF16_UNIT_BYTES = 2           # browsers count string offsets in UTF-16 code units
_BRACKET_DELIMITERS = 2         # the open and close bracket around the hint
_NAVIGATION_TAGS = frozenset({RepeatableTag.TITLE.value, RepeatableTag.TOCTREE.value})
_OPENING_BRACKETS = frozenset(opening for opening, _ in HINT_BRACKET_PAIRS)


def reset_navigation_cache(app) -> None:
    """Forget the cached navigation labels (the records changed)."""
    setattr(app, _NAVIGATION_CACHE_ATTR, None)


def _mark(node, hint):
    text = node.astext()
    start = len(hint.lead)
    end = start + len(hint.bracket) + _BRACKET_DELIMITERS
    is_native_bracket = hint.side == HintSide.ENGLISH_LEAD
    marker = nodes.inline()
    side = ReadingHintSide.NATIVE if is_native_bracket else ReadingHintSide.ENGLISH
    # Doctrees are pickled: store plain strings, never enum members.
    marker[NodeKey.HINT.value] = {
        ReadingHintAttr.HINT.value: text[start:end],
        ReadingHintAttr.OFFSET.value: str(len(text[:start].encode(_UTF16)) // _UTF16_UNIT_BYTES),
        ReadingHintAttr.SIDE.value: side.value,
        ReadingHintAttr.SOURCE.value: hint.source,
    }
    marker.extend(node.children)
    node.children = []
    node.append(marker)


def _has_marker(node):
    return any(NodeKey.HINT in marker for marker in node.findall(nodes.inline))


def _is_reading_label(hint):
    if hint is None:
        return False
    is_english_bracket = hint.side != HintSide.ENGLISH_LEAD
    has_words_in_bracket = any(char.isalpha() for char in hint.bracket)
    return is_english_bracket or has_words_in_bracket


def _message_hint(node, msgid):
    text = node.astext()
    label, shortcut, _ = msgid.partition(_KBD_ROLE_OPEN)
    if shortcut:
        # The shortcut has its own semantics. Use only the preceding label
        # as provenance so key names cannot take the label's place.
        label = label.rstrip().removesuffix(":").strip()
        return classify_terminal_hint(text, label) if label else None
    hint = classify_terminal_hint(text, msgid)
    has_reference = next(node.findall(nodes.reference), None) is not None
    if hint is None and has_reference:
        label = explicit_reference_label(msgid)
        if label is not None:
            return classify_terminal_hint(text, label)
    return hint


def mark_document(doctree):
    # Prefer the most specific translated element when messages are nested.
    for node, msgid in reversed(list(extract_messages(doctree))):
        is_translated = node.get("translated") is True
        if not is_translated or _has_marker(node):
            continue
        is_short_paragraph = isinstance(node, nodes.paragraph) and bool(msgid.strip()) and not is_sentence_like(msgid)
        is_candidate = is_short_paragraph or is_repeatable_message(node, msgid)
        if not is_candidate:
            continue
        hint = _message_hint(node, msgid)
        if _is_reading_label(hint):
            _mark(node, hint)
    doctree[NodeKey.DOCUMENT_MARKED.value] = True


def navigation_hints(app):
    """Index only unambiguous navigation labels with translation provenance."""
    env = app.builder.env
    cached = getattr(app, _NAVIGATION_CACHE_ATTR, None)
    is_cached_for_env = cached is not None and cached[0] is env
    if is_cached_for_env:
        return cached[1]
    candidates = {}
    for records in getattr(env, RepeatableEnv.RECORDS.value, {}).values():
        for record in records:
            is_navigation_label = record.node_tagname in _NAVIGATION_TAGS
            has_bracket = bool(record.msgstr) and any(c in record.msgstr for c in _OPENING_BRACKETS)
            if is_navigation_label and has_bracket:
                candidates.setdefault(normalized(record.msgstr), set()).add(record.msgid)
    result = {text: next(iter(msgids)) for text, msgids in candidates.items() if len(msgids) == 1}
    setattr(app, _NAVIGATION_CACHE_ATTR, (env, result))
    return result


def _navigation_candidates(root, sources):
    for node in root.findall(lambda item: isinstance(item, (nodes.reference, nodes.title))):
        if _has_marker(node):
            continue
        text = node.astext()
        msgid = sources.get(normalized(text))
        if msgid is not None:
            hint = classify_terminal_hint(text, msgid)
            if _is_reading_label(hint):
                yield node, hint


def mark_navigation(root, sources):
    for node, hint in _navigation_candidates(root, sources):
        _mark(node, hint)


def install_navigation(app):
    """Serialize provenance and carry it through native navigation fragments."""
    builder = app.builder
    is_installed = getattr(builder, _INSTALLED_ATTR, False)
    renders_partials = hasattr(builder, "render_partial")
    if is_installed or not renders_partials:
        return
    native = builder.render_partial
    native_translator = builder.get_translator_class()

    class ReadingHintTranslator(native_translator):
        def visit_inline(self, node):
            hint = node.get(NodeKey.HINT)
            if hint is None:
                super().visit_inline(node)
            else:
                self.body.append(self.starttag(node, "span", "", **hint))

        def depart_inline(self, node):
            if NodeKey.HINT in node:
                self.body.append("</span>")
            else:
                super().depart_inline(node)

    # Only ordinary Docutils inline nodes are persisted. An older checkout
    # can deserialize them and render their literal text on rollback.
    app.set_translator(builder.name, ReadingHintTranslator, override=True)

    def render_partial(node):
        is_navigation_node = isinstance(
            node, (addnodes.compact_paragraph, nodes.bullet_list, nodes.title, nodes.reference))
        if is_navigation_node:
            sources = navigation_hints(app)
            # Native titles can belong to the persistent environment.
            if next(_navigation_candidates(node, sources), None) is not None:
                node = node.deepcopy()
                mark_navigation(node, sources)
        return native(node)

    builder.render_partial = render_partial
    setattr(builder, _INSTALLED_ATTR, True)
