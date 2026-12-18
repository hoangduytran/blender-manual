"""Pair native and grouped MIHR across exact atomic Manual PO selections."""

import argparse
import gettext
from hashlib import sha256
from html import escape
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import pickle
import re
import signal
import sys
from types import SimpleNamespace
from urllib.parse import urlencode

from sphinx.util.nodes import extract_messages

from benchmark_state import Structure, canonical, digest, search_projection


QUOTED = rb'"(?:[^"\\\r\n]|\\[^\r\n])*"'
ENTRY = re.compile(rb'(?m)^msgid (?P<msgid>' + QUOTED + rb'(?:\n' + QUOTED + rb')*)\n'
                   rb'msgstr (?P<msgstr>' + QUOTED + rb'(?:\n' + QUOTED + rb')*)\n?\Z')
MARKER = 'mihr nhóm mẫu'
DIRECT = 'MIHR authoritative document state published '


def decoded(lines):
    return ''.join(json.loads(line) for line in lines)


class Catalogue:
    def __init__(self, original, doc, before):
        self.blocks = original.split(b'\n\n')
        self.targets = {}
        wanted_ref = f'../../manual/{doc}.rst:'.encode()
        for index, block in enumerate(self.blocks):
            if wanted_ref not in block or b'\nmsgctxt ' in block:
                continue
            if not (entry := ENTRY.search(block)):
                continue
            msgid = decoded(entry['msgid'].splitlines())
            if msgid not in before:
                continue
            lines = entry['msgstr'].splitlines()
            if msgid in self.targets or decoded(lines) != before[msgid]:
                raise RuntimeError(f'Invalid catalogue baseline for {msgid!r}')
            self.targets[msgid] = (index, entry.span('msgstr'), lines)
        if before.keys() != self.targets.keys():
            raise RuntimeError(f'Missing catalogue records {before.keys() - self.targets.keys()}')

    def edit(self, replacements):
        blocks = self.blocks.copy()
        for key, value in replacements.items():
            index, (begin, end), lines = self.targets[key]
            prefix = decoded(lines[:-1])
            kept = lines[:-1] if value.startswith(prefix) else [b'""'] * (len(lines)-1)
            tail = value[len(prefix):] if value.startswith(prefix) else value
            serialized = b'\n'.join([*kept, json.dumps(tail, ensure_ascii=False).encode()])
            blocks[index] = blocks[index][:begin] + serialized + blocks[index][end:]
        return b'\n\n'.join(blocks)


class Paragraphs(HTMLParser):
    def __init__(self, page):
        super().__init__(convert_charrefs=True)
        self.paragraphs = []
        self.current = None
        self.feed(page.decode('utf-8'))

    def handle_starttag(self, tag, attrs):
        if tag == 'p':
            self.current = []

    def handle_endtag(self, tag):
        if tag == 'p' and self.current is not None:
            self.paragraphs.append(''.join(self.current))
            self.current = None

    def handle_data(self, data):
        if self.current is not None:
            self.current.append(data)


def find_ready(job, lang, route, expected):
    status, data = job.read_http('/api/search?' + urlencode(
        {'lang': lang, 'q': MARKER+r' [0-9]+', 'regex': 1, 'field': 'msgstr', 'limit': 200}))
    if status != 200:
        return False
    rows = [json.loads(line[6:]) for line in data.splitlines() if line.startswith(b'data: ')]
    if any('error' in row for row in rows) or not any(row.get('done') for row in rows):
        return False
    found = {hit['msgid']: hit['msgstr'] for row in rows for hit in row.get('hits', ())
             if hit['html_page'] == route}
    return found == expected


def one_pass(page, before, after):
    spans = []
    for msgid, old in before.items():
        previous = f'<p>{escape(old)}</p>\n'.encode()
        replacement = f'<p>{escape(after[msgid])}</p>\n'.encode()
        if page.count(previous) != 1:
            return None
        start = page.index(previous)
        spans.append((start, start+len(previous), replacement))
    result, offset = [], 0
    for start, end, replacement in sorted(spans):
        if start < offset:
            return None
        result.extend((page[offset:start], replacement))
        offset = end
    result.append(page[offset:])
    return b''.join(result)


def snapshot(job, lang, doc, parents, expected):
    outputs, doctrees = job.root/lang, job.root/'.doctrees'/lang
    with (doctrees/f'{doc}.doctree').open('rb') as stream:
        tree = pickle.load(stream)
    if (doctrees/'environment.pickle').is_file():
        with (doctrees/'environment.pickle').open('rb') as stream:
            env = pickle.load(stream)
    else:
        from translations.environment_git import EnvironmentGit
        pin = json.loads((job.root/'.translation_cache'/f'{lang}.compile-receipt.json').read_bytes())['environment_git']
        env = EnvironmentGit(Path(pin['parent']), job.repo, job.root, lang).recover(pin['revision'])
    shard = job.root/'.i18n_shards/locale'/lang/'LC_MESSAGES'/f'{doc}.mo'
    with shard.open('rb') as stream:
        mo = gettext.GNUTranslations(stream)
    doc_nodes = {msgid: node for node, msgid in extract_messages(tree) if msgid in expected}
    for msgid, value in expected.items():
        node = doc_nodes[msgid]
        if (mo.gettext(msgid) != value or node.astext() != value.strip('*')
                or not all(child.parent is node for child in node.children)):
            raise RuntimeError(f'Unexpected persisted translation for {msgid}')
    receipt = json.loads((job.root/'.translation_cache'/f'{lang}.compile-receipt.json').read_bytes())
    pending = receipt['invalidation_state']
    if (pending['pending'] or pending['compiled_generation'] != pending['rendered_generation']
            or receipt.get('cache_deferred')):
        raise RuntimeError('Final compiler or render generation is pending')
    docs = {}
    for name in (doc, *parents):
        html = (outputs/f'{name}.html').read_bytes()
        docs[name] = {'bytes': sha256(html).hexdigest(), 'structure': digest(Structure(html).tags)}
    fields = ('dependencies', 'metadata', 'included', 'titles', 'longtitles', 'tocs',
              'toctree_includes', 'files_to_rebuild', 'domaindata', 'repeatable_records',
              'search_index_records', 'indexentries', 'toc_secnumbers', 'toc_fignumbers')
    environment = {}
    for field in fields:
        value = getattr(env, field, None)
        if field in ('included', 'metadata') and isinstance(value, dict):
            value = {name: item for name, item in value.items() if item}
        environment[field] = digest(canonical(value))
    posting, search = search_projection(outputs/'searchindex.js', doc)
    return {'documents': docs, 'tree': digest(canonical(tree)), 'anchors': sorted(tree.ids),
            'environment': environment, 'terms': posting, 'native_index': search,
            'unchanged_freshness': digest({key: ts for key, ts in env.all_docs.items() if key != doc}),
            'generation': pending['compiled_generation'], 'shard': sha256(shard.read_bytes()).hexdigest(),
            'qa': {p.name: sha256(p.read_bytes()).hexdigest() for p in outputs.glob('repeatable*') if p.is_file()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('worktree', type=Path)
    parser.add_argument('checkout', type=Path)
    parser.add_argument('diagnostics', type=Path)
    parser.add_argument('--mode', choices=('native','single','direct'), required=True)
    parser.add_argument('--language', choices=('vi','fr'), default='vi')
    parser.add_argument('--sizes', default='1,2,5,10')
    parser.add_argument('--layouts', default='contiguous,spread')
    parser.add_argument('--schedule')
    parser.add_argument('--audit', action='store_true')
    parser.add_argument('--manifest', type=Path, default=Path(__file__).with_name('qualified-real-workloads.json'))
    parser.add_argument('--document')
    parser.add_argument('--mixed', action='store_true')
    args = parser.parse_args()
    worktree, repo, directory = (p.resolve() for p in (args.worktree, args.checkout, args.diagnostics))
    root = repo/'author-preview'
    markers = (repo/'.manual-browser-fixture', root/'.resource-only-v1')
    if root.is_symlink() or any(marker.is_symlink() or not marker.is_file() for marker in markers):
        parser.error('Use the marked private Manual checkout')
    if directory.is_relative_to(repo):
        parser.error('Keep diagnostics outside the private checkout')
    directory.mkdir()
    sys.path[:0] = [str(worktree/'tests'), str(repo/'tools'), str(repo/'build_files/extensions')]
    from manual_livehtml_lifecycle import AtomicCatalogue
    from manual_warm_benchmark import Benchmark, Conflict, VerifiedPage, attach_audit, stop_on_signal
    import time

    signal.signal(signal.SIGTERM, stop_on_signal)
    job = Benchmark(repo, root, directory, SimpleNamespace(
        languages=('en','vi','fr'), fixture=False, timeout=150, audit=args.audit,
        fast_livehtml=True, poll_ms=10))
    if args.audit:
        job.env['PYTHONPATH'] = (str(Path(__file__).with_name('audit-probe')) + os.pathsep
                                 + job.env.get('PYTHONPATH', ''))
    lang = args.language
    data = json.loads(args.manifest.read_text())
    selected = next(row for group in data for row in group if row['language'] == lang
                    and (args.document is None or row['doc'] == args.document))
    doc, entries = selected['doc'], selected['entries']
    parents = selected['parent_docs']
    schedule = [(layout, int(size)) for size, _, layout in
                (item.partition(':') for item in args.schedule.split(','))] if args.schedule else [
        (layout, int(size)) for layout in args.layouts.split(',') for size in args.sizes.split(',')]
    if args.mode == 'single':
        schedule = [('contiguous', 1)]
    if not all(0 < size <= len(entries) for _, size in schedule):
        parser.error(f'{doc} has only {len(entries)} qualifying paragraphs')
    route = f'/{lang}/{doc}.html'
    html = root/route.lstrip('/')
    before = {entry['msgid']: entry['before'] for entry in entries}
    evidence = directory/'semantic-states.jsonl'

    def checked_page(texts):
        status, body = job.read_http(route)
        received = time.monotonic()
        if status != 200:
            return None
        visible = set(Paragraphs(body).paragraphs)
        return VerifiedPage(received) if texts <= visible else None

    def scope(row):
        doc_html = set(row['document_html'])
        allowed_html = {f'{lang}/{name}.html' for name in (doc,*parents)}
        if (not {f'{lang}/{doc}.html'} <= doc_html <= allowed_html
                or row['doctrees'] != [f'.doctrees/{lang}/{doc}.doctree']
                or row['mo_files'] != [f'.i18n_shards/locale/{lang}/LC_MESSAGES/{doc}.mo']
                or row['shared_files'] or row['link_changes']):
            raise Conflict(f'Unexpected output scope for {doc}')

    with job.exclusive():
        try:
            job.preflight()
            job.warm_start()
            po = AtomicCatalogue(repo/'locale'/lang/'LC_MESSAGES/blender_manual.po', directory/'original.po')
            job.sources.append(po)
            catalogue = Catalogue(po.original, doc, before)
            qa = snapshot(job, lang, doc, parents, before)['qa']
            cases = [('seed', 1, [0])]
            for layout, size in schedule:
                if layout not in {'spread','contiguous'}:
                    raise ValueError(f'Unsupported layout {layout}')
                indices = (list(range(size)) if layout == 'contiguous' or size == 1 else
                           [round(i*(len(entries)-1)/(size-1)) for i in range(size)])
                cases.append((layout, size, indices))
            if args.mixed and args.mode != 'single':
                cases.append(('mixed', 2, [0, len(entries)-1]))
            for trial, (layout, size, indices) in enumerate(cases, 1):
                replacements = {}
                for ordinal in indices:
                    entry = entries[ordinal]
                    ending = (' theo bản đối chiếu' if ordinal%3 == 0 else
                              ' với phần thử dài hơn & đủ' if ordinal%3 == 1 else '')
                    new = entry['before'].removesuffix('.')+f' {MARKER} {ordinal+1}'+ending+'.'
                    replacements[entry['msgid']] = '*'+new+'*' if layout=='mixed' and ordinal==indices[-1] else new
                body = catalogue.edit(replacements)
                for action, payload, changed in (('edit', body, replacements), ('restore', po.original, {})):
                    expected = {**before, **changed}
                    target_text = {expected[entries[i]['msgid']].strip('*') for i in indices}
                    alternate = {key: before[key] for key in replacements}
                    splice = (one_pass(html.read_bytes(), alternate if changed else replacements,
                                       replacements if changed else alternate) if layout != 'mixed' else None)
                    offset = job.logfile.stat().st_size
                    job.measure(f'{layout}-{size}-{action}', trial, po, payload,
                                {lang: lambda: checked_page(target_text)}, validate=scope,
                                reload_paths={lang:route}, http_files={lang:html}, grace=12,
                                search_checks={lang: lambda: find_ready(job, lang, route, changed)},
                                workload='mihr-paragraph')
                    row = job.records[-1]
                    if row['status'] != 'PASS':
                        raise RuntimeError(row['diagnostic'])
                    log = job.read_log(offset)
                    direct = log.count(DIRECT+lang+' generation ')
                    counts = [json.loads(line.split('MIHR authoritative timings ',1)[1])
                              for line in log.splitlines() if 'MIHR authoritative timings ' in line]
                    state = snapshot(job, lang, doc, parents, expected)
                    exact_splice = splice is not None and html.read_bytes() == splice
                    if state['qa'] != qa and layout != 'mixed':
                        raise RuntimeError('QA inventory unexpectedly changed for an eligible paragraph')
                    with evidence.open('a', encoding='utf-8') as stream:
                        print(json.dumps({'trial':trial,'layout':layout,'size':size,'action':action,
                                          'language':lang,'doc':doc,'direct':direct,
                                          'native_updates':len(row['source_counts_from_sphinx']),
                                          'outside_ranges_unchanged': exact_splice,
                                          'authoritative_timings':counts, **state}, ensure_ascii=False),file=stream)
                    if args.mode == 'direct' and layout not in {'seed','mixed'}:
                        if direct != 1 or len(counts) != 1 or row['source_counts_from_sphinx']:
                            raise RuntimeError('Qualified grouped save missed the authoritative path')
                        if not exact_splice:
                            raise RuntimeError('The grouped save changed bytes outside its expected paragraph ranges')
                        timing = counts[0]
                        if (timing['fragment_count'] != size or timing['node_update_count'] != size
                                or any(timing[key] != 1 for key in ('html_publication_count',
                                       'doctree_write_count', 'environment_serialization_count',
                                       'native_index_update_count'))):
                            raise RuntimeError(f'Incorrect grouped transaction counts: {timing}')
                    if layout == 'mixed' and direct:
                        raise RuntimeError('Mixed selection should always use the whole-document fallback')
            if po.read()[0] != po.original:
                raise RuntimeError('Original PO bytes were not restored')
        except (Exception, KeyboardInterrupt) as exc:
            job.add({'case':'benchmark exit','status':'FAIL','diagnostic':str(exc)})
            raise
        finally:
            try:
                job.cleanup()
            finally:
                job.stop()
                if args.audit:
                    attach_audit(job.records, directory)
                (directory/'results.json').write_text(json.dumps(job.records, ensure_ascii=False, indent=2))
    return int(not all(row['status']=='PASS' for row in job.records))


if __name__ == '__main__':
    raise SystemExit(main())
