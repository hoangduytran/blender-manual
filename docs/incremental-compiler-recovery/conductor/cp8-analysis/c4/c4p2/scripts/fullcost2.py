"""C4p-2 review fix: browser cost of the Full Manual vi reading_hints.json (2,163,120 bytes, derived
read-only earlier from the production pickle; no Full Manual build) after the B2 caching fix, served
with Reduced Manual vi pages through the real DocsHandler. Scratch only.

Per navigation, separately: transfer (server status; CDP encodedDataLength = bytes on the wire;
Resource Timing decodedBodySize and fetch duration), JSON parse and lookup construction (the script's
own measures), and the apply measure split in two:
- "rescan": a second apply() on the already pilled page: the host query, each host's shown text and the
  innermost grouping (hostsByText), then pill() returns early because the host holds a styled span.
  It leaves out the per-host verification (isRepeat: shown text and offsets again, textParts, rangeFor,
  the protected check) and the wrapping.
- "first_apply_less_rescan": the first apply() less that rescan, i.e. per-host verification plus
  wrapping/styling. It is an upper bound on styling, not styling alone (review-c4p2 fix verification).
"""
import json, shutil, sys, pathlib
R = "/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual"
S = pathlib.Path("/private/tmp/claude-501/s/796286061145/scratchpad/cp8")
sys.path.insert(0, R + "/tests/repeatable"); sys.path.insert(0, R + "/tools")
import test_reading_hints_browser as t, serve_docs
from livehtml import reload_response
TAG = sys.argv[1] if len(sys.argv) > 1 else "after_b2"
if TAG == "before_b2":      # the response as a986a089f sent it: HTTP/1.0, no Connection header (control)
    plain = lambda handler, status: handler.send_response(status)
    reload_response.send_revalidatable_status = plain
    serve_docs.send_revalidatable_status = plain
from playwright.sync_api import sync_playwright
HINTS = S / "c4p1/work/full_vi_reading_hints.json"
root = S / "c4p2fix/fullcost/site"
if root.exists():
    shutil.move(str(root), str(S / "c4p2fix/trash" / f"site-{id(root)}"))
shutil.copytree(S / "c4p2/rm/build/tests/vi", root / "vi")
for js in ("reading_hints.js", "manual_config.js"):
    shutil.copy(f"{R}/build_files/theme/js/{js}", root / "vi/_static/js" / js)
shutil.copy(f"{R}/build_files/theme/css/theme_overrides.css", root / "vi/_static/css/theme_overrides.css")
shutil.copy(HINTS, root / "vi/reading_hints.json")
PAGES = ["glossary/index.html", "addons/scene_gltf2.html", "addons/node_wrangler.html",
         "addons/rigify/rig_features.html", "files/linked_libraries/library_overrides.html", "index.html"]
statuses = []
send_response = serve_docs.DocsHandler.send_response
def recorded(handler, code, message=None):
    if handler.path.split("?")[0].endswith("/reading_hints.json"): statuses.append(int(code))
    return send_response(handler, code, message)
serve_docs.DocsHandler.send_response = recorded
ONE = """() => { const m = name => performance.getEntriesByType('measure').filter(x => x.name === 'reading-hints:' + name).map(x => x.duration);
    const r = performance.getEntriesByType('resource').find(x => x.name.endsWith('/reading_hints.json'));
    const t0 = performance.now(); ManualReadingHints.apply(); const scan = performance.now() - t0;
    const apply = m('apply')[0];
    return {parse: m('parse')[0], lookup: m('lookup')[0], apply, rescan: scan, first_apply_less_rescan: apply - scan,
            fetch_ms: r.responseEnd - r.startTime, decoded: r.decodedBodySize, transfer_rt: r.transferSize,
            ready_ms: performance.getEntriesByName('reading-hints:apply')[0].startTime + apply}; }"""
def pct(xs, p):
    xs = sorted(xs); return xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))]
def summary(xs):
    return {"n": len(xs), "p50": round(pct(xs, 50), 2), "p90": round(pct(xs, 90), 2), "max": round(max(xs), 2)} if xs else {"n": 0}
out = {"hints_bytes": HINTS.stat().st_size}
log = []
with sync_playwright() as d:
    b = d.chromium.launch(executable_path=str(t._headless_shell(d.chromium.executable_path)))
    with t._serve(root, t._config(S / "c4p2fix/fullcost/cfg", True)) as base:
        for mode in ("cold", "navigation"):
            rows = []; ctx = None
            for rep in range(5):
                for key in PAGES:
                    if ctx is None or mode == "cold":
                        if ctx: ctx.close()
                        ctx = b.new_context()
                        page = ctx.new_page(); cdp = ctx.new_cdp_session(page); cdp.send("Network.enable")
                        ids, wire = set(), []
                        cdp.on("Network.responseReceived", lambda e, ids=ids: ids.add(e["requestId"]) if e["response"]["url"].endswith("/reading_hints.json") else None)
                        cdp.on("Network.loadingFinished", lambda e, ids=ids, wire=wire: wire.append(int(e["encodedDataLength"])) if e["requestId"] in ids else None)
                    n = len(statuses); w = len(wire)
                    page.goto(f"{base}/vi/{key}"); page.wait_for_function(t.APPLIED, timeout=30000); page.wait_for_timeout(50)
                    row = page.evaluate(ONE); row["status"] = statuses[n:]; row["wire"] = wire[w:]; row["page"] = key
                    rows.append(row)
                    log.append({"mode": mode, "rep": rep, "page": key, "server_status": row["status"], "cdp_encodedDataLength": row["wire"], "decodedBodySize": row["decoded"], "fetch_ms": round(row["fetch_ms"], 2)})
            ctx.close()
            first = [r for r in rows if r["status"] == [200]]; later = [r for r in rows if r["status"] == [304]]
            out[mode] = {"server_statuses": {str(s): sum(r["status"] == [s] for r in rows) for s in (200, 304)},
                         "wire_bytes_200": summary([r["wire"][0] for r in first if r["wire"]]),
                         "wire_bytes_304": summary([r["wire"][0] for r in later if r["wire"]]),
                         "decoded_bytes": summary([r["decoded"] for r in rows]),
                         **{k: summary([r[k] for r in rows]) for k in ("fetch_ms", "parse", "lookup", "rescan", "first_apply_less_rescan", "apply", "ready_ms")},
                         "fetch_ms_200": summary([r["fetch_ms"] for r in first]), "fetch_ms_304": summary([r["fetch_ms"] for r in later])}
        ctx = b.new_context(); page = ctx.new_page()
        page.goto(f"{base}/vi/glossary/index.html"); page.wait_for_function(t.APPLIED)
        n = len(statuses)
        times = page.evaluate("""() => { const out = [];
            for (const old of [...document.querySelectorAll('article[role=main] p')].slice(0, 200)) {
                const node = document.createElement('p'); node.textContent = old.textContent; old.replaceWith(node);
                const t0 = performance.now(); ManualReadingHints.apply(node); out.push(performance.now() - t0); } return out; }""")
        out["dom_update_apply_ms_per_paragraph"] = summary(times); out["dom_update_hint_requests"] = len(statuses) - n
        ctx.close()
    b.close()
(S / f"c4p2fix/fullcost_{TAG}.json").write_text(json.dumps(out, indent=1))
(S / f"c4p2fix/network_log_{TAG}.json").write_text(json.dumps(log, indent=1))
print(json.dumps(out, indent=1))
