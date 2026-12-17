#!/usr/bin/env python3
"""Select soak workloads for the Reduced Manual from its own catalogues.

Writes a ``qualified-real-workloads.json`` in the shape ``soak.py`` reads:
one group per language for one page, each entry a translated message that

* belongs to that page only (one PO reference, no context, not fuzzy);
* is a plain sentence in both msgid and msgstr (MIHR's eligibility class);
* is a standalone plain paragraph of the page's doctree (MIHR's paragraph
  table holds only those: ``is_plain_paragraph``);
* is served verbatim on the built page (so the soak can see it change);
* with ``--baseline``: is bound in the page's MIHR paragraph table stored in
  the compiler receipt by the last native LiveHTML render of that page
  (``native_occurrences``: complete occurrence set, single-line source
  paragraph whose text equals its msgid, exact rendered fragment in the page).
  This is the authoritative eligibility test; the checks above only narrow
  the candidates.

Usage: reduced_workloads.py PROJECT OUT.json [--page DOC] [--langs vi fr]
With no --page, lists the pages with the most qualifying messages.
Read-only: it never writes inside PROJECT.
"""

import argparse
from html import unescape
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))

from translations.mihr_paragraph_group import is_plain_paragraph, is_sentence, shown, source_message  # noqa: E402
from types import SimpleNamespace as NS  # noqa: E402

QUOTED = r'"(?:[^"\\\r\n]|\\[^\r\n])*"'
ENTRY = re.compile(r'(?m)^msgid (?P<msgid>' + QUOTED + r'(?:\n' + QUOTED + r')*)\n'
                   r'msgstr (?P<msgstr>' + QUOTED + r'(?:\n' + QUOTED + r')*)\n?\Z')
REFERENCE = re.compile(r'^#: (.+)$', re.M)


def decoded(text):
    return ''.join(json.loads(line) for line in text.splitlines())


def candidates(po: Path):
    for block in po.read_text(encoding='utf-8').split('\n\n'):
        if '\nmsgctxt ' in block or block.startswith('msgctxt ') or re.search(r'^#,.*fuzzy', block, re.M):
            continue
        if not (entry := ENTRY.search(block)):
            continue
        references = [ref for line in REFERENCE.findall(block) for ref in line.split()]
        docs = {ref.rsplit(':', 1)[0].removeprefix('../../manual/').removesuffix('.rst') for ref in references}
        if len(docs) != 1:
            continue
        msgid, msgstr = decoded(entry['msgid']), decoded(entry['msgstr'])
        if msgstr and is_sentence(msgid) and is_sentence(msgstr):
            line = int(references[0].rsplit(':', 1)[1]) if references[0].rsplit(':', 1)[1].isdigit() else 0
            yield docs.pop(), dict(msgid=msgid, before=msgstr, line=line,
                                   po_string_lines=entry['msgstr'].count('\n') + 1)


def plain_paragraphs(project: Path, lang: str, doc: str) -> set[str]:
    import pickle
    from docutils import nodes

    sys.path.insert(0, str(project / 'build_files' / 'extensions'))
    tree = pickle.loads((project / 'build' / 'tests' / '.doctrees' / lang / f'{doc}.doctree').read_bytes())
    source = project / 'tests' / 'manual' / f'{doc}.rst'
    return {source_message(node) for node in tree.findall(nodes.paragraph) if is_plain_paragraph(node, source)}


def baseline_table(project: Path, lang: str, doc: str, receipts: Path | None = None) -> set[str] | None:
    receipt = (receipts or project / 'build' / 'tests' / '.translation_cache') / f'{lang}.compile-receipt.json'
    base = (json.loads(receipt.read_bytes()).get('mihr_fragment_base') or {}).get('documents') or {}
    return set(base[doc]['paragraphs']) if doc in base else None


def _html_app(language):
    return NS(config=NS(language=language, smartquotes=True, smartquotes_action='qDe',
                        smartquotes_excludes={'languages': ['ja', 'zh_CN', 'zh_TW'], 'builders': ['man', 'text']}),
              builder=NS(name='html'), env=NS(settings={'language_code': language}))


def qualified(project: Path, lang: str):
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
        # The page and doctree hold the text after Sphinx's SmartQuotes (CP-3 step 4).
        before = shown(_html_app(lang), entry['before'])
        if text.count(before) == 1 and before in plain[doc]:
            yield doc, entry


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('project', type=Path)
    parser.add_argument('out', type=Path, nargs='?')
    parser.add_argument('--page')
    parser.add_argument('--minimum', type=int, default=5, help='qualifying messages needed per language')
    parser.add_argument('--langs', nargs='+', default=['vi', 'fr'])
    parser.add_argument('--baseline', action='store_true',
                        help='keep only messages in the stored MIHR paragraph table of --page')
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
