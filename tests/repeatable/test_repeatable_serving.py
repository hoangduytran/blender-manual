"""Reload tokens of LiveHTML serving across atomic publication.

The browser pill checks moved to test_reading_hints_browser (CP8 C4p-2).
"""

from contextlib import contextmanager
from http.server import ThreadingHTTPServer
import os
from pathlib import Path
import sys
from threading import Thread
from urllib.request import urlopen

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "tools"))
import serve_docs
import livehtml.reload_response
from serve_docs import DocsHandler


@contextmanager
def serve(root, *, managed=False):
    class FixtureHandler(DocsHandler):
        build_dir = str(root)
        available_langs = ["en", "vi", "fr"]
        quiet = True
        stage6_external_watch = managed

    with ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join(timeout=5)
            assert not thread.is_alive()


@pytest.mark.parametrize("managed", [False, True])
def test_atomic_publication_keeps_reload_token_with_open_html(tmp_path, monkeypatch, managed):
    language = tmp_path / "vi"
    language.mkdir()
    page = language / "index.html"
    replacement = language / "next.html"
    page.write_text("<html><body>Previous translation.</body></html>", encoding="utf-8")
    replacement.write_text("<html><body>Current translation.</body></html>", encoding="utf-8")
    old_mtime = page.stat().st_mtime - 10
    os.utime(page, (old_mtime, old_mtime))
    old_mtime = page.stat().st_mtime
    new_mtime = replacement.stat().st_mtime

    def replace_after_open(path, *args, **kwargs):
        stream = open(path, *args, **kwargs)
        if Path(path) == page and replacement.exists():
            replacement.replace(page)
        return stream

    monkeypatch.setattr(serve_docs, "open", replace_after_open, raising=False)
    monkeypatch.setattr(livehtml.reload_response, "resource_token",
                        lambda root, lang: old_mtime if replacement.exists() else new_mtime)
    with serve(tmp_path, managed=managed) as base:
        with urlopen(f"{base}/vi/index.html", timeout=5) as response:
            old_response = response.read().decode()
        with urlopen(f"{base}/vi/index.html", timeout=5) as response:
            new_response = response.read().decode()
    assert "Previous translation." in old_response
    assert f"var TOKEN = {old_mtime:.6f};" in old_response
    assert "Current translation." in new_response
    assert f"var TOKEN = {new_mtime:.6f};" in new_response
