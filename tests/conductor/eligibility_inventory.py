#!/usr/bin/env python3
"""Checkpoint 3A: inventory of MIHR eligibility over a built Manual's real messages.

For every translated catalogue message (non-empty msgstr, not fuzzy) the
English doctrees are searched for its gettext occurrences (Sphinx's own
``extract_messages``). Each message gets

* a structural category from its occurrence nodes (paragraph, list item,
  nested list item, definition list, admonition, table cell, caption,
  heading, other:<node>),
* properties: inline markup kinds (emphasis, strong, literal, role/xref,
  reference, other inline), multi-line source, repeated within a page,
  shared across pages, included fragment, msgstr parses as one plain Text paragraph,
  markup-changing translation,
* data-integrity findings, kept apart from structural limits: the catalogue's
  ``#:`` locations disagree with the doctree occurrences (stale), or no
  occurrence exists in this build (outside the build or obsolete),
* ``eligible_now``: the current MIHR paragraph rule (msgstr parses as plain
  text, standalone paragraph directly under a section or document, one Text
  node, no attributes, single-line source, owned by the page's own source,
  catalogue locations current), and the first blocking reason otherwise.

``eligible_now`` reproduces the static part of the rule in
``translations.mihr_paragraph_group`` (``is_message``, ``is_plain_paragraph``,
the single-line capture of ``capture_source``); the rendered-fragment check
(exact ``<p>`` in the page) is runtime evidence and is reported separately by
``reduced_workloads.py --baseline``.

Usage: eligibility_inventory.py PROJECT OUT.json [--langs vi fr]
Read-only: loads doctrees and catalogues, writes OUT.json only.
"""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import pickle
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'build_files' / 'extensions'))

from docutils import nodes  # noqa: E402
from sphinx import addnodes  # noqa: E402
from sphinx.util.nodes import extract_messages  # noqa: E402

from translations.mihr_paragraph_group import is_message, is_plain_paragraph  # noqa: E402
from docutils.core import publish_doctree  # noqa: E402

QUOTED = r'"(?:[^"\\\r\n]|\\[^\r\n])*"'
FIELD = re.compile(r'(?m)^(msgctxt|msgid|msgstr) (' + QUOTED + r'(?:\n' + QUOTED + r')*)')
MARKUP = re.compile(r'(\*\*?[^*\s]|`|:[a-z]+:|\|[^|\s]+\||\[\d+\]_|_\b)')
REASONS = ('stale_location', 'not_in_build', 'heading', 'caption', 'table', 'admonition', 'definition_list',
           'nested_list', 'list_item', 'other_node', 'inline_markup', 'included_fragment', 'multi_line',
           'markup_changing', 'not_plain_text', 'repeated_or_shared', 'node_attributes')


def _decode(value):
    return ''.join(json.loads(line) for line in value.splitlines())


def catalogue(path):
    """msgid -> dict(msgstr, fuzzy, context, references) for every entry."""
    entries = {}
    for block in path.read_text(encoding='utf-8').split('\n\n'):
        if block.lstrip().startswith('#~'):
            continue
        fields = {name: _decode(value) for name, value in FIELD.findall(block)}
        if 'msgid' not in fields or not fields['msgid']:
            continue
        references = [ref for line in re.findall(r'(?m)^#: (.+)$', block) for ref in line.split()]
        entries[fields['msgid']] = dict(
            msgstr=fields.get('msgstr', ''), fuzzy=bool(re.search(r'(?m)^#,.*\bfuzzy\b', block)),
            context='msgctxt' in fields, references=references)
    return entries


def _category(node):
    if isinstance(node, (nodes.title, nodes.subtitle, nodes.rubric)):
        return 'heading'
    if isinstance(node, nodes.caption):
        return 'caption'
    lists, parent = 0, node.parent
    kinds = set()
    while parent is not None:
        if isinstance(parent, nodes.list_item):
            lists += 1
        elif isinstance(parent, (nodes.definition_list_item, nodes.term, nodes.definition)):
            kinds.add('definition_list')
        elif isinstance(parent, nodes.Admonition):
            kinds.add('admonition')
        elif isinstance(parent, (nodes.entry, nodes.table)):
            kinds.add('table')
        parent = parent.parent
    for kind in ('table', 'admonition', 'definition_list'):
        if kind in kinds:
            return kind
    if lists:
        return 'nested_list' if lists > 1 else 'list_item'
    if isinstance(node, nodes.paragraph):
        return 'paragraph'
    if isinstance(node, nodes.term):
        return 'definition_list'
    return f'other:{type(node).__name__}'


def _inline(node):
    kinds = set()
    for child in node.findall(include_self=False):
        if isinstance(child, nodes.Text):
            continue
        if isinstance(child, nodes.strong):
            kinds.add('strong')
        elif isinstance(child, nodes.emphasis):
            kinds.add('emphasis')
        elif isinstance(child, (nodes.literal, addnodes.literal_emphasis)):
            kinds.add('literal')
        elif isinstance(child, (addnodes.pending_xref, addnodes.download_reference)):
            kinds.add('role_xref')
        elif isinstance(child, nodes.reference):
            kinds.add('reference')
        elif isinstance(child, (nodes.inline, nodes.abbreviation, nodes.image, nodes.substitution_reference)):
            kinds.add('role_inline')
        else:
            kinds.add('other_inline')
    return kinds


def occurrences(project, srcdir, doctrees=None):
    """msgid -> [(doc, source_relative, line, node facts)] from the English doctrees."""
    found = defaultdict(list)
    doctrees = doctrees or project / 'build' / 'tests' / '.doctrees' / 'en'
    if not doctrees.is_dir():
        doctrees = project / 'build' / '.doctrees' / 'en'
    for path in sorted(doctrees.rglob('*.doctree')):
        doc = path.relative_to(doctrees).with_suffix('').as_posix()
        tree = pickle.loads(path.read_bytes())
        own = (srcdir / f'{doc}.rst').resolve()
        for node, msgid in extract_messages(tree):
            source = Path(node.source).resolve() if node.source else None
            relative = source.relative_to(srcdir.resolve()).as_posix() if source and source.is_relative_to(
                srcdir.resolve()) else None
            found[msgid].append(dict(
                doc=doc, source=relative, line=node.line, included=source != own,
                category='paragraph' if source and is_plain_paragraph(node, source) else _category(node),
                inline=sorted(_inline(node)),
                multi_line='\n' in (node.rawsource or ''),
                plain=bool(source and is_plain_paragraph(node, source)),
                attributes=any(v for k, v in node.attributes.items()
                               if k not in ('translated', 'classes', 'ids', 'names', 'dupnames', 'backrefs'))))
    return found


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


def classify(msgid, entry, rows, srcdir_name, language=None):
    facts = dict(categories=sorted({row['category'] for row in rows}),
                 inline=sorted({kind for row in rows for kind in row['inline']}),
                 multi_line=any(row['multi_line'] for row in rows),
                 included=any(row['included'] for row in rows),
                 pages=len({row['doc'] for row in rows}), occurrences=len(rows),
                 plain_text=is_message(entry['msgstr']) and parses_as_plain_text(entry['msgstr']),
                 markup_changing=bool(MARKUP.findall(entry['msgstr'])) != bool(MARKUP.findall(msgid))
                 or sorted(MARKUP.findall(entry['msgstr'])) != sorted(MARKUP.findall(msgid)))
    referenced = {ref.split(f'{srcdir_name}/', 1)[-1] for ref in entry['references'] if f'{srcdir_name}/' in ref}
    built = {f"{row['source']}:{row['line']}" for row in rows if row['source']}
    built_files = {row['source'] for row in rows if row['source']}
    reasons = []
    if not rows:
        reasons.append('not_in_build')
    elif {ref for ref in referenced if ref.rsplit(':', 1)[0] in built_files} != built:
        # The catalogue's #: locations (file and line) differ from the doctree's
        # occurrences in this build: stale catalogue data, not a rendering limit.
        reasons.append('stale_location')
    for category in ('heading', 'caption', 'table', 'admonition', 'definition_list', 'nested_list', 'list_item'):
        if category in facts['categories']:
            reasons.append(category)
    if any(c.startswith('other:') for c in facts['categories']):
        reasons.append('other_node')
    if facts['inline']:
        reasons.append('inline_markup')
    if facts['included']:
        reasons.append('included_fragment')
    # CP-3 step 2: a paragraph written over several source lines is compared
    # as gettext joins it (source_message); multi_line stays a recorded fact.
    if facts['multi_line'] and not all(row['category'] == 'paragraph' for row in rows):
        reasons.append('multi_line')
    if facts['markup_changing']:
        reasons.append('markup_changing')
    if not facts['plain_text']:
        reasons.append('not_plain_text')
    if facts['occurrences'] > 1:
        reasons.append('repeated_or_shared')
    if rows and not reasons and not all(row['plain'] for row in rows):
        reasons.append('node_attributes')
    facts['reasons'] = reasons
    facts['eligible_now'] = not reasons
    return facts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--langs', nargs='+', default=['vi', 'fr'])
    parser.add_argument('--locale-dir', default='tests/locale')
    parser.add_argument('--source-dir', default='tests/manual')
    parser.add_argument('--doctrees', type=Path, help='English doctree directory (default build/tests/.doctrees/en)')
    options = parser.parse_args()
    project = options.project.resolve()
    srcdir = project / options.source_dir
    found = occurrences(project, srcdir, options.doctrees)
    report = dict(project=str(project), english_messages_in_build=len(found), languages={})
    for lang in options.langs:
        entries = catalogue(project / options.locale_dir / lang / 'LC_MESSAGES' / 'blender_manual.po')
        totals = Counter(entries=len(entries))
        first, any_reason, categories, inline, eligible_pages = Counter(), Counter(), Counter(), Counter(), Counter()
        samples = defaultdict(list)
        blocked_only = Counter()
        shared = []
        for msgid, entry in entries.items():
            if entry['context']:
                totals['context_entries'] += 1
                continue
            if not entry['msgstr']:
                totals['untranslated'] += 1
                continue
            if entry['fuzzy']:
                totals['fuzzy'] += 1
                continue
            rows = found.get(msgid, [])
            if not rows and not any(f'{srcdir.name}/' in ref for ref in entry['references']):
                totals['no_location'] += 1
            facts = classify(msgid, entry, rows, srcdir.name, lang)
            if not rows:
                totals['translated_not_in_build'] += 1
                continue
            totals['translated_in_build'] += 1
            totals['occurrences_in_build'] += facts['occurrences']
            for category in facts['categories']:
                categories[category] += 1
            for kind in facts['inline']:
                inline[kind] += 1
            if facts['eligible_now']:
                totals['eligible_now'] += 1
                totals['eligible_occurrences'] += facts['occurrences']
                eligible_pages[rows[0]['doc']] += 1
            else:
                first[facts['reasons'][0]] += 1
                for reason in facts['reasons']:
                    any_reason[reason] += 1
                    if len(samples[reason]) < 5:
                        samples[reason].append(dict(msgid=msgid[:160], msgstr=entry['msgstr'][:160],
                                                    pages=sorted({row['doc'] for row in rows})[:4]))
            # What lifting one category (or a pair) alone would add.
            if facts['reasons']:
                blocked_only['+'.join(sorted(set(facts['reasons'])))] += 1
            if facts['reasons'] == ['repeated_or_shared']:
                # Eligible in every other respect: candidates for the shared-message route.
                shared.append(dict(msgid=msgid, msgstr=entry['msgstr'],
                                   occurrences=[[row['doc'], row['source'], row['line']] for row in rows]))
        in_build = totals['translated_in_build'] or 1
        report['languages'][lang] = dict(
            totals=dict(totals), coverage_now=round(totals['eligible_now'] / in_build, 4),
            first_blocking_reason=dict(first.most_common()), any_blocking_reason=dict(any_reason.most_common()),
            categories=dict(categories.most_common()), inline_kinds=dict(inline.most_common()),
            eligible_by_page=dict(eligible_pages.most_common(20)),
            blocked_only_by=dict(blocked_only.most_common(25)), shared_candidates=shared, samples=samples)
    options.out.write_text(json.dumps(report, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps({lang: dict(coverage_now=data['coverage_now'], totals=data['totals'],
                                 first=data['first_blocking_reason'],
                                 blocked_only_by=dict(list(data['blocked_only_by'].items())[:12]))
                      for lang, data in report['languages'].items()},
                     indent=1))


if __name__ == '__main__':
    main()
