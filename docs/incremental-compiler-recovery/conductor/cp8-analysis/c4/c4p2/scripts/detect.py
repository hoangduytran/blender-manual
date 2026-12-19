import sys, pathlib
W = "/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p2fix/wt"
sys.path.insert(0, W + "/tests/repeatable"); sys.path.insert(0, W + "/tools")
import test_reading_hints_browser as t
from playwright.sync_api import sync_playwright
tmp = pathlib.Path(sys.argv[1]); tmp.mkdir(parents=True, exist_ok=True)
root = t._site(tmp / "a")
with sync_playwright() as d:
    try:
        b = d.chromium.launch()
    except Exception:
        b = d.chromium.launch(executable_path=str(t._headless_shell(d.chromium.executable_path)))
    print(b.version)
    with t._serve(root, t._config(tmp / "c", False)) as base:
        page = b.new_page()
        page.goto(f"{base}/vi/doc.html?find-query=x#camera:~:text=Quan%20Tr%E1%BB%8Dng%20%5BImportant%5D")
        page.wait_for_timeout(500)
        print(page.evaluate("""() => ({href: location.href, hash: location.hash,
          nav: performance.getEntriesByType('navigation')[0].name,
          fd: typeof document.fragmentDirective, fdk: document.fragmentDirective && Object.getOwnPropertyNames(Object.getPrototypeOf(document.fragmentDirective)),
          tt: (()=>{try{return document.querySelector(':target-text')}catch(e){return String(e)}})(),
        })"""))
        # click via in-page link
        page.evaluate("""() => { const a = document.createElement('a'); a.href = 'doc.html#:~:text=Hi%E1%BB%83n%20Th%E1%BB%8B'; a.id='zz'; document.body.append(a); a.textContent='go'; }""")
        page.click("#zz"); page.wait_for_timeout(500)
        print(page.evaluate("() => [location.href, performance.getEntriesByType('navigation')[0].name]"))
    b.close()
