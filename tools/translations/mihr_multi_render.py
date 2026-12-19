"""Stage one language's changed pages against a single environment and index."""

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from enum import Enum
from hashlib import sha256
import json
import os
from pathlib import Path
import pickle
import resource
import time
from typing import TYPE_CHECKING

from sphinx.search import js_index

from common.constants import ENV_MIHR_DOM, ENV_MIHR_MARKERS, ENV_MIHR_PARTITION, ENV_SERVING_SOCKET, MAX_MIHR_POOL, mihr_document_limit
from common.durability import sync_fd
from livehtml.serving import serving_call
from translations import environment_authority as authority
from translations.compiler_receipt import fsync_directory
from translations.mihr_authoritative import (
    gains_reading_hint,
    NATIVE_INDEX, _baseline_current, _index_terms, pickle_doctree, _replace_leaves, repeat_unchanged,
    verified_repeat,
)
from translations.mihr_multi_occurrences import prepare_document
from translations.mihr_multi_proof import MULTI_VERSION, _versions
from translations.mihr_profile import RenderProfile
from translations.mihr_paragraph_group import is_message
from translations.po_delta import MAX_CHANGES
from translations.mihr_reconciliation import _previous_version, _version
from translations.pending_invalidations import RenderTicket

if TYPE_CHECKING:  # annotations only: importing Sphinx's application here would be circular at runtime
    from sphinx.application import Sphinx

    from translations.mihr_multi_proof import MultiDocumentProof


REFUSED_UNBOUND = 'No occurrence table binds the changed messages'
REFUSED_STALE_BASELINE = 'The page baseline no longer matches its sources or outputs'
REFUSED_FIND_SCOPE = 'Find and MIHR occurrence scopes differ'


class Reconciliation(Enum):
    """What :func:`reconcile_generation` did with a generation."""

    DECLINED = 'declined'    # nothing published; native Sphinx renders the whole generation
    PUBLISHED = 'published'  # every page published
    PARTIAL = 'partial'      # only the eligible pages; native Sphinx renders the refused ones
PARTITION_FILE = 'partition.json'


def partition_possible(endpoint: str | None, single_early_page: bool) -> bool:
    """Whether this generation may be split between MIHR and native Sphinx (decision 3).

    It needs the switch, a serving process to hide the eligible pages until
    native Sphinx finishes, and the native index (the singleton early path
    has none, so the refused pages' search terms could not be left
    untouched). With the authoritative Git environment (increment 3) the
    eligible part is committed and pinned when it is acknowledged (a partial
    pin: the refused documents stay pending), and native Sphinx materializes
    that pin for the refused pages, as for any native render. When it is not possible, the first refusal declines the generation
    before any further page is bound or prepared (no wasted work).
    """
    return bool(endpoint and not single_early_page and os.environ.get(ENV_MIHR_PARTITION) == '1')


def write_partition(directory: Path, ticket: RenderTicket) -> None:
    """Record the eligible part of the ticket that MIHR published."""
    (directory / PARTITION_FILE).write_text(json.dumps(asdict(ticket)), encoding='utf-8')


def read_partition(directory: Path) -> RenderTicket:
    """The eligible part of the ticket that MIHR published before native Sphinx renders the rest."""
    fields = json.loads((directory / PARTITION_FILE).read_text(encoding='utf-8'))
    return RenderTicket(**{**fields, 'documents': tuple(fields['documents'])})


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

    def exclude(self, documents: Iterable[str]) -> None:
        """Leave the postings of refused documents untouched (native Sphinx indexes them)."""
        dropped = {self.positions.pop(doc) for doc in documents if doc in self.positions}
        for positions in self.desired.values():
            positions -= dropped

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
                # An empty posting is removed, as in a clean build.
                mapping[term] = next(iter(new)) if len(new) == 1 else sorted(new) if new else None
                self.changed = True
        for term in [term for term, posting in mapping.items() if posting is None]:
            del mapping[term]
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
    sync_fd(stream.fileno())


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
        # The project's doctree-read annotation (reading hints) runs once per
        # read; a live translation must not be one it would now annotate.
        # It is asked on a copy of each updated node (its decision depends
        # only on the node, its msgid and its text), so the tree is untouched.
        with profile.span('verify_reading_hints', doc=doc):
            if any(gains_reading_hint(node) for node, _ in update.replacements):
                raise RuntimeError(f'A new translation gains a reading hint in {doc}')

    with profile.span('verify_repeat', doc=doc):
        if not repeat_unchanged(app, doc, update.doctree):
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
        _write_stage(stage / 'tree', paths['doctree'], lambda stream: pickle_doctree(tree, stream), profile)
    with profile.span('calculate_native_index_terms', doc=doc):
        index.add(app, doc, tree)
    app.env._pickled_doctree_cache.pop(doc, None)
    app.env._write_doc_doctree_cache.pop(doc, None)


@dataclass
class _Prepared:
    """The eligible documents' staged pages, the refusals and what serving needs."""

    retained: dict
    refused: dict[str, str]
    failures: dict[str, RuntimeError] = field(default_factory=dict)
    pending: dict[str, Path] = field(default_factory=dict)
    digests: dict[str, str] = field(default_factory=dict)
    patches: dict[str, object] = field(default_factory=dict)
    updated: int = 0
    # The singleton synchronized path stages its doctree after serving: (doc, stage, tree).
    deferred: tuple | None = None


def _declined(app, proof, changes, parent_pin, authoritative, environment_git, environment_seed) -> bool:
    """Whether the generation as a whole is outside MIHR (it then renders natively, with no work done)."""
    baseline = proof.base
    if authoritative and (environment_git is None or not authority.same_pin(parent_pin, environment_seed)):
        return True
    return bool(changes is None or proof.native_only or not isinstance(baseline, dict)
                or baseline.get('version') != MULTI_VERSION
                or (parent_pin is None and proof.before_env != baseline.get('environment'))
                or not authority.same_pin(parent_pin, baseline.get('environment_pin'))
                or app.config.root_doc in proof.routes or not _baseline_current(app, baseline.get('direct')))


def classify_documents(app: 'Sphinx', proof: 'MultiDocumentProof', changes: dict, profile: RenderProfile, *,
                       partition: bool) -> tuple[dict, dict[str, str]] | None:
    """The page baselines MIHR can use, and the documents refused with the reason.

    ``None`` declines the whole generation before any page is prepared: too
    many pages, a changed page that other pages embed, or an unbound page
    while marker binding is off. With *partition* (decision 3, per-document
    fallback) a refusal that names one document is recorded against it and
    the other documents are still evaluated; without it the first refusal
    declines the generation.
    """
    candidates = proof.base.get('documents')
    direct = proof.base['direct']
    if (not isinstance(candidates, dict) or len(candidates) > mihr_document_limit()
            or proof.routes.keys() & direct['dependent_html'].keys()):
        return None
    unbound = [doc for doc in proof.routes if doc not in candidates
               or not isinstance(candidates[doc], dict) or not isinstance(candidates[doc].get('paragraphs'), dict)
               or not changes[doc].keys() <= candidates[doc]['paragraphs'].keys()]
    refused = {}
    if unbound:
        # CP-4: a page outside the pool of the last native render, or whose
        # table no longer holds a changed message, is bound on demand (marker
        # path only), from Sphinx's render of its current state.
        if os.environ.get(ENV_MIHR_MARKERS) != '1' or proof.native_only:
            return None
        from translations.mihr_multi_occurrences import bind_published

        candidates = dict(candidates)
        for doc in unbound:
            with profile.span('bind_published', doc=doc):
                table = bind_published(app.builder, doc, proof.cfg.srcdir, proof.sources[doc],
                                       proof.routes[doc]['html'].read_bytes(), prefer=changes[doc].keys())
            if not table:
                if not partition:
                    return None
                refused[doc] = REFUSED_UNBOUND
                continue
            candidates[doc] = {'sources': proof.sources[doc], 'outputs': proof.before[doc], 'paragraphs': table}
    for doc in proof.routes:
        saved = candidates.get(doc)
        if doc not in refused and (
                not isinstance(saved, dict) or saved.get('sources') != proof.sources[doc]
                or saved.get('outputs') != proof.before[doc] or not isinstance(saved.get('paragraphs'), dict)):
            if not partition:
                return None
            refused[doc] = REFUSED_STALE_BASELINE
    return candidates, refused


def _staging_directory(proof, stage) -> Path:
    staged = Path(stage)
    if (staged.parent != proof.cfg.doctree_dir or not staged.name.startswith('.prewarmed-environment-')
            or not staged.is_dir() or staged.resolve(strict=True) != staged):
        raise RuntimeError('Invalid multi-document environment staging directory')
    return staged


def _one_device(proof, staged, authoritative) -> bool:
    """Every destination is on the staging directory's device (publication is a rename)."""
    device = staged.stat().st_dev
    destinations = [stamp for files in proof.before.values() for stamp in files.values()]
    if not authoritative:
        destinations.append(proof.before_env)
    if proof.base['direct']['index'] is not None:
        destinations.append(proof.base['direct']['index'])
    return all(stamp is not None and stamp[0] == device for stamp in destinations)


def _prepare_documents(app, proof, candidates, changes, refused, staged, index, profile, *,
                       synchronized, browser, partition) -> _Prepared:
    """Stage every document not yet refused; a document MIHR cannot render is refused with its error.

    Without *partition* the first such error is raised at once (its original
    exception), before any further page is prepared.
    """
    # The result owns its refusals: a copy of the classification's, extended here.
    prepared = _Prepared(retained=dict(candidates), refused=dict(refused))
    for number, doc in enumerate(proof.routes):
        if doc in prepared.refused:
            continue
        target_stage = staged / str(number)
        target_stage.mkdir()
        prepared.pending[doc] = target_stage
        try:
            with profile.span('prepare_document', doc=doc):
                table, count, digest, deferred_tree, patch = _prepare_one(
                    app, proof, doc, candidates[doc], changes[doc], target_stage, index, profile,
                    synchronized=synchronized, browser=browser,
                )
        except RuntimeError as exc:
            if not partition:
                raise
            prepared.refused[doc] = str(exc)
            prepared.failures[doc] = exc
            continue
        if synchronized:
            prepared.digests[doc] = digest
        if patch is not None:
            prepared.patches[doc] = patch
        if deferred_tree is not None:
            prepared.deferred = (doc, target_stage, deferred_tree)
        prepared.updated += count
        prepared.retained[doc] = {'sources': proof.sources[doc], 'paragraphs': table}
    return prepared


def _refuse_find_scope(proof, prepared: _Prepared) -> None:
    """Refuse the documents of a changed message whose Find locations differ from MIHR's occurrences."""
    for row in proof.inputs['changes']:
        if prepared.refused.keys() & set(row['documents']):
            continue
        actual = Counter((source, line) for doc in row['documents']
                         for source, line, *_ in prepared.retained[doc]['paragraphs'][row['identity']])
        expected = Counter((source.removeprefix('manual/'), line) for source, line in row.get('locations', ()))
        if actual != expected:
            prepared.refused.update(dict.fromkeys(row['documents'], REFUSED_FIND_SCOPE))


def _decline_refused(prepared: _Prepared) -> 'Reconciliation':
    """Without per-document fallback a refusal declines the whole generation.

    A refusal that is an error (a page MIHR could not render, or a Find
    scope mismatch) is raised: the original exception with its traceback
    when there is one. An unbound or stale page only declines.
    """
    for doc, reason in prepared.refused.items():
        if reason in (REFUSED_UNBOUND, REFUSED_STALE_BASELINE):
            continue
        if doc in prepared.failures:
            raise prepared.failures[doc]
        raise RuntimeError(reason)
    return Reconciliation.DECLINED


def _publish_to_serving(app, proof, prepared: _Prepared, endpoint: str, browser: bool, started: float,
                        profile: RenderProfile) -> object:
    """Give the serving process the staged pages; it prepared Find from the same compiler delta.

    Both become visible before the shared durable environment is written.
    Returns the serving revision recorded with the environment.
    """
    direct = proof.base['direct']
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

        if len(json.dumps(prepared.patches, ensure_ascii=True)) <= MAX_PROOF_BYTES:
            browser_fields['patches'] = prepared.patches
    with profile.span('publish_serving_generation'):
        return serving_call(
            endpoint, 'commit', language=ticket.language,
            key=[ticket.epoch, ticket.generation, ticket.fingerprint],
            files={doc: str(path / 'page') for doc, path in prepared.pending.items()},
            digests=prepared.digests, **browser_fields)


def reconcile_generation(app: 'Sphinx', proof: 'MultiDocumentProof', directory: Path, stage: Path, *,
                         environment_git: object = None,
                         authoritative: bool = False, environment_seed: dict | None = None,
                         profile: RenderProfile | None = None) -> 'Reconciliation':
    """Publish a fully staged generation; a failed attempt leaves its ticket pending.

    Returns :attr:`Reconciliation.PUBLISHED` when every page was published,
    :attr:`Reconciliation.PARTIAL` when only the eligible pages were (native
    Sphinx renders the rest before the generation becomes visible), and
    :attr:`Reconciliation.DECLINED` when the generation is declined before any
    page is published.
    """
    started, cpu = time.perf_counter(), time.process_time()
    profile = profile or RenderProfile(directory)
    profile.point('reconcile_started', generation=proof.ticket.generation,
                  language=proof.ticket.language, documents=len(proof.routes))
    parent_pin = authority.receipt_pin(proof.receipt) if authoritative else None
    changes = _changes(proof)
    if _declined(app, proof, changes, parent_pin, authoritative, environment_git, environment_seed):
        return Reconciliation.DECLINED
    endpoint = os.environ.get(ENV_SERVING_SOCKET)
    browser = bool(endpoint and os.environ.get(ENV_MIHR_DOM) == '1')
    single_early_page = bool(endpoint and len(proof.routes) == 1)
    partition = partition_possible(endpoint, single_early_page)
    plan = _plan(app, proof, changes, stage, authoritative, profile, partition=partition)
    if plan is None:
        return Reconciliation.DECLINED
    candidates, refused, read_time, staged = plan
    index_path = Path(app.outdir) / NATIVE_INDEX
    with profile.span('load_native_index'):
        index = None if single_early_page else NativeIndexUpdate(index_path, proof.base['direct']['index'],
                                                                 proof.routes.keys())
    prepared = _prepare_documents(app, proof, candidates, changes, refused, staged, index, profile,
                                  synchronized=bool(endpoint), browser=browser, partition=partition)
    if endpoint:
        _refuse_find_scope(proof, prepared)
    refused = prepared.refused
    partial = bool(refused)
    if partial and (not partition or all(doc in refused for doc in proof.routes)):
        # Only a Find-scope refusal can remain here without partition; with
        # it, nothing is left for MIHR when every page is refused.
        report_partition(proof.ticket, [doc for doc in proof.routes if doc not in refused], refused)
        return _decline_refused(prepared)
    if partial:
        proof, endpoint = _begin_partition(proof, prepared, index, endpoint), None
    serving_revision = None
    if endpoint:
        serving_revision = _publish_to_serving(app, proof, prepared, endpoint, browser, started, profile)
    indexed, index_loaded = _stage_index(app, proof, prepared, index, staged, index_path, profile)
    del index
    freshness = dict.fromkeys(proof.routes, read_time)
    app.env.all_docs.update(freshness)
    app.env.__dict__.pop('master_doctree', None)
    environment_stage = _stage_environment(app, proof, staged, profile, freshness, environment_git=environment_git,
                                           authoritative=authoritative, parent_pin=parent_pin,
                                           serving_revision=serving_revision)
    _publish_generation(app, proof, prepared, staged, index_path, indexed, environment_stage, freshness,
                        environment_git=environment_git, serving_revision=serving_revision)
    _mark_completed(directory, proof.ticket, partial)
    _report_timings(proof, prepared, environment_stage, index_loaded, indexed, started, cpu)
    return Reconciliation.PARTIAL if partial else Reconciliation.PUBLISHED


def _mark_completed(directory: Path, ticket: RenderTicket, partial: bool) -> None:
    """Tell the acknowledging parent what was published: the eligible part, or every page."""
    if partial:
        write_partition(directory, ticket)
        return
    for number, _ in enumerate(ticket.documents):
        (directory / str(number)).touch()


def _stage_index(app, proof, prepared: _Prepared, index: 'NativeIndexUpdate | None', staged: Path,
                 index_path: Path, profile: RenderProfile) -> tuple[bool, bool]:
    """Stage the native search index; returns whether it changed and whether it was loaded.

    The singleton synchronized path loads the index and stages its one
    doctree only now, after serving; larger generations staged and released
    each tree in turn to bound working memory.
    """
    if prepared.deferred is not None:
        with profile.span('load_native_index'):
            index = NativeIndexUpdate(index_path, proof.base['direct']['index'], proof.routes.keys())
        doc, target_stage, deferred_tree = prepared.deferred
        prepared.deferred = None
        _stage_native_tree(app, doc, proof.routes[doc], target_stage, index, deferred_tree, profile)
        del deferred_tree
    with profile.span('stage_native_index'):
        indexed = index.stage(staged / 'index', index_path)
    return indexed, index.frozen is not None


def _plan(app, proof, changes: dict, stage: Path, authoritative: bool, profile: RenderProfile, *,
          partition: bool) -> tuple[dict, dict[str, str], int, Path] | None:
    """Classify the documents and check the inputs and staging area; ``None`` declines (no work done).

    Returns the page baselines, the refusals, the read time recorded for the
    rendered documents and the staging directory.
    """
    classified = classify_documents(app, proof, changes, profile, partition=partition)
    if classified is None:
        return None
    read_time = time.time_ns() // 1_000
    if any(version is None or version[3] // 1_000 > read_time
           for doc in proof.routes for version in (*proof.sources[doc].values(), proof.inputs['mo'][doc])):
        return None
    staged = _staging_directory(proof, stage)
    if not _one_device(proof, staged, authoritative):
        return None
    return (*classified, read_time, staged)


def _begin_partition(proof, prepared: _Prepared, index: 'NativeIndexUpdate', endpoint: str):
    """Decision 3: hide the served view, then publish only the eligible pages.

    The serving process keeps showing the previous generation (native_begin)
    while MIHR publishes the eligible pages behind it and native Sphinx
    renders the rest; the whole generation becomes visible at native_commit.
    Returns the proof restricted to the eligible documents.
    """
    eligible = [doc for doc in proof.routes if doc not in prepared.refused]
    report_partition(proof.ticket, eligible, prepared.refused)
    serving_call(endpoint, 'native_begin', language=proof.ticket.language)
    index.exclude(prepared.refused)
    prepared.pending = {doc: prepared.pending[doc] for doc in eligible}
    return proof.restrict(eligible)


def _publish_generation(app, proof, prepared: _Prepared, staged: Path, index_path: Path, indexed: bool,
                        environment_stage: dict, freshness: dict, *, environment_git: object,
                        serving_revision: object) -> None:
    """Publish the staged files, then record the new baseline with the compiler receipt."""
    pin = environment_stage['pin']
    after, environment, direct = _publish_files(app, proof, prepared, staged, index_path, indexed, pin)
    base = {'version': MULTI_VERSION, 'environment': environment,
            'documents': _bounded_pool(prepared.retained, proof.routes), 'direct': direct}
    if pin is not None:
        base['environment_pin'] = pin
        print(f'LiveHTML environment Git committed {proof.ticket.language} {pin["revision"]} '
              f'({environment_stage["bytes"]} bytes, {environment_stage["ms"]:.1f} ms) '
              f'work {json.dumps(environment_git.work, sort_keys=True)}', flush=True)
    proof.write(after, environment, direct['dependent_html'], base=base, artifacts=direct, pin=pin, freshness=freshness)
    if environment_git is not None and pin is None:
        _mirror_environment(environment_git, proof, environment, freshness, serving_revision,
                            verified_repeat(app, freshness))


def _stage_environment(app, proof, staged: Path, profile: RenderProfile, freshness: dict, *,
                       environment_git: object, authoritative: bool, parent_pin: dict | None,
                       serving_revision: object) -> dict:
    """Record the environment: a commit in the authoritative Git history, or a staged pickle.

    Returns the receipt pin (``None`` for the pickle), the commit's size, the
    Git CPU time and the elapsed time.
    """
    started = time.perf_counter()
    pin, size, git_cpu_ms = None, 0, 0.0
    if authoritative:
        authority.mark(proof.environment.parent)
        children = resource.getrusage(resource.RUSAGE_CHILDREN)
        revision, size = environment_git.commit_authoritative(
            parent_pin, proof.before_env, freshness, compiler=authority.compiler_identity(proof.ticket),
            serving=serving_revision, repeat=verified_repeat(app, freshness))
        finished = resource.getrusage(resource.RUSAGE_CHILDREN)
        git_cpu_ms = (finished.ru_utime - children.ru_utime + finished.ru_stime - children.ru_stime) * 1000
        pin = authority.make_pin(environment_git, revision, proof.ticket)
    else:
        _write_stage(staged / 'environment', proof.environment,
                     lambda stream: pickle.dump(app.env, stream, pickle.HIGHEST_PROTOCOL), profile)
    return dict(pin=pin, bytes=size, git_cpu_ms=git_cpu_ms, ms=(time.perf_counter() - started) * 1000)


def _publish_files(app, proof, prepared: _Prepared, staged: Path, index_path: Path, indexed: bool,
                   pin: dict | None) -> tuple[dict, object, dict]:
    """Rename the staged pages, doctrees, index and environment into place, then verify them.

    Every destination is checked against the revision it was staged from;
    a target that changed meanwhile raises and the ticket stays pending.
    Returns the published versions of the pages, the environment and the
    shared artifacts.
    """
    direct = proof.base['direct']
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
        after[doc] = {'html': _publish(prepared.pending[doc] / 'page', paths['html'], proof.before[doc]['html']),
                      'doctree': _publish(prepared.pending[doc] / 'tree', paths['doctree'],
                                          proof.before[doc]['doctree'])}
        prepared.retained[doc]['outputs'] = after[doc]
    if indexed:
        direct = {**direct, 'index': _publish(staged / 'index', index_path, direct['index'])}
    environment = None if pin is not None else _publish(staged / 'environment', proof.environment, proof.before_env)
    for parent in {proof.environment.parent, index_path.parent} | {
        path.parent for files in proof.routes.values() for path in files.values()
    }:
        fsync_directory(parent)
    proof.check_inputs(app)
    if (not _baseline_current(app, direct) or _versions(proof.routes) != after
            or _previous_version(proof.environment) != environment):
        raise RuntimeError('Files changed before multi-document verification')
    return after, environment, direct


def _bounded_pool(retained: dict, routes: dict) -> dict:
    """Keep this generation's pages and the most recently bound others, at most :data:`MAX_MIHR_POOL`."""
    if len(retained) <= MAX_MIHR_POOL:
        return retained
    others = [doc for doc in retained if doc not in routes]
    room = max(MAX_MIHR_POOL - len(routes), 0)
    keep = others[len(others) - room:] if room else []
    return {doc: retained[doc] for doc in (*keep, *routes)}


def _mirror_environment(environment_git, proof, environment, freshness: dict, serving_revision,
                        repeat: dict | None) -> None:
    """Mirror the published environment into Git (opt-in, best effort: the pickle stays authoritative)."""
    ticket = proof.ticket
    try:
        revision, size = environment_git.update(
            proof.before_env, environment, freshness,
            compiler={'epoch': ticket.epoch, 'generation': ticket.generation, 'fingerprint': ticket.fingerprint},
            serving=serving_revision, repeat=repeat)
        print(f'LiveHTML environment Git mirrored {ticket.language} {revision} ({size} bytes)', flush=True)
    except Exception as exc:  # the mirror never blocks publication; the failure is reported
        print(f'LiveHTML environment Git mirror unavailable for {ticket.language}: {exc!r}', flush=True)


def _report_timings(proof, prepared: _Prepared, environment_stage: dict, index_loaded: bool, indexed: bool,
                    started: float, cpu: float) -> None:
    pin = environment_stage['pin']
    usage = resource.getrusage(resource.RUSAGE_SELF)
    print('MIHR multi-document timings ' + json.dumps({
        'document_count': len(proof.routes), 'fragment_count': prepared.updated,
        'node_update_count': prepared.updated,
        'html_publication_count': len(proof.routes), 'doctree_write_count': len(proof.routes),
        'environment_serialization_count': int(pin is None), 'environment_git_count': int(pin is not None),
        'environment_git_bytes': environment_stage['bytes'],
        'environment_git_cpu_ms': round(environment_stage['git_cpu_ms'], 1),
        'native_index_load_count': int(index_loaded),
        'native_index_update_count': int(indexed), 'environment_ms': round(environment_stage['ms'], 1),
        'elapsed_ms': round((time.perf_counter() - started) * 1000, 1),
        'cpu_ms': round((time.process_time() - cpu) * 1000, 1),
        'peak_rss_os_units': usage.ru_maxrss,
    }), flush=True)
