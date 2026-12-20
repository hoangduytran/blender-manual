"""Reading-hint pills in the browser (CP8 C4p-2; owner 15:42, 15:49, 15:51, 16:19).

``manual_config.js`` reads the one client configuration document;
``reading_hints.js`` fetches ``reading_hints.json`` only when that document
enables pills, validates all of it, and wraps exactly the exported ranges of
the recorded occurrences: located by page, section, recorded node type and
expected text, paired by order only when the counts agree. Navigation links
are bound to the target page's recorded titles (plan v2 §5.7, option (a)).
Each check has a negative control: an unrecorded element with identical text,
a corrupt or stale resource, an invalid configuration, a stripped header.

Find coexistence (owner 17:17): LiveHTML Find opens a hit with a text fragment
(``#:~:text=``); the page styles ``::target-text`` magenta, so a screenshot
shows whether the browser's own highlight is still painted.

The pages are served by the real ``serve_docs.DocsHandler`` with the real
``build_config`` client document; the browser is Playwright's Chromium.
"""

from __future__ import annotations

import io
import json
import shutil
import sys
import time
from collections.abc import Generator
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
for _path in (_REPO_ROOT / "build_files" / "extensions", _REPO_ROOT / "tools"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import serve_docs  # type: ignore[import-not-found]  # noqa: E402
from common.build_config import MultiLanguageBuildConfig  # type: ignore[import-not-found]  # noqa: E402
from common.utils import canonical_json  # type: ignore[import-not-found]  # noqa: E402
from repeatable_json import encode_reading_hints  # type: ignore[import-not-found]  # noqa: E402
from repeatable_record import RepeatableRecord  # type: ignore[import-not-found]  # noqa: E402
from search.index_searcher import make_fragment_url  # type: ignore[import-not-found]  # noqa: E402

playwright_api = pytest.importorskip("playwright.sync_api")
pil_image = pytest.importorskip("PIL.Image")

LANG = "vi"
THEME = _REPO_ROOT / "build_files" / "theme"
STYLED = "[data-reading-hint-styled]"
PILLS = ".i18n-en-hint, .i18n-native-hint"
NESTED = f"{STYLED} {STYLED}"
HINTS_PATH = f"/{LANG}/reading_hints.json"
CONFIG_PATH = "/api/get_config"
STATIC_CONFIG_PATH = f"/{LANG}/manual_config.json"
UTF16 = "utf-16-le"
POLL_TIMEOUT_MS = 8000
APPLIED = "performance.getEntriesByName('reading-hints:apply').length > 0"
LOOKUP_BUILT = "performance.getEntriesByName('reading-hints:lookup').length > 0"
HIGHLIGHT_TIMEOUT_S = 5.0
HIGHLIGHT_POLL_S = 0.1

# Elements pilled on doc.html: element id -> pill text. Everything else stays plain.
EXPECTED = {
    "h-title": "Camera", "h-admonition": "Reference", "h-field": "Menu", "h-term": "Máy Ảnh",
    "h-rubric": "Display", "h-caption": "Figure", "h-emphasis": "Note", "h-strong": "Important",
    "h-inline": "Load", "h-reference": "Site", "h-mid": "Select", "h-strongspan": "Adjust",
    "twice-1": "Again", "twice-2": "Again", "h-astral": "Cam",
    "nav-doc": "Camera", "nav-other": "Options", "nav-caption": "Guide", "body-link": "Camera",
    "related": "Options", "toc-top": "Camera", "nest-inner": "Open",
}
UNPILLED = ("neg-term", "neg-field", "neg-p-strong", "dup-1", "dup-2", "nav-unrecorded",
            "body-link-neg", "h-protected", "neg-other-section", "neg-subsection",
            "neg-code-span", "neg-not-section")

PAGE = """<!doctype html>
<html lang="vi" data-content_root="./"><head><meta charset="utf-8">
<link rel="stylesheet" href="_static/css/theme_overrides.css">
<style>::target-text { background-color: #ff00ff; }</style>
<script src="_static/js/manual_config.js"></script>
<script src="_static/js/reading_hints.js"></script>
</head><body>
<aside><div class="sidebar-tree">
<p class="caption" role="heading"><span class="caption-text" id="nav-caption">Hướng Dẫn [Guide]</span></p>
<ul><li class="toctree-l1"><a class="reference internal" href="doc.html" id="nav-doc">Máy Ảnh [Camera]</a>
<ul><li class="toctree-l2"><a class="reference internal" href="other.html" id="nav-other">Tùy Chọn [Options]</a></li></ul></li>
<li class="toctree-l1"><a class="reference internal" href="other.html" id="nav-unrecorded">Máy Ảnh [Camera]</a></li></ul>
</div></aside>
<article role="main">
<section id="camera">
<h1 id="h-title">Máy Ảnh [Camera]<a class="headerlink" href="#camera" title="Link">¶</a></h1>
<div class="admonition"><p class="admonition-title" id="h-admonition">Tham Chiếu [Reference]</p>
<dl class="field-list simple"><dt id="h-field">Trình Đơn [Menu]<span class="colon">:</span></dt><dd><p>x</p></dd></dl></div>
<dl class="glossary simple"><dt id="h-term">Camera [Máy Ảnh]</dt><dd><p>y</p></dd>
<dt id="neg-term">Trình Đơn [Menu]</dt><dd><p>z</p></dd></dl>
<dl class="field-list simple"><dt id="neg-field">Camera [Máy Ảnh]<span class="colon">:</span></dt><dd><p>w</p></dd></dl>
<p class="rubric" id="h-rubric">Hiển Thị [Display]</p>
<figure><figcaption><p><span class="caption-text" id="h-caption">Hình Ảnh [Figure]</span></p></figcaption></figure>
<p id="h-multi"><em id="h-emphasis">Ghi Chú [Note]</em> và <strong id="h-strong">Quan Trọng [Important]</strong>
và <span class="guilabel" id="h-inline">Tải [Load]</span>
và <a class="reference external" href="https://example.org/" id="h-reference">Trang [Site]</a></p>
<p id="neg-p-strong">Quan Trọng [Important]</p>
<p><code><span id="neg-code-span">Tải [Load]</span></code></p>
<p><span class="nest" id="nest-outer"><span id="nest-inner">Mở [Open]</span></span></p>
<div id="not-a-section"><p class="rubric" id="neg-not-section">Lặp Lại [Again]</p></div>
<section id="camera-sub"><p class="rubric" id="neg-subsection">Hiển Thị [Display]</p></section>
</section>
<section id="second"><h2 id="h-mid">Chọn [Select] Tất Cả<a class="headerlink" href="#second">¶</a></h2>
<p><strong id="neg-other-section">Quan Trọng [Important]</strong></p></section>
<section id="adjust"><h2 id="h-strongspan">Điều Chỉnh (<strong>Adjust</strong>)<a class="headerlink" href="#adjust">¶</a></h2></section>
<section id="dup"><p class="rubric" id="dup-1">Lặp [Repeat]</p><p class="rubric" id="dup-2">Lặp [Repeat]</p></section>
<section id="twice"><p class="rubric" id="twice-1">Lặp Lại [Again]</p><p class="rubric" id="twice-2">Lặp Lại [Again]</p></section>
<section id="unicode"><h2 id="h-astral">𝐀 Máy [Cam]</h2>
<p>Xem <a class="reference internal" href="#camera" id="body-link"><span class="std std-ref">Máy Ảnh [Camera]</span></a>
và <a class="reference internal" href="#second" id="body-link-neg"><span class="std std-ref">Máy Ảnh [Camera]</span></a>.</p></section>
<section id="protected"><h2 id="h-protected">Tệp (<code>.glb</code>)</h2></section>
</article>
<div class="related-pages"><a class="next-page" href="other.html"><div class="page-info">
<div class="context"><span>Next</span></div><div class="title" id="related">Tùy Chọn [Options]</div></div></a></div>
<aside class="toc-drawer"><div class="toc-tree"><ul>
<li><a class="reference internal" href="#" id="toc-top">Máy Ảnh [Camera]</a></li></ul></div></aside>
</body></html>
"""

OTHER_PAGE = PAGE.replace('id="h-', 'id="o-')


def _row(text: str, group: str, side: str = "english_bracket") -> list:
    """A hint row: *text* and the UTF-16 range of its delimited *group*."""
    index = text.index(group)
    start = len(text[:index].encode(UTF16)) // 2
    return [text, start, start + len(group.encode(UTF16)) // 2, side]


ROWS = [
    _row("Máy Ảnh [Camera]", "[Camera]"),                       # 0
    _row("Tham Chiếu [Reference]", "[Reference]"),              # 1
    _row("Trình Đơn [Menu]", "[Menu]"),                         # 2
    _row("Camera [Máy Ảnh]", "[Máy Ảnh]", "english_lead"),      # 3
    _row("Hiển Thị [Display]", "[Display]"),                    # 4
    _row("Hình Ảnh [Figure]", "[Figure]"),                      # 5
    _row("Ghi Chú [Note]", "[Note]"),                           # 6
    _row("Quan Trọng [Important]", "[Important]"),              # 7
    _row("Tải [Load]", "[Load]"),                               # 8
    _row("Trang [Site]", "[Site]"),                             # 9
    _row("Chọn [Select] Tất Cả", "[Select]"),                   # 10 mid-text
    _row("Điều Chỉnh (Adjust)", "(Adjust)"),                    # 11 spans <strong>
    _row("Lặp [Repeat]", "[Repeat]"),                           # 12
    _row("Lặp Lại [Again]", "[Again]"),                         # 13
    _row("𝐀 Máy [Cam]", "[Cam]"),                               # 14 astral: UTF-16 offsets
    _row("Tùy Chọn [Options]", "[Options]"),                    # 15
    _row("Hướng Dẫn [Guide]", "[Guide]"),                       # 16
    _row("Tệp (.glb)", "(.glb)"),                               # 17 inside <code>
    _row("Mất [Gone]", "[Gone]"),                               # 18 section without anchor
    _row("Mở [Open]", "[Open]"),                                # 19 nested hosts
    _row("Việc Cần Làm [Todo]", "[Todo]"),                      # 20 recorded, never rendered
]


def _hints() -> dict:
    """A valid reading_hints.json for doc.html, other.html and the root toctree."""
    ident = iter(f"{n:016x}" for n in range(1, 1000))

    def body(*entries):
        return [[next(ident), tag, row] for tag, row in entries]

    return {
        "schema": 1, "language": LANG, "hints": [list(row) for row in ROWS],
        "pages": {
            "doc.html": {"body": {
                "camera": body(("title", 0), ("title", 1), ("field_name", 2), ("term", 3), ("rubric", 4),
                               ("caption", 5), ("emphasis", 6), ("strong", 7), ("inline", 8), ("reference", 9),
                               ("inline", 19), ("title", 20)),
                "second": body(("title", 10)),
                "adjust": body(("title", 11)),
                "dup": body(("rubric", 12)),
                "twice": body(("rubric", 13), ("rubric", 13)),
                "unicode": body(("title", 14)),
                "protected": body(("title", 17)),
                "no-such-section": body(("title", 18)),
                "not-a-section": body(("rubric", 13)),
            }},
            "other.html": {"body": {"options": body(("title", 15))}},
            "index.html": {"toc": [[next(ident), 16]]},
        },
    }


# ---------------------------------------------------------------------------
# Fixtures: the browser, a configuration, a site, a server
# ---------------------------------------------------------------------------


def _headless_shell(executable: str) -> Path | None:
    """The newest installed Playwright headless shell (no download), when the expected revision is missing."""
    cache = next((parent.parent for parent in Path(executable).parents if parent.name.startswith("chromium-")), None)
    if cache is None:
        return None
    shells = sorted(cache.glob("chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell"),
                    key=lambda path: int(path.parts[-3].rsplit("-", 1)[1]))
    return shells[-1] if shells else None


@pytest.fixture(scope="module")
def browser():
    """Playwright's Chromium: the bundled build, else an installed headless shell, else Chrome; skip if none."""
    with playwright_api.sync_playwright() as driver:
        launched = None
        try:
            launched = driver.chromium.launch()
        except playwright_api.Error as exc:
            if "Executable doesn't exist" not in str(exc):
                raise
            shell = _headless_shell(driver.chromium.executable_path)
            try:
                launched = (driver.chromium.launch(executable_path=str(shell)) if shell
                            else driver.chromium.launch(channel="chrome"))
            except playwright_api.Error:
                pytest.skip("no Chromium is installed for Playwright")
        try:
            yield launched
        finally:
            launched.close()


def _config(tmp_path: Path, pilling: bool) -> MultiLanguageBuildConfig:
    """A configuration record from the one owner, with pilling on or off."""
    root = tmp_path / "project"
    (root / "manual").mkdir(parents=True, exist_ok=True)
    (root / "manual" / "conf.py").write_text('project = "fixture"\n', encoding="utf-8")
    catalogue = root / "locale" / LANG / "LC_MESSAGES"
    catalogue.mkdir(parents=True, exist_ok=True)
    (catalogue / "blender_manual.po").write_text("", encoding="utf-8")
    return MultiLanguageBuildConfig.from_inputs(root, languages=("en", LANG), pilling_repeatable=pilling)


def _site(tmp_path: Path, hints: dict | bytes | bool | None = None,
          static_config: MultiLanguageBuildConfig | None = None, page: str = PAGE) -> Path:
    """The served tree: build/vi with the theme scripts, doc.html, other.html and the derived resources.

    *hints*: None for the valid file, False for none, else the document (or raw bytes) to write.
    """
    root = tmp_path / "build"
    language = root / LANG
    (language / "_static" / "js").mkdir(parents=True, exist_ok=True)
    (language / "_static" / "css").mkdir(parents=True, exist_ok=True)
    for name in ("manual_config.js", "reading_hints.js"):
        shutil.copyfile(THEME / "js" / name, language / "_static" / "js" / name)
    shutil.copyfile(THEME / "css" / "theme_overrides.css", language / "_static" / "css" / "theme_overrides.css")
    (language / "doc.html").write_text(page, encoding="utf-8")
    (language / "other.html").write_text(OTHER_PAGE, encoding="utf-8")
    data = _hints() if hints is None else hints
    if isinstance(data, bytes):
        (language / "reading_hints.json").write_bytes(data)
    elif isinstance(data, dict):
        (language / "reading_hints.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    if static_config is not None:
        (language / "manual_config.json").write_bytes(canonical_json(static_config.client_document()) + b"\n")
    return root


def _handler(root: Path, config: MultiLanguageBuildConfig | None) -> type:
    return type("FixtureHandler", (serve_docs.DocsHandler,), {
        "build_dir": str(root), "available_langs": ["en", LANG], "quiet": True,
        "client_config": b"" if config is None else canonical_json(config.client_document()),
        "client_fingerprint": "" if config is None else config.client_fingerprint(),
    })


@contextmanager
def _serve(root: Path, config: MultiLanguageBuildConfig | None, port: int = 0) -> Generator[str, None, None]:
    """Serve *root* with DocsHandler (LiveHTML poll mode); yield the base URL."""
    with ThreadingHTTPServer(("127.0.0.1", port), _handler(root, config)) as server:
        server.daemon_threads = True
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join(timeout=5)


class Requests:
    """Paths requested by one browser page."""

    def __init__(self, page) -> None:
        self.paths: list[str] = []
        page.on("request", lambda request: self.paths.append(request.url.split("://", 1)[1].split("/", 1)[1]))

    def count(self, path: str) -> int:
        return sum(1 for seen in self.paths if ("/" + seen).split("?")[0] == path)


def _open(browser, url: str, *, wait_applied: bool = True):
    """A new page at *url*, with its request log; waits for the first apply() when *wait_applied*."""
    page = browser.new_page()
    requests = Requests(page)
    page.goto(url)
    page.wait_for_function("window.ManualConfig && ManualConfig.current() !== null")
    if wait_applied:
        page.wait_for_function(APPLIED)
    return page, requests


def _plain_html(browser, url: str) -> dict:
    """The article and navigation markup as served, read with JavaScript disabled."""
    context = browser.new_context(java_script_enabled=False)
    try:
        page = context.new_page()
        page.goto(url)
        return _markup(page)
    finally:
        context.close()


def _markup(page) -> dict:
    return page.evaluate("""() => Object.fromEntries(['article', '.sidebar-tree', '.related-pages', '.toc-tree']
        .map(selector => [selector, document.querySelector(selector).innerHTML]))""")


def _pill_texts(page) -> dict:
    """Element id -> the text of its pills, for every element holding one."""
    return page.evaluate(f"""() => {{
        const found = {{}};
        for (const pill of document.querySelectorAll('{PILLS}')) {{
            const host = pill.closest('[id]:not([data-reading-hint-styled])');
            found[host.id] = (found[host.id] ?? '') + pill.textContent;
        }}
        return found;
    }}""")


# ---------------------------------------------------------------------------
# The configuration gates every request and every element (R1)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("pilling", [False, True])
def test_pills_off_by_default_create_nothing_and_fetch_no_hints(browser, tmp_path, pilling):
    """Off: no hints request, no element, the served markup untouched. On (the control): one request, pills."""
    root = _site(tmp_path)
    with _serve(root, _config(tmp_path, pilling)) as base:
        url = f"{base}/{LANG}/doc.html"
        page, requests = _open(browser, url, wait_applied=pilling)
        page.wait_for_timeout(200)
        assert requests.count(CONFIG_PATH) == 1
        if pilling:
            assert requests.count(HINTS_PATH) == 1 and page.locator(STYLED).count() > 0
        else:
            assert requests.count(HINTS_PATH) == 0 and page.locator(STYLED).count() == 0
            assert _markup(page) == _plain_html(browser, url)
        page.close()


# ---------------------------------------------------------------------------
# isRepeat: recorded occurrences only, exact ranges, every node type
# ---------------------------------------------------------------------------


def test_enabled_pills_exactly_the_recorded_occurrences_and_their_ranges(browser, tmp_path):
    """All ten node types (toctree through the sidebar caption), mid-text, astral and <strong>-spanning hints.

    Negative controls on the same page: identical text in an element of another
    node type, in another section, in a field list instead of a glossary (and the
    reverse), duplicated beyond the recorded count, in a link to another target,
    or crossing <code>, stays plain.
    """
    root = _site(tmp_path)
    with _serve(root, _config(tmp_path, True)) as base:
        url = f"{base}/{LANG}/doc.html"
        plain = _plain_html(browser, url)
        page, _ = _open(browser, url)
        assert _pill_texts(page) == EXPECTED
        for element in UNPILLED:
            assert page.locator(f"#{element} {STYLED}").count() == 0, element
        assert page.locator("#h-term .i18n-native-hint").count() == 1
        assert page.locator("#h-title .i18n-en-hint").count() == 1
        # The text, links and anchors are those served; only the hint range is wrapped.
        assert page.evaluate("document.querySelector('article').textContent") == \
            page.evaluate("html => Object.assign(document.createElement('template'), {innerHTML: html}).content.textContent",
                          plain["article"])
        assert page.locator("#h-strongspan > strong .i18n-en-hint").text_content() == "Adjust"
        delimiters = page.locator("#h-mid .reading-hint-delimiter").all_text_contents()
        assert delimiters == ["[", "]"]
        assert page.locator("#h-mid").text_content() == "Chọn [Select] Tất Cả¶"
        assert page.locator("#h-title .headerlink").get_attribute("href") == "#camera"
        assert page.locator("#body-link").get_attribute("href") == "#camera"
        assert page.locator(NESTED).count() == 0
        assert page.locator("#nest-inner > .i18n-en-hint").text_content() == "Open"
        # dup: two rubrics for one occurrence (ambiguous); camera's Todo title is not rendered (missing);
        # no-such-section, not-a-section (an id that names no <section>) and protected are rejected.
        assert page.evaluate("ManualReadingHints.stats") == {
            "pilled": len(EXPECTED), "ambiguous": 1, "missing": 1, "rejected": 3}
        page.close()


def test_the_exporter_and_the_browser_agree_on_ranges_and_provenance(browser, tmp_path):
    """The real encoder's output (ids, UTF-16 ranges) pills the recorded heading only."""
    def record(msgid, msgstr, ordinal, section):
        return RepeatableRecord(docname="doc", source_path="manual/doc.rst", source_line=ordinal + 1,
                                node_tagname="title", msgid=msgid, msgstr=msgstr, html_page=f"/{LANG}/doc.html",
                                section_id=section, ordinal=ordinal)

    records = {"doc": [record("Camera", "Máy Ảnh [Camera]", 0, "camera"),
                       record("Select", "Chọn [Select] Tất Cả", 1, "second"),
                       record("Cam", "𝐀 Máy [Cam]", 2, "unicode")]}
    data = encode_reading_hints(LANG, records)
    root = _site(tmp_path, hints=data)
    with _serve(root, _config(tmp_path, True)) as base:
        page, _ = _open(browser, f"{base}/{LANG}/doc.html")
        pills = _pill_texts(page)
        assert pills["h-title"] == "Camera" and pills["nav-doc"] == "Camera" and pills["toc-top"] == "Camera"
        assert pills["h-mid"] == "Select"    # a mid-text hint, exported by the real encoder
        # The encoder's UTF-16 offsets (repeatable_json, owner 15:52) after an astral character.
        assert pills["h-astral"] == "Cam"
        assert "h-admonition" not in pills and "h-field" not in pills
        page.close()


# ---------------------------------------------------------------------------
# Corrupt, stale and invalid resources leave the HTML unchanged (owner 16:19)
# ---------------------------------------------------------------------------


def _corrupt(kind: str) -> dict | bytes | bool:
    data = _hints()
    doc = data["pages"]["doc.html"]["body"]
    if kind == "missing":
        return False
    if kind == "not json":
        return b'{"schema": 1, "language": "vi", "hints": ['
    if kind == "wrong language":
        data["language"] = "fr"
    elif kind == "other schema":
        data["schema"] = 2
    elif kind == "stale texts":     # another revision: every recorded text differs from the page
        data["hints"] = [[text + " cũ", start, end, side] for text, start, end, side in data["hints"]]
    elif kind == "row not a list":
        data["hints"][3] = {"text": "x"}
    elif kind == "row index out of range":
        doc["camera"][0][2] = len(data["hints"])
    elif kind == "negative row index":
        doc["camera"][0][2] = -1
    elif kind == "unknown node type":
        doc["camera"][0][1] = "paragraph"
    elif kind == "toctree in the body":
        doc["camera"][0][1] = "toctree"
    elif kind == "occurrence id format":
        doc["camera"][0][0] = "XYZ"
    elif kind == "duplicate occurrence id":
        doc["second"][0][0] = doc["camera"][0][0]
    elif kind == "end beyond the text":
        data["hints"][0][2] = len(data["hints"][0][0]) + 1
    elif kind == "start after end":
        data["hints"][0][1] = data["hints"][0][2]
    elif kind == "unknown side":
        data["hints"][0][3] = "native"
    elif kind == "unnormalized text":
        data["hints"][0][0] = "Máy  Ảnh [Camera]"
    elif kind == "entry shape":
        doc["camera"][0].append("extra")
    elif kind == "pages not an object":
        data["pages"] = []
    return data


CORRUPTIONS = ("missing", "not json", "wrong language", "other schema", "stale texts", "row not a list",
               "row index out of range", "negative row index", "unknown node type", "toctree in the body",
               "occurrence id format", "duplicate occurrence id", "end beyond the text", "start after end",
               "unknown side", "unnormalized text", "entry shape", "pages not an object")


@pytest.mark.parametrize("kind", (*CORRUPTIONS, "valid"))
def test_invalid_or_stale_hints_leave_the_html_unchanged(browser, tmp_path, kind):
    """Each kind of corruption gives the served markup unchanged; the valid file (control) pills."""
    root = _site(tmp_path, hints=None if kind == "valid" else _corrupt(kind))
    with _serve(root, _config(tmp_path, True)) as base:
        url = f"{base}/{LANG}/doc.html"
        page, requests = _open(browser, url, wait_applied=kind in ("valid", "stale texts"))
        page.wait_for_timeout(300)
        assert requests.count(HINTS_PATH) == 1
        if kind == "valid":
            assert page.locator(STYLED).count() > 0
        else:
            assert page.locator(STYLED).count() == 0
            assert _markup(page) == _plain_html(browser, url)
        page.close()


# ---------------------------------------------------------------------------
# The configuration: validation, one request, static and offline (one interface)
# ---------------------------------------------------------------------------

def _document(**changes) -> str:
    body = {"config": {"available_languages": ["en", "vi"], "languages": ["en", "vi"], "pilling_repeatable": True},
            "fingerprint": "a" * 64, "schema": 1}
    for key, value in changes.items():
        if key in body["config"]:
            body["config"][key] = value
        else:
            body[key] = value
    return json.dumps(body)


INVALID_CONFIGURATIONS = {
    "500": (500, "text/plain", "error"),
    "html 404": (404, "text/html", "<html>missing</html>"),
    "not json": (200, "application/json", "{"),
    "other schema": (200, "application/json", _document(schema=2)),
    "string true": (200, "application/json", _document(pilling_repeatable="true")),
    "short fingerprint": (200, "application/json", _document(fingerprint="a" * 63)),
    "missing languages": (200, "application/json", _document(languages=None)),
    "language not a code": (200, "application/json", _document(languages=["../x"])),
    "array body": (200, "application/json", "[]"),
}


@pytest.mark.parametrize("kind", (*INVALID_CONFIGURATIONS, "abort", "valid"))
def test_invalid_configuration_responses_give_the_defaults(browser, tmp_path, kind):
    """An invalid or failed get_config gives frozen defaults: pills off, no hints request. Control: valid → on."""
    root = _site(tmp_path)
    with _serve(root, _config(tmp_path, False)) as base:
        page = browser.new_page()
        requests = Requests(page)
        if kind == "abort":
            page.route(f"**{CONFIG_PATH}", lambda route: route.abort())
        else:
            status, content_type, body = INVALID_CONFIGURATIONS.get(kind, (200, "application/json", _document()))
            page.route(f"**{CONFIG_PATH}", lambda route: route.fulfill(status=status, content_type=content_type,
                                                                      body=body))
        page.goto(f"{base}/{LANG}/doc.html")
        page.wait_for_function("window.ManualConfig && ManualConfig.current() !== null")
        current = page.evaluate("ManualConfig.current()")
        if kind == "valid":
            page.wait_for_function(APPLIED)
            assert current["source"] == "server" and current["pilling_repeatable"] is True
            assert requests.count(HINTS_PATH) == 1 and page.locator(STYLED).count() > 0
        else:
            page.wait_for_timeout(200)
            assert current == {"pilling_repeatable": False, "languages": [], "available_languages": [],
                               "fingerprint": None, "source": "default"}
            assert page.evaluate("Object.isFrozen(ManualConfig.current())")
            assert requests.count(HINTS_PATH) == 0 and page.locator(STYLED).count() == 0
        page.close()


def test_one_configuration_request_per_page_across_components_and_tabs(browser, tmp_path):
    """Five concurrent readers (reading_hints and four ready() callers) share one request; each tab makes one.

    Control: observe() with a new fingerprint makes exactly one more request, so
    the counter does see additional requests.
    """
    root = _site(tmp_path)
    with _serve(root, _config(tmp_path, True)) as base:
        context = browser.new_context()
        context.add_init_script("""document.addEventListener('DOMContentLoaded', () => {
            window.readers = Promise.all([1, 2, 3, 4].map(() => ManualConfig.ready()));
        });""")
        tabs = []
        for _ in range(2):
            page = context.new_page()
            requests = Requests(page)
            page.goto(f"{base}/{LANG}/doc.html")
            page.wait_for_function(APPLIED)
            assert page.evaluate("window.readers.then(list => list.every(item => item === ManualConfig.current()))")
            tabs.append((page, requests))
        for page, requests in tabs:
            assert requests.count(CONFIG_PATH) == 1
        page, requests = tabs[0]
        page.evaluate("ManualConfig.observe('b'.repeat(64)); ManualConfig.observe('b'.repeat(64))")
        page.wait_for_timeout(300)
        assert requests.count(CONFIG_PATH) == 2
        context.close()


@pytest.mark.parametrize("present", [True, False])
def test_static_pages_read_manual_config_json(browser, tmp_path, present):
    """Without the injected link the page reads manual_config.json beside it; absent → off, no hints request."""
    config = _config(tmp_path, True)
    root = _site(tmp_path, static_config=config if present else None)
    with _serve(root, None) as base:
        page, requests = _open(browser, f"{base}/{LANG}/doc.html", wait_applied=present)
        page.wait_for_timeout(200)
        assert requests.count(CONFIG_PATH) == 0 and requests.count(STATIC_CONFIG_PATH) == 1
        assert page.evaluate("ManualConfig.current().source") == ("static" if present else "default")
        assert requests.count(HINTS_PATH) == int(present)
        assert (page.locator(STYLED).count() > 0) is present
        page.close()


def test_file_urls_leave_pills_off(browser, tmp_path):
    """Offline file:// pages cannot fetch the configuration: defaults, plain text."""
    root = _site(tmp_path, static_config=_config(tmp_path, True))
    page = browser.new_page()
    page.goto((root / LANG / "doc.html").as_uri())
    page.wait_for_function("window.ManualConfig && ManualConfig.current() !== null")
    page.wait_for_timeout(200)
    assert page.evaluate("ManualConfig.current().source") == "default"
    assert page.locator(STYLED).count() == 0
    assert page.locator("#h-title").text_content() == "Máy Ảnh [Camera]¶"
    page.close()


def test_without_javascript_the_brackets_stay_literal(browser, tmp_path):
    root = _site(tmp_path)
    with _serve(root, _config(tmp_path, True)) as base:
        context = browser.new_context(java_script_enabled=False)
        page = context.new_page()
        page.goto(f"{base}/{LANG}/doc.html")
        assert page.locator(STYLED).count() == 0
        assert page.locator("#h-title").text_content() == "Máy Ảnh [Camera]¶"
        context.close()


# ---------------------------------------------------------------------------
# DOM updates, removal, Find (R7)
# ---------------------------------------------------------------------------


def test_dom_replacements_reuse_the_data_and_never_nest(browser, tmp_path):
    """Three MIHR-style replacements of a section, each followed by apply() twice: one pill per occurrence,
    none nested, no second hints request. Control: a planted nested pill is detected by the same check."""
    root = _site(tmp_path)
    with _serve(root, _config(tmp_path, True)) as base:
        url = f"{base}/{LANG}/doc.html"
        fresh = _plain_html(browser, url)["article"]
        page, requests = _open(browser, url)
        before = _pill_texts(page)
        for _ in range(3):
            page.evaluate("""html => {
                const parsed = new DOMParser().parseFromString(`<article>${html}</article>`, 'text/html');
                const section = parsed.getElementById('camera');
                const target = document.getElementById('camera');
                target.replaceWith(section);
                document.dispatchEvent(new CustomEvent('manual-generation', {detail: {generation: 'x'}}));
                ManualReadingHints.apply(section);
                ManualReadingHints.apply(section);
            }""", fresh)
            assert _pill_texts(page) == before
            assert page.locator(NESTED).count() == 0
        page.evaluate("ManualReadingHints.apply(document); ManualReadingHints.apply(document.getElementById('h-title'))")
        assert _pill_texts(page) == before and page.locator(NESTED).count() == 0
        assert requests.count(HINTS_PATH) == 1
        page.evaluate("""() => { const pill = document.querySelector('#h-title .i18n-en-hint');
            const extra = document.createElement('span'); extra.setAttribute('data-reading-hint-styled', '');
            pill.firstChild.before(extra); }""")
        assert page.locator(NESTED).count() == 1
        page.close()


def test_remove_restores_the_served_markup(browser, tmp_path):
    root = _site(tmp_path)
    with _serve(root, _config(tmp_path, True)) as base:
        url = f"{base}/{LANG}/doc.html"
        plain = _plain_html(browser, url)
        page, _ = _open(browser, url)
        assert _markup(page) != plain     # control: pills changed the markup
        page.evaluate("ManualReadingHints.remove()")
        assert _markup(page) == plain and page.locator(STYLED).count() == 0
        page.close()


def test_find_and_anchors_still_work_across_pills(browser, tmp_path):
    """The browser's find matches the visible text across a pill; anchors and links keep their nodes."""
    root = _site(tmp_path)
    with _serve(root, _config(tmp_path, True)) as base:
        page = browser.new_page()
        page.add_init_script("""document.addEventListener('DOMContentLoaded', () => {
            window.servedNodes = ['camera', 'body-link', 'nav-doc'].map(id => document.getElementById(id));
        });""")
        page.goto(f"{base}/{LANG}/doc.html")
        page.wait_for_function(APPLIED)
        assert page.locator(f"#h-title {STYLED}").count() > 0
        assert page.evaluate("window.find('Máy Ảnh [Camera]') && getSelection().toString()") == "Máy Ảnh [Camera]"
        assert page.evaluate("window.find('[Camera] nowhere on this page')") is False      # control
        assert page.evaluate("window.servedNodes.every((node, i) => node === document.getElementById("
                             "['camera', 'body-link', 'nav-doc'][i]))")
        page.goto(f"{base}/{LANG}/doc.html#adjust")
        page.wait_for_function(APPLIED)
        assert page.evaluate("document.querySelector(':target').id") == "adjust"
        page.close()


# ---------------------------------------------------------------------------
# A configuration change is a server restart (S3)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("header", [True, False])
def test_a_poll_mode_restart_with_another_setting_reaches_the_open_tab(browser, tmp_path, header):
    """Restart on the same port with pilling off, then on again: the open tab follows through the existing
    /__livereload poll (X-Manual-Config), removing pills back to the served markup and reapplying them with
    the data already loaded. Control: with the header stripped, the tab never notices."""
    root = _site(tmp_path)
    on, off = _config(tmp_path, True), _config(tmp_path, False)
    assert on.client_fingerprint() != off.client_fingerprint()
    page = browser.new_page()
    requests = Requests(page)
    if not header:
        def strip(route):
            response = route.fetch()
            headers = {k: v for k, v in response.headers.items() if k.lower() != "x-manual-config"}
            route.fulfill(response=response, headers=headers)
        page.route("**/__livereload?*", strip)
    with _serve(root, on) as base:
        port = int(base.rsplit(":", 1)[1])
        url = f"{base}/{LANG}/doc.html"
        plain = _plain_html(browser, url)
        page.goto(url)
        page.wait_for_function(APPLIED)
        assert page.locator(STYLED).count() > 0
    with _serve(root, off, port):
        if header:
            page.wait_for_function(f"!document.querySelector('{STYLED}')", timeout=POLL_TIMEOUT_MS)
            assert _markup(page) == plain
            assert page.evaluate("ManualConfig.current().pilling_repeatable") is False
        else:
            page.wait_for_timeout(3000)
            assert page.locator(STYLED).count() > 0
            assert page.evaluate("ManualConfig.current().pilling_repeatable") is True
    if header:
        with _serve(root, on, port):
            page.wait_for_function(f"!!document.querySelector('{STYLED}')", timeout=POLL_TIMEOUT_MS)
            assert requests.count(HINTS_PATH) == 1
            assert requests.count(CONFIG_PATH) == 3
    assert any(path.startswith("__livereload?") for path in requests.paths)
    page.close()


# ---------------------------------------------------------------------------
# One owner per element; the whitespace contract; removal keeps untouched nodes (R5-4, R5-6, R5-7)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("recorded", [0, 1, 2])
def test_a_link_has_one_owner_the_recorded_body_occurrence_first(browser, tmp_path, recorded):
    """Two internal links in section "unicode" show the same text; *recorded* reference occurrences exist.

    0 (control): navigation binds #body-link to its target's title. 1: the body
    pass locates both links for one occurrence: ambiguous, and navigation may not
    take either. 2: the body pass pairs both, including #body-link-neg, which
    navigation would never have bound.
    """
    data = _hints()
    if recorded:
        data["pages"]["doc.html"]["body"]["unicode"] += [[f"{900 + n:016x}", "reference", 0] for n in range(recorded)]
    root = _site(tmp_path, hints=data)
    with _serve(root, _config(tmp_path, True)) as base:
        page, _ = _open(browser, f"{base}/{LANG}/doc.html")
        pills = _pill_texts(page)
        expected = {0: ("Camera", None), 1: (None, None), 2: ("Camera", "Camera")}[recorded]
        assert (pills.get("body-link"), pills.get("body-link-neg")) == expected
        assert page.locator(NESTED).count() == 0
        page.close()


def test_js_normalized_agrees_with_python_on_the_shared_fixtures(browser):
    """reading_hints.js's own normalized() (with its WHITESPACE), evaluated in Chromium, on the fixtures
    the Python half checks: NBSP, U+2028, U+0085, U+001C collapse; U+FEFF is kept."""
    from test_reading_hints_js_contract import NORMALIZATION_FIXTURES  # type: ignore[import-not-found]

    source = (THEME / "js" / "reading_hints.js").read_text(encoding="utf-8")
    start = source.index("    const WHITESPACE = ")
    constants = source[start:source.index("\n", source.index("const WHITESPACE_RUNS", start))]
    function = source[source.index("    function normalized(text)"):source.index("    /** The whitespace-normalized")]
    page = browser.new_page()
    try:
        results = page.evaluate(f"fixtures => {{ {constants}\n{function}\n return fixtures.map(normalized); }}",
                                [shown for shown, _ in NORMALIZATION_FIXTURES])
    finally:
        page.close()
    assert results == [expected for _, expected in NORMALIZATION_FIXTURES]


def test_the_browser_normalizes_whitespace_as_python_does(browser, tmp_path):
    """The browser half of the contract (test_reading_hints_js_contract has the Python half):
    NBSP and U+2028 collapse, U+FEFF does not. Control: a row whose text kept the U+2028 never matches."""
    shown = {"h-title": "Máy\u00a0Ảnh\u2028[Camera]", "h-mid": "Chọn [Select]\ufeffTất Cả"}
    page_html = PAGE.replace('<h1 id="h-title">Máy Ảnh [Camera]', f'<h1 id="h-title">{shown["h-title"]}')
    page_html = page_html.replace('<h2 id="h-mid">Chọn [Select] Tất Cả', f'<h2 id="h-mid">{shown["h-mid"]}')
    data = _hints()
    data["hints"][10] = _row("Chọn [Select]\ufeffTất Cả", "[Select]")
    data["hints"][1] = _row("Máy\u2028Ảnh [Reference]", "[Reference]")      # unnormalized: invalid
    for valid in (False, True):
        if valid:
            data["hints"][1] = _row("Tham Chiếu [Reference]", "[Reference]")
        root = _site(tmp_path / str(valid), hints=data, page=page_html)
        with _serve(root, _config(tmp_path / str(valid), True)) as base:
            page, _ = _open(browser, f"{base}/{LANG}/doc.html", wait_applied=valid)
            page.wait_for_timeout(200)
            pills = _pill_texts(page)
            if valid:
                assert pills["h-title"] == "Camera" and pills["h-mid"] == "Select"
            else:
                assert pills == {}
            page.close()


def test_remove_unwraps_and_keeps_every_text_node(browser, tmp_path):
    """remove() only unwraps: no text node is merged away, so a highlight on text the pills split (or
    never touched) survives, the served markup returns, and apply() again splits nothing more.
    Control: Node.normalize() on the same parent would have merged the split text away."""
    root = _site(tmp_path)
    with _serve(root, _config(tmp_path, True)) as base:
        url = f"{base}/{LANG}/doc.html"
        plain = _plain_html(browser, url)
        page = browser.new_page()
        # A Find-style split before the pills: "Tham " | "Chiếu [Reference]", with a highlight on "Tham".
        page.add_init_script("""document.addEventListener('DOMContentLoaded', () => {
            const title = document.getElementById('h-admonition');
            window.untouched = title.firstChild;
            window.rest = window.untouched.splitText(5);
            window.highlight = new Range();
            window.highlight.setStart(window.untouched, 0);
            window.highlight.setEnd(window.untouched, 4);
            CSS.highlights.set('find', new Highlight(window.highlight));
        });""")
        page.goto(url)
        page.wait_for_function(APPLIED)
        assert page.locator("#h-admonition .i18n-en-hint").text_content() == "Reference"
        nodes = """() => [...document.getElementById('h-admonition').childNodes]"""
        page.evaluate(f"window.pieces = ({nodes})().flatMap(node => node.nodeType === 3 ? [node] : [...node.childNodes])")
        page.evaluate("ManualReadingHints.remove()")
        assert page.evaluate("""() => [window.untouched.isConnected, window.untouched.data,
            window.highlight.toString(), CSS.highlights.get('find').has(window.highlight)]""") == \
            [True, "Tham ", "Tham", True]
        assert page.evaluate(f"window.pieces.every(node => node.isConnected) && ({nodes})().length === window.pieces.length")
        assert page.evaluate("window.rest.data") == "Chiếu "      # the served node keeps its leading text
        assert _markup(page) == plain
        page.evaluate("ManualReadingHints.apply()")
        assert page.evaluate(f"({nodes})().flatMap(node => node.nodeType === 3 ? [node] : [...node.childNodes])"
                             ".every((node, i) => node === window.pieces[i])")
        page.evaluate("ManualReadingHints.remove(); document.getElementById('h-admonition').normalize()")
        assert page.evaluate("window.rest.isConnected") is False      # control: normalize() merged it away
        page.close()


# ---------------------------------------------------------------------------
# DOM mode (part of BF_LIVEHTML_MIHR since CP8 C5c): a restart reloads every tab, which reads the configuration again
# ---------------------------------------------------------------------------


@contextmanager
def _serve_dom(root: Path, config: MultiLanguageBuildConfig, port: int = 0,
               prefix: str | None = None) -> Generator[tuple[int, str], None, None]:
    """LiveHTML DOM mode: ServingState with DomStreams. Yields (port, generation prefix)."""
    from common.constants import SEARCH_INDEX_FILENAME  # type: ignore[import-not-found]
    from livehtml.browser_http import DomStreams  # type: ignore[import-not-found]
    from livehtml import serving  # type: ignore[import-not-found]
    from search.index_builder import write_index  # type: ignore[import-not-found]

    output = root / LANG
    if not (output / SEARCH_INDEX_FILENAME).exists():
        write_index([], output / SEARCH_INDEX_FILENAME)
    minted = serving.uuid4
    if prefix is not None:      # the negative control: a process that kept the old epoch
        serving.uuid4 = lambda: SimpleNamespace(hex=prefix)
    try:
        state = serving.ServingState(root, {LANG: output}, dom=True)
    finally:
        serving.uuid4 = minted
    handler = type("DomHandler", (_handler(root, config),), {"serving": state, "lang_dirs": {LANG: str(output)}})
    server = serve_docs.ThreadedHTTPServer(("127.0.0.1", port), handler, max_workers=6)
    server.dom_streams = DomStreams(state)
    server.dom_script = (_REPO_ROOT / "tools" / "live_dom.js").read_bytes()
    server.dom_worker = (_REPO_ROOT / "tools" / "live_dom_worker.js").read_bytes()
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        yield server.server_port, state.prefix
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
        state.close()


@pytest.mark.parametrize("new_epoch", [True, False])
def test_a_dom_mode_restart_reloads_the_tab_which_reads_the_new_configuration(browser, tmp_path, new_epoch):
    """DOM-mode pages have no livereload poll, so observe() is never called there: a restart gives the
    server a new generation prefix, the next fragment request answers 409, live_dom reloads, and the
    reloaded page reads get_config again. Control: a restart that kept the old prefix does not reload."""
    root = _site(tmp_path)
    page = browser.new_page()
    requests = Requests(page)
    navigations: list[str] = []
    page.on("framenavigated", lambda frame: navigations.append(frame.url) if frame == page.main_frame else None)
    with _serve_dom(root, _config(tmp_path, True)) as (port, prefix):
        page.goto(f"http://127.0.0.1:{port}/{LANG}/doc.html")
        page.wait_for_function(APPLIED)
        assert page.evaluate("document.documentElement.dataset.manualGeneration").startswith(prefix)
        assert page.locator(STYLED).count() > 0
    with _serve_dom(root, _config(tmp_path, False), port, None if new_epoch else prefix):
        if new_epoch:
            page.wait_for_function(f"!document.querySelector('{STYLED}')", timeout=POLL_TIMEOUT_MS * 2)
            assert len(navigations) == 2 and requests.count(CONFIG_PATH) == 2
            assert page.evaluate("ManualConfig.current().pilling_repeatable") is False
        else:
            page.wait_for_timeout(5000)
            assert len(navigations) == 1 and requests.count(CONFIG_PATH) == 1
            assert page.locator(STYLED).count() > 0
    page.close()


def test_serving_pills_reads_no_repeatable_artifact(browser, tmp_path, monkeypatch):
    """Moved from test_repeatable_serving: pills come from reading_hints.json; serving never opens
    repeatable.po or another REPEAT QA file, and the served page carries no pill markup."""
    root = _site(tmp_path)
    (root / LANG / "repeatable.po").write_text("", encoding="utf-8")

    def forbid_repeatable(call):
        def checked(path, *args, **kwargs):
            assert not Path(path).name.startswith("repeatable."), path
            return call(path, *args, **kwargs)
        return checked

    monkeypatch.setattr(Path, "stat", forbid_repeatable(Path.stat))
    monkeypatch.setattr(Path, "open", forbid_repeatable(Path.open))
    with _serve(root, _config(tmp_path, True)) as base:
        page = browser.new_page()
        response = page.goto(f"{base}/{LANG}/doc.html")
        assert response is not None and "i18n-en-hint" not in response.text()
        page.wait_for_function(APPLIED)
        assert page.locator(STYLED).count() > 0
        page.close()


def test_a_page_restored_from_the_back_forward_cache_revalidates_once(browser, tmp_path):
    """pageshow (persisted) revalidates reading_hints.json: an unchanged validator (ETag) reuses the
    lookup without parsing; a rewritten file replaces the pills. Control: the rewrite is seen."""
    root = _site(tmp_path)
    with _serve(root, _config(tmp_path, True)) as base:
        page, requests = _open(browser, f"{base}/{LANG}/doc.html")
        parses = "performance.getEntriesByType('measure').filter(m => m.name === 'reading-hints:parse').length"
        restore = "window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true}))"
        before = _pill_texts(page)
        page.evaluate(restore)
        page.wait_for_function("() => true")
        page.wait_for_timeout(300)
        assert requests.count(HINTS_PATH) == 2 and page.evaluate(parses) == 1 and _pill_texts(page) == before
        data = _hints()
        del data["pages"]["doc.html"]["body"]["twice"]
        (root / LANG / "reading_hints.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        page.evaluate(restore)
        page.wait_for_function(f"!document.querySelector('#twice-1 {STYLED}')")
        assert requests.count(HINTS_PATH) == 3 and page.evaluate(parses) == 2
        assert _pill_texts(page) == {key: value for key, value in before.items() if not key.startswith("twice")}
        page.close()


# ---------------------------------------------------------------------------
# Find and pills coexist (owner 17:17, 18:04). A page view opened from a Find hit shows no pills, since
# no pill can be applied inside the browser's highlight without shrinking it (b1-proof.txt); when the
# pills come first, a later Find highlight covers them and neither destroys the other's nodes.
# ---------------------------------------------------------------------------

FIND_PHRASE = "Quan Trọng [Important]"          # #h-strong, in the block #h-multi
SPANNING_PHRASE = "Ghi Chú [Note] và Quan Trọng [Important]"     # two pills, three elements
PILLED_PHRASE = "Tham Chiếu [Reference]"        # #h-admonition, pilled on an ordinary page view
SETTLE_MS = 300


def _find_hit(base: str, text: str, section: str = "camera") -> str:
    """The URL LiveHTML Find opens for a hit on *text* (search.index_searcher.make_fragment_url)."""
    return base + make_fragment_url(f"/{LANG}/doc.html", section, text)


def _highlighted(page, selector: str) -> int:
    """Pixels of *selector* painted in the page's ::target-text colour (magenta): the browser's Find highlight."""
    image = pil_image.open(io.BytesIO(page.locator(selector).screenshot())).convert("RGB")
    data = image.tobytes()
    return sum(1 for i in range(0, len(data), 3) if data[i] > 200 and data[i + 1] < 80 and data[i + 2] > 200)


def _wait_highlighted(page, selector: str) -> int:
    """The highlight of *selector* once the browser has painted it (it searches after the load)."""
    deadline = time.monotonic() + HIGHLIGHT_TIMEOUT_S
    while (painted := _highlighted(page, selector)) == 0 and time.monotonic() < deadline:
        time.sleep(HIGHLIGHT_POLL_S)
    return painted


def _open_find_hit(browser, base: str, text: str):
    """Open the Find hit for *text*. Any reading_hints.json request is held until the browser has
    highlighted the match (so pills could only come after it), then released; returns
    (page, requests, highlight) once the configuration is read and the page has settled."""
    page = browser.new_page()
    requests = Requests(page)
    routes: list = []
    page.route(f"**{HINTS_PATH}", lambda route: routes.append(route))
    page.goto(_find_hit(base, text))
    before = _wait_highlighted(page, "#h-multi")
    page.unroute(f"**{HINTS_PATH}")
    for route in routes:
        route.continue_()
    page.wait_for_function("window.ManualConfig && ManualConfig.current() !== null")
    page.wait_for_timeout(SETTLE_MS)
    return page, requests, before


def _open_pilled_then_find(browser, base: str):
    """An ordinary (pilled) page view, then a Find hit on it (a same-document navigation) on a pilled heading."""
    page, requests = _open(browser, f"{base}/{LANG}/doc.html")
    page.goto(_find_hit(base, PILLED_PHRASE))
    return page, requests, _wait_highlighted(page, "#h-admonition")


# The elements and text nodes of #h-multi other than pills (which remove() takes away by design).
SERVED_NODES = """() => { window.served = [...document.querySelectorAll('#h-multi, #h-multi *')]
    .flatMap(element => [element, ...element.childNodes])
    .filter(node => node.nodeType !== 1 || !node.hasAttribute('data-reading-hint-styled')); }"""
SERVED_KEPT = "window.served.every(node => node.isConnected)"
PILLS_KEPT = """() => { const now = [...document.querySelectorAll('[data-reading-hint-styled]')];
    return now.length === window.pills.length && window.pills.every(pill => pill.isConnected); }"""
REMEMBER_PILLS = "window.pills = [...document.querySelectorAll('[data-reading-hint-styled]')]"
REPLACE_PARAGRAPH = """() => { for (let i = 0; i < 3; i++) {
    const old = document.getElementById('neg-p-strong');
    const fresh = Object.assign(document.createElement('p'), {id: 'neg-p-strong', textContent: old.textContent});
    old.replaceWith(fresh); ManualReadingHints.apply(fresh); } }"""


@pytest.mark.parametrize("pilling", [True, False])
def test_a_find_page_view_keeps_its_highlight_and_shows_no_pills(browser, tmp_path, pilling):
    """A page opened from a Find hit: the highlight is fully intact, no pill is applied, no hints are
    fetched, and the configuration still enables pills. Off (the control): the same highlight.
    Second control: wrapping the highlighted text, as a pill would, erases part of the painted highlight."""
    root = _site(tmp_path)
    with _serve(root, _config(tmp_path, pilling)) as base:
        page, requests, before = _open_find_hit(browser, base, FIND_PHRASE)
        assert before > 0
        page.evaluate(SERVED_NODES)
        page.wait_for_timeout(SETTLE_MS)
        assert _highlighted(page, "#h-multi") == before and page.evaluate(SERVED_KEPT)
        assert page.locator(STYLED).count() == 0 and requests.count(HINTS_PATH) == 0
        assert page.evaluate("ManualConfig.current().pilling_repeatable") is pilling
        page.evaluate("""() => { const text = document.getElementById('h-strong').firstChild;
            const range = new Range(); range.setStart(text, 11); range.setEnd(text, 22);
            range.surroundContents(document.createElement('span')); }""")
        assert _highlighted(page, "#h-multi") < before
        page.close()


@pytest.mark.parametrize("opened", ["find-query", "plain"])
def test_the_find_suppression_lasts_one_page_view(browser, tmp_path, opened):
    """The suppression changes no setting and nothing persisted: a page carrying LiveHTML Find's
    find-query marker is plain, and the next ordinary navigation pills again. Control: a plain URL pills."""
    root = _site(tmp_path)
    with _serve(root, _config(tmp_path, True)) as base:
        url = f"{base}/{LANG}/doc.html"
        page = browser.new_page()
        page.goto(f"{url}?find-query=Quan" if opened == "find-query" else url)
        page.wait_for_function("window.ManualConfig && ManualConfig.current() !== null")
        if opened == "plain":
            page.wait_for_function(APPLIED)
            assert _pill_texts(page) == EXPECTED
        else:
            page.wait_for_timeout(SETTLE_MS)
            assert page.locator(STYLED).count() == 0
        assert page.evaluate("ManualConfig.current().pilling_repeatable") is True
        assert page.evaluate("localStorage.length + sessionStorage.length + document.cookie.length") == 0
        page.goto(f"{base}/{LANG}/other.html")
        page.goto(url)                  # an ordinary navigation back to the page
        page.wait_for_function(APPLIED)
        assert _pill_texts(page) == EXPECTED
        page.close()


def test_a_find_highlight_made_after_the_pills_covers_them(browser, tmp_path):
    """A Find hit on a pilled page (a same-document navigation) highlights across the pill: the pills are
    inline boxes in the text flow, so the browser's match is not cut at the pill. The pills stay as they are."""
    root = _site(tmp_path)
    with _serve(root, _config(tmp_path, True)) as base:
        page, _ = _open(browser, f"{base}/{LANG}/doc.html")
        pills = _pill_texts(page)
        page.evaluate(REMEMBER_PILLS)
        page.goto(_find_hit(base, PILLED_PHRASE))
        assert _wait_highlighted(page, "#h-admonition") > 0
        assert _pill_texts(page) == pills and page.evaluate(PILLS_KEPT)
        page.close()


@pytest.mark.parametrize("order", ["find first", "pills first"])
def test_a_find_match_wholly_inside_a_pill_is_highlighted(browser, tmp_path, order):
    """"Important", the text of #h-strong's pill. Find first: the whole highlight, no pills. Pills first:
    the highlight inside the pill, with every pill kept."""
    root = _site(tmp_path)
    with _serve(root, _config(tmp_path, True)) as base:
        if order == "find first":
            page, _, before = _open_find_hit(browser, base, "Important")
            assert before > 0 and _highlighted(page, "#h-multi") == before
            assert page.locator(STYLED).count() == 0
        else:
            page, _ = _open(browser, f"{base}/{LANG}/doc.html")
            page.evaluate(REMEMBER_PILLS)
            page.goto(_find_hit(base, "Important"))
            assert _wait_highlighted(page, "#h-strong .i18n-en-hint") > 0 and page.evaluate(PILLS_KEPT)
        page.close()


@pytest.mark.parametrize("order", ["find first", "pills first"])
def test_a_find_match_spanning_pill_boundaries_is_highlighted(browser, tmp_path, order):
    """A match across two pills and three elements of #h-multi, in both orders."""
    root = _site(tmp_path)
    with _serve(root, _config(tmp_path, True)) as base:
        if order == "find first":
            page, _, before = _open_find_hit(browser, base, SPANNING_PHRASE)
            assert before > 0 and _highlighted(page, "#h-multi") == before
            assert page.locator(STYLED).count() == 0
        else:
            page, _ = _open(browser, f"{base}/{LANG}/doc.html")
            assert page.locator(f"#h-multi {STYLED}").count() == 12      # four pills and their delimiters
            page.evaluate(REMEMBER_PILLS)
            page.goto(_find_hit(base, SPANNING_PHRASE))
            assert _wait_highlighted(page, "#h-emphasis .i18n-en-hint") > 0
            assert _highlighted(page, "#h-strong .i18n-en-hint") > 0 and page.evaluate(PILLS_KEPT)
        page.close()


@pytest.mark.parametrize("order", ["find first", "pills first"])
def test_clearing_the_find_highlight_keeps_the_pills(browser, tmp_path, order):
    """The browser clears a text-fragment highlight only when the page loads again without the fragment
    (its context menu aside). Find first: that load pills the whole page. Pills first: every pill stays."""
    root = _site(tmp_path)
    with _serve(root, _config(tmp_path, True)) as base:
        if order == "find first":
            page, _, before = _open_find_hit(browser, base, FIND_PHRASE)
            assert before > 0 and page.locator(STYLED).count() == 0
            selector = "#h-multi"
        else:
            page, _, before = _open_pilled_then_find(browser, base)
            assert before > 0 and _pill_texts(page) == EXPECTED
            selector = "#h-admonition"
        page.goto(f"{base}/{LANG}/doc.html#camera")     # the section link (same document), then a reload
        page.reload()
        page.wait_for_function(APPLIED)
        page.wait_for_timeout(SETTLE_MS)
        assert _highlighted(page, selector) == 0
        assert _pill_texts(page) == EXPECTED and page.locator(NESTED).count() == 0
        page.close()


@pytest.mark.parametrize("order", ["find first", "pills first"])
def test_disabling_the_pills_keeps_the_find_highlights(browser, tmp_path, order):
    """Pills off (a configuration change through observe()) unwraps the pills and keeps the highlight:
    one made inside a pill (pills first), or the whole highlight of a Find page view (find first)."""
    root = _site(tmp_path)
    with _serve(root, _config(tmp_path, True)) as base:
        if order == "find first":
            page, _, before = _open_find_hit(browser, base, FIND_PHRASE)
            selector = "#h-multi"
        else:
            page, _, before = _open_pilled_then_find(browser, base)
            selector = "#h-admonition"
        assert before > 0
        page.route(f"**{CONFIG_PATH}", lambda route: route.fulfill(
            status=200, content_type="application/json", body=_document(pilling_repeatable=False)))
        page.evaluate("ManualConfig.observe('a'.repeat(64))")
        page.wait_for_function("ManualConfig.current().pilling_repeatable === false")
        page.wait_for_function(f"!document.querySelector('{STYLED}')")
        page.wait_for_timeout(SETTLE_MS)
        # Pills first: the pill's box is gone, the text it held stays highlighted (no fewer pixels).
        assert _highlighted(page, selector) >= before
        page.close()


@pytest.mark.parametrize("order", ["find first", "pills first"])
def test_a_dom_replacement_with_find_and_pills_active(browser, tmp_path, order):
    """MIHR-style replacements of a paragraph in the highlighted section, each followed by apply() on it:
    the highlight and the served nodes stay, the pills are unchanged (none in a Find page view), no nesting."""
    root = _site(tmp_path)
    with _serve(root, _config(tmp_path, True)) as base:
        if order == "find first":
            page, _, before = _open_find_hit(browser, base, FIND_PHRASE)
            selector = "#h-multi"
        else:
            page, _, before = _open_pilled_then_find(browser, base)
            selector = "#h-admonition"
        page.evaluate(SERVED_NODES)
        page.evaluate(REMEMBER_PILLS)
        page.evaluate(REPLACE_PARAGRAPH)
        page.wait_for_timeout(SETTLE_MS)
        assert _highlighted(page, selector) == before > 0 and page.evaluate(SERVED_KEPT)
        assert page.evaluate(PILLS_KEPT) and page.locator(NESTED).count() == 0
        assert page.locator(STYLED).count() == (0 if order == "find first" else len(EXPECTED) * 3)
        page.close()


@pytest.mark.parametrize("order", ["find first", "pills first"])
def test_repeated_application_keeps_the_highlight_and_adds_nothing(browser, tmp_path, order):
    """apply() three times, then remove() and apply() twice: the highlight and the served nodes stay,
    no pill nests or repeats, and the second cycle leaves exactly the nodes of the first."""
    root = _site(tmp_path)
    with _serve(root, _config(tmp_path, True)) as base:
        if order == "find first":
            page, _, before = _open_find_hit(browser, base, FIND_PHRASE)
            selector = "#h-multi"
        else:
            page, _, before = _open_pilled_then_find(browser, base)
            selector = "#h-admonition"
        page.evaluate(SERVED_NODES)
        pills = _pill_texts(page)
        count = "document.querySelectorAll('article *, article').length + " \
                "[...document.querySelectorAll('article *')].reduce((n, e) => n + e.childNodes.length, 0)"
        page.evaluate("for (let i = 0; i < 3; i++) ManualReadingHints.apply()")
        sizes = []
        for _ in range(2):
            page.evaluate("ManualReadingHints.remove(); ManualReadingHints.apply()")
            sizes.append(page.evaluate(count))
        page.wait_for_timeout(SETTLE_MS)
        assert _highlighted(page, selector) == before > 0 and page.evaluate(SERVED_KEPT)
        assert _pill_texts(page) == pills == ({} if order == "find first" else EXPECTED)
        assert page.locator(NESTED).count() == 0 and sizes[0] == sizes[1]
        page.close()


def test_a_failed_configuration_refresh_gives_the_defaults_once(browser, tmp_path):
    """observe() announces a new fingerprint whose get_config fails: the defaults apply (pills removed),
    and later polls announcing the same fingerprint request nothing more (no request storm).
    Control: another fingerprint makes exactly one more request."""
    root = _site(tmp_path)
    with _serve(root, _config(tmp_path, True)) as base:
        page, requests = _open(browser, f"{base}/{LANG}/doc.html")
        page.route(f"**{CONFIG_PATH}", lambda route: route.fulfill(status=500, content_type="text/plain", body="error"))
        page.evaluate("ManualConfig.observe('b'.repeat(64))")
        page.wait_for_function(f"!document.querySelector('{STYLED}')")
        assert page.evaluate("ManualConfig.current()") == {
            "pilling_repeatable": False, "languages": [], "available_languages": [], "fingerprint": None,
            "source": "default"}
        for _ in range(3):
            page.evaluate("ManualConfig.observe('b'.repeat(64))")
            page.wait_for_timeout(100)
        assert requests.count(CONFIG_PATH) == 2
        page.evaluate("ManualConfig.observe('c'.repeat(64))")
        page.wait_for_timeout(300)
        assert requests.count(CONFIG_PATH) == 3
        page.close()


def test_a_hint_at_the_start_of_its_element(browser, tmp_path):
    """"[Display] Hiển Thị": the hint at offset 0. The served text node keeps the leading "[" (moved into the
    delimiter, then back), and remove() restores the served markup."""
    page_html = PAGE.replace('<p class="rubric" id="h-rubric">Hiển Thị [Display]</p>',
                             '<p class="rubric" id="h-rubric">[Display] Hiển Thị</p>')
    data = _hints()
    data["hints"][4] = _row("[Display] Hiển Thị", "[Display]")
    root = _site(tmp_path, hints=data, page=page_html)
    with _serve(root, _config(tmp_path, True)) as base:
        url = f"{base}/{LANG}/doc.html"
        plain = _plain_html(browser, url)
        page = browser.new_page()
        page.add_init_script("""document.addEventListener('DOMContentLoaded', () => {
            window.served = document.getElementById('h-rubric').firstChild; });""")
        page.goto(url)
        page.wait_for_function(APPLIED)
        assert _pill_texts(page)["h-rubric"] == "Display"
        assert page.evaluate("""() => { const rubric = document.getElementById('h-rubric');
            return [rubric.firstChild.className, rubric.firstChild.firstChild === window.served,
                    window.served.data, rubric.textContent]; }""") == \
            ["reading-hint-delimiter", True, "[", "[Display] Hiển Thị"]
        page.evaluate("ManualReadingHints.remove()")
        assert _markup(page) == plain and page.evaluate("document.getElementById('h-rubric').firstChild === window.served")
        page.close()


PARTIAL_RUBRIC = '<p class="rubric" id="h-rubric">Hiển Thị [Disp<em class="partial">lay] Mới</em></p>'


def test_a_hint_partly_inside_an_inline_element_wraps_its_text_in_place(browser, tmp_path):
    """"Hiển Thị [Disp<em>lay] Mới</em>": the hint group only partly contains the <em>, so the
    surroundContents path cannot take it (review-c4p2 fix verification V1, mutation j). Each text piece is
    wrapped where it stands: the <em> (same node) keeps "lay] Mới" and its formatting, the pills read
    exactly "Display" and the delimiters "[" and "]", and remove() restores the served markup."""
    page_html = PAGE.replace('<p class="rubric" id="h-rubric">Hiển Thị [Display]</p>', PARTIAL_RUBRIC)
    data = _hints()
    data["hints"][4] = _row("Hiển Thị [Display] Mới", "[Display]")
    root = _site(tmp_path, hints=data, page=page_html)
    with _serve(root, _config(tmp_path, True)) as base:
        url = f"{base}/{LANG}/doc.html"
        plain = _plain_html(browser, url)
        page = browser.new_page()
        page.add_init_script("""document.addEventListener('DOMContentLoaded', () => {
            window.servedEm = document.querySelector('#h-rubric em'); });""")
        page.goto(url)
        page.wait_for_function(APPLIED)
        assert _pill_texts(page)["h-rubric"] == "Display"
        assert page.evaluate("""() => { const rubric = document.getElementById('h-rubric');
            const em = rubric.querySelector('em');
            const pill = em.querySelector('.i18n-en-hint');
            const inEm = [...em.querySelectorAll('.i18n-en-hint, .reading-hint-delimiter')]
                .map(span => [span.className, span.textContent]);
            return [em === window.servedEm, em.parentElement === rubric, em.textContent,
                    pill && getComputedStyle(pill).fontStyle, inEm,
                    [...rubric.querySelectorAll('.reading-hint-delimiter')].map(span => span.textContent),
                    rubric.textContent]; }""") == \
            [True, True, "lay] Mới", "italic", [["i18n-en-hint", "lay"], ["reading-hint-delimiter", "]"]],
             ["[", "]"], "Hiển Thị [Display] Mới"]
        assert page.locator(NESTED).count() == 0
        page.evaluate("ManualReadingHints.remove()")
        assert _markup(page) == plain and page.evaluate("document.querySelector('#h-rubric em') === window.servedEm")
        page.close()


@pytest.mark.parametrize("code, tag, pilled", [
    ("vi", None, True), ("zh-hans", None, True), ("pt_BR", None, True), ("zh_HANS", None, True),
    ("pt_BR", "pt", False),     # control: another language
])
def test_the_hints_language_matches_the_html_lang_sphinx_writes(browser, tmp_path, code, tag, pilled):
    """<html lang> is Sphinx's convert_locale_to_language_tag(language) ("_" becomes "-"); the hints file
    carries the build's language code. Both spellings of one code match; another language never does."""
    from sphinx.builders.html import convert_locale_to_language_tag

    lang = tag or convert_locale_to_language_tag(code)
    data = _hints()
    data["language"] = code
    root = _site(tmp_path, hints=data, page=PAGE.replace('<html lang="vi"', f'<html lang="{lang}"'))
    with _serve(root, _config(tmp_path, True)) as base:
        page, requests = _open(browser, f"{base}/{LANG}/doc.html", wait_applied=pilled)
        page.wait_for_timeout(200)
        assert requests.count(HINTS_PATH) == 1
        assert (page.locator(STYLED).count() > 0) is pilled
        page.close()


# ---------------------------------------------------------------------------
# On the wire: the browser revalidates reading_hints.json (review B2; owner 14:59, 16:19, 18:04)
# ---------------------------------------------------------------------------


class Wire:
    """reading_hints.json on the wire for one browser context: the status each response was sent with
    (server side) and the bytes each transfer took (CDP Network.loadingFinished encodedDataLength)."""

    def __init__(self, context, monkeypatch) -> None:
        self.context = context
        self.statuses: list[int] = []
        self.transfers: list[int] = []
        send_response = serve_docs.DocsHandler.send_response

        def recorded(handler, code, message=None):
            if handler.path.split("?")[0] == HINTS_PATH:
                self.statuses.append(int(code))
            return send_response(handler, code, message)

        monkeypatch.setattr(serve_docs.DocsHandler, "send_response", recorded)

    def page(self):
        page = self.context.new_page()
        session = self.context.new_cdp_session(page)
        session.send("Network.enable")
        hints: set[str] = set()
        session.on("Network.responseReceived", lambda event: hints.add(event["requestId"])
                   if event["response"]["url"].split("?")[0].endswith(HINTS_PATH) else None)
        session.on("Network.loadingFinished", lambda event: self.transfers.append(int(event["encodedDataLength"]))
                   if event["requestId"] in hints else None)
        return page

    def visit(self, page, url: str) -> tuple[list[int], list[int]]:
        """Navigate and apply; the statuses and transfers this navigation added."""
        statuses, transfers = len(self.statuses), len(self.transfers)
        page.goto(url)
        page.wait_for_function(APPLIED)
        page.wait_for_timeout(200)
        return self.statuses[statuses:], self.transfers[transfers:]


def test_the_browser_revalidates_the_hints_and_downloads_them_only_when_changed(browser, tmp_path, monkeypatch):
    """First navigation 200 with the body; the next navigation, a second tab and a restarted server
    304 without it; a DOM update no request; a rewritten file 200 with the new content. On a 304 the
    bytes on the wire are fewer than the decoded resource (the headers only)."""
    root = _site(tmp_path)
    resource = root / LANG / "reading_hints.json"
    context = browser.new_context()
    wire = Wire(context, monkeypatch)
    with _serve(root, _config(tmp_path, True)) as base:
        port = int(base.rsplit(":", 1)[1])
        tab = wire.page()
        size = resource.stat().st_size
        statuses, transfers = wire.visit(tab, f"{base}/{LANG}/doc.html")
        assert statuses == [200] and transfers[0] > size
        statuses, transfers = wire.visit(tab, f"{base}/{LANG}/other.html")
        assert statuses == [304] and transfers[0] < size
        assert wire.visit(wire.page(), f"{base}/{LANG}/doc.html")[0] == [304]       # a second tab
        before = len(wire.statuses)
        tab.evaluate("ManualReadingHints.apply(document.getElementById('camera'))")
        tab.wait_for_timeout(200)
        assert len(wire.statuses) == before                                         # a DOM update
        data = _hints()
        del data["pages"]["doc.html"]["body"]["twice"]
        resource.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        statuses, transfers = wire.visit(tab, f"{base}/{LANG}/doc.html")
        assert statuses == [200] and transfers[0] > resource.stat().st_size
        assert "twice-1" not in _pill_texts(tab)                                    # the new content
    with _serve(root, _config(tmp_path, True), port) as base:                      # a restart
        assert wire.visit(tab, f"{base}/{LANG}/other.html")[0] == [304]
    context.close()
