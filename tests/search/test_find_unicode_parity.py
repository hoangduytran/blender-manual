"""Unicode parity for managed Find matching.

Managed Find must preserve NFC matching and Vietnamese tone folding
without stemming. A folded match must still report the accented words
that appear on the page, because the snippet and the Text Fragment
highlight are matched against the rendered HTML.
"""

from __future__ import annotations

import unicodedata
from urllib.parse import unquote

from search.index_builder import _strip_tones
from search.index_searcher import search_batch
from search.searchable_record import SearchableRecord
from common.constants import FIELD_BOTH, FIELD_MSGSTR


def _record(msgid: str, msgstr: str) -> SearchableRecord:
    return SearchableRecord(
        msgid=msgid,
        msgstr=msgstr,
        msgid_stripped=_strip_tones(msgid),
        msgstr_stripped=_strip_tones(msgstr),
        locations=[("manual/x.rst", 1)],
        html_pages=["/vi/x.html"],
        section_keys=["x"],
    )


def _search(records, query, *, regex=False, case=False, word=False, field=FIELD_BOTH):
    return search_batch((records, query, regex, case, word, field, 50))


def _highlight(hit) -> str:
    return unquote(hit.fragment_url.split(":~:text=", 1)[1])


def test_tone_folded_hit_highlights_the_accented_page_text():
    record = _record("Active", "Đang Hoạt Động trên lưới")
    hits = _search([record], "hoat dong", field=FIELD_MSGSTR)
    assert len(hits) == 1
    assert _highlight(hits[0]) == "Hoạt Động"
    assert "<mark>Hoạt Động</mark>" in hits[0].snippet
    assert hits[0].msgstr == "Đang Hoạt Động trên lưới"


def test_folded_regex_and_d_stroke_map_back_to_original_offsets():
    record = _record("Directory", "Thư mục điều khiển")
    hits = _search([record], r"dieu\s+khien", regex=True, field=FIELD_MSGSTR)
    assert [_highlight(hit) for hit in hits] == ["điều khiển"]


def test_whole_word_is_checked_on_the_original_text():
    record = _record("Control", "điều khiển")
    assert _search([record], "khien", word=True, field=FIELD_MSGSTR)
    assert not _search([record], "hien", word=True, field=FIELD_MSGSTR)


def test_decomposed_query_matches_nfc_catalogue_text():
    record = _record("Settings", "Thiết lập")
    query = unicodedata.normalize("NFD", "Thiết")
    assert query != "Thiết"
    hits = _search([record], query, field=FIELD_MSGSTR)
    assert [_highlight(hit) for hit in hits] == ["Thiết"]


def test_exact_accented_match_still_wins_before_folding():
    record = _record("Mode", "chế độ chè")
    hits = _search([record], "chè", field=FIELD_MSGSTR)
    assert [_highlight(hit) for hit in hits] == ["chè"]


def test_case_sensitive_folding_and_no_stemming():
    record = _record("Rendering renders", "Kết xuất")
    assert not _search([record], "KET", case=True, field=FIELD_MSGSTR)
    assert _search([record], "Ket", case=True, field=FIELD_MSGSTR)
    # Literal matching only: a stem does not match a different word form.
    assert not _search([record], "rendered", field=FIELD_BOTH)


def test_invalid_regex_fallback_highlights_the_matched_text_itself():
    """D1 fix: the case-insensitive substring fallback no longer shifts offsets after ``İ``."""
    record = _record("İstanbul (city", "x")
    hits = _search([record], "(city", regex=True)
    assert [_highlight(hit) for hit in hits] == ["(city"]
    assert "<mark>(city</mark>" in hits[0].snippet


def test_concurrent_pool_shutdowns_terminate_the_pool_once(monkeypatch):
    """D1 fix: ``shutdown_pool`` holds the pool lock."""
    import threading
    import time

    from search import index_searcher

    calls = []

    class Pool:
        def terminate(self):
            calls.append("terminate")
            time.sleep(0.05)

        def join(self):
            calls.append("join")

    monkeypatch.setattr(index_searcher, "_pool", Pool())
    errors = []

    def shutdown():
        try:
            index_searcher.shutdown_pool()
        except Exception as exc:  # noqa: BLE001 - the test records any failure
            errors.append(exc)

    threads = [threading.Thread(target=shutdown) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5)
    assert not errors and calls == ["terminate", "join"] and index_searcher._pool is None
