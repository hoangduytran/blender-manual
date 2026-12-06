"""Focused tests for the Find feature: matching, endpoint, watcher and server hook.

Search runs in-process here: ``run_parallel_search`` is replaced by the same
``search_batch`` worker the production pool runs, so no processes are started.

Run: python3 -m pytest tests/search/test_find_feature.py -q
"""

from __future__ import annotations

import json
import os
import sys
import threading
import urllib.error
import urllib.request
from http.client import HTTPConnection
from pathlib import Path

import pytest

_TOOLS = Path(__file__).resolve().parents[2] / "tools"
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

import serve_docs  # noqa: E402
from common.constants import SEARCH_API_PATH, SEARCH_INDEX_FILENAME  # noqa: E402
from common.po_changes import PoChange  # noqa: E402
from search import endpoint, index_loader, index_refresh  # noqa: E402
from search.feature import SearchFeature  # noqa: E402
from search.index_builder import _strip_tones, write_index  # noqa: E402
from search.index_searcher import search_batch  # noqa: E402
from common.search_hook import DisabledSearch  # noqa: E402
from search.searchable_record import SearchableRecord  # noqa: E402

ROWS = [
    ("Node Wrangler", "Trình Thao Tác Nút [Node Wrangler]", "addons/node_wrangler"),
    ("Glossary", "Thuật Ngữ [Glossary]", "glossary/index"),
    ("Control", "Điều Khiển", "interface/controls"),
    ("Undo with Ctrl-Z.", "Hoàn tác bằng Ctrl-Z.", "interface/undo"),
    ("Buttons", "nút bấm", "interface/buttons"),
]


def _record(msgid: str, msgstr: str, doc: str) -> SearchableRecord:
    return SearchableRecord(
        msgid=msgid, msgstr=msgstr, msgid_stripped=_strip_tones(msgid), msgstr_stripped=_strip_tones(msgstr),
        locations=[(f"manual/{doc}.rst", 1)], html_pages=[f"/vi/{doc}.html"], section_keys=[doc.split("/")[-1]],
    )


def _in_process_search(index, request):
    """The production worker over each batch, without the process pool."""
    for batch in index.batches:
        yield search_batch((batch, request.query, request.regex, request.case_sensitive,
                            request.whole_word, request.field, request.limit))


@pytest.fixture
def build_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """build/vi with a small index; search runs in-process; the index cache starts empty."""
    build = tmp_path / "build"
    (build / "vi").mkdir(parents=True)
    write_index([_record(*row) for row in ROWS], build / "vi" / SEARCH_INDEX_FILENAME)
    monkeypatch.setattr(endpoint, "run_parallel_search", _in_process_search)
    monkeypatch.setattr(index_loader, "_cache", {})
    return build


def _events(build: Path, query: str) -> list[dict]:
    return list(endpoint.search_events(query, build))


def _msgstrs(build: Path, query: str) -> list[str]:
    return [hit["msgstr"] for event in _events(build, query) for hit in event.get("hits", [])]


@pytest.mark.parametrize("query, expected", [
    ("q=Thu%E1%BA%ADt+Ng%E1%BB%AF", {"Thuật Ngữ [Glossary]"}),          # diacritics
    ("q=thuat+ngu", {"Thuật Ngữ [Glossary]"}),                          # typed without diacritics
    ("q=n%C3%BAt", {"Trình Thao Tác Nút [Node Wrangler]", "nút bấm"}),  # case-insensitive default
    ("q=N%C3%BAt&cs=1", {"Trình Thao Tác Nút [Node Wrangler]"}),        # case-sensitive
    ("q=Ctrl-Z.&regex=0", {"Hoàn tác bằng Ctrl-Z."}),                   # punctuation, literal
    ("q=Thao+T%C3%A1c+N%C3%BAt", {"Trình Thao Tác Nút [Node Wrangler]"}),  # multiword phrase
    ("q=[&regex=1", {"Trình Thao Tác Nút [Node Wrangler]", "Thuật Ngữ [Glossary]"}),  # bad regex = substring
])
def test_matching(build_dir: Path, query: str, expected: set[str]) -> None:
    assert set(_msgstrs(build_dir, f"lang=vi&{query}")) == expected


def test_whole_word_rejects_matches_inside_vietnamese_words(build_dir: Path) -> None:
    assert _msgstrs(build_dir, "lang=vi&q=Khi") == ["Điều Khiển"]
    assert _msgstrs(build_dir, "lang=vi&q=Khi&ww=1") == []
    assert _msgstrs(build_dir, "lang=vi&q=Khi%E1%BB%83n&ww=1") == ["Điều Khiển"]


def test_hits_ranked_exact_first(build_dir: Path) -> None:
    hits = _events(build_dir, "lang=vi&q=Glossary")[0]["hits"]
    assert [hit["score"] for hit in hits] == sorted((hit["score"] for hit in hits), reverse=True)
    assert hits[0]["html_page"] == "/vi/glossary/index.html" and hits[0]["section_key"] == "#index"


@pytest.mark.parametrize("query", ["lang=vi&q=", "lang=vi&q=+++", "lang=vi"])
def test_empty_query(build_dir: Path, query: str) -> None:
    assert _events(build_dir, query) == [{"done": True, "total": 0}]


def test_missing_and_damaged_index(build_dir: Path) -> None:
    assert _events(build_dir, "lang=xx&q=a") == [{"error": "index not found for lang=xx", "done": True, "total": 0}]
    (build_dir / "vi" / SEARCH_INDEX_FILENAME).write_bytes(b"not gzip")
    assert _events(build_dir, "lang=vi&q=a") == [{"error": "index not readable for lang=vi", "done": True, "total": 0}]


def test_invalidated_cache_reloads_the_index(build_dir: Path) -> None:
    assert _msgstrs(build_dir, "lang=vi&q=Glossary")
    index_loader.invalidate_cache("vi")
    assert "vi" not in index_loader._cache
    write_index([_record("Glossary", "Bảng Thuật Ngữ [Glossary]", "glossary/index")],
                build_dir / "vi" / SEARCH_INDEX_FILENAME)
    assert _msgstrs(build_dir, "lang=vi&q=Glossary") == ["Bảng Thuật Ngữ [Glossary]"]


def test_po_change_refreshes_and_hot_swaps_the_index(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple] = []
    monkeypatch.setattr(index_refresh, "_rebuild_index", lambda *args: calls.append(("index", args[3])))
    refresher = SearchFeature(tmp_path / "build").po_listener(tmp_path)
    refresher.invalidate = lambda lang: calls.append(("invalidate", lang))
    refresher.on_po_change(PoChange("vi", tmp_path / "vi.po", frozenset({"a"}), frozenset(), None))
    assert calls == [("index", "vi"), ("invalidate", "vi")]


def test_index_older_than_po_needs_initial_refresh(build_dir: Path, tmp_path: Path) -> None:
    refresher = SearchFeature(build_dir).po_listener(tmp_path)
    po = tmp_path / "vi.po"
    po.write_text("", encoding="utf-8")
    index = build_dir / "vi" / SEARCH_INDEX_FILENAME
    os.utime(po, (100, 100))
    os.utime(index, (200, 200))
    assert not refresher.needs_initial_refresh("vi", po)
    os.utime(po, (300, 300))
    assert refresher.needs_initial_refresh("vi", po)
    assert refresher.needs_initial_refresh("ru", po)  # no index yet


@pytest.fixture
def serve(tmp_path: Path):
    """Start DocsHandler on a free port with the given Search; stop it afterwards."""
    servers = []

    def start(search) -> int:
        (tmp_path / "build" / "vi").mkdir(parents=True, exist_ok=True)
        for name in ("index.html", "search.html"):
            (tmp_path / "build" / "vi" / name).write_text("<html><body>x</body></html>", encoding="utf-8")
        handler = type("Handler", (serve_docs.DocsHandler,), {
            "build_dir": str(tmp_path / "build"), "lang_dirs": {"vi": str(tmp_path / "build" / "vi")},
            "available_langs": ["en", "vi"], "quiet": True, "search": search})
        server = serve_docs.ThreadedHTTPServer(("127.0.0.1", 0), handler, max_workers=2)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return server.server_address[1]

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def _get(port: int, path: str) -> tuple[int, str | None, str]:
    connection = HTTPConnection("127.0.0.1", port, timeout=5)
    connection.request("GET", path)
    response = connection.getresponse()
    body = response.read().decode("utf-8")
    connection.close()
    return response.status, response.getheader("Location"), body


def test_server_with_search_enabled(serve, build_dir: Path) -> None:
    port = serve(SearchFeature(build_dir))
    assert "<!-- PO search overlay" in _get(port, "/vi/index.html")[2]
    assert _get(port, "/vi/search.html?q=n%C3%BAt+x")[:2] == (302, "/vi/?ls-q=n%C3%BAt%20x")
    assert _get(port, "/vi/search.html")[0] == 200
    status, _, body = _get(port, f"{SEARCH_API_PATH}?lang=vi&q=thuat+ngu")
    events = [json.loads(line[6:]) for line in body.split("\n\n") if line.startswith("data: ")]
    assert status == 200 and events[-1] == {"done": True, "total": 1}
    assert events[0]["hits"][0]["msgstr"] == "Thuật Ngữ [Glossary]"


def test_server_with_search_disabled(serve) -> None:
    port = serve(DisabledSearch())
    assert "PO search overlay" not in _get(port, "/vi/index.html")[2]
    assert _get(port, "/vi/search.html?q=x")[0] == 200   # Sphinx's own search page
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(f"http://127.0.0.1:{port}{SEARCH_API_PATH}?q=x", timeout=5)
    assert error.value.code == 503
