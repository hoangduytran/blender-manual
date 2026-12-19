"""Durable output proof for one language's multi-document generation."""

from copy import copy
from dataclasses import asdict, replace
from gettext import GNUTranslations, _translations
from hashlib import sha256
import json
import os
from os.path import normpath
from pathlib import Path

from common.constants import ENV_MIHR_MARKERS, mihr_document_limit
from translations.compiler_receipt import PENDING_MO, _file_signature, fsync_directory, input_signature, safe_slug
from translations import environment_authority as authority
from translations.mihr_authoritative import NATIVE_INDEX, _qa_artifacts, native_baseline
from translations.mihr_multi_occurrences import capture_occurrences, native_occurrences
from translations.mihr_reconciliation import _PROOF_FILE, _durable_version, _outputs, _previous_version, source_versions, _version
from translations.pending_invalidations import FIELD, FRAGMENT_BASE, acknowledge_locked, render_snapshot_locked


MULTI_VERSION = 3


def _same_generation(current, ticket):
    """The ticket is the current one, or the eligible part of it (per-document fallback)."""
    return (current == ticket
            or (ticket.documents and set(ticket.documents) <= set(current.documents)
                and replace(current, documents=ticket.documents) == ticket))


def _snapshot(cfg, ticket, snapshot=None):
    receipt, current = snapshot if snapshot is not None else render_snapshot_locked(cfg)
    po = input_signature(cfg.po_path)
    if not _same_generation(current, ticket) or receipt.get('input_signature') != po:
        raise RuntimeError('Compiler generation no longer matches the PO')
    mo = {doc: _version(cfg.shard_lc_dir / (doc + '.mo')) for doc in ticket.documents}
    signatures = receipt.get(PENDING_MO)
    if not isinstance(signatures, dict) or any(signatures.get(doc) != stamp for doc, stamp in mo.items()):
        raise RuntimeError('MO shards no longer match the compiler generation')
    return {'po': po, 'mo': mo, 'changes': (receipt.get('changed_effective_translations')
                                          if receipt.get('compilation_mode') == 'incremental' else None)}


def _routes(cfg, documents):
    if not 0 < len(documents) <= mihr_document_limit() or not all(safe_slug(doc) for doc in documents):
        raise RuntimeError('Invalid multi-document ticket')
    return {doc: {key: value for key, value in _outputs(cfg, doc).items() if key != 'environment'}
            for doc in documents}


def _versions(routes, version=_version):
    return {doc: {key: version(path) for key, path in files.items()} for doc, files in routes.items()}


def _native_dependency(path):
    """Sign an external or linked native dependency without opening its contents."""
    if not path.is_absolute():
        raise RuntimeError('Native dependency path must be absolute')
    try:
        link = _file_signature(path.lstat())
        resolved = path.resolve(strict=True)
        return [link, str(resolved), _file_signature(resolved.stat())]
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
        self.file = directory / _PROOF_FILE
        self.routes = _routes(cfg, ticket.documents)
        self.environment = cfg.doctree_dir / 'environment.pickle'
        first = Path(app.srcdir) / app.config.locale_dirs[0] if app.config.locale_dirs else None
        if (app.parallel != 1 or app.config.gettext_compact is not False or first is None
                or first.resolve() != cfg.shard_root or Path(app.doctreedir) != cfg.doctree_dir
                or any(app.builder.get_output_path(doc) != files['html'] for doc, files in self.routes.items())):
            raise RuntimeError('Native paths do not match multi-document MIHR')
        self.catalogues = [(GNUTranslations, str(cfg.shard_lc_dir / (doc + '.mo'))) for doc in self.routes]
        for key in self.catalogues:
            _translations.pop(key, None)
        self.before = _versions(self.routes, _previous_version)
        self.before_env = _previous_version(self.environment)
        self.inputs = _snapshot(cfg, ticket, snapshot)
        self.sources, self.native_only = self.source_versions(app)
        receipt, _ = snapshot
        self.receipt = receipt
        self.base = (receipt.get(FRAGMENT_BASE)
                     if ticket.generation == receipt[FIELD]['rendered_generation'] + 1 else None)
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
        part.inputs = dict(self.inputs, mo={doc: self.inputs['mo'][doc] for doc in part.routes})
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
        if (self.inputs != _snapshot(self.cfg, self.ticket)
                or (self.sources, self.native_only) != self.source_versions(app)):
            raise RuntimeError('PO, MO or source versions changed during multi-document MIHR')

    def capture(self, doc, tree):
        if not self.native_only and doc in self.sources:
            self.captured[doc] = capture_occurrences(tree, self.cfg.srcdir, self.sources[doc])

    def record_selection(self, documents):
        self.selected_pages.update(documents)

    def record_html(self, document, path, rendered):
        if not safe_slug(document) or path != self.cfg.record.output_dir / (document + '.html'):
            raise RuntimeError('Unexpected multi-document HTML destination')
        self.html_digests[document] = sha256(rendered).digest()

    def confirm(self, builder, doc, tree, body, page):
        if doc not in self.captured:
            return
        captured = self.captured.pop(doc)
        if os.environ.get(ENV_MIHR_MARKERS) == '1':
            from translations.mihr_multi_occurrences import marker_occurrences
            table = marker_occurrences(builder, doc, self.cfg.srcdir, self.sources[doc], captured, body, page)
        else:
            table = native_occurrences(builder, tree, self.cfg.srcdir, self.sources[doc], captured, body, page)
        if table:
            self.paragraphs[doc] = table

    def write(self, outputs, environment, dependents, *, base=None, artifacts=None, pin=None, freshness=None):
        evidence = {'format': 'multi', 'ticket': asdict(self.ticket), 'inputs': self.inputs,
                    'sources': self.sources, 'native_only': self.native_only, 'outputs': outputs, 'environment': environment,
                    'dependent_html': dependents, 'fragment_base': base}
        if pin is not None:
            evidence.update(environment_pin=pin, environment_freshness=freshness)
        if artifacts is not None:
            evidence.update(native_index=artifacts['index'], qa=artifacts['qa'],
                            native_index_file=artifacts.get('index_file', NATIVE_INDEX))
        self.file.write_text(json.dumps(evidence), encoding='utf-8')

    def finish(self, app):
        """Seal native recovery and establish a new bounded set of page baselines."""
        if (not self.routes.keys() <= self.selected_pages or self.selected_pages != self.html_digests.keys()
                or not all(key in _translations for key in self.catalogues)):
            raise RuntimeError('Native MIHR did not reconcile every selected page and catalogue')
        self.check_inputs(app)
        outputs = {doc: {'html': _durable_version(files['html'], digest=self.html_digests[doc]),
                         'doctree': _durable_version(files['doctree'])}
                   for doc, files in self.routes.items()}
        environment = _durable_version(self.environment)
        if environment == self.before_env or any(
            outputs[doc][key] == self.before[doc][key] for doc in self.routes for key in self.routes[doc]
        ):
            raise RuntimeError('Native Sphinx left one of the previous document versions')
        root = self.cfg.record.output_dir
        dependents = {doc: _durable_version(root / (doc + '.html'), digest=digest)
                      for doc, digest in self.html_digests.items() if doc not in self.routes}
        # Native Sphinx renamed every file into place before this point, so
        # one sync of each directory, the output root included (search index
        # and QA files), covers them all; the file syncs follow below.
        for parent in {self.environment.parent, root} | {
            path.parent for files in self.routes.values() for path in files.values()
        } | {(root / doc).parent for doc in dependents}:
            fsync_directory(parent)
        index_file = app.builder.searchindex_filename if app.builder.search else None
        if index_file is not None and not safe_slug(index_file):
            raise RuntimeError('Unexpected native search index path')
        qa = _qa_artifacts(app)
        if not all(safe_slug(name) for name in qa):
            raise RuntimeError('Unexpected native QA path')
        artifacts = {'index_file': index_file,
                     'index': _durable_version(root / index_file) if index_file is not None else None,
                     'qa': {name: _durable_version(root / name) for name in qa}}
        direct = native_baseline(app, dependents) if self.paragraphs else None
        base = None
        if direct is not None:
            base = {'version': MULTI_VERSION, 'environment': environment, 'direct': direct,
                    'documents': {doc: {'sources': self.sources[doc], 'outputs': outputs[doc],
                                        'paragraphs': table} for doc, table in self.paragraphs.items()}}
        self.write(outputs, environment, dependents, base=base, artifacts=artifacts)


def acknowledge_multi_locked(cfg, ticket, completed, state, *, native_environment=False, partial=False):
    """Verify every published file before acknowledging the whole generation."""
    routes = _routes(cfg, ticket.documents)
    root = cfg.record.output_dir
    dependents = state['dependent_html']
    sources = state['sources']
    external = state['native_only']
    if (not isinstance(external, dict) or not all(Path(name).is_absolute() for name in external)
            or not isinstance(dependents, dict) or not all(safe_slug(doc) for doc in dependents)
            or not isinstance(sources, dict) or sources.keys() != routes.keys()):
        raise RuntimeError('Invalid multi-document proof scope')
    pin = state.get('environment_pin')
    environment = _previous_version(cfg.doctree_dir / 'environment.pickle')
    if (state['inputs'] != _snapshot(cfg, ticket)
            or state['outputs'] != _versions(routes)
            or state['environment'] != environment
            or (pin is None and environment is None)
            or dependents != {doc: _version(root / (doc + '.html')) for doc in dependents}
            or sources != {doc: source_versions(cfg.srcdir, versions) if versions else {}
                           for doc, versions in sources.items()}
            or external != {name: _native_dependency(Path(name)) for name in external}):
        raise RuntimeError('Multi-document MIHR proof is stale')
    if pin is not None:
        freshness = state['environment_freshness']
        if (native_environment or environment is not None or not authority.guarded(cfg.doctree_dir)
                or (state.get('fragment_base') or {}).get('environment_pin') != pin
                or pin['compiler'] != authority.compiler_identity(ticket) or freshness.keys() != routes.keys()
                or any(type(stamp) is not int for stamp in freshness.values())
                or 'native_index' not in state):
            raise RuntimeError('Invalid authoritative Git render proof')
        for doc in routes:
            mo = cfg.shard_lc_dir / (doc + '.mo')
            if _durable_version(mo) != state['inputs']['mo'][doc]:
                raise RuntimeError('The MO changed before Git environment acknowledgement')
        for parent in {(cfg.shard_lc_dir / (doc + '.mo')).parent for doc in routes}:
            fsync_directory(parent)
        authority.store_for_pin(cfg, pin).verify_authoritative(pin, freshness)
    if 'native_index' in state:
        index, qa = state['native_index'], state['qa']
        index_file = state.get('native_index_file')
        if (not isinstance(qa, dict) or not all(safe_slug(name) for name in qa)
                or (index is not None and (not isinstance(index_file, str) or not safe_slug(index_file)
                                           or index != _version(root / index_file)))
                or qa != {name: _version(root / name) for name in qa}):
            raise RuntimeError('Native search or QA changed before multi-document acknowledgement')
    acknowledge_locked(cfg, ticket, completed, success=True, fragment_base=state.get('fragment_base'),
                       environment_pin=dict(pin, sources=sources) if pin is not None and partial else pin,
                       native_environment=native_environment, partial=partial)
