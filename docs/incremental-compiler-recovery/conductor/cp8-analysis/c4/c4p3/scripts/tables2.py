"""C4p-2 tables: today's pills (HEAD JS + server markers) vs new JSON pills on the same build (scratch only).

Classification by recorded provenance (review-c4p2 S1): a pill is a "record node" only when its host
element is of an HTML type that renders the record's RepeatableTag (reading_hints.js HOSTS) and a record
of that tag on the same document has that text. Identical text in another element type is not
provenance. (records.json carries no section ids, so the section is not compared.)"""
import collections, json, sys, statistics
W, R = sys.argv[1], sys.argv[2]
sys.path.insert(0, f"{R}/build_files/extensions"); sys.path.insert(0, f"{R}/tools")
from repeatable_extract import normalized
b = json.load(open(f"{W}/browse2.json")); recs = json.load(open(f"{W}/records.json"))
SPECIAL = ("genindex.html", "search.html", "404.html")
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6", "caption"}
TITLE_CLASSES = {"admonition-title", "topic-title", "sidebar-title"}


def host_tags(tag, classes):
    """The RepeatableTags an element of HTML *tag* with *classes* can render (reading_hints.js HOSTS)."""
    found = set()
    if tag in HEADINGS or (tag == "p" and classes & TITLE_CLASSES): found.add("title")
    if tag == "p" and "rubric" in classes: found.add("rubric")
    if tag == "dt": found |= {"term", "field_name"}     # the parent list's class is not recorded
    if tag == "span" and "caption-text" in classes: found.add("caption")
    found |= {"em": {"emphasis"}, "strong": {"strong"}, "span": {"inline"}, "a": {"reference"}}.get(tag, set())
    return found
out = {}
for lang in ("vi", "fr"):
    tr = collections.defaultdict(set); en = collections.defaultdict(set)     # doc -> {(tag, text)}
    for doc, rs in recs[lang]["records"].items():
        for r in rs: (tr if r["msgstr"] else en)[doc].add((r["tag"], normalized(r["msgstr"] or r["msgid"])))
    def cat(page, g, text):
        doc = page.split("/", 1)[1][:-5]
        if page.endswith(SPECIAL) and g["region"] == "chrome": return "chrome navigation (special page)"
        if g["region"] == "chrome": return "chrome navigation"
        if page.endswith("genindex.html"): return "genindex entry"
        kinds = host_tags(g["hostTag"], set(g.get("hostClass", "").split()))
        if any((kind, text) in tr[doc] for kind in kinds): return "record node (translated)"
        if any((kind, text) in en[doc] for kind in kinds): return "record node (msgstr empty: English text)"
        if g["hostTag"] == "a": return "body navigation reference"
        if g["hostTag"] == "span" and g["hostPath"].split(">")[-2:-1] and "a:" in g["hostPath"].split(">")[-2]: return "cross-reference span in body"
        if g["hostTag"] == "p": return "non-record short paragraph"
        return f"non-record other ({g['hostTag']})"
    today, new = {}, {}
    for page, d in b.items():
        if not page.startswith(lang + "/"): continue
        for g in d["today"]["groups"]:
            if g["styled"]: today[f"{page}|{g['start']}|{g['group']}|{g['side']}"] = cat(page, g, normalized(g["markerText"]))
        for g in d["new"]:
            new[f"{page}|{g['start']}|{g['group']}|{g['side']}"] = cat(page, g, normalized(g["hostText"]))
    tab = collections.defaultdict(collections.Counter); ex = collections.defaultdict(list)
    for k, c in today.items():
        tab[c]["today"] += 1
        if k in new: tab[c]["kept"] += 1
        else:
            tab[c]["lost"] += 1
            if len(ex["lost: " + c]) < 6: ex["lost: " + c].append(k)
    for k, c in new.items():
        if k not in today:
            tab[c]["gained"] += 1
            if len(ex["gained: " + c]) < 6: ex["gained: " + c].append(k)
    stats = collections.Counter(); applies = []; nested = 0
    for page, d in b.items():
        if page.startswith(lang + "/"):
            if d["stats"]: stats.update(d["stats"])
            if d["apply_ms"] is not None: applies.append(d["apply_ms"])
            nested += d["nested"]
    print(f"\n== {lang}: today={len(today)} new={len(new)}  stats={dict(stats)} nested={nested}")
    print(f"   {'category':45s} today  kept  lost gained")
    T = collections.Counter()
    for c, r in sorted(tab.items()):
        print(f"   {c:45s} {r['today']:5d} {r['kept']:5d} {r['lost']:5d} {r['gained']:6d}"); T.update(r)
    print(f"   {'TOTAL':45s} {T['today']:5d} {T['kept']:5d} {T['lost']:5d} {T['gained']:6d}")
    a = sorted(applies)
    if a: print(f"   apply() at load, per page: n={len(a)} median={statistics.median(a):.1f} ms p90={a[int(0.9*(len(a)-1))]:.1f} max={a[-1]:.1f}")
    for c, xs in sorted(ex.items()):
        print("  ##", c)
        for x in xs: print("     ", x)
    out[lang] = {"table": {c: dict(r) for c, r in tab.items()}, "examples": ex, "stats": dict(stats)}
json.dump(out, open(f"{W}/tables2.json", "w"), ensure_ascii=False, indent=1)
