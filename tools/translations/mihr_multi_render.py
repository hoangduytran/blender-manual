"""Stage one language's changed pages against a single environment and index."""

from collections import Counter, defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import pickle
import resource
import time

from sphinx.search import js_index

from common.constants import ENV_MIHR_DOM, ENV_MIHR_MARKERS, ENV_SERVING_SOCKET, MAX_MIHR_POOL, mihr_document_limit
from livehtml.serving import serving_call
from translations import environment_authority as authority
from translations.compiler_receipt import fsync_directory
from translations.mihr_authoritative import (
    gains_reading_hint,
    NATIVE_INDEX, _baseline_current, _index_terms, _pickle_doctree, _replace_leaves,
)
from translations.mihr_multi_occurrences import prepare_document
from translations.mihr_multi_proof import MULTI_VERSION, _versions
from translations.mihr_profile import RenderProfile
from translations.mihr_paragraph_group import is_message
from translations.po_delta import MAX_CHANGES
from translations.mihr_reconciliation import _previous_version, _version
from translations.pending_invalidations import RenderTicket


REFUSED_UNBOUND = 'No occurrence table binds the changed messages'
REFUSED_STALE_BASELINE = 'The page baseline no longer matches its sources or outputs'
REFUSED_FIND_SCOPE = 'Find and MIHR occurrence scopes differ'


def report_partition(ticket: RenderTicket, eligible: list[str], refused: dict[str, str]) -> None:
    """Log which documents MIHR accepts and why the others need native Sphinx."""
    print(f'MIHR partition {ticket.language} generation {ticket.generation} '
          f'eligible={json.dumps(eligible)} refused={json.dumps(refused, sort_keys=True)}', flush=True)


def _changes(proof):
    rows = proof.inputs['changes']
    if not isinstance(rows, list) or not 0 < len(rows) <= MAX_CHANGES:
        return None
    grouped, unique = defaultdict(dict), set()
    for row in rows:
        if not isinstance(row, dict) or not all(is_message(row.get(k)) for k in ('identity', 'before', 'after')):
            return None
        identity, before, after = row['identity'], row['before'], row['after']
        owners = row.get('documents')
        if (identity in unique or before == after or not isinstance(owners, list) or not owners
                or not all(isinstance(doc, str) and doc in proof.routes for doc in owners)
                or len(owners) != len(set(owners))):
            return None
        unique.add(identity)
        for doc in owners:
            grouped[doc][identity] = (before, after)
    return grouped if grouped.keys() == proof.routes.keys() else None


class NativeIndexUpdate:
    """Keep one shared native index and add each document's updated terms once."""

    def __init__(self, path, version, documents):
        self.frozen = None
        self.positions = {}
        self.desired = defaultdict(set)
        self.changed = False
        if version is None:
            return
        with path.open(encoding='utf-8') as stream:
            self.frozen = js_index.load(stream)
        self.positions = {doc: i for i, doc in enumerate(self.frozen['docnames']) if doc in documents}
        if self.positions.keys() != documents:
            raise RuntimeError('An affected page is missing from the native index')
        affected = set(self.positions.values())
        self.titles = defaultdict(set)
        for term, posting in self.frozen['titleterms'].items():
            for position in self._positions(posting) & affected:
                self.titles[position].add(term)

    @staticmethod
    def _positions(posting):
        return set(posting) if isinstance(posting, list) else {posting}

    def add(self, app, doc, tree):
        if self.frozen is None:
            return
        terms, titles = _index_terms(app, doc, tree, self.frozen)
        position = self.positions[doc]
        if titles.keys() != self.titles[position]:
            raise RuntimeError('Multi-document MIHR would change native search title terms')
        for term in terms:
            self.desired[term].add(position)

    def stage(self, path, destination):
        if self.frozen is None:
            return False
        affected = set(self.positions.values())
        mapping = self.frozen['terms']
        for term, posting in mapping.items():
            desired = self.desired.pop(term, set())
            # Most terms belong to unrelated documents. Leave their postings
            # untouched, including their original scalar/list representation.
            if isinstance(posting, list):
                if not desired and affected.isdisjoint(posting):
                    continue
            elif not desired and posting not in affected:
                continue
            old = self._positions(posting)
            new = old - affected | desired
            if old != new:
                mapping[term] = next(iter(new)) if len(new) == 1 else sorted(new)
                self.changed = True
        for term, posting in self.desired.items():
            mapping[term] = next(iter(posting)) if len(posting) == 1 else sorted(posting)
            self.changed = True
        if self.changed:
            with path.open('x', encoding='utf-8') as stream:
                os.fchmod(stream.fileno(), destination.stat().st_mode & 0o777)
                js_index.dump(self.frozen, stream)
                _sync(stream)
        return self.changed


def _sync(stream):
    stream.flush()
    os.fsync(stream.fileno())


def _write_stage(path, destination, writer, profile):
    with path.open('xb') as stream:
        os.fchmod(stream.fileno(), destination.stat().st_mode & 0o777)
        writer(stream)
        with profile.span('sync_staged_file', kind=path.name, bytes=stream.tell() if profile.enabled else 0):
            _sync(stream)


def _publish(stage, target, before):
    if _version(target) != before or stage.stat().st_dev != before[0]:
        raise RuntimeError(f'Unexpected destination revision for {target}')
    os.replace(stage, target)
    return _version(target)


def _prepare_one(app, proof, doc, baseline, changes, stage, index, profile, *, synchronized, browser):
    paths = proof.routes[doc]
    update = prepare_document(app, doc, proof.cfg.srcdir, proof.sources[doc], paths['html'],
                              proof.cfg.shard_lc_dir / (doc + '.mo'), baseline['paragraphs'], changes,
                              browser=browser, profile=profile)
    with profile.span('replace_doctree_leaves', doc=doc):
        if update is None or not _replace_leaves(app, update, app.env.doc2path(doc), doc):
            raise RuntimeError(f'At least one occurrence needs native processing in {doc}')
    if 'repeatable_builder' in app.extensions:
        from repeatable_builder import _build_context, extract_repeatable_records

        # The project's doctree-read annotation (reading hints) runs once per
        # read; a live translation must not be one it would now annotate.
        # It is asked on a copy of each updated node (its decision depends
        # only on the node, its msgid and its text), so the tree is untouched.
        with profile.span('verify_reading_hints', doc=doc):
            if any(gains_reading_hint(node) for node, _ in update.replacements):
                raise RuntimeError(f'A new translation gains a reading hint in {doc}')

        with profile.span('verify_repeat', doc=doc):
            records = extract_repeatable_records(update.doctree, _build_context(app, doc))
            if records != app.env.repeatable_records.get(doc):
                raise RuntimeError(f'Native REPEAT output has changed for {doc}')
    with profile.span('stage_html', doc=doc):
        _write_stage(stage / 'page', paths['html'], lambda stream: stream.write(update.body), profile)
    tree = update.doctree
    if index is not None:
        _stage_native_tree(app, doc, paths, stage, index, tree, profile)
        tree = None
    digest = sha256(update.body).hexdigest() if synchronized else None
    return update.paragraphs, len(update.replacements), digest, tree, update.browser


def _stage_native_tree(app, doc, paths, stage, index, tree, profile):
    with profile.span('stage_doctree', doc=doc):
        _write_stage(stage / 'tree', paths['doctree'], lambda stream: _pickle_doctree(tree, stream), profile)
    with profile.span('calculate_native_index_terms', doc=doc):
        index.add(app, doc, tree)
    app.env._pickled_doctree_cache.pop(doc, None)
    app.env._write_doc_doctree_cache.pop(doc, None)


def reconcile_generation(app, proof, directory, stage, *, environment_git=None,
                         authoritative=False, environment_seed=None, profile=None):
    """Publish a fully staged generation; a failed attempt leaves its ticket pending."""
    started, cpu = time.perf_counter(), time.process_time()
    profile = profile or RenderProfile(directory)
    profile.point('reconcile_started', generation=proof.ticket.generation,
                  language=proof.ticket.language, documents=len(proof.routes))
    baseline = proof.base
    parent_pin = authority.receipt_pin(proof.receipt) if authoritative else None
    if authoritative and (environment_git is None or parent_pin != environment_seed):
        return False
    changes = _changes(proof)
    if (changes is None or proof.native_only or not isinstance(baseline, dict) or baseline.get('version') != MULTI_VERSION
            or (parent_pin is None and proof.before_env != baseline.get('environment'))
            or parent_pin != baseline.get('environment_pin')
            or app.config.root_doc in proof.routes or not _baseline_current(app, baseline.get('direct'))):
        return False
    candidates = baseline.get('documents')
    direct = baseline['direct']
    if (not isinstance(candidates, dict) or len(candidates) > mihr_document_limit()
            or proof.routes.keys() & direct['dependent_html'].keys()):
        return False
    unbound = [doc for doc in proof.routes if doc not in candidates
               or not isinstance(candidates[doc], dict) or not isinstance(candidates[doc].get('paragraphs'), dict)
               or not changes[doc].keys() <= candidates[doc]['paragraphs'].keys()]
    # Decision 3 (per-document fallback): a refusal that names one document
    # is recorded against it, and the other documents are still evaluated.
    refused = {}
    if unbound:
        # CP-4: a page outside the pool of the last native render, or whose
        # table no longer holds a changed message, is bound on demand (marker
        # path only), from Sphinx's render of its current state.
        if os.environ.get(ENV_MIHR_MARKERS) != '1' or proof.native_only:
            return False
        from translations.mihr_multi_occurrences import bind_published

        candidates = dict(candidates)
        for doc in unbound:
            with profile.span('bind_published', doc=doc):
                table = bind_published(app.builder, doc, proof.cfg.srcdir, proof.sources[doc],
                                       proof.routes[doc]['html'].read_bytes(), prefer=changes[doc].keys())
            if not table:
                refused[doc] = REFUSED_UNBOUND
                continue
            candidates[doc] = {'sources': proof.sources[doc], 'outputs': proof.before[doc], 'paragraphs': table}
    for doc in proof.routes:
        saved = candidates.get(doc)
        if doc not in refused and (
                not isinstance(saved, dict) or saved.get('sources') != proof.sources[doc]
                or saved.get('outputs') != proof.before[doc] or not isinstance(saved.get('paragraphs'), dict)):
            refused[doc] = REFUSED_STALE_BASELINE

    read_time = time.time_ns() // 1_000
    if any(version is None or version[3] // 1_000 > read_time
           for doc in proof.routes for version in (*proof.sources[doc].values(), proof.inputs['mo'][doc])):
        return False
    staged = Path(stage)
    if (staged.parent != proof.cfg.doctree_dir or not staged.name.startswith('.prewarmed-environment-')
            or not staged.is_dir() or staged.resolve(strict=True) != staged):
        raise RuntimeError('Invalid multi-document environment staging directory')
    device = staged.stat().st_dev
    destinations = [stamp for files in proof.before.values() for stamp in files.values()]
    if not authoritative:
        destinations.append(proof.before_env)
    if direct['index'] is not None:
        destinations.append(direct['index'])
    if any(stamp is None or stamp[0] != device for stamp in destinations):
        return False
    index_path = Path(app.outdir) / NATIVE_INDEX
    endpoint = os.environ.get(ENV_SERVING_SOCKET)
    serving_revision = None
    browser = bool(endpoint and os.environ.get(ENV_MIHR_DOM) == '1')
    single_early_page = bool(endpoint and len(proof.routes) == 1)
    with profile.span('load_native_index'):
        index = None if single_early_page else NativeIndexUpdate(index_path, direct['index'], proof.routes.keys())
    retained, pending, digests, updated = dict(candidates), {}, {}, 0
    patches = {}
    for number, doc in enumerate(proof.routes):
        if doc in refused:
            continue
        target_stage = staged / str(number)
        target_stage.mkdir()
        pending[doc] = target_stage
        try:
            with profile.span('prepare_document', doc=doc):
                table, count, digest, deferred_tree, patch = _prepare_one(
                    app, proof, doc, candidates[doc], changes[doc], target_stage, index, profile,
                    synchronized=bool(endpoint), browser=browser,
                )
        except RuntimeError as exc:
            refused[doc] = str(exc)
            continue
        if endpoint:
            digests[doc] = digest
        if patch is not None:
            patches[doc] = patch
        updated += count
        retained[doc] = {'sources': proof.sources[doc], 'paragraphs': table}
    if endpoint:
        for row in proof.inputs['changes']:
            if refused.keys() & set(row['documents']):
                continue
            actual = Counter((source, line) for doc in row['documents']
                             for source, line, *_ in retained[doc]['paragraphs'][row['identity']])
            expected = Counter((source.removeprefix('manual/'), line) for source, line in row.get('locations', ()))
            if actual != expected:
                refused.update(dict.fromkeys(row['documents'], REFUSED_FIND_SCOPE))
    if refused:
        report_partition(proof.ticket, [doc for doc in proof.routes if doc not in refused], refused)
        # Increment 1 classifies only: any refusal still renders the whole
        # generation natively (PER-DOCUMENT-FALLBACK.md section 3), with the
        # same outcome as before (a raised refusal, or a declined generation).
        raised = [reason for reason in refused.values()
                  if reason not in (REFUSED_UNBOUND, REFUSED_STALE_BASELINE)]
        if raised:
            raise RuntimeError(raised[0])
        return False
    if endpoint:
        # The serving process already prepared Find from this compiler delta.
        # Both become visible before the shared durable environment is written.
        with profile.span('validate_before_serving'):
            proof.check_inputs(app)
            if (not _baseline_current(app, direct) or _versions(proof.routes) != proof.before
                    or _previous_version(proof.environment) != proof.before_env):
                raise RuntimeError('A target changed before synchronized publication')
        ticket = proof.ticket
        print(f'MIHR synchronized HTML staged {ticket.language} compiler generation '
              f'{ticket.generation} at {time.monotonic_ns()} '
              f'({(time.perf_counter() - started) * 1000:.3f} ms)', flush=True)
        browser_fields = {}
        if browser:
            from livehtml.fragments import MAX_PROOF_BYTES

            if len(json.dumps(patches, ensure_ascii=True)) <= MAX_PROOF_BYTES:
                browser_fields["patches"] = patches
        with profile.span('publish_serving_generation'):
            serving_revision = serving_call(
                endpoint, 'commit', language=ticket.language,
                key=[ticket.epoch, ticket.generation, ticket.fingerprint],
                files={doc: str(path / 'page') for doc, path in pending.items()},
                digests=digests, **browser_fields)
    if single_early_page:
        # Only the singleton path retains a tree. Larger generations still
        # stage and release each tree in turn to bound working memory.
        with profile.span('load_native_index'):
            index = NativeIndexUpdate(index_path, direct['index'], proof.routes.keys())
        _stage_native_tree(app, doc, proof.routes[doc], target_stage, index, deferred_tree, profile)
        del deferred_tree
    with profile.span('stage_native_index'):
        indexed = index.stage(staged / 'index', index_path)
    index_loaded = index.frozen is not None
    del index
    app.env.all_docs.update({doc: read_time for doc in proof.routes})
    app.env.__dict__.pop('master_doctree', None)
    env_started = time.perf_counter()
    pin = None
    git_cpu_ms = 0
    freshness = dict.fromkeys(proof.routes, read_time)
    if authoritative:
        authority.mark(proof.environment.parent)
        children = resource.getrusage(resource.RUSAGE_CHILDREN)
        revision, size = environment_git.commit_authoritative(
            parent_pin, proof.before_env, freshness, compiler=authority.compiler_identity(proof.ticket),
            serving=serving_revision)
        finished_children = resource.getrusage(resource.RUSAGE_CHILDREN)
        git_cpu_ms = (finished_children.ru_utime - children.ru_utime
                      + finished_children.ru_stime - children.ru_stime) * 1000
        pin = authority.make_pin(environment_git, revision, proof.ticket)
    else:
        _write_stage(staged / 'environment', proof.environment,
                     lambda stream: pickle.dump(app.env, stream, pickle.HIGHEST_PROTOCOL), profile)
    env_ready = time.perf_counter()

    proof.check_inputs(app)
    if (not _baseline_current(app, direct) or _versions(proof.routes) != proof.before
            or _previous_version(proof.environment) != proof.before_env):
        raise RuntimeError('A target changed before multi-document publication')
    if pin is not None:
        # A native invocation must never load the old environment after the
        # corresponding doctrees and pages have been replaced.
        authority.drop_native(proof.environment)
    # HTTP can see either file revision during this loop. The compiler
    # receipt remains pending until all document and shared files verify.
    after = {}
    for doc, paths in proof.routes.items():
        after[doc] = {'html': _publish(pending[doc] / 'page', paths['html'], proof.before[doc]['html']),
                      'doctree': _publish(pending[doc] / 'tree', paths['doctree'], proof.before[doc]['doctree'])}
        retained[doc]['outputs'] = after[doc]
    if indexed:
        direct = {**direct, 'index': _publish(staged / 'index', index_path, direct['index'])}
    environment = None if pin is not None else _publish(staged / 'environment', proof.environment, proof.before_env)
    for parent in {proof.environment.parent, index_path.parent} | {
        path.parent for files in proof.routes.values() for path in files.values()
    }:
        fsync_directory(parent)

    proof.check_inputs(app)
    if not _baseline_current(app, direct) or _versions(proof.routes) != after or _previous_version(proof.environment) != environment:
        raise RuntimeError('Files changed before multi-document verification')
    if len(retained) > MAX_MIHR_POOL:
        # Keep this generation's pages and the most recently bound others.
        others = [doc for doc in retained if doc not in proof.routes]
        room = max(MAX_MIHR_POOL - len(proof.routes), 0)
        keep = others[len(others) - room:] if room else []
        retained = {doc: retained[doc] for doc in (*keep, *proof.routes)}
    base = {'version': MULTI_VERSION, 'environment': environment, 'documents': retained, 'direct': direct}
    if pin is not None:
        base['environment_pin'] = pin
        print(f'LiveHTML environment Git committed {proof.ticket.language} {pin["revision"]} '
              f'({size} bytes, {(env_ready - env_started) * 1000:.1f} ms)', flush=True)
    proof.write(after, environment, direct['dependent_html'], base=base, artifacts=direct, pin=pin, freshness=freshness)
    if environment_git is not None and pin is None:
        ticket = proof.ticket
        try:
            revision, size = environment_git.update(
                proof.before_env, environment, dict.fromkeys(proof.routes, read_time),
                compiler={'epoch': ticket.epoch, 'generation': ticket.generation, 'fingerprint': ticket.fingerprint},
                serving=serving_revision)
            print(f'LiveHTML environment Git mirrored {ticket.language} {revision} ({size} bytes)', flush=True)
        except Exception as exc:
            print(f'LiveHTML environment Git mirror unavailable for {ticket.language}: {exc}', flush=True)
    for number, _ in enumerate(proof.ticket.documents):
        (directory / str(number)).touch()
    usage = resource.getrusage(resource.RUSAGE_SELF)
    print('MIHR multi-document timings ' + json.dumps({
        'document_count': len(proof.routes), 'fragment_count': updated, 'node_update_count': updated,
        'html_publication_count': len(proof.routes), 'doctree_write_count': len(proof.routes),
        'environment_serialization_count': int(pin is None), 'environment_git_count': int(pin is not None),
        'environment_git_bytes': size if pin is not None else 0, 'environment_git_cpu_ms': round(git_cpu_ms, 1),
        'native_index_load_count': int(index_loaded),
        'native_index_update_count': int(indexed), 'environment_ms': round((env_ready - env_started) * 1000, 1),
        'elapsed_ms': round((time.perf_counter() - started) * 1000, 1),
        'cpu_ms': round((time.process_time() - cpu) * 1000, 1),
        'peak_rss_os_units': usage.ru_maxrss,
    }), flush=True)
    return True
