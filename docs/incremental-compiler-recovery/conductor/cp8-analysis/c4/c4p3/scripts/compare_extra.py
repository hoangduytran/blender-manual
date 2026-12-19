"""C4p-3: the remaining non-HTML differences, explained (searchindex.pkl.gz envversion; records unchanged)."""
import gzip, pickle, sys
sys.path[:0] = [f"{sys.argv[1]}/build_files/extensions", f"{sys.argv[1]}/tools"]
A, B = sys.argv[2], sys.argv[3]
a = pickle.loads(gzip.decompress(open(f"{A}/build/tests/en/searchindex.pkl.gz", "rb").read()))
b = pickle.loads(gzip.decompress(open(f"{B}/build/tests/en/searchindex.pkl.gz", "rb").read()))
def walk(x, y, path=""):
    if type(x) is not type(y): print("type", path); return
    if isinstance(x, dict):
        for k in x.keys() | y.keys():
            if k not in x or k not in y: print("key", path, k)
            else: walk(x[k], y[k], f"{path}/{k}")
    elif x != y: print("differs", path, repr(x)[:120], repr(y)[:120])
walk(a, b)
for lang in ("vi", "fr"):
    ea = pickle.load(open(f"{A}/build/tests/.doctrees/{lang}/environment.pickle", "rb"))
    eb = pickle.load(open(f"{B}/build/tests/.doctrees/{lang}/environment.pickle", "rb"))
    print(lang, "records equal:", ea.repeatable_records == eb.repeatable_records,
          "docs", len(ea.repeatable_records), "records", sum(map(len, ea.repeatable_records.values())),
          "| reading_hints digest equal:", ea.repeatable_reading_hints == eb.repeatable_reading_hints,
          "| env versions", ea.version.get("repeatable_builder"), eb.version.get("repeatable_builder"))
    marked = sum(1 for d in ea.tocs.values() for n in d.findall() if "manual_reading_hint" in getattr(n, "attributes", {}))
    marked_b = sum(1 for d in eb.tocs.values() for n in d.findall() if "manual_reading_hint" in getattr(n, "attributes", {}))
    print(lang, "env.tocs marker inlines: A", marked, "B", marked_b)
print("en searchindex.pkl.gz: lengths", len(a), len(b), "| same multiset:", sorted(map(repr, a)) == sorted(map(repr, b)))
def key(r):
    return (r.msgid, r.msgstr, r.msgctxt, sorted(zip(r.locations, r.html_pages, r.section_keys)), r.flags)
print("en searchindex.pkl.gz equal with each record's locations order ignored (parallel read order):",
      sorted(map(repr, map(key, a))) == sorted(map(repr, map(key, b))))
