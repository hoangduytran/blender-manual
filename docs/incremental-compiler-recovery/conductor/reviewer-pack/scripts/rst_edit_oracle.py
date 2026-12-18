"""English RST adapter against native Sphinx, paragraph by paragraph (owner 16:33 UTC).

Usage: python rst_edit_oracle.py <checkout> <scratch root> [--per-page N]

Copies the checkout's English sources (``tests/manual``) into
``<scratch root>/src`` and builds them once with plain Sphinx (no managed
tags; the Manual's configuration keeps native behavior for an unmanaged
output). Then, for each indexed paragraph (at most N per page), appends a
token to the paragraph's last line and compares:

- the adapter's result (``mihr_rst_edit.paragraph_patches`` applied to the
  cached doctree), with
- the doctree native Sphinx reads from the edited source
  (``builder.read_doc``),

both printed by docutils' ``pformat`` without the root element (which
names the source path). The copy and its cached doctree are restored after every edit. Never
writes the checkout. Prints counts: equal, refused (with reasons), and
different (with the first examples).
"""
import argparse
import collections
from pathlib import Path
import shutil
import sys
import time


def body(tree):
    return ''.join(child.pformat() for child in tree.children)


def read(app, doc):
    """Native Sphinx's doctree of *doc* as its source is now (written to the scratch doctrees)."""
    app.builder.read_doc(doc)
    app.env._pickled_doctree_cache.pop(doc, None)
    app.env._write_doc_doctree_cache.pop(doc, None)
    return app.env.get_doctree(doc)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('checkout', type=Path)
    parser.add_argument('scratch', type=Path)
    parser.add_argument('--per-page', type=int, default=0)
    opts = parser.parse_args()
    checkout, scratch = opts.checkout.resolve(), opts.scratch.resolve()
    sys.path.insert(0, str(checkout / 'build_files' / 'extensions'))
    sys.path.insert(0, str(Path(__file__).resolve().parents[5] / 'tools'))
    from sphinx.application import Sphinx
    from sphinx.util.docutils import docutils_namespace, patch_docutils

    from translations.mihr_rst_edit import Refused, paragraph_patches
    from translations.mihr_rst_index import ParagraphIndex, resolve

    source = scratch / 'src'
    if not source.exists():
        shutil.copytree(checkout / 'tests' / 'manual', source, symlinks=True)
    outcome, reasons, examples, timing = collections.Counter(), collections.Counter(), [], []
    with patch_docutils(source), docutils_namespace():
        app = Sphinx(str(source), str(source), str(scratch / 'en'), str(scratch / '.doctrees' / 'en'), 'html',
                     confoverrides={'language': 'en', 'shared_assets_enabled': '0'}, status=None,
                     warning=None, freshenv=False)
        if not app.env.all_docs:
            app.build(force_all=True)
        for doc in sorted(app.env.all_docs):
            read(app, doc)  # every cached doctree from the sources as they are now
        for doc in sorted(app.env.all_docs):
            path = Path(app.env.doc2path(doc))
            if not path.is_relative_to(source):
                continue
            original = path.read_bytes()
            cached = app.env.get_doctree(doc)
            entries = ParagraphIndex.build(cached, original, str(path)).entries
            if opts.per_page:
                entries = entries[:opts.per_page]
            lines = original.decode('utf-8').split('\n')
            for entry in entries:
                edited = list(lines)
                edited[entry.last] = edited[entry.last].rstrip() + ' oracletoken'
                new = '\n'.join(edited).encode('utf-8')
                tree = app.env.get_doctree(doc)
                started = time.perf_counter()
                try:
                    patches = paragraph_patches(app, doc, tree, original, new)
                except Refused as exc:
                    outcome['refused'] += 1
                    reasons[str(exc).split(' ', 2)[-1] if 'Paragraph' in str(exc) else str(exc)] += 1
                    continue
                timing.append((time.perf_counter() - started) * 1000)
                for patch in patches:
                    resolve(tree, patch.path).replace_self(patch.node)
                path.write_bytes(new)
                try:
                    native = read(app, doc)
                finally:
                    path.write_bytes(original)
                    read(app, doc)  # the cached doctree of the original source again
                if body(native) == body(tree):
                    outcome['equal'] += 1
                else:
                    outcome['different'] += 1
                    if len(examples) < 5:
                        import difflib
                        delta = [line for line in difflib.unified_diff(
                            body(tree).splitlines(), body(native).splitlines(), 'adapter', 'native', n=1, lineterm='')]
                        examples.append((doc, entry.first + 1, delta[:14]))
    timing.sort()
    print(dict(outcome))
    print('refusals', dict(reasons.most_common()))
    if timing:
        print(f'adapter ms per edit: median {timing[len(timing) // 2]:.2f}, max {timing[-1]:.2f}')
    for doc, line, delta in examples:
        print(f'--- {doc}:{line}')
        print('\n'.join(delta))


if __name__ == '__main__':
    main()
