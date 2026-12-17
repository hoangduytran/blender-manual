#!/usr/bin/env python3
"""CP-3 investigation: can Sphinx's own HTML translator carry an internal marker?

Builds a small Sphinx project covering paragraphs, simple and nested lists,
figure captions, admonitions, table cells, headings, inline markup, repeated
messages and two documents. For each document it renders the resolved doctree
through the builder's own writer (the same path ``write_doc`` uses):

A  unmarked render (native bytes)
B  render with ``data-mihr-id`` markers on the target nodes
   -> stripping the markers must give A byte for byte (no semantic change)
   -> every marker must delimit one element (or be reported missing)
C  marked render after changing the targets, D its unmarked render
   -> splicing C's marked elements into A must give D byte for byte

Writes a JSON report (and timings) to OUT.

Usage: marker_probe.py OUT [--rounds N] [--project DIR]
"""

import argparse
import json
from pathlib import Path
import statistics
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))

from docutils import nodes  # noqa: E402
from sphinx.application import Sphinx  # noqa: E402
from sphinx.util.osutil import relative_uri  # noqa: E402

from translations.mihr_markers import Occurrence, Transaction, assert_unmarked, extract, marking, splice  # noqa: E402

INDEX = """\
Title
=====

.. toctree::

   other

Plain body paragraph.

- First simple item.
- Second simple item.

- Outer item.

  - Inner nested item.

.. figure:: image.png

   Figure caption text.

.. note::

   Admonition body paragraph.

.. list-table::

   * - Cell one paragraph.
     - Cell two paragraph.

Second Heading
--------------

Paragraph with *emphasis* and a :ref:`link <target>`.

Repeated message.

Repeated message.

.. _target:

Target Section
--------------

Closing paragraph.
"""

OTHER = """\
Other
=====

Other body paragraph.

Term
   Definition paragraph.
"""

# (label, document, predicate over a node) -> the first node (or all, for 'repeated').
TARGETS = [
    ('paragraph', 'index', lambda n: isinstance(n, nodes.paragraph) and n.astext() == 'Plain body paragraph.'),
    ('simple_list_item', 'index', lambda n: isinstance(n, nodes.paragraph) and n.astext() == 'Second simple item.'),
    ('nested_list_item', 'index', lambda n: isinstance(n, nodes.list_item) and n.astext() == 'Inner nested item.'),
    ('caption', 'index', lambda n: isinstance(n, nodes.caption)),
    ('admonition_paragraph', 'index',
     lambda n: isinstance(n, nodes.paragraph) and n.astext() == 'Admonition body paragraph.'),
    ('table_cell', 'index', lambda n: isinstance(n, nodes.entry) and n.astext() == 'Cell two paragraph.'),
    ('heading', 'index', lambda n: isinstance(n, nodes.title) and n.astext() == 'Second Heading'),
    ('inline_markup', 'index', lambda n: isinstance(n, nodes.paragraph) and n.astext().startswith('Paragraph with')),
    ('repeated', 'index', lambda n: isinstance(n, nodes.paragraph) and n.astext() == 'Repeated message.'),
    ('second_document', 'other', lambda n: isinstance(n, nodes.paragraph) and n.astext() == 'Other body paragraph.'),
    ('definition_term', 'other', lambda n: isinstance(n, nodes.term)),
]


def project(directory):
    (directory / 'conf.py').write_text("extensions = []\nlanguage = 'en'\n")
    (directory / 'index.rst').write_text(INDEX)
    (directory / 'other.rst').write_text(OTHER)
    # A one-pixel PNG keeps the figure valid.
    (directory / 'image.png').write_bytes(bytes.fromhex(
        '89504e470d0a1a0a0000000d4948445200000001000000010806000000'
        '1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082'))


def render(app, doc, tree, marks):
    """The document body as the builder's writer produces it (write_doc's path)."""
    builder = app.builder
    tree.settings = builder.docsettings
    builder.secnumbers = app.env.toc_secnumbers.get(doc, {})
    builder.fignumbers = app.env.toc_fignumbers.get(doc, {})
    builder.imgpath = relative_uri(builder.get_target_uri(doc), '_images')
    builder.dlpath = relative_uri(builder.get_target_uri(doc), '_downloads')
    builder.current_docname = doc
    with marking(builder, marks):
        visitor = builder.create_translator(tree, builder)
        tree.walkabout(visitor)
    return ''.join(visitor.fragment)


def targets(tree, doc):
    found = {}
    for label, owner, predicate in TARGETS:
        if owner != doc:
            continue
        matches = [node for node in tree.findall() if predicate(node)]
        found[label] = matches if label == 'repeated' else matches[:1]
    return found


def change(node):
    """Change the node's text the way a new translation would (new Text / inline nodes)."""
    if isinstance(node, nodes.paragraph) and node.astext().startswith('Paragraph with'):
        node.children = []
        node += [nodes.Text('Changed with '), nodes.strong('', 'strong'), nodes.Text(' markup.')]
        for child in node.children:
            child.parent = node
        return
    for text in list(node.findall(nodes.Text)):
        text.parent.replace(text, nodes.Text(f'{text} [changed]'))


def build(app, doc, changed, marked):
    """Fresh resolved doctree (the translator mutates what it renders, so every
    render needs its own copy, as ``write_doc`` has), optionally changed and marked."""
    tree = app.env.get_and_resolve_doctree(doc, app.builder)
    found = targets(tree, doc)
    if changed:
        for matched in found.values():
            for node in matched:
                change(node)
    transaction, labels = Transaction('en', doc, 'probe'), {}
    if marked:
        for label, matched in found.items():
            for ordinal, node in enumerate(matched):
                labels[transaction.mark(node, Occurrence('en', doc, label, ordinal))] = label
    started = time.perf_counter()
    html = render(app, doc, tree, transaction.marks)
    return html, labels, (time.perf_counter() - started) * 1000


def run(app, doc, report):
    timings = report.setdefault('timings_ms', {'unmarked': [], 'marked': []})
    native, _, elapsed = build(app, doc, False, False)
    timings['unmarked'].append(elapsed)
    again, _, _ = build(app, doc, False, False)
    marked, labels, elapsed = build(app, doc, False, True)
    timings['marked'].append(elapsed)
    stripped, spans = extract(marked)
    assert_unmarked(native)
    expected, _, _ = build(app, doc, True, False)
    changed_marked, _, _ = build(app, doc, True, True)
    changed_stripped, changed_spans = extract(changed_marked)
    # Replace only outermost marked spans (a marked node inside another is carried by it).
    outer = [name for name, span in spans.items()
             if not any(other != name and o[0] <= span[0] and span[1] <= o[1] for other, o in spans.items())]
    spliced = splice(native, spans, {name: changed_spans[name][2] for name in outer if name in changed_spans})

    rows = {}
    for name, label in labels.items():
        rows.setdefault(label, []).append(dict(
            marker=name, found=name in spans,
            element=spans[name][2].split('>', 1)[0] + '>' if name in spans else None,
            fragment=spans[name][2] if name in spans else None,
            changed_fragment=changed_spans[name][2] if name in changed_spans else None))
    report['documents'][doc] = dict(
        native_render_repeatable=again == native,
        markers_stripped_equal_native=stripped == native,
        changed_markers_stripped_equal_native=changed_stripped == expected,
        spliced_equal_native_after_change=spliced == expected,
        no_marker_in_native='data-mihr-id' not in native and 'data-mihr-id' not in expected,
        targets=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('out', type=Path)
    parser.add_argument('--rounds', type=int, default=20)
    opts = parser.parse_args()
    opts.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='mihr-marker-probe-') as scratch:
        scratch = Path(scratch)
        source = scratch / 'src'
        source.mkdir()
        project(source)
        app = Sphinx(source, source, scratch / 'html', scratch / 'doctrees', 'html',
                     status=None, warning=None, freshenv=True, parallel=1)
        app.build(force_all=True)
        report = dict(documents={})
        import docutils
        import sphinx
        report['versions'] = dict(sphinx=sphinx.__version__, docutils=docutils.__version__)
        for _ in range(opts.rounds):
            for doc in ('index', 'other'):
                run(app, doc, report)
        report['timings_ms'] = {key: dict(n=len(values), median=round(statistics.median(values), 3),
                                          max=round(max(values), 3))
                                for key, values in report['timings_ms'].items()}
        report['ok'] = all(row['native_render_repeatable'] and row['markers_stripped_equal_native'] and row['changed_markers_stripped_equal_native']
                           and row['spliced_equal_native_after_change'] and row['no_marker_in_native']
                           for row in report['documents'].values())
    (opts.out / 'marker-probe.json').write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
