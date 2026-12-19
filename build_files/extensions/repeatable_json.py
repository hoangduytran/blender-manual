"""Canonical JSON for REPEAT records (REPEAT-JSON.md §4; owner decision 2026-12-19 00:51 UTC).

One document per Sphinx document: deterministic UTF-8 JSON (sorted keys,
compact separators, no ASCII escaping), records in the order
``group_records_by_doc`` gives them and without the ``docname`` each would
repeat. The same records always give the same bytes, so an unchanged
document keeps its Git blob.
"""

from __future__ import annotations

from dataclasses import fields
import json

from repeatable_record import RepeatableRecord

SCHEMA = 1
# Every record field except the document name, which is the document's key.
FIELDS = tuple(field.name for field in fields(RepeatableRecord) if field.name != "docname")
_TYPES = {field.name: field.type for field in fields(RepeatableRecord)}


def order(record: RepeatableRecord) -> tuple:
    """The canonical order of a document's records (that of ``repeatable_extract.group_records_by_doc``)."""
    return (record.source_line, record.node_tagname, record.ordinal, record.msgid)


def encode_document(docname: str, records) -> bytes:
    """The canonical bytes of *docname*'s records, in :func:`order`."""
    rows = []
    for record in sorted(records, key=order):
        if record.docname != docname:
            raise ValueError(f"A record of {record.docname} cannot be stored under {docname}")
        rows.append([getattr(record, name) for name in FIELDS])
    document = {"doc": docname, "fields": list(FIELDS), "records": rows, "schema": SCHEMA}
    return json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8") + b"\n"


def decode_document(data: bytes) -> tuple[str, tuple[RepeatableRecord, ...]]:
    """The document name and records of canonical bytes; refuses anything else."""
    document = json.loads(data.decode("utf-8"))
    if (not isinstance(document, dict) or document.get("schema") != SCHEMA
            or document.get("fields") != list(FIELDS) or not isinstance(document.get("doc"), str)
            or not isinstance(document.get("records"), list)):
        raise ValueError("Not a REPEAT document of this schema")
    docname = document["doc"]
    records = []
    for row in document["records"]:
        if not isinstance(row, list) or len(row) != len(FIELDS):
            raise ValueError(f"Invalid REPEAT record in {docname}")
        values = dict(zip(FIELDS, row))
        for name, value in values.items():
            expected = {"int": int, "str": str, "bool": bool}[_TYPES[name]]
            if type(value) is not expected:
                raise ValueError(f"Invalid {name} in a REPEAT record of {docname}")
        records.append(RepeatableRecord(docname=docname, **values))
    records = tuple(records)
    if list(records) != sorted(records, key=order) or encode_document(docname, records) != data:
        raise ValueError(f"The REPEAT document of {docname} is not canonical")
    return docname, records
