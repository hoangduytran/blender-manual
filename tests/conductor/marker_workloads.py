#!/usr/bin/env python3
"""CP-3: soak workloads of messages the marker path can render live (Reduced Manual).

A message qualifies in a language when it occurs once in the page, its
catalogue references equal the English doctree's occurrence lines, its
translated node is marker-eligible (any parent, inline markup allowed), it
is not a REPEAT label, and its msgstr is one line. Writes the workload JSON
the soak and oracle read (one list per language, one group per page).

Usage: marker_workloads.py CHECKOUT OUT.json --pages A,B | --top N  [--per-page K]
"""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import pickle
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT / 'tests' / 'conductor'), str(ROOT / 'build_files' / 'extensions')]

from sphinx.util.nodes import extract_messages  # noqa: E402

from sphinx_intl.catalog import load_po  # noqa: E402

from repeatable_extract import is_repeatable_message  # noqa: E402
from translations.mihr_paragraph_group import is_marked_paragraph, is_message  # noqa: E402

LANGS = ('vi', 'fr')


def load_catalogue(path):
    """msgid -> dict(msgstr, fuzzy, context, references) for every active entry (``sphinx_intl.catalog.load_po``)."""
    entries = {}
    for message in load_po(str(path)):
        msgid = message.id if isinstance(message.id, str) else message.id[0]
        if not msgid:
            continue
        string = message.string if isinstance(message.string, str) else message.string[0]
        entries[msgid] = dict(msgstr=string or '', fuzzy=message.fuzzy, context=message.context is not None,
                              references=[f'{name}:{line}' if line else name for name, line in message.locations])
    return entries


def qualifying(checkout, lang):
    trees = checkout / 'build' / 'tests' / '.doctrees'
    catalogue = load_catalogue(checkout / 'tests' / 'locale' / lang / 'LC_MESSAGES' / 'blender_manual.po')
    found = defaultdict(list)
    for path in sorted((trees / lang).rglob('*.doctree')):
        doc = path.relative_to(trees / lang).with_suffix('').as_posix()
        english = trees / 'en' / (doc + '.doctree')
        if not english.is_file():
            continue
        lines = defaultdict(list)
        for node, message in extract_messages(pickle.loads(english.read_bytes())):
            lines[message].append(node.line)
        source = checkout / 'tests' / 'manual' / (doc + '.rst')
        occurrences = defaultdict(list)
        for node, message in extract_messages(pickle.loads(path.read_bytes())):
            occurrences[message].append(node)
        for message, nodes in occurrences.items():
            entry = catalogue.get(message)
            if not entry or entry['fuzzy'] or entry['context'] or len(nodes) != 1:
                continue
            node = nodes[0]
            references = entry['references']
            if (len({ref.rsplit(':', 1)[0] for ref in references}) != 1
                    or [int(ref.rsplit(':', 1)[1]) for ref in references if '.rst:' in ref] != lines.get(message)
                    or lines.get(message) != [node.line]):
                continue
            if (node.get('translated') is not True or not is_marked_paragraph(node, source)
                    or is_repeatable_message(node, message) or not is_message(entry['msgstr'])
                    or '\n' in entry['msgstr'] or not entry['msgstr'].rstrip().endswith('.')):
                continue
            found[doc].append(dict(msgid=message, before=entry['msgstr'], line=node.line, po_string_lines=1))
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('checkout', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--pages')
    parser.add_argument('--top', type=int)
    parser.add_argument('--per-page', type=int, default=2)
    opts = parser.parse_args()
    found = {lang: qualifying(opts.checkout.resolve(), lang) for lang in LANGS}
    if opts.pages:
        pages = opts.pages.split(',')
    else:
        both = [doc for doc in found['vi'] if len(found['fr'].get(doc, ())) >= opts.per_page
                and len(found['vi'][doc]) >= opts.per_page]
        pages = sorted(both, key=lambda doc: -min(len(found['vi'][doc]), len(found['fr'][doc])))[:opts.top]
    workloads = [[dict(language=lang, doc=doc, count=len(found[lang][doc][:opts.per_page]),
                       entries=found[lang][doc][:opts.per_page]) for doc in pages] for lang in LANGS]
    opts.out.parent.mkdir(parents=True, exist_ok=True)
    opts.out.write_text(json.dumps(workloads, ensure_ascii=False, indent=1))
    print(','.join(pages))
    print(json.dumps({lang: {doc: len(found[lang].get(doc, ())) for doc in pages} for lang in LANGS}))


if __name__ == '__main__':
    main()
