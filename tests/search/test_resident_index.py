from dataclasses import replace
from pathlib import Path
import sys

import pytest

_TOOLS = str(Path(__file__).resolve().parents[2] / "tools")
if _TOOLS not in sys.path:
    sys.path.insert(0, _TOOLS)

from common.constants import FIELD_MSGSTR  # noqa: E402
from common.semantic_identity import message_key, message_value  # noqa: E402
from search import resident_index  # noqa: E402
from search.index_builder import _strip_tones  # noqa: E402
from search.index_loader import _make_batches  # noqa: E402
from search.index_searcher import search_batch  # noqa: E402
from search.resident_index import ResidentIndex  # noqa: E402
from search.searchable_record import SearchableRecord, SearchRequest  # noqa: E402


def record(msgid, text, documents=("geometry/nodes",), *, context=None):
    return SearchableRecord(
        msgid, text, _strip_tones(msgid), _strip_tones(text),
        [(f"manual/{doc}.rst", index + 1) for index, doc in enumerate(documents)],
        [f"/vi/{doc}.html" for doc in documents],
        [f"section-{index}" for index in range(len(documents))],
        msgctxt=context, semantic_key=message_key(msgid, context),
    )


def delta(original, current, documents=("geometry/nodes",)):
    return {"identity": original.semantic_key, "before": original.msgstr,
            "after": current, "documents": documents}


def hits(view, query, **kwargs):
    kwargs.setdefault("regex", False)
    request = SearchRequest(query=query, field=FIELD_MSGSTR, lang="vi", **kwargs)
    return [hit for batch in view.search(request) for hit in batch]


def test_resident_views_keep_old_occurrences_and_share_unchanged_chunks(monkeypatch):
    monkeypatch.setattr(resident_index, "_CHUNK_SIZE", 4)
    original = record("Shared paragraph", "Cũ", ("geometry/nodes", "geometry/nodes", "editors"))
    others = [record(f"Unchanged {n}", f"Unchanged {n}") for n in range(8)]
    old = ResidentIndex([original, *others], "vi")

    updated = old.updated([delta(original, "Đã đổi", ("geometry/nodes", "editors"))])
    assert updated._chunks[0] is not old._chunks[0]
    assert updated._chunks[0][1] is old._chunks[0][1]
    assert updated._chunks[1] is old._chunks[1]
    assert updated._chunks[2] is old._chunks[2]
    assert updated._positions is old._positions

    original.msgstr = "External mutation"
    original.html_pages.clear()
    assert len(hits(old, "Cũ")) == 3
    assert not hits(old, "Đã đổi")
    assert not hits(updated, "Cũ")
    current = hits(updated, "Da doi", regex=False)
    assert [(hit.html_page, hit.section_key) for hit in current] == [
        ("/vi/geometry/nodes.html", "#section-0"),
        ("/vi/geometry/nodes.html", "#section-1"),
        ("/vi/editors.html", "#section-2"),
    ]


@pytest.mark.parametrize("changed", [
    {"identity": "Unknown"},
    {"before": "Other generation"},
    {"after": "Cũ"},
    {"documents": ["unknown"]},
    {"documents": []},
    {"identity": ["unhashable"]},  # review of the CP8 style cleanup: refused, not a TypeError
])
def test_invalid_delta_does_not_change_baseline(changed):
    original = record("Original", "Cũ")
    prior = ResidentIndex([original], "vi")
    with pytest.raises(ValueError):
        prior.updated([{**delta(original, "New"), **changed}])
    assert hits(prior, "Cũ")
    assert not hits(prior, "New")


def test_context_and_plural_slots_use_semantic_identity():
    old = record("Properties", "Thuộc tính", context="")
    alias = record("Properties", "Thuộc tính")
    plural = "Cubes"
    old_forms = ("Hình khối", "Các hình khối")
    new_forms = ("Nút", "Các nút")
    first = replace(record("Cube", old_forms[0]), plural_index=0,
                    msgid_plural=plural, msgstr_plural=old_forms,
                    semantic_key=message_key(("Cube", plural)))
    second = replace(first, msgid=plural, msgid_stripped=plural, plural_index=1,
                     msgstr=old_forms[1], msgstr_stripped=_strip_tones(old_forms[1]))
    original = ResidentIndex([old, alias, first, second], "vi")
    updated = original.updated([delta(old, "Đặc tính"), {
        **delta(first, ""), "before": message_value(old_forms), "after": message_value(new_forms),
    }])
    assert [hit.msgid for hit in hits(updated, "Thuộc tính")] == ["Properties"]
    assert [hit.msgid for hit in hits(updated, "Đặc tính")] == ["Properties"]
    assert [hit.msgstr for hit in hits(updated, "nut")] == list(new_forms)
    assert not hits(updated, "hinh khoi")
    assert len(hits(original, "hinh khoi")) == 2

    incomplete = ResidentIndex([first], "vi")
    with pytest.raises(ValueError):
        incomplete.updated([{
            **delta(first, ""), "before": message_value(old_forms), "after": message_value(new_forms),
        }])


def test_verified_anchor_projection_is_scoped_to_changed_occurrences():
    original = replace(record("Shared", "Cũ", ("geometry/nodes", "editors", "editors")),
                       section_keys=["#section-%C4%91", "#", ""])
    unchanged = record("Other", "Không đổi")
    rows = [delta(original, "Mới", ("geometry/nodes", "editors"))]
    view = ResidentIndex([original, unchanged], "vi").updated(rows)
    assert view.changed_anchors(rows) == {
        "geometry/nodes": frozenset({"section-đ"}), "editors": frozenset(),
    }


def test_full_route_projection_preserves_legacy_pseudo_paths_for_reconciliation():
    normal = replace(record("Normal", "Cũ"), section_keys=["#section-%C4%91"])
    legacy = replace(record("Included", "Có", ("common/fragment.rst.frag",)), section_keys=[""])
    view = ResidentIndex([normal, legacy], "vi")
    assert view.route_anchors() == {
        "geometry/nodes": frozenset({"section-đ"}), "common/fragment.rst.frag": frozenset(),
    }


def test_accepted_occurrences_validate_source_line_and_multiplicity():
    first = ("manual/geometry/nodes.rst", 17)
    second = ("manual/geometry/nodes.rst", 20)
    original = replace(record("Repeated", "Cũ", ("geometry/nodes",) * 3),
                       locations=[first, first, second])
    index = ResidentIndex([original], "vi")
    row = delta(original, "Mới")
    accepted = index.updated([{**row, "locations": [list(second), list(first), list(first)]}])
    assert len(hits(accepted, "Mới")) == 3
    for different in ([first,second], [first,second,second], [first,first,("bad.rst",20)]):
        with pytest.raises(ValueError, match="occurrences differ"):
            index.updated([{**row, "locations": different}])


def test_matcher_and_query_limits_match_legacy_batch_processing(monkeypatch):
    monkeypatch.setattr(resident_index, "_CHUNK_SIZE", 11)
    monkeypatch.setattr(resident_index, "_n_workers", lambda: 3)
    records = [record(str(n), "Việt [<&>]") for n in range(34)]
    view = ResidentIndex(records, "vi")
    try:
        for query, regex, whole_word in [
            ("Viet", False, True), ("^Vi.t", True, False),
            ("<&>", False, False), ("[", True, False),
        ]:
            req = SearchRequest(query=query, field=FIELD_MSGSTR, lang="vi",
                                regex=regex, whole_word=whole_word, limit=7)
            args = (req.query, req.regex, req.case_sensitive, req.whole_word, req.field, 2)
            expected = [hit for batch in _make_batches(records, 3) for hit in search_batch((batch, *args))]
            assert [hit for batch in view.search(req) for hit in batch] == expected
    finally:
        view.close()


def test_regex_worker_reuses_its_corpus_across_pinned_views():
    row = record("Original", "Original")
    original = ResidentIndex([row], "vi")
    try:
        assert hits(original, "^Original$", regex=True)
        worker = original._regex._process
        updated = original.updated([delta(row, "Changed")])
        assert hits(updated, "^Changed$", regex=True)
        assert updated._regex._process is worker
        assert not hits(updated, "^Original$", regex=True)
        assert hits(original, "^Original$", regex=True)
        assert original._regex._process is worker
    finally:
        original.close()


def test_repeated_regex_cache_preserves_saturated_batch_across_views(monkeypatch):
    monkeypatch.setattr(resident_index, "_CHUNK_SIZE", 4)
    monkeypatch.setattr(resident_index, "_n_workers", lambda: 3)
    matching = {0, 4, 5, 6, 8, 9, 12, 13, 15, 17}
    rows = [record(str(index), "Match" if index in matching else "Other")
            for index in range(20)]
    original = ResidentIndex(rows, "vi")
    request = SearchRequest(query="^Match$", lang="vi", field=FIELD_MSGSTR, limit=6)
    updated = original.updated([delta(rows[0], "Other")])
    crossed_boundary = updated.updated([delta(rows[4], "Other"), delta(rows[6], "Other")])

    def fresh(view):
        return list(resident_index._search(view._chunks, view._chunk_size, view._ranges, request))

    try:
        assert [[hit.msgid for hit in batch] for batch in fresh(original)] == [
            ["0", "4"], ["6", "8"], ["12", "13"],
        ]
        assert [hit.msgid for hit in fresh(updated)[0]] == ["4", "5"]
        assert [hit.msgid for hit in fresh(crossed_boundary)[1]] == ["8", "9"]
        for view in (original, original, updated, crossed_boundary, updated, original):
            assert list(view.search(request)) == fresh(view)
    finally:
        original.close()


def test_regex_result_cache_recomputes_only_affected_slices(monkeypatch):
    monkeypatch.setattr(resident_index, "_CHUNK_SIZE", 4)
    monkeypatch.setattr(resident_index, "_n_workers", lambda: 3)
    rows = [record(str(index), "Other") for index in range(20)]
    base = ResidentIndex(rows, "vi")
    updated = base.updated([delta(rows[6], "Match")])
    request = SearchRequest(query="^Match$", lang="vi", field=FIELD_MSGSTR, limit=6)
    cached = resident_index._RegexResults()
    calls = []
    matcher = resident_index.search_batch

    def observed(args):
        records, *options = args
        records = list(records)
        calls.append(tuple(row.msgid for row in records))
        return matcher((records, *options))

    monkeypatch.setattr(resident_index, "search_batch", observed)
    cached.prepare(request, base._ranges, [])
    assert not list(resident_index._search(base._chunks, 4, base._ranges, request, cached))
    assert len(calls) > 2

    calls.clear()
    another = replace(request, query="^Never$")
    cached.prepare(another, base._ranges, [])
    assert not list(resident_index._search(base._chunks, 4, base._ranges, another, cached))
    assert len(calls) > 2

    calls.clear()
    cached.prepare(request, updated._ranges, [(1, updated._chunks[1])])
    batches = list(resident_index._search(updated._chunks, 4, updated._ranges, request, cached))
    assert [hit.msgid for batch in batches for hit in batch] == ["6"]
    assert calls == [("4", "5"), ("6", "7")]

    calls.clear()
    assert list(resident_index._search(updated._chunks, 4, updated._ranges, request, cached)) == batches
    assert not calls

    cached.prepare(another, updated._ranges, [])
    assert not list(resident_index._search(updated._chunks, 4, updated._ranges, another, cached))
    assert calls == [("4", "5"), ("6", "7")]

    calls.clear()
    cached.prepare(request, updated._ranges, [])
    assert list(resident_index._search(updated._chunks, 4, updated._ranges, request, cached)) == batches
    assert not calls


def test_stalled_regex_worker_is_stopped_and_can_rewarm(monkeypatch):
    view = ResidentIndex([record("Original", "a" * 100 + "!")], "vi")
    try:
        assert hits(view, "!$", regex=True)
        with monkeypatch.context() as settings:
            settings.setattr(resident_index, "REGEX_TIMEOUT_SECONDS", 0.1)
            with pytest.raises(TimeoutError, match="time limit"):
                hits(view, "^(a+)+$", regex=True)
        assert view._regex._process is None
        assert hits(view, "!$", regex=True)
    finally:
        view.close()
