#!/usr/bin/env python3
"""C4p-4 item 1 (a): MIHR shape eligibility per message, and the retired reading-hint gate.

Runs tests/conductor/marker_coverage.py's rule (P33 method: a message counts when
every occurrence in its document is eligible) on one built Reduced Manual copy,
with the implementation of CODE (a worktree) on sys.path, and writes one row per
(language, document, msgid):

    fragment, marker, marker_live          marker_coverage.py's three paths
    gate_marker   (only when CODE has reading_hint_metadata): some occurrence node
                  holds a NodeKey.HINT inline in the built doctree (mark_document
                  ran at doctree-read)
    gate_probe    same CODE: mihr_authoritative.gains_reading_hint() on a copy of
                  each occurrence node with its marker inlines unwrapped, i.e. the
                  node as MIHR would render it from the current translation

Read-only on CHECKOUT. Usage: eligibility_gate.py CODE CHECKOUT OUT.json [--langs vi fr]
"""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import pickle
import sys


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('code', type=Path)
    parser.add_argument('checkout', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--langs', nargs='+', default=['vi', 'fr'])
    opts = parser.parse_args()
    code = opts.code.resolve()
    sys.path[:0] = [str(code / 'tools'), str(code / 'build_files' / 'extensions')]

    from docutils import nodes
    from sphinx.util.nodes import extract_messages
    from translations.mihr_paragraph_group import is_marked_paragraph, is_plain_paragraph
    from repeatable_extract import is_repeatable_message
    try:
        from reading_hint_metadata import NodeKey
        from translations.mihr_authoritative import gains_reading_hint
    except ImportError:
        NodeKey = gains_reading_hint = None

    def has_marker(node):
        return any(NodeKey.HINT.value in inline for inline in node.findall(nodes.inline))

    def unmarked(node):
        copy = node.deepcopy()
        for inline in list(copy.findall(nodes.inline)):
            if NodeKey.HINT.value in inline:
                inline.replace_self(inline.children)
        return copy

    checkout = opts.checkout.resolve()
    rows, totals = [], {}
    for lang in opts.langs:
        trees = checkout / 'build' / 'tests' / '.doctrees' / lang
        count = Counter()
        for path in sorted(trees.rglob('*.doctree')):
            doc = path.relative_to(trees).with_suffix('').as_posix()
            source = checkout / 'tests' / 'manual' / (doc + '.rst')
            tree = pickle.loads(path.read_bytes())
            occurrences = defaultdict(list)
            for node, message in extract_messages(tree):
                if node.get('translated') is True:
                    occurrences[message].append(node)
            for message, found in occurrences.items():
                row = dict(lang=lang, doc=doc, msgid=message, kind=type(found[0]).__name__,
                           parent=type(found[0].parent).__name__, text=found[0].astext())
                plain = [unmarked(node) if NodeKey else node for node in found]
                # Shape is judged on the node as MIHR renders it (no marker inline).
                for node, copy in zip(found, plain):
                    copy.parent, copy.source, copy.line = node.parent, node.source, node.line
                row['fragment'] = all(is_plain_paragraph(n, source) for n in found)
                row['marker'] = all(is_marked_paragraph(n, source) for n in found)
                row['marker_live'] = row['marker'] and not any(is_repeatable_message(n, message) for n in found)
                if NodeKey:
                    row['gate_marker'] = any(has_marker(n) for n in found)
                    row['gate_probe'] = any(gains_reading_hint(n) for n in plain)
                rows.append(row)
                count['messages'] += 1
                for key in ('fragment', 'marker', 'marker_live', 'gate_marker', 'gate_probe'):
                    count[key] += bool(row.get(key))
                count['marker_live_and_gate'] += bool(row['marker_live'] and row.get('gate_probe'))
        totals[lang] = dict(count)
    opts.out.write_text(json.dumps(dict(code=str(code), checkout=str(checkout), totals=totals, rows=rows),
                                   ensure_ascii=False, indent=0))
    print(json.dumps(totals, indent=1))


if __name__ == '__main__':
    main()
