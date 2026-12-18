"""Coverage of mihr_rst_index.ParagraphIndex over a checkout's English doctrees (reads only).

Usage: python rst_index_coverage.py <checkout> [doctree dir, default build/tests/.doctrees/en]
"""
import collections
from pathlib import Path
import pickle
import sys
import time


def main():
    checkout = Path(sys.argv[1]).resolve()
    root = checkout / (sys.argv[2] if len(sys.argv) > 2 else 'build/tests/.doctrees/en')
    sys.path.insert(0, str(checkout / 'build_files' / 'extensions'))
    sys.path.insert(0, str(Path(__file__).resolve().parents[5] / 'tools'))
    from translations.mihr_rst_index import ParagraphIndex

    totals, kinds, build_ms = collections.Counter(), collections.Counter(), []
    for tree_path in sorted(root.rglob('*.doctree')):
        doc = str(tree_path.relative_to(root))[:-len('.doctree')]
        source = checkout / 'tests' / 'manual' / (doc + '.rst')
        if not source.is_file():
            continue
        document = pickle.loads(tree_path.read_bytes())
        started = time.perf_counter()
        index = ParagraphIndex.build(document, source.read_bytes(), str(source))
        build_ms.append((time.perf_counter() - started) * 1000)
        totals['pages'] += 1
        totals['indexed'] += len(index.entries)
        totals['skipped'] += index.skipped
        for entry in index.entries:
            kinds['marker' if entry.marker else 'exact'] += 1
    build_ms.sort()
    print(dict(totals), dict(kinds),
          f'build ms median {build_ms[len(build_ms) // 2]:.2f} max {build_ms[-1]:.2f}')


if __name__ == '__main__':
    main()
