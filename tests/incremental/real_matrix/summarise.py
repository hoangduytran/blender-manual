"""results.jsonl -> Markdown tables for the A3 report.

usage: summarise.py <a3 run dir>

Sphinx's own counts ("N added, M changed, K removed") come from each build's
log (logs/<tag>_<chain>_<lang>.log), so rows recorded before the driver's
parser was fixed are filled in too.

Timing class (10 CPUs; the 1-minute load average includes the matrix's own
previous build, so it is a coarse signal):
  unsuitable    another sphinx-build outside the matrix ran during the build
  contended     no foreign build, load before > 5
  uncontended   no foreign build, load before <= 5
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

RUN = Path(sys.argv[1])
ENV_RE = re.compile(r"(\d+) added, (\d+) changed, (\d+) removed")
rows = [json.loads(line) for line in (RUN / "results.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]


def tag(step) -> str:
    return f"s{step:02d}" if isinstance(step, int) else f"s{step}"


def log_counts(row: dict) -> tuple[int, int, int] | None:
    if row["step"] == "repeat":
        return None
    log = RUN / "logs" / f"{tag(row['step'])}_{row['chain']}_{row['lang']}.log"
    if not log.is_file():
        return None
    found = ENV_RE.findall(log.read_text(encoding="utf-8", errors="replace"))
    return tuple(map(int, found[-1])) if found else None


def timing_class(row: dict) -> str:
    if row.get("foreign_sphinx_builds"):
        return "unsuitable"
    load = row.get("load_before")
    if load is None:
        return "–"
    return "contended" if load > 5 else "uncontended"


def cell(v):
    return "–" if v is None else str(v)


def tier(r):
    t = r.get("tier", "") or ""
    for key in ("tier 1", "tier 2", "tier 3", "partial", "tier 4"):
        if key in t:
            return key
    return "server path" if r.get("live") else "–"


print("| step | case | chain | lang | ok | s | timing | clean s | MO tier | MO written | Sphinx re-read (+added) / removed "
      "| doctrees reused | HTML written | HTML changed | written, same bytes | HTML removed | nav rewrite | assets relinked "
      "| differ vs clean | only chain / only clean | resources (chain) |")
print("|" + "---|" * 21)
for r in rows:
    if r["step"] == "repeat":
        continue
    counts = log_counts(r)
    reread = f"{counts[0] + counts[1]} (+{counts[0]}) / {counts[2]}" if counts else "–"
    e = r.get("equivalence", {})
    res = r.get("resources", {}).get("chain", {})
    print("| " + " | ".join(map(cell, [
        r["step"], r["case"], r["chain"], r["lang"], "yes" if r.get("ok") else "**NO**", r.get("seconds"),
        timing_class(r), r.get("full_build_seconds"), tier(r) if r["lang"] == "vi" else "–", r.get("mo_written"),
        reread, r.get("doctrees_reused"), r.get("html_written"), r.get("html_content_changed"),
        r.get("html_written_same_bytes"), len(r.get("html_removed") or []) or None,
        "yes" if r.get("navigation_rewrite_all") else "", r.get("assets_copied_or_relinked"),
        e.get("html_differ"), f"{len(e.get('only_chain', []))} / {len(e.get('only_ref', []))}",
        (f"{res.get('resolved')}/{res.get('references')} {res.get('counts') or 'clean'}" if res else None)])) + " |")

print("\n### Differences, removed pages and assets\n")
for r in rows:
    e = r.get("equivalence", {})
    if e.get("html_differ") or e.get("only_chain") or e.get("only_ref") or r.get("assets") or r.get("html_removed"):
        print(f"- step {r['step']} {r['chain']}/{r['lang']}: differ={e.get('html_differ')} {e.get('differ', [])[:5]} "
              f"only_chain={e.get('only_chain')} only_ref={e.get('only_ref')} removed={r.get('html_removed')} "
              f"deleted_by_rule={r.get('deleted_pages_removed')} assets={r.get('assets')}")

print("\n### Resource references, chain vs clean (reference by reference)\n")
for r in rows:
    if "resources" in r:
        c = r["resources"]
        print(f"- step {r['step']} {r['chain']}/{r['lang']}: chain {c['chain']['counts'] or 'no findings'} "
              f"({c['chain']['resolved']}/{c['chain']['references']}), clean {c['ref']['counts'] or 'no findings'} "
              f"({c['ref']['resolved']}/{c['ref']['references']}), differ [only chain, only clean, other bytes] "
              f"{c['compare']['counts']}")

print("\n### Server path (cases 13, 14)\n")
for r in rows:
    if r.get("live"):
        live = r["live"]
        print(f"- step {r['step']} chain {r['chain']}: results={live.get('results')} total={live.get('seconds')}s "
              f"error={live.get('error')}")
        for t, what in live.get("timeline", []):
            print(f"  - {t}s {what}")

print("\n### Repeats (chain N, vi)\n")
for r in rows:
    if r["step"] == "repeat":
        print(f"- {r['case']}: {r['seconds']} s ({timing_class(r)}, load {r.get('load_before')}), "
              f"tier: {(r.get('tier') or '')[:70]}, HTML written {r.get('html_written')}, "
              f"changed {r.get('html_content_changed')}, re-read {r.get('sphinx_reread')}")
