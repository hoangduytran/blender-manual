"""Exact, counted text replacement: rep.py FILE SPEC.py, where SPEC defines PAIRS = [(old, new), ...]."""
import sys, runpy
from pathlib import Path
path = Path(sys.argv[1]); pairs = runpy.run_path(sys.argv[2])["PAIRS"]
s = path.read_text()
for old, new in pairs:
    n = s.count(old)
    if n != 1:
        sys.exit(f"{path}: {n} matches for {old[:80]!r}")
    s = s.replace(old, new)
path.write_text(s)
print(path, len(pairs), "replacements")
