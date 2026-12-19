"""C4p-3: records.json from build B's environment, browse2.json views for tables2.py, and head-vs-new equality."""
import json, pickle, sys, collections
sys.path[:0] = [f"{sys.argv[1]}/build_files/extensions", f"{sys.argv[1]}/tools"]
B, browse, out = sys.argv[2], json.load(open(sys.argv[3])), sys.argv[4]
recs = {}
for lang in ("vi", "fr"):
    env = pickle.load(open(f"{B}/.doctrees/{lang}/environment.pickle", "rb"))
    recs[lang] = {"revision": env.repeatable_revision, "records": {
        doc: [{"tag": r.node_tagname, "msgid": r.msgid, "msgstr": r.msgstr} for r in rs]
        for doc, rs in env.repeatable_records.items()}}
json.dump(recs, open(f"{out}/records.json", "w"), ensure_ascii=False)
json.dump({page: {"today": row["today"], "new": row["new"], "stats": row["new_stats"], "apply_ms": None,
                  "nested": row["new_nested"]} for page, row in browse.items()},
          open(f"{out}/browse2.json", "w"), ensure_ascii=False)
# hostPath is compared separately: in build A a host inside a server marker span has that span in its path.
KEY = ("start", "group", "side", "hostTag", "hostClass", "region", "hostText")


def marker_free(path_a, path_b):
    """Whether *path_a* (build A) is *path_b* plus server-marker span segments only."""
    a, b = path_a.split(">"), path_b.split(">")
    while a != b and len(a) > len(b):
        extra = next((i for i, (x, y) in enumerate(zip(a, b + [None])) if x != y), None)
        if extra is None or not a[extra].startswith("span:"):
            return False
        del a[extra]
    return a == b
diff = collections.Counter(); total = collections.Counter(); examples = []
for page, row in browse.items():
    lang = page.split("/")[0]
    head = sorted(tuple(g[k] for k in KEY) for g in row["head"]); new = sorted(tuple(g[k] for k in KEY) for g in row["new"])
    total[lang + " head"] += len(head); total[lang + " new"] += len(new)
    if head != new:
        diff[lang] += 1; examples.append(page)
    hp = sorted((tuple(g[k] for k in KEY), g["hostPath"]) for g in row["head"])
    np_ = sorted((tuple(g[k] for k in KEY), g["hostPath"]) for g in row["new"])
    for (_, a), (_, b) in zip(hp, np_):
        if a != b:
            total[lang + " hostPath differs only by a marker span"] += marker_free(a, b)
            diff[lang + " hostPath other"] += not marker_free(a, b)
    if row["head_stats"] != row["new_stats"]:
        diff[lang + " stats"] += 1; examples.append(("stats", page, row["head_stats"], row["new_stats"]))
    total[lang + " nested"] += (row["head_nested"] or 0) + (row["new_nested"] or 0)
print("pills: HEAD JS on build A vs this change on build B (text offset, group, side, host tag/class/text, region; host path separately):")
print("  totals", dict(total)); print("  pages differing", dict(diff) or 0, examples[:10])
