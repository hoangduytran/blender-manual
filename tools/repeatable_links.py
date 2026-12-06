"""Which internal links on a served page carry a REPEAT label, decided by the link's target.

A link label ``vi [en]`` / ``vi (en)`` is a REPEAT occurrence when its target proves it:

* the target page/section title is a Vietnamese-first REPEAT record in the build's
  ``repeatable.pkl.gz`` (``(html_page, section_id)``; a page's first title also answers
  a bare page link), or
* the link's own PO entry repeats the msgid's link label as the trailing bracket of the
  msgstr label, for the same target (covers generated pages such as ``genindex``).

Missing, damaged or incompatible inputs answer "no REPEAT links", never an error.
"""

import gzip
import html
import importlib.util
import pickle
import posixpath
import re
import sys
import zlib
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from sphinx.util.inventory import InventoryFile
from sphinx_intl.catalog import load_po

from common.constants import (
    LC_MESSAGES,
    LOCALE_DIR,
    PO_FILENAME,
    REPEATABLE_PICKLE_FILENAME,
    REPEATABLE_RECORD_MODULE,
    REPEATABLE_RECORD_PATH,
    REPEATABLE_SCHEMA_VERSION,
    SPHINX_OBJECTS_INV_FILENAME,
)


BRACKET = re.compile(r"\[([^\[\]]+)\]|\(([^()]+)\)")
_LINK_ROLE = re.compile(r":(ref|doc):`([^`<]*?)\s*<([^>`]+)>`")
_INTERNAL_HREF = re.compile(r'<a class="reference internal" href="([^"]*)"')
_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_UNREADABLE = (OSError, EOFError, ImportError, AttributeError, TypeError, KeyError, ValueError,
               pickle.UnpicklingError, zlib.error)

Targets = dict[tuple[str, str], frozenset[str]]


def normalized(text: str) -> str:
    """Whitespace-collapsed, case-folded text: the comparison key for English sources."""
    return " ".join(text.split()).casefold()


def repeat_bracket(text: str, source: str) -> re.Match | None:
    """The bracket of *text* holding *source*, with Vietnamese text before it (``vi [en]``/``vi (en)``)."""
    key = normalized(source)
    for match in BRACKET.finditer(text):
        if normalized(match[1] or match[2]) == key and text[:match.start()].strip():
            return match
    return None


@lru_cache(maxsize=1)
def _record_class() -> type:
    """This repository's ``RepeatableRecord`` (the dataclass needs its module registered)."""
    module = sys.modules.get(REPEATABLE_RECORD_MODULE)
    if module is None:
        spec = importlib.util.spec_from_file_location(REPEATABLE_RECORD_MODULE, _PROJECT_ROOT / REPEATABLE_RECORD_PATH)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot load {REPEATABLE_RECORD_PATH}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[REPEATABLE_RECORD_MODULE] = module
        spec.loader.exec_module(module)
    return module.RepeatableRecord


class _InventoryUnpickler(pickle.Unpickler):
    """Unpickle the inventory, refusing every class except ``RepeatableRecord``."""

    def find_class(self, module: str, name: str) -> type:
        if (module, name) == (REPEATABLE_RECORD_MODULE, "RepeatableRecord"):
            return _record_class()
        raise pickle.UnpicklingError(f"refused {module}.{name}")


@lru_cache(maxsize=8)
def _title_targets(path: Path, _mtimes: tuple[int, ...]) -> Targets:
    """REPEAT titles of ``repeatable.pkl.gz`` by ``(html_page, section_id)`` and ``(html_page, "")``."""
    with gzip.open(path, "rb") as stream:
        envelope = _InventoryUnpickler(stream).load()
    if envelope["schema_version"] != REPEATABLE_SCHEMA_VERSION:
        raise ValueError(f"repeatable inventory schema {envelope['schema_version']!r}")
    records_by_doc = envelope["records_by_doc"]
    targets: dict[tuple[str, str], set[str]] = {}
    for records in records_by_doc.values():
        titles = sorted((r for r in records if r.node_tagname == "title"), key=lambda r: r.ordinal)
        for index, record in enumerate(titles):
            if record.is_glossary or not record.msgid or not repeat_bracket(record.msgstr, record.msgid):
                continue
            source = normalized(record.msgid)
            targets.setdefault((record.html_page, record.section_id), set()).add(source)
            if index == 0:
                targets.setdefault((record.html_page, ""), set()).add(source)
    return {key: frozenset(value) for key, value in targets.items()}


def _served_target(role: str, target: str, location: str, lang: str, labels: dict) -> tuple[str, str] | None:
    """Served ``(path, fragment)`` of a ``:ref:`` (via objects.inv) or ``:doc:`` (via its document)."""
    target = target.strip()
    if role == "ref":
        item = labels.get(target.lower())
        if item is None:
            return None
        uri = item.uri
    else:
        docname = posixpath.splitext(location.split("manual/", 1)[-1])[0]
        doc = target.lstrip("/") if target.startswith("/") else posixpath.normpath(
            posixpath.join(posixpath.dirname(docname), target))
        uri = f"{doc}.html"
    path, _, fragment = uri.partition("#")
    return f"/{lang}/{path}", fragment


@lru_cache(maxsize=8)
def _label_targets(po: Path, objects_inv: Path, lang: str, _mtimes: tuple[int, ...]) -> Targets:
    """Link labels whose msgstr label ends with the msgid's own label, by served target."""
    labels = InventoryFile.loads(objects_inv.read_bytes(), uri="").data.get("std:label", {})
    targets: dict[tuple[str, str], set[str]] = {}
    for message in load_po(str(po)):
        msgid, msgstr = message.id, message.string
        if message.fuzzy or not message.locations or not isinstance(msgid, str) or not isinstance(msgstr, str):
            continue
        sources = {(m[1], m[3].strip()): m[2].strip() for m in _LINK_ROLE.finditer(msgid) if m[2].strip()}
        for role, label, target in (m.groups() for m in _LINK_ROLE.finditer(msgstr)):
            english = sources.get((role, target.strip()))
            if english is None:
                continue
            bracket = repeat_bracket(label, english)
            if bracket is None or bracket.end() != len(label.rstrip()):
                continue
            served = _served_target(role, target, message.locations[0][0], lang, labels)
            if served:
                targets.setdefault(served, set()).add(normalized(english))
    return {key: frozenset(value) for key, value in targets.items()}


def _mtimes(*paths: Path) -> tuple[int, ...]:
    """Cache key part: the files' modification times."""
    return tuple(path.stat().st_mtime_ns for path in paths)


def _read(compute: Callable[[], Targets]) -> Targets:
    """*compute*'s targets, or none when an input is missing, damaged or incompatible."""
    try:
        return compute()
    except _UNREADABLE:
        return {}


def link_sources(lang_dir: Path, page_url: str, page: str) -> dict[str, list[str]]:
    """For each internal ``href`` of *page*, the normalized REPEAT English its target carries.

    Without a readable inventory there are no REPEAT links at all; without a readable
    catalogue or ``objects.inv`` only the title identity is used.
    """
    inventory = lang_dir / REPEATABLE_PICKLE_FILENAME
    titles = _read(lambda: _title_targets(inventory, _mtimes(inventory)))
    if not titles:
        return {}
    po = lang_dir.parents[1] / LOCALE_DIR / lang_dir.name / LC_MESSAGES / PO_FILENAME
    objects_inv = lang_dir / SPHINX_OBJECTS_INV_FILENAME
    labels = _read(lambda: _label_targets(po, objects_inv, lang_dir.name, _mtimes(po, objects_inv)))
    links = {}
    for href in set(_INTERNAL_HREF.findall(page)):
        target = urlsplit(urljoin(page_url, html.unescape(href)))
        key = (target.path, target.fragment)
        sources = titles.get(key, frozenset()) | labels.get(key, frozenset())
        if sources:
            links[href] = sorted(sources)
    return links
