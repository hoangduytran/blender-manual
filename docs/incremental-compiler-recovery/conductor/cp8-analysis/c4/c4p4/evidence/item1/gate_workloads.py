#!/usr/bin/env python3
"""C4p-4 item 1 (b): soak/oracle workloads of newly eligible messages (gate-refused at fee3681b8).

Same qualification as tests/conductor/marker_workloads.py (one occurrence in the page,
catalogue references equal the English doctree lines, marker-eligible, not REPEAT,
one-line msgstr), except that the msgstr need not end with '.', and additionally the
message must be in newly_eligible.json (join_gate.py) for that language. Each entry
carries ``edited``: the msgstr with the token placeholder ``{token}`` inserted before
its last bracket, so the hint stays terminal (the gate at fee3681b8 would still fire).
Run with the HEAD worktree's tests/conductor on sys.path (marker_workloads imports).

Usage: gate_workloads.py HEADTREE CHECKOUT newly_eligible.json OUT.json --per-page K --pages-per-lang N
"""
import argparse, json, pickle, re, sys
from collections import defaultdict
from pathlib import Path

p = argparse.ArgumentParser()
for a in ('tree', 'checkout', 'newly', 'out'):
    p.add_argument(a, type=Path)
p.add_argument('--per-page', type=int, default=3)
p.add_argument('--pages-per-lang', type=int, default=3)
o = p.parse_args()
tree = o.tree.resolve()
sys.path[:0] = [str(tree / 'tools'), str(tree / 'tests' / 'conductor'), str(tree / 'build_files' / 'extensions')]
from sphinx.util.nodes import extract_messages
import eligibility_inventory
from repeatable_extract import is_repeatable_message
from translations.mihr_paragraph_group import is_marked_paragraph, is_message

newly = json.loads(o.newly.read_text())
LAST_BRACKET = re.compile(r' ([(\[])(?!.*[(\[])')


def qualifying(checkout, lang, wanted):
    trees = checkout / 'build' / 'tests' / '.doctrees'
    catalogue = eligibility_inventory.catalogue(checkout / 'tests' / 'locale' / lang / 'LC_MESSAGES' / 'blender_manual.po')
    found = defaultdict(list)
    for doc in sorted({d for d, _ in wanted}):
        path = trees / lang / (doc + '.doctree')
        english = trees / 'en' / (doc + '.doctree')
        lines = defaultdict(list)
        for node, message in extract_messages(pickle.loads(english.read_bytes())):
            lines[message].append(node.line)
        source = checkout / 'tests' / 'manual' / (doc + '.rst')
        occurrences = defaultdict(list)
        for node, message in extract_messages(pickle.loads(path.read_bytes())):
            occurrences[message].append(node)
        for message, nodes_ in occurrences.items():
            if (doc, message) not in wanted:
                continue
            entry = catalogue.get(message)
            if not entry or entry['fuzzy'] or entry['context'] or len(nodes_) != 1:
                continue
            node = nodes_[0]
            refs = entry['references']
            if (len({r.rsplit(':', 1)[0] for r in refs}) != 1
                    or [int(r.rsplit(':', 1)[1]) for r in refs if '.rst:' in r] != lines.get(message)
                    or lines.get(message) != [node.line]):
                continue
            msgstr = entry['msgstr']
            if (node.get('translated') is not True or not is_marked_paragraph(node, source)
                    or is_repeatable_message(node, message) or not is_message(msgstr) or '\n' in msgstr):
                continue
            match = LAST_BRACKET.search(msgstr)
            if not match:
                continue
            edited = msgstr[:match.start()] + ' {token}' + msgstr[match.start():]
            found[doc].append(dict(msgid=message, before=msgstr, edited=edited, line=node.line,
                                   text=node.astext(), po_string_lines=1))
    return found


out, summary = {}, {}
for lang in ('vi', 'fr'):
    wanted = {(s['doc'], s['msgid']) for s in newly[lang]['newly_eligible_marker_live']}
    found = qualifying(o.checkout.resolve(), lang, wanted)
    summary[lang] = {d: len(v) for d, v in found.items()}
    pages = sorted(found, key=lambda d: -len(found[d]))[:o.pages_per_lang]
    out[lang] = [dict(language=lang, doc=d, count=len(found[d][:o.per_page]), entries=found[d][:o.per_page])
                 for d in pages]
o.out.write_text(json.dumps(out, ensure_ascii=False, indent=1))
print(json.dumps(summary, indent=1))
