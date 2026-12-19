"""Canonical JSON for REPEAT records (REPEAT-JSON.md §4; owner decision 2026-12-19 00:51 UTC).

A document's records are stored as two files:

- an **English occurrence file**, the same for every language: per
  occurrence its stable id, source reference, node tag, message, section,
  glossary flag and page (without the language);
- a **translation file** per language: occurrence id to translation and to
  traversal ordinal (a ``:sorted:`` glossary orders terms by translation).

An occurrence id is the hash of the document, the message identity
(``common.semantic_identity.message_key``) and the number of earlier
occurrences of that message in the document, in source order (file, then
line): the occurrence scheme of ``tools/translations/mihr_markers.Occurrence``
without the language, counted in an order that is the same in every
language. Adding a paragraph changes no other occurrence's id, so the
translation files of the other occurrences keep their entries; line numbers
and ordinals are data.

Both files are deterministic UTF-8 JSON (sorted keys, compact separators, no
ASCII escaping), records in source order (``_source_order``), which is the
same in every language.
The same records always give the same bytes, so an unchanged file keeps its
Git blob.
"""

from __future__ import annotations

from hashlib import sha1
import json

from repeatable_extract import record_sort_key
from repeatable_record import RepeatableRecord  # type: ignore[import-not-found]

from common.semantic_identity import message_key  # type: ignore[import-not-found]

SCHEMA = 1
# English occurrence fields after the id; ``page`` is ``html_page`` without its language.
FIELDS = ("source_path", "source_line", "node_tagname", "msgid", "page", "section_id", "is_glossary")
_TYPES = dict(source_path=str, source_line=int, node_tagname=str, msgid=str, page=str, section_id=str,
              is_glossary=bool)


def _dumps(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8") + b"\n"


def _source_order(record: RepeatableRecord) -> tuple:
    """Source order, the same in every language: by file, then line, then tag and message.

    Not the traversal ``ordinal``: a ``:sorted:`` glossary orders its terms by
    their translation, so the traversal differs by language. Not the line
    alone either: an included file's lines interleave by number with the
    including page's, so an edit of the included file could swap two
    occurrences; the file comes first. The ordinal breaks remaining ties.
    """
    return (record.source_path, record.source_line, record.node_tagname, record.msgid, record.ordinal)


def occurrence_ids(docname: str, records) -> list[str]:
    """The stable ids of *records* of *docname*, in the order given.

    An id hashes the document, the message identity and ``n``, the number of
    earlier occurrences of the same message in :func:`_source_order`.
    """
    ids: dict[int, str] = {}
    seen: dict[str, int] = {}
    for index, record in sorted(enumerate(records), key=lambda item: _source_order(item[1])):
        key = message_key(record.msgid)
        payload = json.dumps([docname, key, seen.get(key, 0)], ensure_ascii=True, separators=(",", ":"))
        seen[key] = seen.get(key, 0) + 1
        ids[index] = sha1(payload.encode()).hexdigest()[:16]
    result = [ids[index] for index in range(len(records))]
    if len(set(result)) != len(result) or len({record.ordinal for record in records}) != len(records):
        raise ValueError(f"Two REPEAT occurrences of {docname} share an id or an ordinal")
    return result


def _page(record: RepeatableRecord, language: str) -> str:
    prefix = f"/{language}/"
    if not record.html_page.startswith(prefix):
        raise ValueError(f"The page {record.html_page} of {record.docname} is not under {prefix}")
    return record.html_page[len(prefix):]


def encode_document(docname: str, language: str, records) -> tuple[bytes, bytes]:
    """``(English occurrence bytes, translation bytes)`` of *docname*'s records in *language*."""
    if any(record.docname != docname for record in records):
        raise ValueError(f"A record of another document cannot be stored under {docname}")
    records = sorted(records, key=_source_order)
    ids = occurrence_ids(docname, records)
    rows = [[ident, *(getattr(record, name) if name != "page" else _page(record, language) for name in FIELDS)]
            for ident, record in zip(ids, records)]
    english = dict(doc=docname, fields=["id", *FIELDS], records=rows, schema=SCHEMA)
    # The translation and the traversal ordinal depend on the language.
    translation = dict(doc=docname, language=language, msgstr=dict(zip(ids, (r.msgstr for r in records))),
                       ordinal=dict(zip(ids, (r.ordinal for r in records))), schema=SCHEMA)
    return _dumps(english), _dumps(translation)


def decode_document(english: bytes, translation: bytes, language: str) -> tuple[str, tuple[RepeatableRecord, ...]]:
    """The document name and *language* records (in ``record_sort_key`` order) of canonical bytes.

    Refuses anything that does not encode back to the same bytes.
    """
    occurrences = json.loads(english.decode("utf-8"))
    translated = json.loads(translation.decode("utf-8"))
    if (not isinstance(occurrences, dict) or occurrences.get("schema") != SCHEMA
            or occurrences.get("fields") != ["id", *FIELDS] or not isinstance(occurrences.get("doc"), str)
            or not isinstance(occurrences.get("records"), list)):
        raise ValueError("Not a REPEAT occurrence file of this schema")
    docname = occurrences["doc"]
    if (not isinstance(translated, dict) or translated.get("schema") != SCHEMA or translated.get("doc") != docname
            or translated.get("language") != language or not isinstance(translated.get("msgstr"), dict)
            or not isinstance(translated.get("ordinal"), dict)):
        raise ValueError(f"Not a {language} REPEAT translation file of {docname}")
    msgstr, ordinal = translated["msgstr"], translated["ordinal"]
    records = []
    for row in occurrences["records"]:
        if not isinstance(row, list) or len(row) != len(FIELDS) + 1:
            raise ValueError(f"Invalid REPEAT occurrence in {docname}")
        ident, values = row[0], dict(zip(FIELDS, row[1:]))
        if any(type(values[name]) is not kind for name, kind in _TYPES.items()):
            raise ValueError(f"Invalid field in a REPEAT occurrence of {docname}")
        if not isinstance(msgstr.get(ident), str) or type(ordinal.get(ident)) is not int:
            raise ValueError(f"No {language} translation of a REPEAT occurrence of {docname}")
        page = values.pop("page")
        records.append(RepeatableRecord(docname=docname, msgstr=msgstr[ident], ordinal=ordinal[ident],
                                        html_page=f"/{language}/{page}", **values))
    records.sort(key=record_sort_key)
    records = tuple(records)
    if len(msgstr) != len(records) or len(ordinal) != len(records) or \
            encode_document(docname, language, records) != (english, translation):
        raise ValueError(f"The REPEAT files of {docname} are not canonical")
    return docname, records
