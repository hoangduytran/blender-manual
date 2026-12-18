"""English RST adapter against native Sphinx, paragraph by paragraph (owner 16:33 UTC).

Usage: python rst_edit_oracle.py <checkout> <scratch root> [--per-page N] [--language vi]

With ``--language``, the cached doctree and the native read are those of
the translated build (the checkout's catalogues copied into the scratch
root, compiled there by Sphinx): the probe for an English edit's patch
applied to a translation through ``mihr_english.translate_patches`` (the
page's catalogue decides: a re-wrap keeps the translation, an untranslated
message renders the new English text, a translated one is refused). Kinds
are split by the cached paragraph's state: ``translated`` or ``english``.

Copies the checkout's English sources (``tests/manual``) into
``<scratch root>/src`` and builds them once with plain Sphinx (no managed
tags; the Manual's configuration keeps native behavior for an unmanaged
output). Then, for each indexed paragraph (at most N per page), applies
each edit of ``edits`` (a word appended, a word put first, markup and quotes
in mid-line, a line deleted, two lines rewrapped into one, two paragraphs in
one save; and two structural edits, a blank line inside and an indentation
change, which must be refused) and compares:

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
import re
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


def _text_start(line, node):
    """Where a paragraph's text starts on its first line (end-anchored, as the index matches it)."""
    return len(line.rstrip()) - len(node.rawsource.splitlines()[0].strip())


def edits(lines, entry, node, following):
    """(kind, edited lines or None, structural) for one indexed paragraph.

    Text edits must equal native Sphinx or be refused; structural edits must
    be refused.
    """
    last, first = entry.last, entry.first

    def changed(*pairs):
        edited = list(lines)
        for index, text in pairs:
            edited[index] = text
        return edited

    yield 'append', changed((last, lines[last].rstrip() + ' oracletoken')), False
    at = _text_start(lines[first], node)
    yield 'first-word', changed((first, lines[first][:at] + 'Oracle ' + lines[first][at:])), False
    line = lines[last]
    words = [i for i, char in enumerate(line) if char == ' ' and i > len(line) - len(line.lstrip())]
    if words:
        middle = words[len(words) // 2]
        yield 'mid-markup', changed((last, line[:middle] + ' "quoted" *emph* ``code``' + line[middle:])), False
    if last - first >= 2:
        yield 'delete-line', lines[:first + 1] + lines[first + 2:], False
    if last > first:
        yield 'rewrap', (lines[:last - 1] + [lines[last - 1].rstrip() + ' ' + lines[last].strip()]
                         + lines[last + 1:]), False
        yield 'blank-inside', lines[:last] + [''] + lines[last:], True
    if following is not None:
        yield 'two-paragraphs', changed((last, lines[last].rstrip() + ' oracletoken'),
                                        (following.last, lines[following.last].rstrip() + ' oracletwo')), False
    yield 'indent', changed((last, '  ' + lines[last])) if last > first else None, True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('checkout', type=Path)
    parser.add_argument('scratch', type=Path)
    parser.add_argument('--per-page', type=int, default=0)
    parser.add_argument('--language', default='en')
    opts = parser.parse_args()
    checkout, scratch = opts.checkout.resolve(), opts.scratch.resolve()
    sys.path.insert(0, str(checkout / 'build_files' / 'extensions'))
    sys.path.insert(0, str(Path(__file__).resolve().parents[5] / 'tools'))
    from sphinx.application import Sphinx
    from sphinx.util.docutils import docutils_namespace, patch_docutils

    from translations.mihr_english import translate_patches
    from translations.mihr_rst_edit import Refused, paragraph_patches
    from translations.mihr_rst_index import ParagraphIndex, resolve

    source = scratch / 'src'
    if not source.exists():
        shutil.copytree(checkout / 'tests' / 'manual', source, symlinks=True)
    lang = opts.language
    overrides = {'language': lang, 'shared_assets_enabled': '0'}
    if lang != 'en':
        locale = scratch / 'locale'
        if not locale.exists():
            shutil.copytree(checkout / 'tests' / 'locale' / lang, locale / lang)
            # The Manual's configuration turns Sphinx's own .mo writer off
            # (``gettext_auto_build = False``): compile the copy here, without
            # fuzzy entries, as the Manual's strict policy installs them.
            from sphinx.util.i18n import CatalogInfo
            CatalogInfo(str(locale / lang / 'LC_MESSAGES'), 'blender_manual', 'utf-8').write_mo(lang)
        overrides.update(locale_dirs=[str(locale)], gettext_compact='blender_manual')
    outcome, reasons, examples, timing = collections.Counter(), collections.Counter(), [], []
    with patch_docutils(source), docutils_namespace():
        app = Sphinx(str(source), str(source), str(scratch / lang), str(scratch / '.doctrees' / lang), 'html',
                     confoverrides=overrides, status=None,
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
            indexed = sorted(ParagraphIndex.build(cached, original, str(path)).entries, key=lambda e: e.first)
            for number, entry in enumerate(entries):
                node = resolve(cached, entry.path)
                following = indexed[indexed.index(entry) + 1] if indexed.index(entry) + 1 < len(indexed) else None
                for kind, edited, structural in edits(lines, entry, node, following):
                    if edited is None or edited == lines:
                        continue
                    new = '\n'.join(edited).encode('utf-8')
                    tree = app.env.get_doctree(doc)
                    started = time.perf_counter()
                    if lang != 'en':
                        # The cached paragraph's state, as the translation sees it.
                        kind = f"{kind}/{'translated' if node.get('translated') else 'english'}"
                    try:
                        patches = paragraph_patches(app, doc, tree, original, new)
                        if lang != 'en' and not structural:
                            # What the translated adapter makes of each patch
                            # through this page's catalogue (ENGLISH-RST §6g).
                            patches = translate_patches(app, doc, tree, patches)
                    except Refused as exc:
                        outcome[(kind, 'refused')] += 1
                        reasons[(kind, re.sub(r'\d+(-\d+)?', 'N', str(exc)))] += 1
                        continue
                    if structural:
                        outcome[(kind, 'ACCEPTED-STRUCTURAL')] += 1
                        examples.append((doc, entry.first + 1, kind, []))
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
                        outcome[(kind, 'equal')] += 1
                    else:
                        outcome[(kind, 'different')] += 1
                        if len(examples) < 8:
                            import difflib
                            delta = [line for line in difflib.unified_diff(
                                body(tree).splitlines(), body(native).splitlines(), 'adapter', 'native', n=1,
                                lineterm='')]
                            examples.append((doc, entry.first + 1, kind, delta[:14]))
    timing.sort()
    for key in sorted(outcome):
        print(*key, outcome[key])
    for (kind, reason), count in sorted(reasons.items()):
        print('refused', kind, count, reason)
    if timing:
        print(f'adapter ms per edit: median {timing[len(timing) // 2]:.2f}, max {timing[-1]:.2f}')
    for doc, line, kind, delta in examples:
        print(f'--- {doc}:{line} {kind}')
        print('\n'.join(delta))


if __name__ == '__main__':
    main()
