#!/usr/bin/env python3
"""CP-3 investigation: markers across a whole translated build, through Sphinx's own pipeline.

Runs the project's conventional HTML build in-process (same sources, conf,
tags and overrides as ``sphinx-build``) into an owned scratch root, with one
observer: for every document, just before Sphinx writes it, the doctree
Sphinx is about to render is copied twice and rendered

A  unmarked, and
B  with a ``data-mihr-id`` marker on every node that can carry a translated
   message (paragraph, title, caption, term, list item, table entry, ...).

Checks per document: A equals the body Sphinx publishes; B with markers
stripped equals A; every marker delimits one element. Per translated node
(``node['translated']``) it records whether the node itself, or only an
ancestor, received a marker: the smallest boundary a marker-based update could
replace.

Usage: marker_scan.py SRC OUT LANG [--tag T ...] [--define K=V ...] [--jobs 1]
Writes OUT/marker-scan-LANG.json; the scratch build goes to --build (default OUT/build).
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))

from docutils import nodes  # noqa: E402
from sphinx.application import Sphinx  # noqa: E402
from sphinx.util.osutil import relative_uri  # noqa: E402

from translations.mihr_markers import MarkerError, Occurrence, Transaction, extract, marking  # noqa: E402
from parser_ranges import htmlparser_ranges, lxml_roundtrip, text_index  # noqa: E402

# Nodes that can hold one translatable message (Sphinx's own i18n list plus
# the containers a message lives in); the marker goes on the node itself.
MARKABLE = (nodes.paragraph, nodes.title, nodes.caption, nodes.term, nodes.list_item, nodes.entry,
            nodes.rubric, nodes.field_name, nodes.field_body, nodes.line, nodes.definition,
            nodes.literal_block, nodes.doctest_block, nodes.image, nodes.raw, nodes.Admonition,
            nodes.table, nodes.figure, nodes.section)


def render(builder, doc, tree, marks):
    tree.settings = builder.docsettings
    builder.secnumbers = builder.env.toc_secnumbers.get(doc, {})
    builder.fignumbers = builder.env.toc_fignumbers.get(doc, {})
    builder.imgpath = relative_uri(builder.get_target_uri(doc), '_images')
    builder.dlpath = relative_uri(builder.get_target_uri(doc), '_downloads')
    builder.current_docname = doc
    with marking(builder, marks):
        visitor = builder.create_translator(tree, builder)
        tree.walkabout(visitor)
    return ''.join(visitor.fragment)


class Scan:
    def __init__(self, app):
        self.app = app
        self.documents = {}
        self.published = {}
        self.translated = Counter()
        self.boundary = Counter()   # (node type, 'self' | ancestor type | 'none')
        self.missing = Counter()    # markable node types whose visitor wrote no tag
        self.examples = []          # translated nodes without a tag of their own
        self.elapsed = {'unmarked': 0.0, 'marked': 0.0, 'extract': 0.0, 'htmlparser': 0.0, 'lxml': 0.0}
        self.compare = Counter()
        self.collisions = 0
        builder = app.builder
        self.write_doc = builder.write_doc
        builder.write_doc = self.observe
        handle_page = builder.handle_page

        def capture(pagename, context, *args, **kwargs):
            if 'body' in context:
                self.published[pagename] = context['body']
            return handle_page(pagename, context, *args, **kwargs)
        builder.handle_page = capture

    def observe(self, doc, doctree):
        builder = self.app.builder
        plain = doctree.deepcopy()
        marked = doctree.deepcopy()
        started = time.perf_counter()
        native = render(builder, doc, plain, {})
        self.elapsed['unmarked'] += time.perf_counter() - started
        # Collected before rendering: the translator adds nodes (admonition titles).
        markable = list(marked.findall(lambda n: isinstance(n, MARKABLE)))
        translated = [node for node in marked.findall(nodes.Element) if node.get('translated')]
        transaction, ordinals = Transaction(self.app.config.language, doc, 'scan'), Counter()
        for node in markable:
            kind = type(node).__name__
            transaction.mark(node, Occurrence(transaction.language, doc, kind, ordinals[kind]))
            ordinals[kind] += 1
        marks = transaction.marks
        self.collisions += transaction.collisions
        started = time.perf_counter()
        html = render(builder, doc, marked, marks)
        self.elapsed['marked'] += time.perf_counter() - started
        started = time.perf_counter()
        try:
            stripped, spans = extract(html)
            transaction.verify(spans)  # every found marker is ours (UnknownMarker otherwise)
            error = None
        except MarkerError as exc:
            stripped, spans, error = None, {}, str(exc)
        self.elapsed['extract'] += time.perf_counter() - started
        found = {name for name in spans}
        # Generic parsers on the same native body: do their element ranges match
        # Sphinx's marked elements, and does lxml keep the bytes?
        started = time.perf_counter()
        ranges, unmatched = htmlparser_ranges(native)
        self.elapsed['htmlparser'] += time.perf_counter() - started
        self.compare['htmlparser_unmatched_tags'] += unmatched
        for start, end, _ in spans.values():
            self.compare['htmlparser_range_equal' if ranges.get(start) == end else 'htmlparser_range_differs'] += 1
        started = time.perf_counter()
        same, elements = lxml_roundtrip(native)
        self.elapsed['lxml'] += time.perf_counter() - started
        self.compare['lxml_roundtrip_identical' if same else 'lxml_roundtrip_changed'] += 1
        self.compare['lxml_elements'] += elements
        self.compare['body_bytes'] += len(native.encode('utf-8'))
        for node in markable:
            if marks[id(node)] not in found:
                self.missing[type(node).__name__] += 1
        index = text_index(native)
        for node in translated:
            marker = marks.get(id(node))
            if marker in spans:
                tag = spans[marker][2][1:].split('>', 1)[0].split()[0].lower()
                hits = index.get((tag, ' '.join(node.astext().split())), 0)
                self.compare['text_locator_' + ('unique' if hits == 1 else 'ambiguous' if hits else 'not_found')] += 1
            kind = type(node).__name__
            self.translated[kind] += 1
            boundary, current = 'none', node
            while current is not None and not isinstance(current, nodes.document):
                if id(current) in marks and marks[id(current)] in found:
                    boundary = 'self' if current is node else type(current).__name__
                    break
                current = current.parent
            self.boundary[(kind, boundary)] += 1
            if boundary != 'self' and len(self.examples) < 50:
                self.examples.append(dict(doc=doc, node=kind, parent=type(node.parent).__name__,
                                          boundary=boundary, text=node.astext()[:80]))
        self.documents[doc] = dict(stripped_equal_unmarked=stripped == native, extract_error=error,
                                   markers=len(marks), found=len(found), unmarked=native)
        self.write_doc(doc, doctree)

    def report(self):
        rows = {}
        for doc, row in self.documents.items():
            native = row.pop('unmarked')
            row['unmarked_equal_published'] = self.published.get(doc) == native
            rows[doc] = row
        bad = {doc: row for doc, row in rows.items()
               if not (row['stripped_equal_unmarked'] and row['unmarked_equal_published'] and row['extract_error'] is None)}
        return dict(
            documents=len(rows), bad_documents=bad,
            markers=sum(row['markers'] for row in rows.values()),
            markers_found=sum(row['found'] for row in rows.values()),
            markable_without_tag=dict(self.missing.most_common()),
            translated_nodes=dict(self.translated.most_common()),
            translated_boundary={f'{kind} -> {boundary}': count for (kind, boundary), count in self.boundary.most_common()},
            translated_without_own_tag=self.examples,
            parser_comparison=dict(self.compare),
            token_collisions=self.collisions,
            elapsed_seconds={key: round(value, 3) for key, value in self.elapsed.items()},
            ok=not bad)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('src', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('lang')
    parser.add_argument('--tag', action='append', default=[])
    parser.add_argument('--define', action='append', default=[])
    parser.add_argument('--build', type=Path, help='owned scratch build root (default OUT/build)')
    opts = parser.parse_args()
    overrides = dict(item.split('=', 1) for item in opts.define)
    overrides['language'] = opts.lang
    build = opts.build or opts.out / 'build'
    app = Sphinx(opts.src, opts.src, build / opts.lang, build / '.doctrees' / opts.lang, 'html',
                 confoverrides=overrides, status=None, warning=sys.stderr, freshenv=True, parallel=1,
                 tags=opts.tag)
    scan = Scan(app)
    started = time.perf_counter()
    app.build(force_all=True)
    report = scan.report()
    report.update(language=opts.lang, build_seconds=round(time.perf_counter() - started, 1))
    (opts.out / f'marker-scan-{opts.lang}.json').write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(json.dumps({key: value for key, value in report.items() if key != 'bad_documents'}, indent=1))
    print('bad documents:', len(report['bad_documents']))
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
