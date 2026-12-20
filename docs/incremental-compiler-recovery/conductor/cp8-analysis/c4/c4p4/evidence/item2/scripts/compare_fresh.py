#!/usr/bin/env python3
"""Compare the upgraded/rolled-forward copy's published HTML with a fresh build of the same commit; scan for stale markers.

Usage: compare_fresh.py UPGRADED_ROOT FRESH_ROOT   (build/tests of each copy). Read-only.
Normalises only the copy-specific absolute path (the two copies live in different directories).
"""
import re, sys
from pathlib import Path

a, b = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
MARKERS = (b'data-reading-hint=', b'manual_reading_hint', b'data-reading-hint-offset', b'class="i18n-en-hint',
           b'class="i18n-native-hint')
BARE = re.compile(rb'<span>')
for lang in ('en', 'vi', 'fr'):
    pages = sorted(p.relative_to(a / lang) for p in (a / lang).rglob('*.html'))
    fresh = sorted(p.relative_to(b / lang) for p in (b / lang).rglob('*.html'))
    same = diff = 0
    diffs = []
    for rel in pages:
        x = (a / lang / rel).read_bytes().replace(str(a.parents[1]).encode(), b'@')
        y = (b / lang / rel).read_bytes().replace(str(b.parents[1]).encode(), b'@') if (b / lang / rel).is_file() else None
        if x == y:
            same += 1
        else:
            diff += 1
            diffs.append(str(rel))
    marker_hits = {m.decode(): sum((a / lang / r).read_bytes().count(m) for r in pages) for m in MARKERS}
    bare = sum(len(BARE.findall((a / lang / r).read_bytes())) for r in pages)
    bare_fresh = sum(len(BARE.findall((b / lang / r).read_bytes())) for r in fresh)
    doctree_hits = sum(p.read_bytes().count(b'manual_reading_hint') for p in (a / '.doctrees' / lang).rglob('*') if p.is_file())
    hints = [(a / lang / 'reading_hints.json'), (b / lang / 'reading_hints.json')]
    hints_equal = all(h.is_file() for h in hints) and hints[0].read_bytes() == hints[1].read_bytes()
    print(f'{lang}: pages {len(pages)} (fresh {len(fresh)}); identical {same}; different {diff} {diffs[:5]}; '
          f'markers {marker_hits}; bare <span> upgraded {bare} fresh {bare_fresh}; doctree manual_reading_hint {doctree_hits}; '
          f'reading_hints.json identical: {hints_equal if lang != "en" else "n/a"}')
