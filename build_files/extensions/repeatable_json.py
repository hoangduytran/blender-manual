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

The same module derives the browser's ``reading_hints.json`` from the records
(:func:`encode_reading_hints`): per page and section, the occurrence ids of
the records whose translation carries a reading-label hint. It is a pure
function of the records, with no configuration and no revision in it.
"""

from __future__ import annotations

import dataclasses
from enum import StrEnum
from hashlib import sha1
import json
import os
from pathlib import Path
import typing

from repeatable_extract import normalized, record_reading_hint, record_sort_key
from repeatable_record import RepeatableRecord  # type: ignore[import-not-found]

from common.constants import (  # type: ignore[import-not-found]
    COMPACT_JSON_SEPARATORS,
    HINT_BRACKET_PAIRS,
    READING_HINTS_SCHEMA_VERSION,
    RepeatableTag,
)
from common.semantic_identity import message_key  # type: ignore[import-not-found]

REPEAT_JSON_SCHEMA_VERSION = 1
OCCURRENCE_ID_HEX_LENGTH = 16   # hex digits of the SHA-1 kept as an occurrence id
_JSON_ENCODING = "utf-8"


class JsonKey(StrEnum):
    """Top-level keys of the two files."""

    DOC = "doc"
    FIELDS = "fields"
    RECORDS = "records"
    SCHEMA = "schema"
    LANGUAGE = "language"
    MSGSTR = "msgstr"
    ORDINAL = "ordinal"


ID_FIELD = "id"
PAGE_FIELD = "page"   # ``html_page`` without its language

# Record fields that depend on the language: kept in the translation file
# (msgstr, ordinal), implied by the file's place (docname), or stored without
# the language (html_page, as ``page``).
_DOCNAME = "docname"
_HTML_PAGE = "html_page"
_LANGUAGE_FIELDS = frozenset({_DOCNAME, JsonKey.MSGSTR.value, JsonKey.ORDINAL.value})
_RECORD_TYPES = typing.get_type_hints(RepeatableRecord)

# English occurrence fields after the id, in RepeatableRecord's order, so a new
# record field cannot be skipped by the codec.
FIELDS = tuple(PAGE_FIELD if field.name == _HTML_PAGE else field.name
               for field in dataclasses.fields(RepeatableRecord) if field.name not in _LANGUAGE_FIELDS)
_TYPES = {name: _RECORD_TYPES[_HTML_PAGE if name == PAGE_FIELD else name] for name in FIELDS}


def _dumps(value) -> bytes:
    """Canonical UTF-8 JSON bytes of *value* (sorted keys, compact, no ASCII escaping), newline-terminated."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=COMPACT_JSON_SEPARATORS).encode(_JSON_ENCODING) + b"\n"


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
        payload = json.dumps([docname, key, seen.get(key, 0)], ensure_ascii=True, separators=COMPACT_JSON_SEPARATORS)
        seen[key] = seen.get(key, 0) + 1
        ids[index] = sha1(payload.encode()).hexdigest()[:OCCURRENCE_ID_HEX_LENGTH]
    result = [ids[index] for index in range(len(records))]
    has_shared_id = len(set(result)) != len(result)
    has_shared_ordinal = len({record.ordinal for record in records}) != len(records)
    if has_shared_id or has_shared_ordinal:
        raise ValueError(f"Two REPEAT occurrences of {docname} share an id or an ordinal")
    return result


def _page(record: RepeatableRecord, language: str) -> str:
    """The page of *record* without its ``/<language>/`` prefix; ``ValueError`` when it lacks that prefix."""
    prefix = f"/{language}/"
    if not record.html_page.startswith(prefix):
        raise ValueError(f"The page {record.html_page} of {record.docname} is not under {prefix}")
    return record.html_page[len(prefix):]


def encode_document(docname: str, language: str, records) -> tuple[bytes, bytes]:
    """``(English occurrence bytes, translation bytes)`` of *docname*'s records in *language*.

    Records are written in :func:`_source_order` with their
    :func:`occurrence_ids`. The English file holds, per occurrence, the id
    and the language-independent fields (the page without its language);
    the translation file maps each id to its msgstr and traversal ordinal.
    Both are canonical JSON (:func:`_dumps`), so equal records give equal
    bytes.

    Raises ``ValueError`` when a record belongs to another document, when a
    page is not under ``/<language>/``, or when two occurrences share an id
    or an ordinal.
    """
    has_other_document = any(record.docname != docname for record in records)
    if has_other_document:
        raise ValueError(f"A record of another document cannot be stored under {docname}")
    records = sorted(records, key=_source_order)
    ids = occurrence_ids(docname, records)
    rows = [[ident, *(_page(record, language) if name == PAGE_FIELD else getattr(record, name) for name in FIELDS)]
            for ident, record in zip(ids, records)]
    english = {JsonKey.DOC: docname, JsonKey.FIELDS: [ID_FIELD, *FIELDS], JsonKey.RECORDS: rows,
               JsonKey.SCHEMA: REPEAT_JSON_SCHEMA_VERSION}
    # The translation and the traversal ordinal depend on the language.
    translation = {JsonKey.DOC: docname, JsonKey.LANGUAGE: language,
                   JsonKey.MSGSTR: dict(zip(ids, (r.msgstr for r in records))),
                   JsonKey.ORDINAL: dict(zip(ids, (r.ordinal for r in records))),
                   JsonKey.SCHEMA: REPEAT_JSON_SCHEMA_VERSION}
    return _dumps(english), _dumps(translation)


_UTF16 = "utf-16-le"
_UTF16_UNIT_BYTES = 2      # browsers count string offsets in UTF-16 code units
_BRACKET_DELIMITERS = 2    # the opening and closing delimiter around the hint
_DELIMITERS = frozenset(HINT_BRACKET_PAIRS)


class HintsKey(StrEnum):
    """Keys of ``reading_hints.json`` (:func:`encode_reading_hints`)."""

    SCHEMA = "schema"
    LANGUAGE = "language"
    HINTS = "hints"     # [[text, start, end, side], ...], deduplicated and sorted
    PAGES = "pages"     # {page: {"body": {section id: [[id, tag, hint], ...]}, "toc": [[id, hint], ...]}}
    BODY = "body"
    TOC = "toc"


class HintRow(typing.NamedTuple):
    """One row of ``hints``: a translation and the UTF-16 range of its delimited hint."""

    text: str      # the whitespace-normalized translation the page shows
    start: int     # UTF-16 offset of the opening delimiter
    end: int       # UTF-16 offset just past the closing delimiter
    side: str      # the ``HintSide`` value


class _HintEntry(typing.NamedTuple):
    """One hint-bearing occurrence, before it is grouped by page."""

    page: str
    section: str | None    # ``None`` for a toctree entry the page owns
    ordinal: int
    ident: str
    tag: str
    row: HintRow


def _utf16_length(text: str) -> int:
    """The length of *text* in UTF-16 code units, as JavaScript counts it."""
    return len(text.encode(_UTF16)) // _UTF16_UNIT_BYTES


def _hint_row(record: RepeatableRecord) -> HintRow | None:
    """The :class:`HintRow` of *record*'s reading-label hint, or ``None``.

    *start* and *end* bound the delimited group (both delimiters included).
    A hint whose span is not one matched delimiter pair is left out.
    """
    hint = record_reading_hint(record.msgid, record.msgstr)
    if hint is None:
        return None
    text = normalized(record.msgstr)
    start = len(hint.lead)
    end = start + len(hint.bracket) + _BRACKET_DELIMITERS
    group = text[start:end]
    is_delimited = len(group) >= _BRACKET_DELIMITERS and (group[0], group[-1]) in _DELIMITERS
    if not is_delimited:
        return None
    return HintRow(text, _utf16_length(text[:start]), _utf16_length(text[:end]), hint.side.value)


def encode_reading_hints(language: str, records_by_doc: typing.Mapping[str, typing.Sequence[RepeatableRecord]]) -> bytes:
    """Canonical bytes of ``reading_hints.json`` for *language* from the REPEAT records.

    Only records with a non-empty msgstr whose hint reads as a label
    (``record_reading_hint``) are listed, each under its page (without the
    language), by its :func:`occurrence_ids` id: titles and other document
    nodes under ``body``, grouped by section id, with their tag; toctree
    entries the page owns under ``toc``. Entries keep the traversal ordinal
    order. Hint rows are deduplicated into ``hints`` and referenced by index.
    No configuration and no revision is included, so the bytes change only
    when the hint-bearing records do.

    Raises ``ValueError`` as :func:`encode_document` does for a page outside
    ``/<language>/`` or two occurrences sharing an id.
    """
    entries: list[_HintEntry] = []
    for docname in sorted(records_by_doc):
        records = list(records_by_doc[docname])
        for ident, record in zip(occurrence_ids(docname, records), records):
            row = _hint_row(record)
            if row is not None:
                is_toc = record.node_tagname == RepeatableTag.TOCTREE.value
                entries.append(_HintEntry(_page(record, language), None if is_toc else record.section_id,
                                          record.ordinal, ident, record.node_tagname, row))
    rows = sorted({entry.row for entry in entries})
    index = {row: position for position, row in enumerate(rows)}
    pages: dict[str, dict] = {}
    for entry in sorted(entries, key=lambda entry: (entry.page, entry.ordinal)):
        holder = pages.setdefault(entry.page, {})
        if entry.section is None:
            holder.setdefault(HintsKey.TOC.value, []).append([entry.ident, index[entry.row]])
        else:
            body = holder.setdefault(HintsKey.BODY.value, {})
            body.setdefault(entry.section, []).append([entry.ident, entry.tag, index[entry.row]])
    return _dumps({HintsKey.SCHEMA.value: READING_HINTS_SCHEMA_VERSION, HintsKey.LANGUAGE.value: language,
                   HintsKey.HINTS.value: [list(row) for row in rows], HintsKey.PAGES.value: pages})


def is_reading_hints_document(path: "str | os.PathLike[str]", language: str) -> bool:
    """Whether *path* holds a ``reading_hints.json`` of this schema for *language*.

    A missing, unreadable or unparsable file, or one of another schema or
    language, is not. The entries themselves are not checked.
    """
    try:
        document = json.loads(Path(path).read_bytes().decode(_JSON_ENCODING))
    except (OSError, ValueError):
        return False
    return (isinstance(document, dict) and document.get(HintsKey.SCHEMA.value) == READING_HINTS_SCHEMA_VERSION
            and document.get(HintsKey.LANGUAGE.value) == language)


def decode_document(english: bytes, translation: bytes, language: str) -> tuple[str, tuple[RepeatableRecord, ...]]:
    """The document name and *language* records (in ``record_sort_key`` order) of canonical bytes.

    Refuses anything that does not encode back to the same bytes.
    """
    occurrences = json.loads(english.decode(_JSON_ENCODING))
    translated = json.loads(translation.decode(_JSON_ENCODING))
    is_occurrence_file = (isinstance(occurrences, dict)
                          and occurrences.get(JsonKey.SCHEMA) == REPEAT_JSON_SCHEMA_VERSION
                          and occurrences.get(JsonKey.FIELDS) == [ID_FIELD, *FIELDS]
                          and isinstance(occurrences.get(JsonKey.DOC), str)
                          and isinstance(occurrences.get(JsonKey.RECORDS), list))
    if not is_occurrence_file:
        raise ValueError("Not a REPEAT occurrence file of this schema")
    docname = occurrences[JsonKey.DOC]
    is_translation_file = (isinstance(translated, dict)
                           and translated.get(JsonKey.SCHEMA) == REPEAT_JSON_SCHEMA_VERSION
                           and translated.get(JsonKey.DOC) == docname
                           and translated.get(JsonKey.LANGUAGE) == language
                           and isinstance(translated.get(JsonKey.MSGSTR), dict)
                           and isinstance(translated.get(JsonKey.ORDINAL), dict))
    if not is_translation_file:
        raise ValueError(f"Not a {language} REPEAT translation file of {docname}")
    msgstr, ordinal = translated[JsonKey.MSGSTR], translated[JsonKey.ORDINAL]
    records = []
    for row in occurrences[JsonKey.RECORDS]:
        is_row = isinstance(row, list) and len(row) == len(FIELDS) + 1
        if not is_row:
            raise ValueError(f"Invalid REPEAT occurrence in {docname}")
        ident, values = row[0], dict(zip(FIELDS, row[1:]))
        has_invalid_field = any(type(values[name]) is not kind for name, kind in _TYPES.items())
        if has_invalid_field:
            raise ValueError(f"Invalid field in a REPEAT occurrence of {docname}")
        is_translated = isinstance(msgstr.get(ident), str) and type(ordinal.get(ident)) is int
        if not is_translated:
            raise ValueError(f"No {language} translation of a REPEAT occurrence of {docname}")
        page = values.pop(PAGE_FIELD)
        records.append(RepeatableRecord(docname=docname, msgstr=msgstr[ident], ordinal=ordinal[ident],
                                        html_page=f"/{language}/{page}", **values))
    records.sort(key=record_sort_key)
    records = tuple(records)
    has_extra_translations = len(msgstr) != len(records) or len(ordinal) != len(records)
    is_canonical = not has_extra_translations and encode_document(docname, language, records) == (english, translation)
    if not is_canonical:
        raise ValueError(f"The REPEAT files of {docname} are not canonical")
    return docname, records
