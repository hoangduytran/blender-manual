"""Decorate validated repeatable hints when serving already-built HTML."""

import html
import json
import re
from functools import lru_cache
from pathlib import Path

from sphinx_intl.catalog import load_po

from common.constants import REPEATABLE_NODE_COMMENT_PREFIX
from repeatable_links import link_sources, repeat_bracket


_TAGS = {"title", "toctree", "rubric", "caption", "term", "field_name"}
# Page tokens are collected per bracket kind, so a "[x]" nested in "(...)" is still found.
_TOKENS = (re.compile(r"\[[^\[\]]+\]"), re.compile(r"\([^()]+\)"))
_SCRIPT = Path(__file__).with_suffix(".js")

Phrases = dict[str, dict[str, tuple[str, str]]]


@lru_cache(maxsize=8)
def _inventory(path: Path, modified_ns: int, size: int) -> Phrases:
    """Inventory phrases with a bracketed copy of their English source, keyed by that bracket."""
    phrases: Phrases = {}
    for message in load_po(str(path)):
        if not isinstance(message.id, str) or not isinstance(message.string, str):
            continue
        if not any(
            f"{REPEATABLE_NODE_COMMENT_PREFIX}{tag}" in message.auto_comments
            for tag in _TAGS
        ):
            continue
        bracket = repeat_bracket(message.string, message.id)
        if bracket:
            phrases.setdefault(bracket[0], {})[message.string] = (bracket[0], message.id)
    return phrases


def make_repeatable_pills(inventory: Path, page: str, page_url: str) -> str:
    """Inject the inventory phrases and REPEAT link labels that occur in this response."""
    try:
        stat = inventory.stat()
        phrases = _inventory(inventory, stat.st_mtime_ns, stat.st_size)
    except OSError:
        return ""
    decoded = html.unescape(page)
    tokens = {token for pattern in _TOKENS for token in pattern.findall(decoded)}
    hints = [(phrase, *hint) for token in tokens
             for phrase, hint in phrases.get(token, {}).items() if phrase in decoded]
    links = link_sources(inventory.parent, page_url, page)
    if not hints and not links:
        return ""
    payload = json.dumps({"hints": hints, "links": links}).replace("<", r"<")
    return (
        f'<script type="application/json" id="repeatable-pills-data">{payload}</script>'
        f'<script>{_SCRIPT.read_text(encoding="utf-8")}</script>'
    )
