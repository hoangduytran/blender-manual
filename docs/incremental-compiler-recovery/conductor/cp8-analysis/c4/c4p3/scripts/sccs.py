import sys
from pathlib import Path
sys.path.insert(0, "tests/architecture")
import test_architecture as t
for label, root in (("before (HEAD tree)", Path(sys.argv[1])), ("after (working tree)", t.ROOT)):
    g = t.build_graph(root)
    pairs = {(e.src, e.dst) for e in g.edges}
    sccs = [s for s in t.strongly_connected(pairs) if len(s) > 1]
    print(label, "modules", len(g.modules), "edges", len(pairs), "SCC sizes", sorted(len(s) for s in sccs),
          "| edges to ext.reading_hint_metadata:", sum(1 for p in pairs if p[1] == "ext.reading_hint_metadata"))
