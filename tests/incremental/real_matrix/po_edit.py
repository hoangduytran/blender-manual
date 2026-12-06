"""Edits to a copy's PO, by entry key, through sphinx_intl (load_po / dump_po).

An edit is {"key": <entry key>, "op": "set"|"clear"|"unfuzzy", "value": str}.
"""
from __future__ import annotations

from pathlib import Path

from sphinx_intl.catalog import dump_po, load_po

WIDTH = 76   # sphinx-intl's default wrap


def _key(message) -> str:
    i = message.id
    msgid = i if isinstance(i, str) else "\x01".join(i)
    return msgid if message.context is None else f"{message.context}\x04{msgid}"


def apply_edits(po: Path, edits: list[dict]) -> None:
    catalog = load_po(str(po))
    by_key = {_key(m): m for m in catalog if m.id}
    for edit in edits:
        message = by_key[edit["key"]]
        if edit["op"] == "set":
            message.string = edit["value"]
        elif edit["op"] == "clear":
            message.string = ""
        elif edit["op"] == "unfuzzy":
            message.flags.discard("fuzzy")
        else:
            raise ValueError(edit)
    dump_po(str(po), catalog, width=WIDTH)


def normalise(po: Path) -> None:
    """Rewrite *po* through load_po/dump_po once, so later edits change only their entries."""
    dump_po(str(po), load_po(str(po)), width=WIDTH)
