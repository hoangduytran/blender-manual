import sys, pathlib, io, urllib.parse
W = "/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p2fix/wt"
sys.path.insert(0, W + "/tests/repeatable"); sys.path.insert(0, W + "/tools")
import test_reading_hints_browser as t
from playwright.sync_api import sync_playwright
from PIL import Image
tmp = pathlib.Path(sys.argv[1]); tmp.mkdir(parents=True, exist_ok=True)
root = t._site(tmp / "a")
def magenta(page, sel):
    im = Image.open(io.BytesIO(page.locator(sel).screenshot())).convert("RGB")
    return sum(1 for r,g,b in im.get_flattened_data() if r > 200 and g < 80 and b > 200)
STYLE = "document.addEventListener('DOMContentLoaded', () => { const s = document.createElement('style'); s.textContent = '::target-text { background-color: #ff00ff; }'; document.head.append(s); });"
OPS = {
 "none": "",
 "wrap outside match, same node": "const n=E.firstChild; const r=new Range(); r.setStart(n,11); r.setEnd(n,22); r.surroundContents(document.createElement('b'));",
 "split outside match": "E.firstChild.splitText(11);",
 "split inside match": "E.firstChild.splitText(4);",
 "wrap other element": "const n=document.getElementById('h-rubric').firstChild; const r=new Range(); r.setStart(n,0); r.setEnd(n,3); r.surroundContents(document.createElement('b'));",
 "insert element sibling": "E.append(document.createElement('span'));",
 "insertData outside match": "E.firstChild.appendData('!');",
 "wrap the whole node (no split)": "const n=E.firstChild; const b=document.createElement('b'); n.before(b); b.append(n);",
 "wrap inside match": "const n=E.firstChild; const r=new Range(); r.setStart(n,5); r.setEnd(n,10); r.surroundContents(document.createElement('b'));",
}
with sync_playwright() as d:
    b = d.chromium.launch(executable_path=str(t._headless_shell(d.chromium.executable_path)))
    with t._serve(root, t._config(tmp / "c", False)) as base:
        for frag in ("Quan Trọng", "Quan Trọng [Important]"):
            for name, op in OPS.items():
                page = b.new_page(); page.add_init_script(STYLE)
                page.goto(f"{base}/vi/doc.html#:~:text=" + urllib.parse.quote(frag, safe=""))
                page.wait_for_timeout(300)
                before = magenta(page, "#h-strong")
                page.evaluate("() => { const E = document.getElementById('h-strong'); " + op + " }")
                page.wait_for_timeout(300)
                print(f"{frag!r:28} {name:34} before={before:5} after={magenta(page, '#h-strong'):5}", flush=True)
                page.close()
    b.close()
