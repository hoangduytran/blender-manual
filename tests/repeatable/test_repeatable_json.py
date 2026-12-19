"""Canonical JSON for REPEAT records: equivalent to the PKZ package (REPEAT-JSON.md §5, step 1)."""

from __future__ import annotations

from dataclasses import replace
import gzip
import pickle

import pytest

from test_repeatable_sphinx_build import _build, project  # noqa: F401  (fixture)

from repeatable_extract import build_catalog
from repeatable_json import FIELDS, decode_document, encode_document
from sphinx_intl.catalog import dump_po


def _envelope(project):  # noqa: F811
    outdir = _build(project, "vi", "vi")
    with gzip.open(outdir / "repeatable.pkl.gz", "rb") as fh:
        return pickle.load(fh)


def test_every_document_round_trips_to_the_same_records(project):  # noqa: F811
    by_doc = _envelope(project)["records_by_doc"]
    assert by_doc
    for docname, records in by_doc.items():
        assert decode_document(encode_document(docname, records)) == (docname, records)


def test_the_bytes_are_canonical_utf8(project):  # noqa: F811
    by_doc = _envelope(project)["records_by_doc"]
    for docname, records in by_doc.items():
        data = encode_document(docname, records)
        assert data == encode_document(docname, tuple(records))
        assert b"\\u" not in data  # UTF-8 text, not ASCII escapes
        assert data.endswith(b"\n") and b"docname" not in data


def test_the_po_export_from_json_equals_the_export_from_the_records(project, tmp_path):  # noqa: F811
    by_doc = _envelope(project)["records_by_doc"]
    decoded = dict(decode_document(encode_document(doc, records)) for doc, records in by_doc.items())

    def exported(records_by_doc, name):
        catalog, conflicts = build_catalog(records_by_doc, "vi", "Project", "1.0")
        catalog.creation_date = catalog.revision_date = None
        path = tmp_path / name
        dump_po(str(path), catalog, width=0, sort_output=True)
        return path.read_bytes(), conflicts

    assert exported(decoded, "json.po") == exported(by_doc, "records.po")


def test_the_order_is_that_of_the_package(project):  # noqa: F811
    from repeatable_extract import group_records_by_doc

    by_doc = _envelope(project)["records_by_doc"]
    for docname, records in by_doc.items():
        assert encode_document(docname, tuple(reversed(records))) == encode_document(docname, records)
        assert group_records_by_doc(records)[docname] == records


def test_a_record_of_another_document_is_refused(project):  # noqa: F811
    docname, records = next(iter(_envelope(project)["records_by_doc"].items()))
    with pytest.raises(ValueError, match="cannot be stored"):
        encode_document(docname + "-other", records)


@pytest.mark.parametrize("damage", ["schema", "fields", "type", "order"])
def test_anything_but_canonical_bytes_is_refused(project, damage):  # noqa: F811
    by_doc = _envelope(project)["records_by_doc"]
    docname, records = max(by_doc.items(), key=lambda item: len(item[1]))
    assert len(records) > 1
    import json
    document = json.loads(encode_document(docname, records))
    if damage == "schema":
        document["schema"] = 2
    elif damage == "fields":
        document["fields"] = list(reversed(FIELDS))
    elif damage == "type":
        document["records"][0][FIELDS.index("source_line")] = "1"
    data = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode() + b"\n"
    if damage == "order":
        document["records"].reverse()
        data = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode() + b"\n"
    with pytest.raises(ValueError):
        decode_document(data)


def test_a_changed_translation_changes_only_its_document(project):  # noqa: F811
    by_doc = _envelope(project)["records_by_doc"]
    before = {doc: encode_document(doc, records) for doc, records in by_doc.items()}
    docname, records = next(iter(by_doc.items()))
    changed = (replace(records[0], msgstr=records[0].msgstr + " (sửa)"), *records[1:])
    after = dict(before, **{docname: encode_document(docname, changed)})
    assert [doc for doc in before if before[doc] != after[doc]] == [docname]
