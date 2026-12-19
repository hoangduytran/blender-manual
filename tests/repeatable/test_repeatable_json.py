"""Canonical JSON for REPEAT records: equivalent to the records a build keeps (REPEAT-JSON.md §5, step 1)."""

from __future__ import annotations

from dataclasses import replace
import json

import pytest

from test_repeatable_sphinx_build import _records, project  # noqa: F401  (fixture)

from repeatable_extract import build_catalog, group_records_by_doc, record_sort_key
from repeatable_json import FIELDS, decode_document, encode_document, occurrence_ids
from repeatable_record import RepeatableRecord
from sphinx_intl.catalog import dump_po


def _by_doc(project):  # noqa: F811
    return group_records_by_doc([record for records in _records(project, "vi").values() for record in records])


def _dumps(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode() + b"\n"


def record(line, msgid, msgstr="", doc="page", language="vi", ordinal=None):
    return RepeatableRecord(docname=doc, source_path=f"manual/{doc}.rst", source_line=line, node_tagname="title",
                            msgid=msgid, msgstr=msgstr or msgid.upper(), html_page=f"/{language}/{doc}.html",
                            section_id="s", ordinal=line if ordinal is None else ordinal, is_glossary=False)


def test_every_document_round_trips_to_the_same_records(project):  # noqa: F811
    by_doc = _by_doc(project)
    assert by_doc
    for docname, records in by_doc.items():
        assert decode_document(*encode_document(docname, "vi", records), "vi") == (docname, records)


def test_the_bytes_are_canonical_utf8(project):  # noqa: F811
    for docname, records in _by_doc(project).items():
        english, translation = encode_document(docname, "vi", records)
        assert (english, translation) == encode_document(docname, "vi", tuple(reversed(records)))
        assert b"\\u" not in english + translation  # UTF-8 text, not ASCII escapes
        assert b"/vi/" not in english  # the occurrence file is the same for every language


def test_the_po_export_from_json_equals_the_export_from_the_records(project, tmp_path):  # noqa: F811
    by_doc = _by_doc(project)
    decoded = {doc: decode_document(*encode_document(doc, "vi", records), "vi")[1] for doc, records in by_doc.items()}

    def exported(records_by_doc, name):
        catalog, conflicts = build_catalog(records_by_doc, "vi", "Project", "1.0")
        catalog.creation_date = catalog.revision_date = None
        path = tmp_path / name
        dump_po(str(path), catalog, width=0, sort_output=True)
        return path.read_bytes(), conflicts

    assert exported(decoded, "json.po") == exported(by_doc, "records.po")


def test_languages_share_the_english_occurrence_file():
    vi = [record(3, "Mask", "Mặt nạ"), record(9, "Node", "Nút")]
    fr = [replace(r, msgstr=r.msgid + " (fr)", html_page="/fr/page.html") for r in vi]
    english_vi, translation_vi = encode_document("page", "vi", vi)
    english_fr, translation_fr = encode_document("page", "fr", fr)
    assert english_vi == english_fr and translation_vi != translation_fr
    assert b"Mask" not in translation_vi  # the English text is stored once, in the occurrence file


def test_inserting_a_paragraph_keeps_every_other_translation_file_entry():
    before = [record(3, "Mask"), record(9, "Node"), record(14, "Mask")]
    after = [record(3, "Mask"), record(6, "New"), *(replace(r, source_line=r.source_line + 3,
                                                           ordinal=r.ordinal + 1) for r in before[1:])]
    old = json.loads(encode_document("page", "vi", before)[1])["msgstr"]
    new = json.loads(encode_document("page", "vi", after)[1])["msgstr"]
    assert set(new) - set(old) == {occurrence_ids("page", after)[1]}
    assert {key: new[key] for key in old} == old


def test_a_repeated_message_gets_one_id_per_occurrence():
    records = [record(3, "Mask"), record(9, "Mask")]
    first, second = occurrence_ids("page", records)
    assert first != second
    assert occurrence_ids("other", records)[0] != first


def test_an_edit_of_an_included_file_keeps_every_id():
    # The first occurrence comes from an included file whose lines number past the page's.
    included = replace(record(50, "Mask", ordinal=0), source_path="manual/include.rst")
    page = record(10, "Mask", ordinal=1)
    before = occurrence_ids("page", [included, page])
    # Editing the included file moves its lines before the page's: the ids stay with their occurrences.
    moved = replace(included, source_line=5)
    assert occurrence_ids("page", [moved, page]) == before


def test_a_sorted_glossary_keeps_the_english_file_of_every_language():
    # Terms on lines 3 and 9; the French glossary sorts them the other way round.
    vi = [record(3, "Bevel", "Vát", ordinal=0), record(9, "Active", "Hoạt động", ordinal=1)]
    fr = [replace(vi[0], msgstr="Biseau", ordinal=1, html_page="/fr/page.html"),
          replace(vi[1], msgstr="Actif", ordinal=0, html_page="/fr/page.html")]
    assert encode_document("page", "vi", vi)[0] == encode_document("page", "fr", fr)[0]
    assert decode_document(*encode_document("page", "fr", fr), "fr")[1] == tuple(sorted(fr, key=record_sort_key))


def test_the_same_message_twice_on_one_line_keeps_the_english_file_in_any_order():
    """Two occurrences that tie on file, line, tag and message differ only by their ordinal.

    Their English rows are equal but for the id, and the ids count
    occurrences (0 and 1) whichever comes first, so a language that orders
    them the other way (a ``:sorted:`` glossary) writes the same English file;
    only its translation file's ordinals differ.
    """
    vi = (record(3, "Term", "Thuật ngữ", ordinal=0, language="vi"), record(3, "Term", "Thuật ngữ", ordinal=1, language="vi"))
    fr = (record(3, "Term", "Terme", ordinal=1, language="fr"), record(3, "Term", "Terme", ordinal=0, language="fr"))
    assert encode_document("page", "vi", vi)[0] == encode_document("page", "fr", fr)[0]
    for language, records in (("vi", vi), ("fr", fr)):
        assert decode_document(*encode_document("page", language, records), language)[1] == tuple(
            sorted(records, key=record_sort_key))


def test_a_duplicate_ordinal_is_refused():
    with pytest.raises(ValueError, match="ordinal"):
        occurrence_ids("page", [record(3, "Mask", ordinal=1), record(9, "Node", ordinal=1)])


def test_a_record_of_another_document_is_refused():
    with pytest.raises(ValueError, match="another document"):
        encode_document("other", "vi", [record(3, "Mask")])


def test_a_page_of_another_language_is_refused():
    with pytest.raises(ValueError, match="not under /fr/"):
        encode_document("page", "fr", [record(3, "Mask")])


@pytest.mark.parametrize("damage", ["schema", "fields", "type", "order", "missing", "extra", "language"])
def test_anything_but_canonical_bytes_is_refused(damage):
    english, translation = encode_document("page", "vi", [record(3, "Mask"), record(9, "Node")])
    occurrences, translated = json.loads(english), json.loads(translation)
    if damage == "schema":
        occurrences["schema"] = 2
    elif damage == "fields":
        occurrences["fields"] = list(reversed(occurrences["fields"]))
    elif damage == "type":
        occurrences["records"][0][1 + FIELDS.index("source_line")] = "3"
    elif damage == "order":
        occurrences["records"].reverse()
    elif damage == "missing":
        translated["msgstr"].pop(occurrences["records"][0][0])
    elif damage == "extra":
        translated["msgstr"]["0" * 16] = "x"
    elif damage == "language":
        translated["language"] = "fr"
    with pytest.raises(ValueError):
        decode_document(_dumps(occurrences), _dumps(translated), "vi")


def test_the_order_is_that_of_the_grouped_records(project):  # noqa: F811
    for docname, records in _by_doc(project).items():
        assert group_records_by_doc(records)[docname] == records
        assert decode_document(*encode_document(docname, "vi", tuple(reversed(records))), "vi")[1] == records


def test_stored_fields_are_pinned_to_the_schema_version():
    """FIELDS is derived from RepeatableRecord: a new record field changes the
    stored files, so it must come with a REPEAT_JSON_SCHEMA_VERSION bump and
    this list (review of the CP8 style cleanup)."""
    from repeatable_json import REPEAT_JSON_SCHEMA_VERSION

    assert REPEAT_JSON_SCHEMA_VERSION == 1
    assert FIELDS == ("source_path", "source_line", "node_tagname", "msgid", "page",
                      "section_id", "is_glossary")
