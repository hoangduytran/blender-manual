#!/usr/bin/env python3
"""Select soak workloads for the Reduced Manual from its own catalogues.

Writes a ``qualified-real-workloads.json`` in the shape ``soak.py`` reads:
one group per language for one page, each entry a translated message that

* belongs to that page only (one PO reference, no context, not fuzzy);
* is a plain sentence in both msgid and msgstr (so the soak can find it);
* is a marker-eligible paragraph of the page's doctree (``is_marked_paragraph``);
* is served verbatim on the built page (so the soak can see it change);
* with ``--baseline``: is bound in the page's MIHR occurrence table stored in
  the compiler receipt by the last native LiveHTML render of that page
  (``marker_occurrences``: complete occurrence set, the element Sphinx wrote
  for each occurrence). This is the authoritative eligibility test; the
  checks above only narrow the candidates.

Usage: reduced_workloads.py PROJECT OUT.json [--page DOC] [--langs vi fr]
With no --page, lists the pages with the most qualifying messages.
Read-only: it never writes inside PROJECT.
"""

import argparse
from html import unescape
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))

from docutils import nodes  # noqa: E402
from docutils.core import publish_doctree  # noqa: E402
from sphinx_intl.catalog import load_po  # noqa: E402
from translations.mihr_paragraph_group import is_marked_paragraph, is_message  # noqa: E402


def parses_as_plain_text(text):
    """Projection only: docutils parses *text* as one paragraph whose single Text is *text*.

    MIHR itself decides with Sphinx's ``_publish_msgstr`` (mihr_parse); Sphinx
    roles are unknown to plain docutils and become problematic nodes here, so
    the projection never counts markup as plain text. Typography is not
    examined: Sphinx's own SmartQuotes runs inside MIHR.
    """
    tree = publish_doctree(text, settings_overrides={
        'report_level': 5, 'halt_level': 5, 'warning_stream': False,
        'file_insertion_enabled': False, 'raw_enabled': False, 'smart_quotes': False})
    return (len(tree) == 1 and type(tree[0]) is nodes.paragraph and len(tree[0]) == 1
            and type(tree[0][0]) is nodes.Text and tree[0].astext() == text)


def candidates(po: Path):
    """(doc, workload entry) for every single-document, context-free, non-fuzzy, singular plain message.

    The catalogue is read with ``sphinx_intl.catalog.load_po`` (one PO reader for the project).
    """
    for message in load_po(str(po)):
        if (not message.id or message.context is not None or message.fuzzy or message.pluralizable
                or not message.locations):
            continue
        docs = {name.removeprefix('../../manual/').removesuffix('.rst') for name, _ in message.locations}
        if len(docs) != 1:
            continue
        msgid, msgstr = message.id, message.string
        # Structural pre-filter only (docutils parse); MIHR itself asks Sphinx.
        # Both sides: an occurrence is captured from the untranslated (msgid) doctree.
        if is_message(msgid) and is_message(msgstr) and parses_as_plain_text(msgid) and parses_as_plain_text(msgstr):
            yield docs.pop(), dict(msgid=msgid, before=msgstr, line=message.locations[0][1] or 0)


def plain_paragraphs(project: Path, lang: str, doc: str) -> dict[int, str]:
    """Source line -> text of the translated marker-eligible paragraphs in *lang*'s doctree.

    Text is opaque: the doctree holds whatever Sphinx made of the msgstr
    (its parse and typography); messages are matched by source line.
    """
    import pickle

    sys.path.insert(0, str(project / 'build_files' / 'extensions'))
    tree = pickle.loads((project / 'build' / 'tests' / '.doctrees' / lang / f'{doc}.doctree').read_bytes())
    source = project / 'tests' / 'manual' / f'{doc}.rst'
    return {node.line: node.astext() for node in tree.findall(nodes.paragraph)
            if node.get('translated') is True
            and is_marked_paragraph(node, source)}


def baseline_table(project: Path, lang: str, doc: str, receipts: Path | None = None) -> set[str] | None:
    receipt = (receipts or project / 'build' / 'tests' / '.translation_cache') / f'{lang}.compile-receipt.json'
    base = (json.loads(receipt.read_bytes()).get('mihr_fragment_base') or {}).get('documents') or {}
    return set(base[doc]['paragraphs']) if doc in base else None


def qualified(project: Path, lang: str):
    """(doc, entry) for each candidate whose paragraph is marker-eligible and served once on its page."""
    po = project / 'tests' / 'locale' / lang / 'LC_MESSAGES' / 'blender_manual.po'
    html_root = project / 'build' / 'tests' / lang
    pages, plain = {}, {}
    for doc, entry in candidates(po):
        page = html_root / f'{doc}.html'
        if not page.is_file():
            continue
        text = pages.setdefault(doc, unescape(page.read_text(encoding='utf-8')))
        if doc not in plain:
            plain[doc] = plain_paragraphs(project, lang, doc)
        shown = plain[doc].get(entry['line'])
        if shown is not None and text.count(shown) == 1:
            yield doc, entry


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('project', type=Path)
    parser.add_argument('out', type=Path, nargs='?')
    parser.add_argument('--page')
    parser.add_argument('--minimum', type=int, default=5, help='qualifying messages needed per language')
    parser.add_argument('--langs', nargs='+', default=['vi', 'fr'])
    parser.add_argument('--baseline', action='store_true',
                        help='keep only messages in the stored MIHR occurrence table of --page')
    parser.add_argument('--receipts', type=Path,
                        help='directory of saved compile receipts (default: the build root\'s)')
    opts = parser.parse_args()
    found = {lang: {} for lang in opts.langs}
    for lang in opts.langs:
        for doc, entry in qualified(opts.project.resolve(), lang):
            found[lang].setdefault(doc, []).append(entry)
    if not opts.page:
        docs = set.intersection(*(set(found[lang]) for lang in opts.langs))
        for doc in sorted(docs, key=lambda d: -min(len(found[lang][d]) for lang in opts.langs))[:10]:
            print(doc, {lang: len(found[lang][doc]) for lang in opts.langs})
        return 0
    if opts.baseline:
        for lang in opts.langs:
            table = baseline_table(opts.project.resolve(), lang, opts.page, opts.receipts)
            if table is None:
                raise SystemExit(f'{lang}: no stored MIHR baseline for {opts.page}; render it natively first')
            found[lang][opts.page] = [entry for entry in found[lang].get(opts.page, []) if entry['msgid'] in table]
    groups = [[dict(language=lang, doc=opts.page, count=len(found[lang].get(opts.page, [])),
                    entries=found[lang].get(opts.page, []))] for lang in opts.langs]
    if any(group[0]['count'] < opts.minimum for group in groups):
        raise SystemExit(f'{opts.page}: fewer than {opts.minimum} qualifying messages in some language')
    opts.out.write_text(json.dumps(groups, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print({group[0]['language']: group[0]['count'] for group in groups})
    return 0


if __name__ == '__main__':
    sys.exit(main())
