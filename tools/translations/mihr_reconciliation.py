"""Prove the native document and HTML writes before advancing an MIHR ticket.

The build holds the compiler's language lock while it captures and seals the
proof. The coordinator acquires that same lock to recheck the proof and clear
pending work. An interrupted build leaves the existing compiler receipt pending.
"""
from dataclasses import asdict
from gettext import GNUTranslations, _translations
from hashlib import sha256
import json
import os
from pathlib import Path
from stat import S_ISREG

from common.constants import (
    ENV_MIHR_AUTHORITATIVE, ENV_MIHR_FRAGMENT, ENV_MIHR_GROUPED, ENV_MIHR_MULTIDOC,
)
from common.durability import sync_fd
from translations.compiler_receipt import (
    PENDING_MO, fsync_directory, input_signature, safe_slug,
)
from translations.pending_invalidations import (
    FIELD, FRAGMENT_BASE, acknowledge_locked, render_lock, render_snapshot_locked,
)


MIHR_DURABLE_RENDER = 'BF_MIHR_DURABLE_RENDER'
_PROOF_FILE = 'document-state.json'
_ENVIRONMENT = 'environment.pickle'


def multidoc_enabled():
    """Keep the multi-document renderer behind the existing MIHR opt-in flags."""
    return all(os.environ.get(flag) == '1' for flag in
               (ENV_MIHR_FRAGMENT, ENV_MIHR_AUTHORITATIVE, ENV_MIHR_GROUPED, ENV_MIHR_MULTIDOC))


class ReconciliationError(RuntimeError):
    """A nominally successful build could not prove durable document state."""


def _signature(info):
    if not S_ISREG(info.st_mode):
        raise RuntimeError('Expected a regular MIHR file')
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]


def _version(path):
    version = _signature(path.lstat())
    if path.resolve(strict=True) != path:
        raise RuntimeError(f'Linked render artifact: {path}')
    return version


def _previous_version(path):
    try:
        return _version(path)
    except FileNotFoundError:
        return None


def _durable_version(path, *, digest=None):
    """Sync a native output and confirm the path still names that file."""
    version = _version(path)
    if not version[2]:
        raise RuntimeError(f'Empty rendered artifact: {path}')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as stream:
        if (version != _signature(os.fstat(stream.fileno()))
                or (digest is not None and sha256(stream.read()).digest() != digest)):
            raise RuntimeError(f'Render artifact changed before reconciliation: {path}')
        sync_fd(stream.fileno())
    if version != _version(path):
        raise RuntimeError(f'Render artifact changed during reconciliation: {path}')
    return version


def _document(ticket):
    if len(ticket.documents) != 1 or not safe_slug(ticket.documents[0]):
        raise RuntimeError('Document state proof requires one existing pending page')
    return ticket.documents[0]


def _inputs(cfg, ticket, *, snapshot=None):
    receipt, current = snapshot if snapshot is not None else render_snapshot_locked(cfg)
    if ticket != current:
        raise RuntimeError('Stale or unavailable MIHR render ticket')
    po = input_signature(cfg.po_path)
    if receipt.get('input_signature') != po:
        raise RuntimeError('The compiled generation no longer matches the PO')
    doc = _document(ticket)
    shard = _version(cfg.shard_lc_dir / (doc + '.mo'))
    if receipt.get(PENDING_MO) != {doc: shard}:
        raise RuntimeError('The MIHR MO shard no longer matches its compiler receipt')
    changes = receipt.get('changed_effective_translations') if receipt.get('compilation_mode') == 'incremental' else None
    return {'po': po, 'mo': shard, 'changes': changes}


def _outputs(cfg, doc):
    return {
        'html': cfg.record.output_dir / (doc + '.html'),
        'doctree': cfg.doctree_dir / (doc + '.doctree'),
        'environment': cfg.doctree_dir / _ENVIRONMENT,
    }


def source_versions(root, names):
    """Version of each named source file under *root* (owned slugs only); shared by the MIHR proofs and pins."""
    if not names or not all(isinstance(name, str) and safe_slug(name) for name in names):
        raise RuntimeError('Unowned MIHR source dependency')
    return {name: _previous_version(root / name) for name in names}


def _source_names(app, cfg, doc):
    source = app.env.doc2path(doc)
    return {
        path.relative_to(cfg.srcdir).as_posix()
        for path in (Path(source), *(cfg.srcdir / name for name in app.env.dependencies.get(doc, ())))
    }


class ReconciliationProof:
    """Collect the before and after state for one native Sphinx render."""

    def __init__(self, app, cfg, directory, ticket):
        self.cfg = cfg
        self.file = directory / _PROOF_FILE
        self.ticket = ticket
        self.doc = _document(ticket)
        self.outputs = _outputs(cfg, self.doc)
        first_locale = Path(app.srcdir) / app.config.locale_dirs[0] if app.config.locale_dirs else None
        if app.parallel != 1:
            raise RuntimeError('MIHR requires a single Sphinx reader and writer')
        if (app.config.gettext_compact is not False or first_locale is None
                or first_locale.resolve() != cfg.shard_root
                or app.builder.get_output_path(self.doc) != self.outputs['html']
                or Path(app.doctreedir) != cfg.doctree_dir):
            raise RuntimeError('Native Sphinx paths do not match the MIHR ticket')
        shard = cfg.shard_lc_dir / (self.doc + '.mo')
        self.catalogue_key = (GNUTranslations, str(shard))
        # A prewarmed interpreter may retain an earlier GNUTranslations object.
        # Only a successful native load during this render counts as evidence.
        _translations.pop(self.catalogue_key, None)
        self.before = {key: _previous_version(path) for key, path in self.outputs.items()}
        snapshot = render_snapshot_locked(cfg)
        self.inputs = _inputs(cfg, ticket, snapshot=snapshot)
        receipt, _ = snapshot
        self.fragment_base = receipt.get(FRAGMENT_BASE)
        self.previous_generation = receipt[FIELD]['rendered_generation']
        self.sources = source_versions(cfg.srcdir, _source_names(app, cfg, self.doc))
        self.selected_pages = set()
        self.html_digests = {}

    def record_selection(self, documents):
        self.selected_pages.update(documents)

    def record_html(self, document, path, rendered):
        if not safe_slug(document) or path != self.cfg.record.output_dir / (document + '.html'):
            raise RuntimeError('Unexpected MIHR HTML destination')
        self.html_digests[document] = sha256(rendered).digest()

    def finish(self, app):
        if self.doc not in self.selected_pages or self.doc not in app.env.all_docs:
            raise RuntimeError('Native Sphinx did not render the requested MIHR page')
        if self.selected_pages != self.html_digests.keys():
            raise RuntimeError('Native Sphinx did not finish writing every selected MIHR page')
        if self.catalogue_key not in _translations:
            raise RuntimeError('Native Sphinx did not load the requested MIHR MO shard')
        if (_inputs(self.cfg, self.ticket) != self.inputs
                or source_versions(self.cfg.srcdir, _source_names(app, self.cfg, self.doc)) != self.sources):
            raise RuntimeError('The PO, MO or source changed during MIHR reconciliation')
        after = {
            key: _durable_version(path, digest=self.html_digests[self.doc] if key == 'html' else None)
            for key, path in self.outputs.items()
        }
        if any(after[key] == version for key, version in self.before.items()):
            raise RuntimeError('Native Sphinx left a previous HTML, doctree or environment version')
        dependent_html = {
            doc: _durable_version(self.cfg.record.output_dir / (doc + '.html'), digest=digest)
            for doc, digest in self.html_digests.items() if doc != self.doc
        }
        # A new doctree or HTML directory entry must survive with its file contents.
        parents = {path.parent for path in self.outputs.values()}
        parents.update((self.cfg.record.output_dir / doc).parent for doc in dependent_html)
        for parent in parents:
            fsync_directory(parent)
        fragment = getattr(app, '_mihr_fragment', None)
        direct = None
        if (fragment is not None and (fragment.native_paragraph or fragment.native_group)
                and os.environ.get(ENV_MIHR_AUTHORITATIVE) == '1'):
            from translations.mihr_authoritative import native_baseline

            direct = native_baseline(app, dependent_html)
        self.file.write_text(json.dumps({
            'fragment_base': fragment.seed(after, direct=direct) if fragment is not None else None,
            'ticket': asdict(self.ticket), 'inputs': self.inputs, 'sources': self.sources,
            'outputs': after, 'dependent_html': dependent_html,
        }), encoding='utf-8')


def acknowledge_reconciled(cfg, directory, ticket, completed, *, native_environment=False, partial=False):
    """Consume a successful native proof under the same lock as the compiler.

    *partial*: the eligible part of a per-document-fallback generation (multi-document proofs only).
    """
    try:
        if tuple(completed) != ticket.documents:
            raise RuntimeError('Missing native HTML proof for the MIHR ticket')
        state = json.loads((directory / _PROOF_FILE).read_text(encoding='utf-8'))
        expected = {**asdict(ticket), 'documents': list(ticket.documents)}
        if state['ticket'] != expected:
            raise RuntimeError('MIHR document state proof belongs to a different ticket')
        if partial and state.get('format') != 'multi':
            raise RuntimeError('Only a multi-document generation can be acknowledged in part')
        with render_lock(cfg):
            if state.get('format') == 'multi':
                from translations.mihr_multi_proof import acknowledge_multi_locked

                acknowledge_multi_locked(cfg, ticket, completed, state, native_environment=native_environment,
                                         partial=partial)
                return
            outputs = {key: _version(path) for key, path in _outputs(cfg, _document(ticket)).items()}
            dependent_html = state['dependent_html']
            if not isinstance(dependent_html, dict) or not all(safe_slug(doc) for doc in dependent_html):
                raise RuntimeError('Invalid MIHR dependent HTML proof')
            current_dependents = {
                doc: _version(cfg.record.output_dir / (doc + '.html')) for doc in dependent_html
            }
            if 'native_index' in state:
                from translations.mihr_authoritative import NATIVE_INDEX

                index = state['native_index']
                qa = state['qa']
                if not isinstance(qa, dict) or not all(safe_slug(name) for name in qa):
                    raise RuntimeError('Invalid authoritative MIHR QA proof')
                out = cfg.record.output_dir
                if (index is not None and index != _version(out / NATIVE_INDEX)
                        or qa != {name: _version(out / name) for name in qa}):
                    raise RuntimeError('Authoritative MIHR search or QA state changed before acknowledgement')
            if (dependent_html != current_dependents or state['outputs'] != outputs
                    or state['sources'] != source_versions(cfg.srcdir, state['sources'])
                    or state['inputs'] != _inputs(cfg, ticket)):
                raise RuntimeError('MIHR inputs or durable outputs changed before acknowledgement')
            acknowledge_locked(cfg, ticket, completed, success=True,
                               fragment_base=state.get('fragment_base'), native_environment=native_environment)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ReconciliationError('Missing or invalid durable MIHR document state proof') from exc
    except RuntimeError as exc:
        raise ReconciliationError(str(exc)) from exc
