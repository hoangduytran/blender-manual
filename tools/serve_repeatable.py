"""Decorate validated repeatable hints when serving already-built HTML."""

import html
import json
import re
from functools import lru_cache
from gettext import GNUTranslations
from pathlib import Path

from sphinx_intl.catalog import load_po

from common.constants import REPEATABLE_NODE_COMMENT_PREFIX
from repeatable_links import link_sources, repeat_bracket


_TAGS = {"title", "toctree", "rubric", "caption", "term", "field_name"}
# Page tokens are collected per bracket kind, so a "[x]" nested in "(...)" is still found.
_TOKENS = (re.compile(r"\[[^\[\]]+\]"), re.compile(r"\([^()]+\)"))
_SCRIPT = Path(__file__).with_suffix(".js")
_SHORTCUT_TERM = re.compile(r"^([^:`]+?)\s+:kbd:`[^`]+`(?:,\s*:kbd:`[^`]+`)*$")
_SHORTCUT_BULLET = re.compile(r"^([^:`]+):\s+:kbd:`[^`]+`(?:,\s*:kbd:`[^`]+`)*$")
_MENU_ROLE = re.compile(r"^:menuselection:`([^`]+)`$")

Phrases = dict[str, dict[str, tuple[str, str, str]]]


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
        phrase, source = message.string, message.id
        selector = ""
        if f"{REPEATABLE_NODE_COMMENT_PREFIX}term" in message.auto_comments:
            match = _SHORTCUT_TERM.fullmatch(source)
            if match:
                source = match[1]
                selector = "article dt"
        bracket = repeat_bracket(phrase, source)
        if bracket:
            if selector:
                phrase = phrase[:bracket.end()]
            phrases.setdefault(bracket[0], {})[phrase] = (bracket[0], source, selector)
    return phrases


@lru_cache(maxsize=32)
def _page_hints(path: Path, modified_ns: int, size: int) -> list[tuple[str, str, str, str]]:
    """Find shortcut and menu labels in the page's compiled translation catalogue."""
    with path.open("rb") as stream:
        catalogue = GNUTranslations(stream)
    hints = []
    for source, phrase in catalogue._catalog.items():
        if not isinstance(source, str) or not isinstance(phrase, str):
            continue
        menu = _MENU_ROLE.fullmatch(source)
        if menu and (translated := _MENU_ROLE.fullmatch(phrase)):
            for english, label in zip(menu[1].split(" --> "), translated[1].split(" --> "), strict=False):
                bracket = repeat_bracket(label, english)
                if bracket and bracket[0].startswith("["):
                    hints.append((label, bracket[0], english, "article .menuselection"))
            continue
        match = _SHORTCUT_BULLET.fullmatch(source)
        if match and (bracket := repeat_bracket(phrase, match[1])):
            if phrase[bracket.end():].startswith(": :kbd:`"):
                hints.append((phrase[:bracket.end() + 1], bracket[0], match[1], "article li > p"))
    return hints


def make_repeatable_pills(
    inventory: Path, page: str, page_url: str, page_mo: Path | None = None,
) -> str:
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
    if page_mo is not None:
        try:
            mo_stat = page_mo.stat()
            hints.extend(hint for hint in _page_hints(page_mo, mo_stat.st_mtime_ns, mo_stat.st_size)
                         if hint[0] in decoded)
        except OSError:
            pass  # Some builds do not have per-page translation shards.
    links = link_sources(inventory.parent, page_url, page)
    if not hints and not links:
        return ""
    payload = json.dumps({"hints": hints, "links": links}).replace("<", r"<")
    return (
        f'<script type="application/json" id="repeatable-pills-data">{payload}</script>'
        f'<script>{_SCRIPT.read_text(encoding="utf-8")}</script>'
    )
