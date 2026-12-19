"""C4p-3 output equivalence: build A (HEAD fee3681b8) vs build B (this change), every output file.

Usage: compare_html.py A_BUILD_ROOT B_BUILD_ROOT  (each = <copy>/build/tests)
HTML files that differ are compared again after unwrapping A's server-side markers
(<span data-reading-hint=...>...</span>, the only markup C4p-3 retires). Reports per language.
"""
import hashlib, re, sys
from collections import Counter
from pathlib import Path

A, B = Path(sys.argv[1]), Path(sys.argv[2])
TAG = re.compile(r"<span\b[^>]*>|</span>")
MARKER = re.compile(r'^<span data-reading-hint="')
SKIP_DIRS = {".doctrees", ".i18n_shards", ".translation_cache"}
# reading_hints.js changed (legacyMarker retired), so Sphinx's cache-busting checksum differs.
JS_CHECKSUM = re.compile(rb"(_static/js/reading_hints\.js)\?v=[0-9a-f]{8}")


def busted(data: bytes) -> bytes:
    return JS_CHECKSUM.sub(rb"\1?v=XXXXXXXX", data)


def unwrap_markers(html: str) -> tuple[str, int]:
    out, stack, pos, count = [], [], 0, 0
    for match in TAG.finditer(html):
        out.append(html[pos:match.start()])
        tag = match.group(0)
        if tag == "</span>":
            is_marker = stack.pop() if stack else False
            if not is_marker:
                out.append(tag)
        else:
            is_marker = bool(MARKER.match(tag))
            stack.append(is_marker)
            count += is_marker
            if not is_marker:
                out.append(tag)
        pos = match.end()
    out.append(html[pos:])
    return "".join(out), count


def files(root: Path):
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if rel.parts[0] in SKIP_DIRS or path.is_dir():
            continue
        yield rel.as_posix(), path


report = {}
for lang in ("en", "vi", "fr"):
    a = dict(files(A / lang)); b = dict(files(B / lang))
    row = Counter(); notes = []
    for rel in sorted(a.keys() | b.keys()):
        if rel not in a or rel not in b:
            row["only in " + ("A" if rel in a else "B")] += 1; notes.append(("only", rel)); continue
        pa, pb = a[rel], b[rel]
        if pa.is_symlink() or pb.is_symlink():
            same = pa.is_symlink() == pb.is_symlink() and (not pa.is_symlink() or (pa.readlink().name == pb.readlink().name))
            row["symlink same" if same else "symlink differs"] += 1; continue
        da, db = pa.read_bytes(), pb.read_bytes()
        if da == db:
            row["identical"] += 1; continue
        if rel.endswith(".html"):
            row["js checksum lines"] += len(JS_CHECKSUM.findall(da))
            da, db = busted(da), busted(db)
        if da == db:
            row["equal but the reading_hints.js checksum"] += 1; continue
        if rel.endswith(".html"):
            stripped, n = unwrap_markers(da.decode("utf-8"))
            row["markers unwrapped in A"] += n
            if stripped.encode("utf-8") == db:
                row["html equal after unwrapping markers"] += 1; continue
        row["DIFFER"] += 1; notes.append(("differ", rel))
    report[lang] = (row, notes)
    print(f"== {lang}: " + ", ".join(f"{k} {v}" for k, v in sorted(row.items())))
    for kind, rel in notes[:40]:
        print(f"   {kind}: {rel}")
