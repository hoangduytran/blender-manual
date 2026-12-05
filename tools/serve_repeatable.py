"""Decorate validated repeatable hints when serving already-built HTML."""

import html
import json
import re
from functools import lru_cache
from pathlib import Path

from sphinx_intl.catalog import load_po

from common.constants import REPEATABLE_NODE_COMMENT_PREFIX


_GROUP = re.compile(r"\[([^\[\]]+)\]|\(([^()]+)\)")
_TAGS = {"title", "toctree"}
_SCRIPT = Path(__file__).with_suffix(".js")


def _normalized(text: str) -> str:
    return " ".join(text.split()).casefold()


@lru_cache(maxsize=8)
def _inventory(path: Path, modified_ns: int, size: int) -> dict[str, tuple[str, str]]:
    """Index inventory phrases with a bracketed copy of their English source."""
    phrases = {}
    for message in load_po(str(path)):
        if not isinstance(message.id, str) or not isinstance(message.string, str):
            continue
        if not any(
            f"{REPEATABLE_NODE_COMMENT_PREFIX}{tag}" in message.auto_comments
            for tag in _TAGS
        ):
            continue
        source = _normalized(message.id)
        for match in _GROUP.finditer(message.string):
            bracket = match[1] or match[2]
            if _normalized(bracket) == source and message.string[:match.start()].strip():
                phrases[message.string] = (match[0], message.id)
                break
    return phrases


def make_repeatable_pills(inventory: Path, page: str) -> str:
    """Inject only inventory phrases that appear in this response."""
    try:
        stat = inventory.stat()
        phrases = _inventory(inventory, stat.st_mtime_ns, stat.st_size)
    except OSError:
        return ""
    decoded = html.unescape(page)
    matches = [(phrase, *hint) for phrase, hint in phrases.items() if phrase in decoded]
    if not matches:
        return ""
    payload = json.dumps(matches).replace("<", r"\u003c")
    return (
        f'<script type="application/json" id="repeatable-pills-data">{payload}</script>'
        f'<script>{_SCRIPT.read_text(encoding="utf-8")}</script>'
    )
