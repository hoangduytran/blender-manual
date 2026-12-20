"""Durable output proof for one language's multi-document generation."""

from copy import copy
from dataclasses import asdict, replace
from gettext import GNUTranslations, _translations
from hashlib import sha256
import json
from os.path import normpath
from pathlib import Path

from common.constants import (
    ENVIRONMENT_PICKLE, FILE_ENCODING, HTML_SUFFIX, MAX_MIHR_DOCUMENTS, MO_SUFFIX,
)
from common.durability import durable_version, file_stamp, file_version, previous_version, sync_directory
from translations.compiler_keys import PendingStateKey, ReceiptField
from translations.compiler_receipt import PENDING_MO, input_signature, safe_slug
from translations import environment_authority as authority
from translations.mihr_authoritative import qa_artifacts, native_baseline
from translations.mihr_keys import (
    BaseKey, InputKey, NativeArtifacts, OutputKey, PinKey, ProofFormat, ProofKey,
)
from translations.mihr_multi_occurrences import capture_occurrences, marker_occurrences
from translations.environment_authority import source_versions
from translations.mihr_reconciliation import PROOF_FILE, ReconciliationError, incremental_changes, outputs
from translations.pending_invalidations import (
    acknowledge_locked, render_lock, render_snapshot_locked,
)


MULTI_VERSION = 3
_CHANGED_DURING_RENDER = 'PO, MO or source versions changed during multi-document MIHR'
_STALE_PROOF = 'Multi-document MIHR proof is stale'
_INVALID_GIT_PROOF = 'Invalid authoritative Git render proof'
_ARTIFACTS_CHANGED = 'Native search or QA changed before multi-document acknowledgement'


def _same_generation(current, ticket):
    """The ticket is the current one, or the eligible part of it (per-document fallback)."""
    if current == ticket:
        return True
    is_nonempty_subset = bool(ticket.documents) and set(ticket.documents) <= set(current.documents)
    return is_nonempty_subset and replace(current, documents=ticket.documents) == ticket


def _snapshot(cfg, ticket, snapshot=None):
    receipt, current = snapshot if snapshot is not None else render_snapshot_locked(cfg)
    po = input_signature(cfg.po_path)
    is_current_po = receipt.get(ReceiptField.INPUT_SIGNATURE) == po
    if not _same_generation(current, ticket) or not is_current_po:
        raise RuntimeError('Compiler generation no longer matches the PO')
    mo = {doc: file_version(cfg.shard_lc_dir / (doc + MO_SUFFIX)) for doc in ticket.documents}
    signatures = receipt.get(PENDING_MO)
    matches_receipt = isinstance(signatures, dict) and all(signatures.get(doc) == stamp for doc, stamp in mo.items())
    if not matches_receipt:
        raise RuntimeError('MO shards no longer match the compiler generation')
    return {InputKey.PO.value: po, InputKey.MO.value: mo, InputKey.CHANGES.value: incremental_changes(receipt)}


def _routes(cfg, documents):
    is_within_limit = 0 < len(documents) <= MAX_MIHR_DOCUMENTS
    if not is_within_limit or not all(safe_slug(doc) for doc in documents):
        raise RuntimeError('Invalid multi-document ticket')
    return {doc: {key: value for key, value in outputs(cfg, doc).items() if key != OutputKey.ENVIRONMENT}
            for doc in documents}


def versions(routes, version=file_version):
    """The version of every routed file (``{doc: {OutputKey: version}}``), read with *version*."""
    return {doc: {key: version(path) for key, path in files.items()} for doc, files in routes.items()}


def _native_dependency(path):
    """Sign an external or linked native dependency without opening its contents."""
    if not path.is_absolute():
        raise RuntimeError('Native dependency path must be absolute')
    try:
        link = list(file_stamp(path.lstat()))
        resolved = path.resolve(strict=True)
        return [link, str(resolved), list(file_stamp(resolved.stat()))]
    except FileNotFoundError:
        return None


def _document_sources(app, root, doc):
    paths = (app.env.doc2path(doc), *(root / path for path in app.env.dependencies.get(doc, ())))
    local, native_only = {}, {}
    for path in paths:
        path = Path(normpath(root / path))
        if path.is_relative_to(root):
            try:
                local.update(source_versions(root, (path.relative_to(root).as_posix(),)))
                continue
            except RuntimeError:
                pass
        native_only[str(path)] = _native_dependency(path)
    return local, native_only


class MultiDocumentProof:
    """Capture a shared native baseline or verify a staged direct generation."""

    def __init__(self, app, cfg, directory, ticket, snapshot):
        self.cfg, self.ticket = cfg, ticket
        self.file = directory / PROOF_FILE
        self.routes = _routes(cfg, ticket.documents)
        self.environment = cfg.doctree_dir / ENVIRONMENT_PICKLE
        first = Path(app.srcdir) / app.config.locale_dirs[0] if app.config.locale_dirs else None
        is_single_process = app.parallel == 1
        is_compact_off = app.config.gettext_compact is False
        uses_shard_root = first is not None and first.resolve() == cfg.shard_root
        uses_ticket_doctrees = Path(app.doctreedir) == cfg.doctree_dir
        writes_ticket_html = all(app.builder.get_output_path(doc) == files[OutputKey.HTML]
                                 for doc, files in self.routes.items())
        if not (is_single_process and is_compact_off and uses_shard_root and uses_ticket_doctrees
                and writes_ticket_html):
            raise RuntimeError('Native paths do not match multi-document MIHR')
        self.catalogues = [(GNUTranslations, str(cfg.shard_lc_dir / (doc + MO_SUFFIX))) for doc in self.routes]
        for key in self.catalogues:
            _translations.pop(key, None)
        self.before = versions(self.routes, previous_version)
        self.before_env = previous_version(self.environment)
        self.inputs = _snapshot(cfg, ticket, snapshot)
        self.sources, self.native_only = self.source_versions(app)
        receipt, _ = snapshot
        self.receipt = receipt
        follows_rendered = ticket.generation == receipt[ReceiptField.INVALIDATION_STATE][PendingStateKey.RENDERED_GENERATION] + 1
        self.base = receipt.get(ReceiptField.MIHR_FRAGMENT_BASE) if follows_rendered else None
        self.selected_pages = set()
        self.html_digests = {}
        self.captured = {}
        self.paragraphs = {}

    def restrict(self, documents: list[str]) -> 'MultiDocumentProof':
        """The same proof for the eligible part of the generation (decision 3).

        Its ticket names only *documents*, at the same generation, so the
        acknowledgement clears them and leaves the refused documents pending
        for native Sphinx.
        """
        part = copy(self)
        part.ticket = replace(self.ticket, documents=tuple(sorted(documents)))
        part.routes = {doc: self.routes[doc] for doc in part.ticket.documents}
        part.before = {doc: self.before[doc] for doc in part.routes}
        part.sources = {doc: self.sources[doc] for doc in part.routes}
        part.inputs = {**self.inputs, InputKey.MO.value: {doc: self.inputs[InputKey.MO][doc] for doc in part.routes}}
        part.catalogues = [key for key, doc in zip(self.catalogues, self.routes) if doc in part.routes]
        return part

    def source_versions(self, app):
        local, external = {}, {}
        for doc in self.routes:
            sources, native_only = _document_sources(app, self.cfg.srcdir, doc)
            local[doc] = sources
            external.update(native_only)
        return local, external

    def check_inputs(self, app):
        # Checked in turn: a later check may raise when an earlier one already failed.
        if self.inputs != _snapshot(self.cfg, self.ticket):
            raise RuntimeError(_CHANGED_DURING_RENDER)
        if (self.sources, self.native_only) != self.source_versions(app):
            raise RuntimeError(_CHANGED_DURING_RENDER)

    def capture(self, doc, tree):
        if not self.native_only and doc in self.sources:
            self.captured[doc] = capture_occurrences(tree, self.cfg.srcdir, self.sources[doc])

    def record_selection(self, documents):
        self.selected_pages.update(documents)

    def record_html(self, document, path, rendered):
        is_expected_destination = path == self.cfg.record.output_dir / (document + HTML_SUFFIX)
        if not safe_slug(document) or not is_expected_destination:
            raise RuntimeError('Unexpected multi-document HTML destination')
        self.html_digests[document] = sha256(rendered).digest()

    def confirm(self, builder, doc, body, page):
        """Bind *doc*'s captured occurrences to the page native Sphinx just wrote (``marker_occurrences``).

        Called by the ``handle_page`` wrapper of ``i18n_shards`` once *page*
        (whose rendered body is *body*) is on disk; the binding re-renders its
        own copy of the doctree. A document with nothing bound keeps no table
        and its next save renders natively or binds on demand.
        """
        if doc not in self.captured:
            return
        captured = self.captured.pop(doc)
        table = marker_occurrences(builder, doc, self.cfg.srcdir, self.sources[doc], captured, body, page)
        if table:
            self.paragraphs[doc] = table

    def write(self, outputs, environment, dependents, *, base=None, artifacts: NativeArtifacts | None = None,
              pin=None, freshness=None):
        evidence = {ProofKey.FORMAT: ProofFormat.MULTI, ProofKey.TICKET: asdict(self.ticket),
                    ProofKey.INPUTS: self.inputs, ProofKey.SOURCES: self.sources,
                    ProofKey.NATIVE_ONLY: self.native_only, ProofKey.OUTPUTS: outputs,
                    ProofKey.ENVIRONMENT: environment, ProofKey.DEPENDENT_HTML: dependents,
                    ProofKey.FRAGMENT_BASE: base}
        if pin is not None:
            evidence.update({ProofKey.ENVIRONMENT_PIN: pin, ProofKey.ENVIRONMENT_FRESHNESS: freshness})
        if artifacts is not None:
            evidence.update({ProofKey.NATIVE_INDEX: artifacts.index, ProofKey.QA: artifacts.qa,
                             ProofKey.NATIVE_INDEX_FILE: artifacts.index_file})
        self.file.write_text(json.dumps(evidence), encoding=FILE_ENCODING)

    def finish(self, app):
        """Seal native recovery and establish a new bounded set of page baselines."""
        selected_every_route = self.routes.keys() <= self.selected_pages
        wrote_every_selected = self.selected_pages == self.html_digests.keys()
        loaded_every_catalogue = all(key in _translations for key in self.catalogues)
        if not (selected_every_route and wrote_every_selected and loaded_every_catalogue):
            raise RuntimeError('Native MIHR did not reconcile every selected page and catalogue')
        self.check_inputs(app)
        outputs = {doc: {OutputKey.HTML.value: durable_version(files[OutputKey.HTML], digest=self.html_digests[doc]),
                         OutputKey.DOCTREE.value: durable_version(files[OutputKey.DOCTREE])}
                   for doc, files in self.routes.items()}
        environment = durable_version(self.environment)
        kept_environment = environment == self.before_env
        kept_document = any(outputs[doc][key] == self.before[doc][key] for doc in self.routes for key in self.routes[doc])
        if kept_environment or kept_document:
            raise RuntimeError('Native Sphinx left one of the previous document versions')
        root = self.cfg.record.output_dir
        dependents = {doc: durable_version(root / (doc + HTML_SUFFIX), digest=digest)
                      for doc, digest in self.html_digests.items() if doc not in self.routes}
        # Native Sphinx renamed every file into place before this point, so
        # one sync of each directory, the output root included (search index
        # and QA files), covers them all; the file syncs follow below.
        for parent in {self.environment.parent, root} | {
            path.parent for files in self.routes.values() for path in files.values()
        } | {(root / doc).parent for doc in dependents}:
            sync_directory(parent)
        index_file = app.builder.searchindex_filename if app.builder.search else None
        has_unsafe_index_path = index_file is not None and not safe_slug(index_file)
        if has_unsafe_index_path:
            raise RuntimeError('Unexpected native search index path')
        qa = qa_artifacts(app)
        if not all(safe_slug(name) for name in qa):
            raise RuntimeError('Unexpected native QA path')
        artifacts = NativeArtifacts(index_file=index_file,
                                    index=durable_version(root / index_file) if index_file is not None else None,
                                    qa={name: durable_version(root / name) for name in qa})
        direct = native_baseline(app, dependents) if self.paragraphs else None
        base = None
        if direct is not None:
            base = {BaseKey.VERSION: MULTI_VERSION, BaseKey.ENVIRONMENT: environment, BaseKey.DIRECT: direct,
                    BaseKey.DOCUMENTS: {doc: {BaseKey.SOURCES: self.sources[doc], BaseKey.OUTPUTS: outputs[doc],
                                              BaseKey.PARAGRAPHS: table} for doc, table in self.paragraphs.items()}}
        self.write(outputs, environment, dependents, base=base, artifacts=artifacts)


def acknowledge_reconciled(cfg, directory, ticket, completed, *, native_environment=False, partial=False):
    """Consume a durable render's document state proof under the same lock as the compiler.

    The proof is the one :class:`MultiDocumentProof` wrote in *directory*
    (``PROOF_FILE``), for a generation of any number of documents. A proof in
    any other format, such as the single-document proof of earlier releases,
    is refused like a missing one: the coordinator then renders natively.

    Parameters:
        cfg: the language's ``ShardRunConfig``.
        directory: the render proof directory.
        ticket: the generation the render was given.
        completed: the documents whose written HTML the render verified, in ticket order.
        native_environment: the render rebuilt the environment natively (recovery).
        partial: *ticket* is the eligible part of a per-document-fallback generation.

    Raises:
        ReconciliationError: ``'Missing or invalid durable MIHR document state proof'``
            when the proof is missing, unreadable or not a multi-document proof;
            otherwise the message of the check that failed. The ticket stays pending.

    Side effects:
        On success, acknowledges the generation (or its eligible part) in the
        compiler receipt under the render lock.
    """
    try:
        if tuple(completed) != ticket.documents:
            raise RuntimeError('Missing native HTML proof for the MIHR ticket')
        state = json.loads((directory / PROOF_FILE).read_text(encoding=FILE_ENCODING))
        # The ticket as the proof's JSON holds it: its documents a list, not a tuple.
        expected = asdict(replace(ticket, documents=list(ticket.documents)))
        if state[ProofKey.TICKET] != expected:
            raise RuntimeError('MIHR document state proof belongs to a different ticket')
        if state.get(ProofKey.FORMAT) != ProofFormat.MULTI:
            raise ValueError('Not a multi-document MIHR proof')
        with render_lock(cfg):
            acknowledge_multi_locked(cfg, ticket, completed, state, native_environment=native_environment,
                                     partial=partial)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ReconciliationError('Missing or invalid durable MIHR document state proof') from exc
    except RuntimeError as exc:
        raise ReconciliationError(str(exc)) from exc


def acknowledge_multi_locked(cfg, ticket, completed, state, *, native_environment=False, partial=False):
    """Verify every published file before acknowledging the whole generation."""
    routes = _routes(cfg, ticket.documents)
    dependents = state[ProofKey.DEPENDENT_HTML]
    sources = state[ProofKey.SOURCES]
    external = state[ProofKey.NATIVE_ONLY]
    has_valid_external = isinstance(external, dict) and all(Path(name).is_absolute() for name in external)
    has_valid_dependents = isinstance(dependents, dict) and all(safe_slug(doc) for doc in dependents)
    has_route_sources = isinstance(sources, dict) and sources.keys() == routes.keys()
    if not (has_valid_external and has_valid_dependents and has_route_sources):
        raise RuntimeError('Invalid multi-document proof scope')
    pin = state.get(ProofKey.ENVIRONMENT_PIN)
    environment = previous_version(cfg.doctree_dir / ENVIRONMENT_PICKLE)
    _check_multi_proof_current(cfg, ticket, state, routes, environment, pin)
    if pin is not None:
        _verify_git_environment(cfg, ticket, state, routes, environment, pin, native_environment=native_environment)
    if ProofKey.NATIVE_INDEX in state:
        _check_native_artifacts(cfg.record.output_dir, state)
    is_partial_pin = pin is not None and partial
    acknowledge_locked(cfg, ticket, completed, success=True, fragment_base=state.get(ProofKey.FRAGMENT_BASE),
                       environment_pin={**pin, PinKey.SOURCES.value: sources} if is_partial_pin else pin,
                       native_environment=native_environment, partial=partial)


def _check_multi_proof_current(cfg, ticket, state, routes, environment, pin):
    """Inputs, outputs, environment, dependents and sources are still the ones the proof recorded.

    Checked in turn: a later check may raise when an earlier one already failed.
    """
    root = cfg.record.output_dir
    dependents, sources, external = (state[ProofKey.DEPENDENT_HTML], state[ProofKey.SOURCES],
                                     state[ProofKey.NATIVE_ONLY])
    if state[ProofKey.INPUTS] != _snapshot(cfg, ticket):
        raise RuntimeError(_STALE_PROOF)
    if state[ProofKey.OUTPUTS] != versions(routes) or state[ProofKey.ENVIRONMENT] != environment:
        raise RuntimeError(_STALE_PROOF)
    has_no_environment = pin is None and environment is None
    if has_no_environment:
        raise RuntimeError(_STALE_PROOF)
    if dependents != {doc: file_version(root / (doc + HTML_SUFFIX)) for doc in dependents}:
        raise RuntimeError(_STALE_PROOF)
    current_sources = {doc: source_versions(cfg.srcdir, recorded) if recorded else {}
                       for doc, recorded in sources.items()}
    if sources != current_sources:
        raise RuntimeError(_STALE_PROOF)
    if external != {name: _native_dependency(Path(name)) for name in external}:
        raise RuntimeError(_STALE_PROOF)


def _verify_git_environment(cfg, ticket, state, routes, environment, pin, *, native_environment):
    """An authoritative Git proof: its pin, freshness and MO shards, then the commit itself."""
    freshness = state[ProofKey.ENVIRONMENT_FRESHNESS]
    has_native_environment = native_environment or environment is not None
    if has_native_environment or not authority.guarded(cfg.doctree_dir):
        raise RuntimeError(_INVALID_GIT_PROOF)
    seeded_pin = (state.get(ProofKey.FRAGMENT_BASE) or {}).get(BaseKey.ENVIRONMENT_PIN)
    is_ticket_pin = seeded_pin == pin and pin[PinKey.COMPILER] == authority.compiler_identity(ticket)
    if not is_ticket_pin:
        raise RuntimeError(_INVALID_GIT_PROOF)
    has_route_freshness = (freshness.keys() == routes.keys()
                           and all(type(stamp) is int for stamp in freshness.values()))
    if not has_route_freshness or ProofKey.NATIVE_INDEX not in state:
        raise RuntimeError(_INVALID_GIT_PROOF)
    for doc in routes:
        mo = cfg.shard_lc_dir / (doc + MO_SUFFIX)
        if durable_version(mo) != state[ProofKey.INPUTS][InputKey.MO][doc]:
            raise RuntimeError('The MO changed before Git environment acknowledgement')
    for parent in {(cfg.shard_lc_dir / (doc + MO_SUFFIX)).parent for doc in routes}:
        sync_directory(parent)
    authority.store_for_pin(cfg, pin).verify_authoritative(pin, freshness)


def _check_native_artifacts(root, state):
    """The proof's native search index and QA files are still the versions it recorded."""
    index, qa = state[ProofKey.NATIVE_INDEX], state[ProofKey.QA]
    index_file = state.get(ProofKey.NATIVE_INDEX_FILE)
    has_valid_qa = isinstance(qa, dict) and all(safe_slug(name) for name in qa)
    if not has_valid_qa:
        raise RuntimeError(_ARTIFACTS_CHANGED)
    if index is not None:
        has_safe_index_file = isinstance(index_file, str) and bool(safe_slug(index_file))
        if not has_safe_index_file or index != file_version(root / index_file):
            raise RuntimeError(_ARTIFACTS_CHANGED)
    if qa != {name: file_version(root / name) for name in qa}:
        raise RuntimeError(_ARTIFACTS_CHANGED)
