"""Stage one language's changed pages against a single environment and index."""

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field, replace
from enum import Enum, StrEnum
from hashlib import sha256
import json
import os
from pathlib import Path
import pickle
import resource
import time
from typing import TYPE_CHECKING

from sphinx.search import js_index

from common.constants import (
    MO_SUFFIX, MS_PER_SECOND,
    ENV_FLAG_ON, ENV_MIHR_DOM, ENV_MIHR_MARKERS, ENV_MIHR_PARTITION, ENV_SERVING_SOCKET, MAX_MIHR_POOL,
    mihr_document_limit,
)
from common.durability import FileVersion, file_version, previous_version, sync_directory, sync_fd
from livehtml.serving import ServingOperation, serving_call
from translations import environment_authority as authority
from translations.compiler_keys import ChangeKey
from translations.mihr_authoritative import (
    gains_reading_hint, has_repeat_extension,
    baseline_current, index_terms, pickle_doctree, replace_leaves, repeat_unchanged,
    verified_repeat,
)
from translations.mihr_keys import (
    ENVIRONMENT_STAGE_PREFIX, MASTER_DOCTREE_CACHE, NATIVE_INDEX, NS_PER_US, PERMISSION_BITS, TIMING_DECIMALS, BaseKey,
    InputKey, NativeBaseline, OutputKey, PinKey, SearchIndexKey, TimingMetric, elapsed_ms,
)
from translations.mihr_multi_occurrences import prepare_document
from translations.mihr_multi_proof import MULTI_VERSION, versions
from translations.mihr_profile import RenderProfile
from translations.mihr_paragraph_group import is_message
from translations.po_delta import MAX_CHANGES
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


class _StagedFile(StrEnum):
    """Names of the staged files inside a generation's staging directory."""

    PAGE = 'page'
    TREE = 'tree'
    INDEX = 'index'
    ENVIRONMENT = 'environment'


class _EnvironmentStage(StrEnum):
    """Fields of the record :func:`_stage_environment` returns."""

    PIN = 'pin'
    BYTES = 'bytes'
    GIT_CPU_MS = 'git_cpu_ms'
    MS = 'ms'


# Find locations name sources from the repository root; MIHR occurrences from the source directory.
_FIND_SOURCE_PREFIX = 'manual/'
# The serving commit field that carries browser patches.
_PATCHES = 'patches'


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
    return bool(endpoint and not single_early_page and os.environ.get(ENV_MIHR_PARTITION) == ENV_FLAG_ON)


def write_partition(directory: Path, ticket: RenderTicket) -> None:
    """Record the eligible part of the ticket that MIHR published."""
    (directory / PARTITION_FILE).write_text(json.dumps(asdict(ticket)), encoding='utf-8')


def read_partition(directory: Path) -> RenderTicket:
    """The eligible part of the ticket that MIHR published before native Sphinx renders the rest."""
    fields = json.loads((directory / PARTITION_FILE).read_text(encoding='utf-8'))
    return RenderTicket(**{**fields, ChangeKey.DOCUMENTS.value: tuple(fields[ChangeKey.DOCUMENTS])})


def report_partition(ticket: RenderTicket, eligible: list[str], refused: dict[str, str]) -> None:
    """Log which documents MIHR accepts and why the others need native Sphinx."""
    print(f'MIHR partition {ticket.language} generation {ticket.generation} '
          f'eligible={json.dumps(eligible)} refused={json.dumps(refused, sort_keys=True)}', flush=True)


_MESSAGE_FIELDS = (ChangeKey.IDENTITY, ChangeKey.BEFORE, ChangeKey.AFTER)


def _has_valid_owners(owners, routes) -> bool:
    """Whether a change names a non-empty list of distinct routed documents."""
    is_document_list = isinstance(owners, list) and bool(owners)
    return (is_document_list and all(isinstance(doc, str) and doc in routes for doc in owners)
            and len(owners) == len(set(owners)))


def _changes(proof):
    rows = proof.inputs[InputKey.CHANGES]
    has_bounded_rows = isinstance(rows, list) and 0 < len(rows) <= MAX_CHANGES
    if not has_bounded_rows:
        return None
    grouped, unique = defaultdict(dict), set()
    for row in rows:
        is_message_row = isinstance(row, dict) and all(is_message(row.get(key)) for key in _MESSAGE_FIELDS)
        if not is_message_row:
            return None
        identity, before, after = row[ChangeKey.IDENTITY], row[ChangeKey.BEFORE], row[ChangeKey.AFTER]
        owners = row.get(ChangeKey.DOCUMENTS)
        is_repeated_or_unchanged = identity in unique or before == after
        if is_repeated_or_unchanged or not _has_valid_owners(owners, proof.routes):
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
        self.positions = {doc: i for i, doc in enumerate(self.frozen[SearchIndexKey.DOCNAMES]) if doc in documents}
        if self.positions.keys() != documents:
            raise RuntimeError('An affected page is missing from the native index')
        affected = set(self.positions.values())
        self.titles = defaultdict(set)
        for term, posting in self.frozen[SearchIndexKey.TITLE_TERMS].items():
            for position in self._positions(posting) & affected:
                self.titles[position].add(term)

    def exclude(self, documents: Iterable[str]) -> None:
        """Leave the postings of refused documents untouched (native Sphinx indexes them)."""
        dropped = {self.positions.pop(doc) for doc in documents if doc in self.positions}
        for positions in self.desired.values():
            positions -= dropped

    @staticmethod
    def _touches(posting, affected) -> bool:
        """Whether a posting (one position or a list of them) names an affected document."""
        if isinstance(posting, list):
            return not affected.isdisjoint(posting)
        return posting in affected

    @staticmethod
    def _positions(posting):
        return set(posting) if isinstance(posting, list) else {posting}

    def add(self, app, doc, tree):
        if self.frozen is None:
            return
        terms, titles = index_terms(app, doc, tree, self.frozen)
        position = self.positions[doc]
        if titles.keys() != self.titles[position]:
            raise RuntimeError('Multi-document MIHR would change native search title terms')
        for term in terms:
            self.desired[term].add(position)

    def stage(self, path, destination):
        if self.frozen is None:
            return False
        affected = set(self.positions.values())
        mapping = self.frozen[SearchIndexKey.TERMS]
        for term, posting in mapping.items():
            desired = self.desired.pop(term, set())
            # Most terms belong to unrelated documents. Leave their postings
            # untouched, including their original scalar/list representation.
            if not desired and not self._touches(posting, affected):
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
                os.fchmod(stream.fileno(), destination.stat().st_mode & PERMISSION_BITS)
                js_index.dump(self.frozen, stream)
                _sync(stream)
        return self.changed


def _sync(stream):
    stream.flush()
    sync_fd(stream.fileno())


def _write_stage(path, destination, writer, profile):
    with path.open('xb') as stream:
        os.fchmod(stream.fileno(), destination.stat().st_mode & PERMISSION_BITS)
        writer(stream)
        with profile.span('sync_staged_file', kind=path.name, bytes=stream.tell() if profile.enabled else 0):
            _sync(stream)


def _publish(stage, target, before):
    is_same_destination = file_version(target) == before
    if not is_same_destination or stage.stat().st_dev != FileVersion(*before).device:
        raise RuntimeError(f'Unexpected destination revision for {target}')
    os.replace(stage, target)
    return file_version(target)


def _prepare_one(app, proof, doc, baseline, changes, stage, index, profile, *, synchronized, browser):
    """Prepare and stage *doc*'s direct publication from *baseline* and *changes* (into *stage*).

    Returns:
        The moved occurrence table, the number of replaced nodes, the page
        digest (``None`` unless *synchronized*), the updated doctree (``None``
        once staged with *index*) and the live-DOM patch.

    Raises:
        RuntimeError: an occurrence needs native processing, a new translation
            gains a reading hint, or the native REPEAT output changed.
    """
    paths = proof.routes[doc]
    update = prepare_document(app, doc, proof.cfg.srcdir, proof.sources[doc], paths[OutputKey.HTML],
                              proof.cfg.shard_lc_dir / (doc + MO_SUFFIX), baseline[BaseKey.PARAGRAPHS], changes,
                              browser=browser, profile=profile)
    with profile.span('replace_doctree_leaves', doc=doc):
        if update is None:
            raise RuntimeError(f'At least one occurrence needs native processing in {doc}')
        replace_leaves(update)
    if has_repeat_extension(app):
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
        _write_stage(stage / _StagedFile.PAGE, paths[OutputKey.HTML], lambda stream: stream.write(update.body), profile)
    tree = update.doctree
    if index is not None:
        _stage_native_tree(app, doc, paths, stage, index, tree, profile)
        tree = None
    digest = sha256(update.body).hexdigest() if synchronized else None
    return update.paragraphs, len(update.replacements), digest, tree, update.browser


def _stage_native_tree(app, doc, paths, stage, index, tree, profile):
    with profile.span('stage_doctree', doc=doc):
        _write_stage(stage / _StagedFile.TREE, paths[OutputKey.DOCTREE], lambda stream: pickle_doctree(tree, stream),
                     profile)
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
    if authoritative:
        has_seeded_git = environment_git is not None and authority.same_pin(parent_pin, environment_seed)
        if not has_seeded_git:
            return True
    if changes is None or proof.native_only:
        return True
    is_multi_base = isinstance(baseline, dict) and baseline.get(BaseKey.VERSION) == MULTI_VERSION
    if not is_multi_base:
        return True
    has_moved_environment = parent_pin is None and proof.before_env != baseline.get(BaseKey.ENVIRONMENT)
    if has_moved_environment or not authority.same_pin(parent_pin, baseline.get(BaseKey.ENVIRONMENT_PIN)):
        return True
    renders_root = app.config.root_doc in proof.routes
    return renders_root or not baseline_current(app, baseline.get(BaseKey.DIRECT))


def _binds_changes(candidate, changes: dict) -> bool:
    """Whether a pool entry holds an occurrence table with every changed message of its page."""
    if not isinstance(candidate, dict):
        return False
    table = candidate.get(BaseKey.PARAGRAPHS)
    return isinstance(table, dict) and changes.keys() <= table.keys()


def _matches_baseline(saved, sources, outputs) -> bool:
    """Whether a pool entry was bound to the page's current sources and outputs."""
    if not isinstance(saved, dict):
        return False
    is_current = saved.get(BaseKey.SOURCES) == sources and saved.get(BaseKey.OUTPUTS) == outputs
    return is_current and isinstance(saved.get(BaseKey.PARAGRAPHS), dict)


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
    candidates = proof.base.get(BaseKey.DOCUMENTS)
    direct = NativeBaseline.from_dict(proof.base[BaseKey.DIRECT])
    has_candidate_pool = isinstance(candidates, dict)
    if not has_candidate_pool:
        return None
    exceeds_document_limit = len(candidates) > mihr_document_limit()
    routes_overlap_dependents = bool(proof.routes.keys() & direct.dependent_html.keys())
    if exceeds_document_limit or routes_overlap_dependents:
        return None
    unbound = [doc for doc in proof.routes if not _binds_changes(candidates.get(doc), changes[doc])]
    refused = {}
    if unbound:
        # CP-4: a page outside the pool of the last native render, or whose
        # table no longer holds a changed message, is bound on demand (marker
        # path only), from Sphinx's render of its current state.
        binds_on_demand = os.environ.get(ENV_MIHR_MARKERS) == ENV_FLAG_ON and not proof.native_only
        if not binds_on_demand:
            return None
        from translations.mihr_multi_occurrences import bind_published

        candidates = dict(candidates)
        for doc in unbound:
            with profile.span('bind_published', doc=doc):
                table = bind_published(app.builder, doc, proof.cfg.srcdir, proof.sources[doc],
                                       proof.routes[doc][OutputKey.HTML].read_bytes(), prefer=changes[doc].keys())
            if not table:
                if not partition:
                    return None
                refused[doc] = REFUSED_UNBOUND
                continue
            candidates[doc] = {BaseKey.SOURCES.value: proof.sources[doc], BaseKey.OUTPUTS.value: proof.before[doc],
                               BaseKey.PARAGRAPHS.value: table}
    for doc in proof.routes:
        if doc in refused:
            continue
        if not _matches_baseline(candidates.get(doc), proof.sources[doc], proof.before[doc]):
            if not partition:
                return None
            refused[doc] = REFUSED_STALE_BASELINE
    return candidates, refused


def _staging_directory(proof, stage) -> Path:
    staged = Path(stage)
    is_named_stage = staged.parent == proof.cfg.doctree_dir and staged.name.startswith(ENVIRONMENT_STAGE_PREFIX)
    if not is_named_stage or not staged.is_dir() or staged.resolve(strict=True) != staged:
        raise RuntimeError('Invalid multi-document environment staging directory')
    return staged


def _one_device(proof, staged, authoritative) -> bool:
    """Every destination is on the staging directory's device (publication is a rename)."""
    device = staged.stat().st_dev
    destinations = [stamp for files in proof.before.values() for stamp in files.values()]
    if not authoritative:
        destinations.append(proof.before_env)
    index = NativeBaseline.from_dict(proof.base[BaseKey.DIRECT]).index
    if index is not None:
        destinations.append(index)
    return all(stamp is not None and FileVersion(*stamp).device == device for stamp in destinations)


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
        prepared.retained[doc] = {BaseKey.SOURCES.value: proof.sources[doc], BaseKey.PARAGRAPHS.value: table}
    return prepared


def _refuse_find_scope(proof, prepared: _Prepared) -> None:
    """Refuse the documents of a changed message whose Find locations differ from MIHR's occurrences."""
    for row in proof.inputs[InputKey.CHANGES]:
        documents = row[ChangeKey.DOCUMENTS]
        has_refused_owner = bool(prepared.refused.keys() & set(documents))
        if has_refused_owner:
            continue
        identity = row[ChangeKey.IDENTITY]
        actual = Counter((source, line) for doc in documents
                         for source, line, *_ in prepared.retained[doc][BaseKey.PARAGRAPHS][identity])
        expected = Counter((source.removeprefix(_FIND_SOURCE_PREFIX), line)
                           for source, line in row.get(ChangeKey.LOCATIONS, ()))
        if actual != expected:
            prepared.refused.update(dict.fromkeys(documents, REFUSED_FIND_SCOPE))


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


def _targets_unchanged(app, proof, direct, documents, environment) -> bool:
    """Whether the baseline, the documents' files and the environment are the expected versions.

    Checked in turn: a later check may raise when an earlier one already failed.
    """
    if not baseline_current(app, direct):
        return False
    if versions(proof.routes) != documents:
        return False
    return previous_version(proof.environment) == environment


def _publish_to_serving(app, proof, prepared: _Prepared, endpoint: str, browser: bool, started: float,
                        profile: RenderProfile) -> object:
    """Give the serving process the staged pages; it prepared Find from the same compiler delta.

    Both become visible before the shared durable environment is written.

    :param app: the Sphinx application of the render.
    :param proof: the multi-document proof being published.
    :param prepared: the staged pages, digests and browser patches.
    :param endpoint: the serving process's control socket.
    :param browser: whether browser patches are sent (when they fit ``MAX_PROOF_BYTES``).
    :param started: ``time.perf_counter()`` at the start of the render.
    :param profile: the render's timing profile.
    :returns: the serving revision (``ServingOperation.COMMIT`` reply) recorded with the environment.
    :raises RuntimeError: when a target changed before publication, or serving replies with an error.
    """
    direct = proof.base[BaseKey.DIRECT]
    with profile.span('validate_before_serving'):
        proof.check_inputs(app)
        if not _targets_unchanged(app, proof, direct, proof.before, proof.before_env):
            raise RuntimeError('A target changed before synchronized publication')
    ticket = proof.ticket
    print(f'MIHR synchronized HTML staged {ticket.language} compiler generation '
          f'{ticket.generation} at {time.monotonic_ns()} '
          f'({(time.perf_counter() - started) * 1000:.3f} ms)', flush=True)
    browser_fields = {}
    if browser:
        from livehtml.fragments import MAX_PROOF_BYTES

        fits_proof = len(json.dumps(prepared.patches, ensure_ascii=True)) <= MAX_PROOF_BYTES
        if fits_proof:
            browser_fields[_PATCHES] = prepared.patches
    with profile.span('publish_serving_generation'):
        return serving_call(
            endpoint, ServingOperation.COMMIT, language=ticket.language,
            key=[ticket.epoch, ticket.generation, ticket.fingerprint],
            files={doc: str(path / _StagedFile.PAGE) for doc, path in prepared.pending.items()},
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
    browser = bool(endpoint and os.environ.get(ENV_MIHR_DOM) == ENV_FLAG_ON)
    single_early_page = bool(endpoint and len(proof.routes) == 1)
    partition = partition_possible(endpoint, single_early_page)
    plan = _plan(app, proof, changes, stage, authoritative, profile, partition=partition)
    if plan is None:
        return Reconciliation.DECLINED
    candidates, refused, read_time, staged = plan
    index_path = Path(app.outdir) / NATIVE_INDEX
    with profile.span('load_native_index'):
        baseline_index = NativeBaseline.from_dict(proof.base[BaseKey.DIRECT]).index
        index = None if single_early_page else NativeIndexUpdate(index_path, baseline_index, proof.routes.keys())
    prepared = _prepare_documents(app, proof, candidates, changes, refused, staged, index, profile,
                                  synchronized=bool(endpoint), browser=browser, partition=partition)
    if endpoint:
        _refuse_find_scope(proof, prepared)
    refused = prepared.refused
    partial = bool(refused)
    refused_everything = all(doc in refused for doc in proof.routes)
    if partial and (not partition or refused_everything):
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
    app.env.__dict__.pop(MASTER_DOCTREE_CACHE, None)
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
            baseline_index = NativeBaseline.from_dict(proof.base[BaseKey.DIRECT]).index
            index = NativeIndexUpdate(index_path, baseline_index, proof.routes.keys())
        doc, target_stage, deferred_tree = prepared.deferred
        prepared.deferred = None
        _stage_native_tree(app, doc, proof.routes[doc], target_stage, index, deferred_tree, profile)
        del deferred_tree
    with profile.span('stage_native_index'):
        indexed = index.stage(staged / _StagedFile.INDEX, index_path)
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
    read_time = time.time_ns() // NS_PER_US
    inputs = ((*proof.sources[doc].values(), proof.inputs[InputKey.MO][doc]) for doc in proof.routes)
    has_missing_or_newer_input = any(version is None or FileVersion(*version).mtime_ns // NS_PER_US > read_time
                                     for document_inputs in inputs for version in document_inputs)
    if has_missing_or_newer_input:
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

    :param proof: the multi-document proof.
    :param prepared: the staged pages; its refused documents are left to native Sphinx.
    :param index: the native search-index update; the refused documents are excluded from it.
    :param endpoint: the serving process's control socket.
    :returns: the proof restricted to the eligible documents.
    :raises RuntimeError: when serving replies to ``ServingOperation.NATIVE_BEGIN`` with an error.
    """
    eligible = [doc for doc in proof.routes if doc not in prepared.refused]
    report_partition(proof.ticket, eligible, prepared.refused)
    serving_call(endpoint, ServingOperation.NATIVE_BEGIN, language=proof.ticket.language)
    index.exclude(prepared.refused)
    prepared.pending = {doc: prepared.pending[doc] for doc in eligible}
    return proof.restrict(eligible)


def _publish_generation(app, proof, prepared: _Prepared, staged: Path, index_path: Path, indexed: bool,
                        environment_stage: dict, freshness: dict, *, environment_git: object,
                        serving_revision: object) -> None:
    """Publish the staged files, then record the new baseline with the compiler receipt."""
    pin = environment_stage[_EnvironmentStage.PIN]
    after, environment, direct = _publish_files(app, proof, prepared, staged, index_path, indexed, pin)
    base = {BaseKey.VERSION: MULTI_VERSION, BaseKey.ENVIRONMENT: environment,
            BaseKey.DOCUMENTS: _bounded_pool(prepared.retained, proof.routes), BaseKey.DIRECT: direct}
    if pin is not None:
        base[BaseKey.ENVIRONMENT_PIN] = pin
        print(f'LiveHTML environment Git committed {proof.ticket.language} {pin[PinKey.REVISION]} '
              f'({environment_stage[_EnvironmentStage.BYTES]} bytes, {environment_stage[_EnvironmentStage.MS]:.1f} ms) '
              f'work {json.dumps(environment_git.work, sort_keys=True)}', flush=True)
    baseline = NativeBaseline.from_dict(direct)
    proof.write(after, environment, baseline.dependent_html, base=base, artifacts=baseline.artifacts(), pin=pin,
                freshness=freshness)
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
        git_cpu_ms = (finished.ru_utime - children.ru_utime + finished.ru_stime - children.ru_stime) * MS_PER_SECOND
        pin = authority.make_pin(environment_git, revision, proof.ticket)
    else:
        _write_stage(staged / _StagedFile.ENVIRONMENT, proof.environment,
                     lambda stream: pickle.dump(app.env, stream, pickle.HIGHEST_PROTOCOL), profile)
    return {_EnvironmentStage.PIN: pin, _EnvironmentStage.BYTES: size, _EnvironmentStage.GIT_CPU_MS: git_cpu_ms,
            _EnvironmentStage.MS: (time.perf_counter() - started) * MS_PER_SECOND}


def _publish_files(app, proof, prepared: _Prepared, staged: Path, index_path: Path, indexed: bool,
                   pin: dict | None) -> tuple[dict, object, dict]:
    """Rename the staged pages, doctrees, index and environment into place, then verify them.

    Every destination is checked against the revision it was staged from;
    a target that changed meanwhile raises and the ticket stays pending.
    Returns the published versions of the pages, the environment and the
    shared artifacts.
    """
    direct = proof.base[BaseKey.DIRECT]
    proof.check_inputs(app)
    if not _targets_unchanged(app, proof, direct, proof.before, proof.before_env):
        raise RuntimeError('A target changed before multi-document publication')
    if pin is not None:
        # A native invocation must never load the old environment after the
        # corresponding doctrees and pages have been replaced.
        authority.drop_native(proof.environment)
    # HTTP can see either file revision during this loop. The compiler
    # receipt remains pending until all document and shared files verify.
    after = {}
    for doc, paths in proof.routes.items():
        pending, before = prepared.pending[doc], proof.before[doc]
        after[doc] = {
            OutputKey.HTML.value: _publish(pending / _StagedFile.PAGE, paths[OutputKey.HTML], before[OutputKey.HTML]),
            OutputKey.DOCTREE.value: _publish(pending / _StagedFile.TREE, paths[OutputKey.DOCTREE],
                                              before[OutputKey.DOCTREE]),
        }
        prepared.retained[doc][BaseKey.OUTPUTS.value] = after[doc]
    if indexed:
        baseline = NativeBaseline.from_dict(direct)
        published_index = _publish(staged / _StagedFile.INDEX, index_path, baseline.index)
        direct = replace(baseline, index=published_index).to_dict()
    environment = (None if pin is not None
                   else _publish(staged / _StagedFile.ENVIRONMENT, proof.environment, proof.before_env))
    for parent in {proof.environment.parent, index_path.parent} | {
        path.parent for files in proof.routes.values() for path in files.values()
    }:
        sync_directory(parent)
    proof.check_inputs(app)
    if not _targets_unchanged(app, proof, direct, after, environment):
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
            compiler=authority.compiler_identity(ticket),
            serving=serving_revision, repeat=repeat)
        print(f'LiveHTML environment Git mirrored {ticket.language} {revision} ({size} bytes)', flush=True)
    except Exception as exc:  # the mirror never blocks publication; the failure is reported
        print(f'LiveHTML environment Git mirror unavailable for {ticket.language}: {exc!r}', flush=True)


def _report_timings(proof, prepared: _Prepared, environment_stage: dict, index_loaded: bool, indexed: bool,
                    started: float, cpu: float) -> None:
    pin = environment_stage[_EnvironmentStage.PIN]
    usage = resource.getrusage(resource.RUSAGE_SELF)
    print('MIHR multi-document timings ' + json.dumps({
        TimingMetric.DOCUMENT_COUNT: len(proof.routes), TimingMetric.FRAGMENT_COUNT: prepared.updated,
        TimingMetric.NODE_UPDATE_COUNT: prepared.updated,
        TimingMetric.HTML_PUBLICATION_COUNT: len(proof.routes), TimingMetric.DOCTREE_WRITE_COUNT: len(proof.routes),
        TimingMetric.ENVIRONMENT_SERIALIZATION_COUNT: int(pin is None),
        TimingMetric.ENVIRONMENT_GIT_COUNT: int(pin is not None),
        TimingMetric.ENVIRONMENT_GIT_BYTES: environment_stage[_EnvironmentStage.BYTES],
        TimingMetric.ENVIRONMENT_GIT_CPU_MS: round(environment_stage[_EnvironmentStage.GIT_CPU_MS], TIMING_DECIMALS),
        TimingMetric.NATIVE_INDEX_LOAD_COUNT: int(index_loaded),
        TimingMetric.NATIVE_INDEX_UPDATE_COUNT: int(indexed),
        TimingMetric.ENVIRONMENT_MS: round(environment_stage[_EnvironmentStage.MS], TIMING_DECIMALS),
        TimingMetric.ELAPSED_MS: elapsed_ms(time.perf_counter() - started),
        TimingMetric.CPU_MS: elapsed_ms(time.process_time() - cpu),
        TimingMetric.PEAK_RSS_OS_UNITS: usage.ru_maxrss,
    }), flush=True)
