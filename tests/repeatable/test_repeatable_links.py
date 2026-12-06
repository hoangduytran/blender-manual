"""Tests for serve-time REPEAT link identity (tools/repeatable_links.py) and the pill payload."""

from __future__ import annotations

import gzip
import json
import os
import pickle
import re
import sys
import zlib
from pathlib import Path

import pytest
from sphinx_intl.catalog import dump_po

REPO_ROOT = Path(__file__).resolve().parents[2]
EXTENSIONS_DIR = REPO_ROOT / "build_files" / "extensions"
TOOLS_DIR = REPO_ROOT / "tools"
for import_path in (EXTENSIONS_DIR, TOOLS_DIR):
    if str(import_path) not in sys.path:
        sys.path.insert(0, str(import_path))

from _doctree_extract import write_gzip_pickle  # noqa: E402
from common.constants import (  # noqa: E402
    LC_MESSAGES,
    LOCALE_DIR,
    PO_FILENAME,
    REPEATABLE_PICKLE_FILENAME,
    REPEATABLE_PO_FILENAME,
    SPHINX_OBJECTS_INV_FILENAME,
)
from repeatable_extract import build_catalog, build_envelope, group_records_by_doc  # noqa: E402
from repeatable_record import RepeatableRecord  # noqa: E402

import repeatable_links  # noqa: E402
from serve_repeatable import make_repeatable_pills  # noqa: E402

LANG = "vi"
INDEX_PAGE = (
    '<a class="reference internal" href="glossary/index.html">Bảng Thuật Ngữ (Glossary)</a>'
    '<a class="reference internal" href="genindex.html"><span class="std std-ref">'
    "Mục Lục [Manual Index]</span></a>"
    '<a class="reference internal" href="nodes/index.html">Nodes [Nút]</a>'
)


def _record(docname: str, msgid: str, msgstr: str, *, section_id: str, ordinal: int = 0,
            is_glossary: bool = False) -> RepeatableRecord:
    return RepeatableRecord(
        docname=docname, source_path=f"manual/{docname}.rst", source_line=1, node_tagname="title",
        msgid=msgid, msgstr=msgstr, html_page=f"/{LANG}/{docname}.html", section_id=section_id,
        ordinal=ordinal, is_glossary=is_glossary,
    )


def _write_objects_inv(path: Path, entries: list[tuple[str, str]]) -> None:
    """A version-2 Sphinx inventory with ``std:label`` entries."""
    body = "".join(f"{name} std:label -1 {uri} -\n" for name, uri in entries)
    header = "# Sphinx inventory version 2\n# Project: t\n# Version: 1\n# The remainder of this file is compressed using zlib.\n"
    path.write_bytes(header.encode() + zlib.compress(body.encode()))


def _write_po(path: Path, entries: list[tuple[str, str]]) -> None:
    body = "".join(
        f'#: ../../manual/index.rst:1\nmsgid "{msgid}"\nmsgstr "{msgstr}"\n\n' for msgid, msgstr in entries)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\n' + body, encoding="utf-8")


@pytest.fixture
def lang_dir(tmp_path: Path) -> Path:
    """build/vi with an inventory, its PO catalogue and objects.inv, plus locale/vi PO."""
    build = tmp_path / "build" / LANG
    build.mkdir(parents=True)
    records = group_records_by_doc([
        _record("glossary/index", "Glossary", "Thuật Ngữ [Glossary]", section_id="glossary"),
        _record("nodes/index", "Nodes", "Nodes [Nút]", section_id="nodes", is_glossary=True),
    ])
    write_gzip_pickle(build_envelope(records, LANG), build / REPEATABLE_PICKLE_FILENAME)
    catalog, _conflicts = build_catalog(records, LANG, "t", "1")
    dump_po(str(build / REPEATABLE_PO_FILENAME), catalog)
    _write_objects_inv(build / SPHINX_OBJECTS_INV_FILENAME, [("genindex", "genindex.html")])
    _write_po(tmp_path / LOCALE_DIR / LANG / LC_MESSAGES / PO_FILENAME,
              [(":ref:`Manual Index <genindex>`", ":ref:`Mục Lục (Manual Index) <genindex>`")])
    for reader in (repeatable_links._title_targets, repeatable_links._label_targets):
        reader.cache_clear()
    return build


def test_title_and_po_label_identity(lang_dir: Path) -> None:
    links = repeatable_links.link_sources(lang_dir, f"/{LANG}/index.html", INDEX_PAGE)
    assert links == {"glossary/index.html": ["glossary"], "genindex.html": ["manual index"]}


def test_english_first_glossary_titles_are_not_repeat(lang_dir: Path) -> None:
    links = repeatable_links.link_sources(lang_dir, f"/{LANG}/index.html", INDEX_PAGE)
    assert "nodes/index.html" not in links


@pytest.mark.parametrize("text, found", [
    ("Thuật Ngữ [Glossary]", "[Glossary]"),
    ("Thuật Ngữ (Glossary)", "(Glossary)"),
    ("Glossary [Thuật Ngữ]", None),
    ("(Glossary)", None),
])
def test_repeat_bracket_accepts_both_brackets_vietnamese_first(text: str, found: str | None) -> None:
    match = repeatable_links.repeat_bracket(text, "glossary")
    assert (match[0] if match else None) == found


class _Hostile:
    def __reduce__(self):
        return (os.system, ("echo should-not-run",))


@pytest.mark.parametrize("damage", [
    lambda p: p.unlink(),
    lambda p: p.write_bytes(b"not gzip"),
    lambda p: p.write_bytes(gzip.compress(b"not a pickle")),
    lambda p: p.write_bytes(gzip.compress(pickle.dumps(_Hostile()))),
    lambda p: p.write_bytes(gzip.compress(pickle.dumps({"schema_version": -1, "records_by_doc": {}}))),
    lambda p: p.write_bytes(gzip.compress(pickle.dumps([1, 2]))),
], ids=["missing", "not-gzip", "not-pickle", "foreign-class", "wrong-schema", "wrong-shape"])
def test_unreadable_inventory_means_no_link_pills(lang_dir: Path, damage) -> None:
    damage(lang_dir / REPEATABLE_PICKLE_FILENAME)
    assert repeatable_links.link_sources(lang_dir, f"/{LANG}/index.html", INDEX_PAGE) == {}


def test_missing_catalogue_keeps_title_identity(lang_dir: Path) -> None:
    (lang_dir.parents[1] / LOCALE_DIR / LANG / LC_MESSAGES / PO_FILENAME).unlink()
    links = repeatable_links.link_sources(lang_dir, f"/{LANG}/index.html", INDEX_PAGE)
    assert links == {"glossary/index.html": ["glossary"]}


def test_payload_carries_hints_and_links(lang_dir: Path) -> None:
    page = INDEX_PAGE + "<h1>Thuật Ngữ [Glossary]</h1>"
    script = make_repeatable_pills(lang_dir / REPEATABLE_PO_FILENAME, page, f"/{LANG}/index.html")
    data = re.search(r'id="repeatable-pills-data">(.*?)</script>', script, re.S)
    assert data is not None
    payload = json.loads(data[1])
    assert payload["links"]["genindex.html"] == ["manual index"]
    assert ["Thuật Ngữ [Glossary]", "[Glossary]", "Glossary"] in payload["hints"]
