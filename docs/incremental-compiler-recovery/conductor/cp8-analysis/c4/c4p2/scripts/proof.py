"""Can any DOM approach isolate a substring of a highlighted text node and keep Chromium's
text-fragment highlight on every part? Pills off; the page styles ::target-text magenta.
Match: "Quan Trọng [Important]" = the whole text node of #h-strong. Each approach isolates
"[Important]" (offsets 11..22) in its own span; we measure the painted pixels of each part."""
import sys, pathlib, io, urllib.parse
R = sys.argv[2]
sys.path.insert(0, R + "/tests/repeatable"); sys.path.insert(0, R + "/tools")
import test_reading_hints_browser as t
from playwright.sync_api import sync_playwright
from PIL import Image
tmp = pathlib.Path(sys.argv[1]); tmp.mkdir(parents=True, exist_ok=True)
root = t._site(tmp / "a")
def painted(page, sel):
    data = Image.open(io.BytesIO(page.locator(sel).screenshot())).convert("RGB").tobytes()
    return sum(1 for i in range(0, len(data), 3) if data[i] > 200 and data[i+1] < 80 and data[i+2] > 200)
PRE = "const n = document.getElementById('h-strong').firstChild; const s = Object.assign(document.createElement('span'), {id: 'iso'});"
APPROACHES = {
 "none (control)": "",
 "move the whole node into a span (no split; isolates nothing)": PRE + "n.before(s); s.append(n); s.id='whole';",
 "Range.surroundContents (clones the substring)": PRE + "const r = new Range(); r.setStart(n, 11); r.setEnd(n, 22); r.surroundContents(s);",
 "splitText twice, move the middle node": PRE + "n.splitText(22); const m = n.splitText(11); m.before(s); s.append(m);",
 "keep the original as the middle: new head node + deleteData": PRE + "n.splitText(22); const head = document.createTextNode(n.data.slice(0, 11)); n.before(head); n.deleteData(0, 11); n.before(s); s.append(n);",
 "Range.extractContents + insert": PRE + "const r = new Range(); r.setStart(n, 11); r.setEnd(n, 22); s.append(r.extractContents()); r.insertNode(s);",
 "Text.replaceData in place (no split; isolates nothing)": PRE + "n.replaceData(0, n.length, n.data);",
}
with sync_playwright() as d:
    b = d.chromium.launch(executable_path=str(t._headless_shell(d.chromium.executable_path)))
    print("browser", b.version)
    with t._serve(root, t._config(tmp / "c", False)) as base:
        for name, op in APPROACHES.items():
            page = b.new_page()
            page.goto(f"{base}/vi/doc.html#:~:text=" + urllib.parse.quote("Quan Trọng [Important]", safe=""))
            for _ in range(50):
                if painted(page, "#h-strong"): break
                page.wait_for_timeout(100)
            before = painted(page, "#h-strong")
            page.evaluate("() => {" + op + "}"); page.wait_for_timeout(300)
            iso = painted(page, "#iso") if page.locator("#iso").count() else None
            print(f"{name:66} whole match before={before:5} after={painted(page, '#h-strong'):5} isolated part={iso}", flush=True)
            page.close()
    b.close()
