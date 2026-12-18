"""Does Sphinx's own paragraph parse reproduce each cached English paragraph? (English RST, owner 16:33)

Usage: python rst_paragraph_reparse.py <checkout> <scratch build root> [doc,doc,...]

The scratch root is a plain, unmanaged Sphinx output (no managed-root
marker, no Stage 5D tags; the Manual's configuration keeps native behavior
for it), for example ``<checkout>/build/rst-reparse``.
Copies the English doctrees into it (never writes the checkout's builds),
opens a Sphinx application on them, and for every paragraph that
``mihr_rst_index`` locates re-parses the paragraph's own source text with
the parse MIHR already uses for translations (``mihr_parse.parsed_once``,
inline markup allowed). It compares the result with the cached node, both
printed by docutils' ``pformat``. A paragraph whose re-parse reproduces
its node is one MIHR could render for a text edit under the same rules;
the rest must render natively. Reports counts by outcome and parent type.
"""
import collections
from pathlib import Path
import shutil
import sys
import textwrap


def main():
    checkout = Path(sys.argv[1]).resolve()
    scratch = Path(sys.argv[2]).resolve()
    only = set(sys.argv[3].split(',')) if len(sys.argv) > 3 else None
    sys.path.insert(0, str(checkout / 'build_files' / 'extensions'))
    sys.path.insert(0, str(Path(__file__).resolve().parents[5] / 'tools'))
    from sphinx.application import Sphinx
    from sphinx.util.docutils import docutils_namespace, patch_docutils

    from translations.mihr_parse import parsed_once
    from translations.mihr_rst_index import ParagraphIndex, resolve

    scratch.mkdir(parents=True, exist_ok=True)
    doctrees = scratch / '.doctrees' / 'en'
    if not doctrees.exists():
        shutil.copytree(checkout / 'build/tests/.doctrees/en', doctrees)
    source_dir = checkout / 'tests' / 'manual'
    outcome, refused = collections.Counter(), collections.Counter()
    examples = []
    with patch_docutils(source_dir), docutils_namespace():
        app = Sphinx(str(source_dir), str(source_dir), str(scratch / 'en'), str(doctrees), 'html',
                     confoverrides={'language': 'en', 'shared_assets_enabled': '0'}, status=None,
                     warning=None, freshenv=False)
        print('environment documents', len(app.env.all_docs))
        for doc in sorted(app.env.all_docs):
            if only and doc not in only:
                continue
            path = Path(app.env.doc2path(doc))
            doctree = app.env.get_doctree(doc)
            index = ParagraphIndex.build(doctree, path.read_bytes(), str(path))
            lines = path.read_text(encoding='utf-8').splitlines()
            for entry in index.entries:
                node = resolve(doctree, entry.path)
                block = lines[entry.first:entry.last + 1]
                if entry.marker:
                    block[0] = block[0][block[0].index(node.rawsource.splitlines()[0].strip()):]
                text = textwrap.dedent('\n'.join(line if n == 0 else line for n, line in enumerate(block)))
                text = '\n'.join(line.strip() for line in text.splitlines())
                patch = parsed_once(app, doc, doctree, node, path, text, inline=True)
                parent = type(node.parent).__name__
                if patch is None:
                    outcome['refused'] += 1
                    refused[parent] += 1
                elif patch.pformat() == node.pformat():
                    outcome['identical'] += 1
                else:
                    outcome['different'] += 1
                    if len(examples) < 5:
                        examples.append((doc, entry.first + 1, node.pformat()[:300], patch.pformat()[:300]))
    print(dict(outcome))
    print('refused by parent', dict(refused.most_common()))
    for doc, line, old, new in examples:
        print(f'--- {doc}:{line}\n{old}\n+++\n{new}')


if __name__ == '__main__':
    main()
