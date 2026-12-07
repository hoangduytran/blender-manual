"""REPEAT pills are a Manual-server feature: injected at request time by tools/serve_docs.py.

The generated HTML never contains them, so a static HTTP server (or file://) shows no pills by
design. These tests serve a small build through the real ``DocsHandler`` on an ephemeral loopback
port and check both sides of that contract:

- a Vietnamese page gets the pill payload and the pill script, and its own content is intact;
- an English page (the source language) gets neither;
- the page file on disk is never changed: pills exist only in the response.

Visible rendering and computed pill style need a browser; see
tests/acceptance/20261207_rendering-acceptance-procedure.md (Manual-server tier).
"""

from __future__ import annotations

import json
import re
import shutil
import sys
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_repeatable_links as links_fixture  # noqa: E402  (production-built inventory fixture)
from test_repeatable_links import lang_dir  # noqa: E402,F401  (fixture)

import serve_docs  # noqa: E402

PILL_DATA = 'id="repeatable-pills-data"'
PAGE = "<html><body><h1>Thuật Ngữ [Glossary]</h1>{links}</body></html>"


@pytest.fixture
def server(lang_dir: Path, monkeypatch: pytest.MonkeyPatch):  # noqa: F811
    build = lang_dir.parent
    (build / "en").mkdir()
    # English gets the same page text and inventory: only the server's language rule keeps pills off it.
    (build / "en" / "index.html").write_text(PAGE.format(links=links_fixture.INDEX_PAGE), encoding="utf-8")
    for name in (links_fixture.REPEATABLE_PO_FILENAME, links_fixture.REPEATABLE_PICKLE_FILENAME):
        shutil.copyfile(lang_dir / name, build / "en" / name)
    (lang_dir / "index.html").write_text(PAGE.format(links=links_fixture.INDEX_PAGE), encoding="utf-8")
    monkeypatch.setattr(serve_docs.DocsHandler, "build_dir", str(build))
    monkeypatch.setattr(serve_docs.DocsHandler, "lang_dirs", {"en": str(build / "en"), "vi": str(lang_dir)})
    monkeypatch.setattr(serve_docs.DocsHandler, "available_langs", ["en", "vi"])
    monkeypatch.setattr(serve_docs.DocsHandler, "quiet", True)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), serve_docs.DocsHandler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}", build
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)
        assert not thread.is_alive()


def _get(url: str) -> str:
    with urllib.request.urlopen(url, timeout=5) as response:
        return response.read().decode("utf-8")


def test_vietnamese_page_gets_pills_at_request_time(server) -> None:
    base, build = server
    on_disk = (build / "vi" / "index.html").read_text(encoding="utf-8")
    served = _get(f"{base}/vi/index.html")
    assert PILL_DATA in served
    assert "i18n-en-hint" in served                       # the pill script that renders them
    payload = json.loads(re.search(PILL_DATA + r">(.*?)</script>", served, re.S)[1])
    assert ["Thuật Ngữ [Glossary]", "[Glossary]", "Glossary"] in payload["hints"]   # the page's REPEAT title
    assert served.startswith(on_disk.split("</body>")[0])  # page content untouched before </body>
    assert PILL_DATA not in on_disk                        # static HTML: no pills, by design
    assert (build / "vi" / "index.html").read_text(encoding="utf-8") == on_disk


def test_english_page_gets_no_pills(server) -> None:
    base, _build = server
    served = _get(f"{base}/en/index.html")
    assert PILL_DATA not in served
    assert "i18n-en-hint" not in served
