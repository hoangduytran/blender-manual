"""Reviewer's own A/B comparison of the Reduced Manual builds (C4p-3 review)."""
import re
import sys
from pathlib import Path

A, B = Path(sys.argv[1]), Path(sys.argv[2])
TAG = re.compile(r'<span\b[^>]*>|</span>')
JSV = re.compile(r'(reading_hints\.js)\?v=[0-9a-f]+')


def unwrap(html):
    """Drop every <span data-reading-hint...> and its matching </span>; count them."""
    out, stack, last, n = [], [], 0, 0
    for m in TAG.finditer(html):
        tok = m.group(0)
        out.append(html[last:m.start()])
        last = m.end()
        if tok.startswith('</'):
            marker = stack.pop()
            if not marker:
                out.append(tok)
        else:
            marker = 'data-reading-hint=' in tok
            stack.append(marker)
            n += marker
            if not marker:
                out.append(tok)
    out.append(html[last:])
    assert not stack
    return ''.join(out), n


for lang in ('en', 'vi', 'fr'):
    pages = sorted(p.relative_to(A / lang) for p in (A / lang).rglob('*.html'))
    pages_b = sorted(p.relative_to(B / lang) for p in (B / lang).rglob('*.html'))
    assert pages == pages_b, (lang, set(pages) ^ set(pages_b))
    raw_equal = js_only = markers = 0
    bad = []
    for rel in pages:
        a = (A / lang / rel).read_text(encoding='utf-8')
        b = (B / lang / rel).read_text(encoding='utf-8')
        if a == b:
            raw_equal += 1
            continue
        a2, n = unwrap(JSV.sub(r'\1', a))
        b2, nb = unwrap(JSV.sub(r'\1', b))
        assert nb == 0
        markers += n
        if a2 == b2:
            js_only += n == 0
        else:
            bad.append(str(rel))
    rh = (A / lang / 'reading_hints.json'), (B / lang / 'reading_hints.json')
    rh_eq = (rh[0].read_bytes() == rh[1].read_bytes()) if rh[0].exists() else (not rh[1].exists(), 'absent')
    print(f'{lang}: pages={len(pages)} raw-equal={raw_equal} equal-after-normalisation={len(pages) - raw_equal - len(bad)} '
          f'(js-checksum-only={js_only}) markers-unwrapped={markers} DIFFERENT={bad} reading_hints.json-equal={rh_eq}')
