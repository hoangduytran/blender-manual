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
STYLE = "document.addEventListener('DOMContentLoaded', () => { const s = document.createElement('style'); s.textContent = '::target-text { background-color: #ff00ff; } ' + window.EXTRA; document.head.append(s); });"
VARIANTS = {
 "as shipped": "",
 "pill inline": ".i18n-en-hint,.i18n-native-hint{display:inline !important}",
 "delim static font0": ".reading-hint-delimiter{position:static !important; width:auto !important; height:auto !important; clip-path:none !important; font-size:0 !important}",
 "delim static clip": ".reading-hint-delimiter{position:static !important; width:auto !important; height:auto !important;}",
 "both inline+font0": ".i18n-en-hint,.i18n-native-hint{display:inline !important} .reading-hint-delimiter{position:static !important; width:auto !important; height:auto !important; clip-path:none !important; font-size:0 !important}",
 "inline-flex?": ".i18n-en-hint,.i18n-native-hint{display:inline !important} .reading-hint-delimiter{position:static !important; display:inline-block !important; width:0 !important; height:auto !important; overflow:hidden !important; clip-path:none !important}",
}
q = lambda s: urllib.parse.quote(s, safe="")
with sync_playwright() as d:
    b = d.chromium.launch(executable_path=str(t._headless_shell(d.chromium.executable_path)))
    with t._serve(root, t._config(tmp / "c", True)) as base:
      for vname, extra in VARIANTS.items():
        res = []
        for frag in ("Quan Trọng [Important]", "Important", "Ghi Chú [Note] và Quan Trọng", "[Important]"):
            page = b.new_page(); page.add_init_script(f"window.EXTRA = {extra!r};"); page.add_init_script(STYLE)
            page.goto(f"{base}/vi/doc.html"); page.wait_for_function(t.APPLIED)
            page.evaluate("f => { const a = document.createElement('a'); a.id='go'; a.href='doc.html#:~:text=' + f; a.textContent='go'; document.body.prepend(a); }", q(frag))
            page.click("#go"); page.wait_for_timeout(300)
            res.append(magenta(page, "#h-multi"))
            if frag == "Important" : page.locator("#h-multi").screenshot(path=str(tmp / f"{vname}.png"))
            page.close()
        print(f"{vname:22}", res, flush=True)
    b.close()
