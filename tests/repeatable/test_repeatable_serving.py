"""Browser rendering from HTML provenance without QA artefacts."""

from contextlib import contextmanager
from http.server import ThreadingHTTPServer
import os
from pathlib import Path
from shutil import copyfile
import sys
from threading import Thread
from urllib.request import urlopen

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "tools"))
import serve_docs
import shared_stage6_http_preview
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


@pytest.mark.parametrize(
    ("language", "english", "native"),
    [("vi", "Máy Ảnh [Camera]", "Camera (Máy Ảnh)"),
     ("fr", "Caméra [Camera]", "Camera (Caméra)")],
)
def test_pills_load_without_repeatable_artifacts(tmp_path, monkeypatch, language, english, native):
    playwright = pytest.importorskip("playwright.sync_api")
    static = tmp_path / language / "_static"
    static.mkdir(parents=True)
    copyfile(_ROOT / "build_files/theme/js/reading_hints.js", static / "reading_hints.js")
    copyfile(_ROOT / "build_files/theme/css/theme_overrides.css", static / "theme_overrides.css")

    def marker(text, index, group, side="english"):
        return (f'<span data-reading-hint="{group}" data-reading-hint-offset="{index}" '
                f'data-reading-hint-side="{side}" data-reading-hint-source="Camera">{text}</span>')

    html = f"""<!doctype html><html lang="{language}"><head>
    <link rel="stylesheet" href="_static/theme_overrides.css">
    <script src="_static/reading_hints.js" defer></script></head><body>
    <h1 id="heading">{marker(english, english.index("["), "[Camera]")}</h1>
    <nav><a href="camera.html" id="nav">{marker(english, english.index("["), "[Camera]")}</a></nav>
    <p id="inline">{marker("Voir [<em>Camera</em>]", 5, "[Camera]")}</p>
    <ul><li id="list">{marker("Outil (Camer)", 6, "(Camer)")}</li></ul>
    <table><tbody><tr><td id="cell">{marker("Outil [Camera]", 6, "[Camera]")}</td></tr></tbody></table>
    <dl><dt id="glossary">{marker(native, native.index("("), native[native.index("("):], "native")}</dt></dl>
    <p id="ordinary">Valeur par défaut (0.5)</p>
    <p id="abbreviation">{marker("Outil [<abbr title='Expansion'>Camera</abbr>]", 6, "[Camera]")}</p>
    <p id="stale">{marker("Outil [Autre]", 6, "[Camera]")}</p>
    <div id="replacement"></div></body></html>"""
    (tmp_path / language / "index.html").write_text(html, encoding="utf-8")

    original_stat = Path.stat
    original_open = Path.open
    def forbid_repeatable(call):
        def checked(path, *args, **kwargs):
            assert not path.name.startswith("repeatable.")
            return call(path, *args, **kwargs)
        return checked

    monkeypatch.setattr(Path, "stat", forbid_repeatable(original_stat))
    monkeypatch.setattr(Path, "open", forbid_repeatable(original_open))

    with serve(tmp_path) as base, playwright.sync_playwright() as driver:
        try:
            browser = driver.chromium.launch(channel="chrome")
        except playwright.Error as exc:
            if "not found" in str(exc) or "doesn't exist" in str(exc):
                pytest.skip("Chrome is not installed")
            raise
        try:
            page = browser.new_page()
            response = page.goto(f"{base}/{language}/index.html")
            assert response.ok
            assert "repeatable-pills-data" not in response.text()
            assert 'class="i18n-en-hint"' not in response.text()
            playwright.expect(page.locator("#heading .i18n-en-hint")).to_have_text("Camera")
            playwright.expect(page.locator("#glossary .i18n-native-hint")).to_have_text(native.split("(")[1][:-1])
            playwright.expect(page.locator("#inline em .i18n-en-hint")).to_have_text("Camera")
            playwright.expect(page.locator("#list .i18n-en-hint")).to_have_text("Camer")
            playwright.expect(page.locator("#cell .i18n-en-hint")).to_have_text("Camera")
            playwright.expect(page.locator("#nav")).to_have_attribute("href", "camera.html")
            assert page.locator("#heading").text_content() == english
            assert page.locator("#glossary").text_content() == native
            assert page.locator("#abbreviation abbr").get_attribute("title") == "Expansion"
            assert not page.locator("#ordinary .i18n-en-hint, #stale .i18n-en-hint, #abbreviation .i18n-en-hint").count()
            assert page.evaluate("""(markup) => {
                const root = document.querySelector('#replacement');
                root.innerHTML = markup;
                performance.mark('hint-start');
                ManualReadingHints.apply(root);
                ManualReadingHints.apply(root);
                performance.mark('hint-end');
                performance.measure('subtree hints', 'hint-start', 'hint-end');
                return root.querySelectorAll('.i18n-en-hint').length;
            }""", marker("Outil [Camera]", 6, "[Camera]")) == 1
            assert page.evaluate("performance.getEntriesByName('subtree hints')[0].duration") >= 0
            page.evaluate("ManualReadingHints.setEnabled(false)")
            playwright.expect(page.locator("#heading .reading-hint-delimiter").first).to_have_css("position", "static")
            page.reload()
            playwright.expect(page.locator("#heading .i18n-en-hint")).to_have_count(1)
        finally:
            browser.close()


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
    monkeypatch.setattr(shared_stage6_http_preview, "resource_token",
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
