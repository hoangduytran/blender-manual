"""Owner 16:33 UTC (English RST): can cached English doctrees locate each paragraph's RST lines?

Usage: python rst_paragraph_lines.py <checkout> [doctree dir, default build/tests/.doctrees/en]
For every paragraph in every English doctree whose source is the page's own
.rst file, checks the RST lines at ``node.line`` against the paragraph's
``rawsource``: exact (stripped lines equal), or near (the first raw line
occurs within the six lines before or two after ``node.line``, as for list
items, field bodies and table cells, where the marker shares the line).
Reads only; prints counts by parent node type.
"""
import collections
from pathlib import Path
import pickle
import sys


def main():
    checkout = Path(sys.argv[1])
    root = checkout / (sys.argv[2] if len(sys.argv) > 2 else 'build/tests/.doctrees/en')
    sys.path.insert(0, str(checkout / 'build_files' / 'extensions'))
    from docutils import nodes

    exact, near, missing, other = collections.Counter(), collections.Counter(), collections.Counter(), 0
    for tree_path in sorted(root.rglob('*.doctree')):
        doc = str(tree_path.relative_to(root))[:-len('.doctree')]
        source = checkout / 'tests' / 'manual' / (doc + '.rst')
        if not source.is_file():
            continue
        lines = source.read_text(encoding='utf-8').splitlines()
        for paragraph in pickle.loads(tree_path.read_bytes()).findall(nodes.paragraph):
            parent = type(paragraph.parent).__name__
            if paragraph.line is None or (paragraph.source and not paragraph.source.endswith(doc + '.rst')):
                other += 1
                continue
            raw = [line.strip() for line in paragraph.rawsource.splitlines()]
            start = paragraph.line - 1
            if raw and [line.strip() for line in lines[start:start + len(raw)]] == raw:
                exact[parent] += 1
            elif raw and any(raw[0] in lines[i] for i in range(max(0, start - 6), min(len(lines), start + 3))):
                near[parent] += 1
            else:
                missing[parent] += 1
    total = sum(exact.values()) + sum(near.values()) + sum(missing.values())
    print(f'paragraphs {total + other}: exact {sum(exact.values())}, near {sum(near.values())}, '
          f'missing {sum(missing.values())}, no line or other source {other}')
    for name, counter in (('exact', exact), ('near', near), ('missing', missing)):
        print(name, dict(counter.most_common()))


if __name__ == '__main__':
    main()
