"""One guarded Full Manual benchmark mode with persisted semantics as evidence."""

import argparse
from dataclasses import asdict, is_dataclass
import gettext
from hashlib import sha256
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import pickle
import re
import signal
import sys
import time
from types import SimpleNamespace

from docutils import nodes


WORKLOADS = {
    'vi-align': ('vi', 'scene_layout/object/editing/transform/align_objects', 12,
                 'The Align tool is used to align multiple selected objects so they line up on a specified axis.'),
    'vi-layout': ('vi', 'advanced/blender_directory_layout', 7,
                  'This page documents the different directories used by Blender.'),
    'fr-layout': ('fr', 'advanced/blender_directory_layout', 7,
                  'This page documents the different directories used by Blender.'),
}
DIRECT_MARKER = 'MIHR authoritative document state published '


def canonical(value):
    if isinstance(value, nodes.Node):
        meta = [type(value).__name__, getattr(value, 'rawsource', None), value.source, value.line]
        if isinstance(value, nodes.Text):
            return [*meta, value.astext()]
        return [*meta, canonical(value.attributes), [canonical(child) for child in value.children]]
    if is_dataclass(value):
        return canonical(asdict(value))
    if isinstance(value, dict):
        return {repr(k): canonical(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [canonical(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return sorted(map(repr, value))
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (str, int, bool, float)) or value is None:
        return value
    return type(value).__name__, sha256(pickle.dumps(value)).hexdigest()


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


class Structure(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.tags = []
        self.feed(html.decode('utf-8'))

    def handle_starttag(self, tag, attrs):
        self.tags.append([tag, sorted(attrs)])

    def handle_endtag(self, tag):
        self.tags.append(['/'+tag])


def search_projection(path, doc):
    data = json.loads(path.read_text(encoding='utf-8').strip()
                      .removeprefix('Search.setIndex(').removesuffix(')'))
    docs = data['docnames']
    position = docs.index(doc)
    for field in ('terms', 'titleterms'):
        data[field] = {term: set(posts if isinstance(posts, list) else [posts])
                       for term, posts in data[field].items()}
    posting = {field: sorted(word for word, posts in data[field].items() if position in posts)
               for field in ('terms', 'titleterms')}
    fields = {
        field: digest({word: sorted(docs[idx] for idx in posts) for word, posts in data[field].items()}
                      if field in ('terms', 'titleterms') else data[field])
        for field in data
    }
    return posting, fields


def state(job, lang, doc, msgid, expected, parents):
    started = time.monotonic()
    outputs = job.root/lang
    doctrees = job.root/'.doctrees'/lang
    with (doctrees/f'{doc}.doctree').open('rb') as stream:
        doctree = pickle.load(stream)
    with (doctrees/'environment.pickle').open('rb') as stream:
        env = pickle.load(stream)
    shard = job.root/'.i18n_shards/locale'/lang/'LC_MESSAGES'/f'{doc}.mo'
    with shard.open('rb') as stream:
        translation = gettext.GNUTranslations(stream).gettext(msgid)
    node, = [p for p in doctree.findall(nodes.paragraph) if p.rawsource == msgid]
    if (translation != expected or node.astext() != expected or not node.get('translated')
            or not all(child.parent is node for child in node.children)):
        raise RuntimeError('The native MO or persisted transition is inconsistent')
    receipt = json.loads((job.root/'.translation_cache'/f'{lang}.compile-receipt.json').read_bytes())
    invalidation = receipt['invalidation_state']
    if (invalidation['pending'] or invalidation['compiled_generation'] != invalidation['rendered_generation']
            or receipt.get('cache_deferred')):
        raise RuntimeError('The timed generation remains pending')
    documents = {}
    for slug in [doc, *sorted(parents)]:
        html = (outputs/f'{slug}.html').read_bytes()
        normalized = re.sub(rb'(Last updated on )\d{4}-\d{2}-\d{2}', rb'\1<DATE>', html)
        documents[slug] = {'bytes': sha256(html).hexdigest(),
                           'date_normalized': sha256(normalized).hexdigest(),
                           'structure': digest(Structure(normalized).tags)}
    posting, search_fields = search_projection(outputs/'searchindex.js', doc)
    qa = {path.name: sha256(path.read_bytes()).hexdigest()
          for path in outputs.glob('repeatable*') if path.is_file()}
    env_names = ('dependencies', 'metadata', 'included', 'titles', 'longtitles', 'tocs',
                 'toctree_includes', 'files_to_rebuild', 'domaindata', 'repeatable_records',
                 'search_index_records', 'indexentries', 'toc_secnumbers', 'toc_fignumbers')
    environment = {}
    for field in env_names:
        value = getattr(env, field, None)
        if field in ('included', 'metadata') and isinstance(value, dict):
            value = {name: item for name, item in value.items() if item}
        environment[field] = digest(canonical(value))
    mtime_floor = max(shard.stat().st_mtime_ns, Path(node.source).stat().st_mtime_ns) // 1000
    if env.all_docs[doc] < mtime_floor:
        raise RuntimeError('The saved environment is older than its RST or gettext shard')
    return {'documents': documents, 'doctree': digest(canonical(doctree)),
            'paragraph': canonical(node), 'anchors': sorted(doctree.ids), 'environment': environment,
            'all_docs': digest(sorted(env.all_docs)), 'freshness_us': env.all_docs[doc],
            'unrelated_freshness': digest({name: stamp for name, stamp in env.all_docs.items() if name != doc}),
            'mo_value': translation, 'mo_hash': sha256(shard.read_bytes()).hexdigest(),
            'generation': invalidation['compiled_generation'], 'qa': qa,
            'search_posting': posting, 'search_fields': search_fields,
            'diagnostic_read_s': time.monotonic()-started}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('worktree', type=Path)
    parser.add_argument('checkout', type=Path)
    parser.add_argument('diagnostics', type=Path)
    parser.add_argument('--mode', choices=('native', 'early', 'direct'), required=True)
    parser.add_argument('--workload', choices=WORKLOADS, default='vi-align')
    parser.add_argument('--repeats', type=int, default=4)
    parser.add_argument('--poll-ms', type=float, default=10)
    parser.add_argument('--audit', action='store_true')
    args = parser.parse_args()
    worktree, repo, directory = (path.resolve() for path in (args.worktree, args.checkout, args.diagnostics))
    root = repo/'author-preview'
    markers = (repo/'.manual-browser-fixture', root/'.resource-only-v1')
    if root.is_symlink() or any(path.is_symlink() or not path.is_file() for path in markers):
        parser.error('Use the marked full Manual fixture and its owned author-preview root')
    if directory.is_relative_to(repo):
        parser.error('Keep diagnostics outside the fixture')
    directory.mkdir()
    sys.path[:0] = [str(worktree/'tests'), str(repo/'tools'), str(repo/'build_files/extensions')]
    from manual_livehtml_lifecycle import AtomicCatalogue
    from manual_warm_benchmark import Benchmark, attach_audit, stop_on_signal, translation_sample

    signal.signal(signal.SIGTERM, stop_on_signal)
    job = Benchmark(repo, root, directory, SimpleNamespace(
        languages=('en', 'vi', 'fr'), fixture=False, timeout=150, audit=args.audit,
        fast_livehtml=True, poll_ms=args.poll_ms))
    job.env.update(BF_LIVEHTML_MIHR='1',
                   BF_LIVEHTML_MIHR_FRAGMENT=str(int(args.mode != 'native')),
                   BF_LIVEHTML_MIHR_AUTHORITATIVE=str(int(args.mode == 'direct')))
    if args.audit:
        job.env['PYTHONPATH'] = str(Path(__file__).with_name('audit-probe')) + os.pathsep + job.env.get('PYTHONPATH', '')
    if os.environ.get('GUARD_TRACE') == '1' and not args.audit:
        job.env['BF_AUTHORITATIVE_GUARD_TRACE'] = str(directory/'guard-trace.jsonl')
        job.env['PYTHONPATH'] = str(Path(__file__).with_name('guard-probe')) + os.pathsep + job.env.get('PYTHONPATH', '')
    lang, doc, line, msgid = WORKLOADS[args.workload]
    suffix = ' pendant la vérification.' if lang == 'fr' else ' trong bản xem thử.'
    route = f'/{lang}/{doc}.html'
    html = root/route.lstrip('/')
    evidence = directory/'semantic-states.jsonl'
    with job.exclusive():
        try:
            job.preflight()
            job.warm_start()
            parents = job.publication_scope(lang).get(doc, [])
            po = AtomicCatalogue(repo/'locale'/lang/'LC_MESSAGES'/'blender_manual.po', directory/f'{lang}-original.po')
            job.sources.append(po)
            original, changed = translation_sample(
                po.original, msgid=msgid, reference=f'#: ../../manual/{doc}.rst:{line}'.encode(),
                replacement=lambda text: text.removesuffix('.')+suffix)
            revised = original.removesuffix('.')+suffix
            qa_baseline = {path.name: sha256(path.read_bytes()).hexdigest()
                           for path in (root/lang).glob('repeatable*') if path.is_file()}
            with (root/'.doctrees'/lang/'environment.pickle').open('rb') as stream:
                env = pickle.load(stream)
            unrelated = digest({name: stamp for name, stamp in env.all_docs.items() if name != doc})
            del env

            def scope(row):
                required = {f'{lang}/{doc}.html'}
                allowed = required | {f'{lang}/{parent}.html' for parent in parents}
                if (not required <= set(row['document_html']) <= allowed
                        or set(row['doctrees']) != {f'.doctrees/{lang}/{doc}.doctree'}
                        or set(row['mo_files']) != {f'.i18n_shards/locale/{lang}/LC_MESSAGES/{doc}.mo'}
                        or row['shared_files'] or row['link_changes'] or row['search_heading_scans']
                        or row['search_full_discovery']):
                    from manual_warm_benchmark import Conflict
                    raise Conflict('Output publication was outside the qualified single-document scope')

            for trial in range(1, args.repeats+1):
                for case, content, value in (('edit', changed, revised), ('restore', po.original, original)):
                    absent = revised if case == 'restore' else None
                    offset = job.logfile.stat().st_size
                    job.measure(case, trial, po, content,
                                {lang: lambda: job.translation_page(route, value, absent=absent)},
                                validate=scope, reload_paths={lang: route}, http_files={lang: html}, grace=8,
                                search_checks={lang: lambda: route in job.search_pages(lang, value)},
                                workload='mihr-paragraph')
                    row = job.records[-1]
                    if row['status'] != 'PASS':
                        raise RuntimeError(row.get('diagnostic'))
                    log = job.read_log(offset)
                    saved = state(job, lang, doc, msgid, value, parents)
                    if saved['qa'] != qa_baseline:
                        raise RuntimeError('This plain paragraph affected REPEAT QA output')
                    if saved['unrelated_freshness'] != unrelated:
                        raise RuntimeError('A different document received a new read timestamp')
                    paths_used = {'direct': log.count(DIRECT_MARKER+lang+' generation '),
                                  'early': row['fragment_publications'],
                                  'native_sphinx_update': len(row['source_counts_from_sphinx']),
                                  'sphinx_or_warm_worker_requests': row['sphinx']}
                    timings = [json.loads(line.split('MIHR authoritative timings ', 1)[1])
                               for line in log.splitlines() if 'MIHR authoritative timings ' in line]
                    with evidence.open('a', encoding='utf-8') as stream:
                        print(json.dumps({'trial': trial, 'case': case, 'mode': args.mode,
                                          'language': lang, 'doc': doc, 'workload': args.workload,
                                          'qa_output_unchanged': True, 'paths_used': paths_used,
                                          'authoritative_timings': timings, **saved},
                                         ensure_ascii=False), file=stream)
                    if (args.mode == 'direct' and trial >= 2 and os.environ.get('REQUIRE_DIRECT') == '1'
                            and (paths_used['direct'] != 1 or paths_used['native_sphinx_update'])):
                        raise RuntimeError('Qualified warm paragraph did not complete on the direct path')
            if po.read()[0] != po.original:
                raise RuntimeError('The two-way benchmark did not restore the original PO bytes')
        except (Exception, KeyboardInterrupt) as exc:
            job.add({'case': 'benchmark exit', 'status': 'FAIL', 'diagnostic': str(exc)})
            raise
        finally:
            try:
                job.cleanup()
            finally:
                job.stop()
                if args.audit:
                    attach_audit(job.records, directory)
                (directory/'results.json').write_text(json.dumps(job.records, ensure_ascii=False, indent=2),
                                                      encoding='utf-8')
    return int(not all(row['status'] == 'PASS' for row in job.records))


if __name__ == '__main__':
    raise SystemExit(main())
