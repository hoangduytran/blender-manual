"""Carry translation provenance through the native HTML writer."""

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
from common.constants import HintSide, RepeatableTag


def _mark(node, hint):
    text = node.astext()
    start = len(hint.lead)
    end = start + len(hint.bracket) + 2
    marker = nodes.inline()
    marker["manual_reading_hint"] = {
        "data-reading-hint": text[start:end],
        "data-reading-hint-offset": str(len(text[:start].encode("utf-16-le")) // 2),
        "data-reading-hint-side": "native" if hint.side == HintSide.ENGLISH_LEAD else "english",
        "data-reading-hint-source": hint.source,
    }
    marker.extend(node.children)
    node.children = []
    node.append(marker)


def _has_marker(node):
    return any("manual_reading_hint" in marker for marker in node.findall(nodes.inline))


def _is_reading_label(hint):
    return hint is not None and (
        hint.side != HintSide.ENGLISH_LEAD or any(char.isalpha() for char in hint.bracket)
    )


def _message_hint(node, msgid):
    text = node.astext()
    label, shortcut, _ = msgid.partition(":kbd:`")
    if shortcut:
        # The shortcut has its own semantics. Use only the preceding label
        # as provenance so key names cannot take the label's place.
        label = label.rstrip().removesuffix(":").strip()
        return classify_terminal_hint(text, label) if label else None
    hint = classify_terminal_hint(text, msgid)
    if hint is None and next(node.findall(nodes.reference), None) is not None:
        label = explicit_reference_label(msgid)
        if label is not None:
            return classify_terminal_hint(text, label)
    return hint


def mark_document(doctree):
    # Prefer the most specific translated element when messages are nested.
    for node, msgid in reversed(list(extract_messages(doctree))):
        if node.get("translated") is not True or _has_marker(node):
            continue
        short_paragraph = isinstance(node, nodes.paragraph) and msgid.strip() and not is_sentence_like(msgid)
        if not short_paragraph and not is_repeatable_message(node, msgid):
            continue
        hint = _message_hint(node, msgid)
        if _is_reading_label(hint):
            _mark(node, hint)
    doctree["manual_reading_hint_metadata"] = True


def navigation_hints(app):
    """Index only unambiguous navigation labels with translation provenance."""
    env = app.builder.env
    cached = getattr(app, "_navigation_reading_hints", None)
    if cached is not None and cached[0] is env:
        return cached[1]
    candidates = {}
    for records in getattr(env, "repeatable_records", {}).values():
        for record in records:
            if (record.node_tagname in {RepeatableTag.TITLE.value, RepeatableTag.TOCTREE.value}
                    and record.msgstr and any(c in record.msgstr for c in "[(")):
                candidates.setdefault(normalized(record.msgstr), set()).add(record.msgid)
    result = {text: next(iter(msgids)) for text, msgids in candidates.items() if len(msgids) == 1}
    app._navigation_reading_hints = (env, result)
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
    if getattr(builder, "_reading_hint_metadata_installed", False) or not hasattr(builder, "render_partial"):
        return
    native = builder.render_partial
    native_translator = builder.get_translator_class()

    class ReadingHintTranslator(native_translator):
        def visit_inline(self, node):
            hint = node.get("manual_reading_hint")
            if hint is None:
                super().visit_inline(node)
            else:
                self.body.append(self.starttag(node, "span", "", **hint))

        def depart_inline(self, node):
            if "manual_reading_hint" in node:
                self.body.append("</span>")
            else:
                super().depart_inline(node)

    # Only ordinary Docutils inline nodes are persisted. An older checkout
    # can deserialize them and render their literal text on rollback.
    app.set_translator(builder.name, ReadingHintTranslator, override=True)

    def render_partial(node):
        if isinstance(node, (addnodes.compact_paragraph, nodes.bullet_list, nodes.title, nodes.reference)):
            sources = navigation_hints(app)
            # Native titles can belong to the persistent environment.
            if next(_navigation_candidates(node, sources), None) is not None:
                node = node.deepcopy()
                mark_navigation(node, sources)
        return native(node)

    builder.render_partial = render_partial
    builder._reading_hint_metadata_installed = True
