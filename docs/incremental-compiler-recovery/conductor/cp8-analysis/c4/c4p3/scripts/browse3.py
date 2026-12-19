"""C4p-3 browser equivalence (scratch only), on the Reduced Manual vi and fr, pilling enabled.

  old    build A (HEAD fee3681b8, server markers) + the pre-C4p-2 marker JS: what the server-side pills showed
  head   build A + HEAD's reading_hints.js (C4p-2 state, JSON pills, markers ignored)
  new    build B (this change, no markers) + this change's reading_hints.js
Usage: browse3.py BUILD_A BUILD_B HEAD_JS_DIR NEW_JS_DIR OUT.json
"""
import functools, json, pathlib, sys, threading
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from playwright.sync_api import sync_playwright

W = pathlib.Path(__file__).parent
A, B, HEAD_JS, NEW_JS, OUT = (pathlib.Path(arg) for arg in sys.argv[1:6])
EXE = "/Volumes/1TB_BK/mini_sequoia/Library/Caches/ms-playwright/chromium_headless_shell-1200/chrome-headless-shell-mac-arm64/chrome-headless-shell"


class H(SimpleHTTPRequestHandler):
    def log_message(self, *a): pass


def serve(root):
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(H, directory=str(root)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}"


base_a, base_b = serve(A), serve(B)
old_js, dump, newd = (W / "old_reading_hints.js").read_text(), (W / "dump.js").read_text(), (W / "newpills.js").read_text()


def js(body):
    return lambda route: route.fulfill(status=200, content_type="text/javascript", body=body)


def enabled_config(lang, root):
    data = json.loads((root / lang / "manual_config.json").read_text())
    data["config"]["pilling_repeatable"] = True
    return json.dumps(data)


res, errors = {}, []
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=EXE)
    c_old, c_head, c_new = browser.new_context(), browser.new_context(), browser.new_context()
    c_old.route("**/_static/js/reading_hints.js*", js(old_js))
    c_old.route("**/_static/js/manual_config.js*", js(""))
    for context, jsdir in ((c_head, HEAD_JS), (c_new, NEW_JS)):
        for name in ("reading_hints.js", "manual_config.js"):
            context.route(f"**/_static/js/{name}*", js((jsdir / name).read_text()))
    for context, root in ((c_head, A), (c_new, B)):
        for lang in ("vi", "fr"):
            context.route(f"**/{lang}/manual_config.json",
                          (lambda body: lambda route: route.fulfill(status=200, content_type="application/json",
                                                                    body=body))(enabled_config(lang, root)))
    pages = {name: context.new_page() for name, context in (("old", c_old), ("head", c_head), ("new", c_new))}
    for name in ("head", "new"):
        pages[name].on("pageerror", (lambda n: lambda e: errors.append(f"{n}: {e}"))(name))
    for lang in ("vi", "fr"):
        for f in sorted((B / lang).rglob("*.html")):
            rel = f.relative_to(B).as_posix()
            pages["old"].goto(f"{base_a}/{rel}", wait_until="load")
            pages["old"].add_script_tag(content=dump)
            row = {"today": pages["old"].evaluate("window.__c4p.pills()")}
            for name, base in (("head", base_a), ("new", base_b)):
                page = pages[name]
                page.goto(f"{base}/{rel}", wait_until="load")
                try:
                    page.wait_for_function("performance.getEntriesByName('reading-hints:apply').length > 0",
                                           timeout=5000)
                except Exception:
                    errors.append(f"no apply ({name}): {rel}")
                page.add_script_tag(content=newd)
                row[name] = page.evaluate("window.__c4p2.pills()")
                row[name + "_stats"] = page.evaluate("window.ManualReadingHints ? ManualReadingHints.stats : null")
                row[name + "_nested"] = page.evaluate(
                    "document.querySelectorAll('[data-reading-hint-styled] [data-reading-hint-styled]').length")
            res[rel] = row
    browser.close()
OUT.write_text(json.dumps(res, ensure_ascii=False))
print(len(res), "pages; notes:", errors)
