#!/usr/bin/env python3
"""CP-3: how many translated messages each MIHR path can render live (Reduced Manual).

For every translated document in a built checkout, a message counts as
eligible when every one of its occurrences in that document is eligible
(the rule MIHR applies). Reported per path: fragment (structural parents),
marker (any parent, unlabelled captions, terms without ids), and
marker_live: marker minus REPEAT messages (short labels whose REPEAT records
change with the translation, so a live save goes native). Shape only:
binding can still refuse an occurrence at render time.

Usage: marker_coverage.py CHECKOUT OUT.json [--langs vi fr] [--build tests]
"""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import pickle
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT / 'build_files' / 'extensions')]

from docutils import nodes  # noqa: E402
from sphinx.util.nodes import extract_messages  # noqa: E402

from translations.mihr_paragraph_group import is_marked_paragraph, is_plain_paragraph  # noqa: E402
from repeatable_extract import is_repeatable_message  # noqa: E402


def kind(node):
    if isinstance(node, nodes.paragraph):
        return 'paragraph/' + type(node.parent).__name__
    return type(node).__name__


def measure(checkout, build, lang):
    trees = checkout / 'build' / build / '.doctrees' / lang
    source_root = checkout / 'tests' / 'manual'
    totals = Counter()
    kinds = defaultdict(Counter)
    for path in sorted(trees.rglob('*.doctree')):
        doc = path.relative_to(trees).with_suffix('').as_posix()
        source = source_root / (doc + '.rst')
        tree = pickle.loads(path.read_bytes())
        occurrences = defaultdict(list)
        for node, message in extract_messages(tree):
            if node.get('translated') is True:
                occurrences[message].append(node)
        for message, found in occurrences.items():
            totals['messages'] += 1
            fragment = all(is_plain_paragraph(node, source) for node in found)
            marker = all(is_marked_paragraph(node, source) for node in found)
            live = marker and not any(is_repeatable_message(node, message) for node in found)
            totals['fragment'] += fragment
            totals['marker'] += marker
            totals['marker_live'] += live
            label = kind(found[0])
            kinds[label]['messages'] += 1
            kinds[label]['fragment'] += fragment
            kinds[label]['marker'] += marker
            kinds[label]['marker_live'] += live
    share = {path: round(100 * totals[path] / totals['messages'], 2) for path in ('fragment', 'marker', 'marker_live')}
    top = dict(sorted(((k, dict(v)) for k, v in kinds.items()), key=lambda item: -item[1]['messages'])[:20])
    return dict(totals=dict(totals), percent=share, by_kind=top)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('checkout', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--langs', nargs='+', default=['vi', 'fr'])
    parser.add_argument('--build', default='tests')
    opts = parser.parse_args()
    report = {lang: measure(opts.checkout.resolve(), opts.build, lang) for lang in opts.langs}
    opts.out.parent.mkdir(parents=True, exist_ok=True)
    opts.out.write_text(json.dumps(report, indent=1, ensure_ascii=False))
    print(json.dumps({lang: (r['totals'], r['percent']) for lang, r in report.items()}))


if __name__ == '__main__':
    main()
