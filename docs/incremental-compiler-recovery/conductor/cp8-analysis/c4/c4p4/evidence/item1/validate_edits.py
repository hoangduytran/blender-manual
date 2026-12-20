#!/usr/bin/env python3
"""C4p-4 item 1 (b): check that each workload edit would still trip the retired gate at fee3681b8.

For each workload entry, the occurrence node of the base build's doctree is copied,
its marker inlines unwrapped, the token inserted before the last bracket of its
last Text descendant holding one, and fee3681b8's gains_reading_hint() asked.
Also asks it of the unedited node. Read-only.

Usage: validate_edits.py BASETREE BASECHECKOUT workloads_gate.json
"""
import json, pickle, re, sys
from pathlib import Path
tree, checkout, wl = map(Path, sys.argv[1:4])
sys.path[:0] = [str(tree / 'tools'), str(tree / 'build_files' / 'extensions')]
from docutils import nodes
from sphinx.util.nodes import extract_messages
from reading_hint_metadata import NodeKey
from translations.mihr_authoritative import gains_reading_hint
LAST = re.compile(r' ([(\[])(?!.*[(\[])')
ok = True
for lang, groups in json.loads(wl.read_text()).items():
    for g in groups:
        doctree = pickle.loads((checkout / 'build/tests/.doctrees' / lang / (g['doc'] + '.doctree')).read_bytes())
        msgs = {m: n for n, m in extract_messages(doctree)}
        for e in g['entries']:
            node = msgs[e['msgid']].deepcopy()
            for inline in list(node.findall(nodes.inline)):
                if NodeKey.HINT.value in inline:
                    inline.replace_self(inline.children)
            before = gains_reading_hint(node)
            texts = [t for t in node.findall(nodes.Text) if LAST.search(str(t))]
            t = texts[-1]
            m = LAST.search(str(t))
            t.parent.replace(t, nodes.Text(str(t)[:m.start()] + ' R2Z' + str(t)[m.start():]))
            after = gains_reading_hint(node)
            ok &= before and after
            print(lang, g['doc'], before, after, node.astext()[:80])
print('ALL GATED' if ok else 'SOME NOT GATED')
