"""Managed translation-only compilation with a durable early render ticket."""
from __future__ import annotations

from collections import ChainMap
from contextlib import contextmanager
from dataclasses import dataclass, replace
from hashlib import sha256
import os
from pathlib import Path
import pickle
import tempfile

from common.constants import ENV_MIHR_MULTIDOC, ENV_MIHR_SYNC_FIND, MAX_MIHR_DOCUMENTS
from common.semantic_identity import message_key, semantic_digest
from search.po_parser import entries_from_catalog
from shared_resource_only_preview import MARKER, managed_root
from translations import compiler_receipt as receipts
from translations import fragment_owners
from translations import pending_invalidations as pending
from translations import smart_mo_compile as compiler
from translations.po_delta import CatalogueState, Unsupported


def _read_source(path):
    def signature(st):
        return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns]

    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), 'rb') as stream:
        expected = signature(os.fstat(stream.fileno()))
        source = stream.read()
        observed = signature(os.fstat(stream.fileno()))
    if (len(source) != expected[2] or expected != observed
            or receipts.input_signature(path) != expected):
        raise Unsupported('PO changed while it was being read')
    return source, expected


def _generation(cfg):
    previous, corrupt = receipts.read_previous(receipts.receipt_path(cfg), cfg.language)
    if corrupt or not previous or previous['status'] != 'compiled':
        return None, None
    state, damaged = pending.load(previous)
    signature = previous.get('input_signature')
    if damaged or not isinstance(signature, list) or len(signature) != 5:
        return None, None
    token = (state['epoch'], state['compiled_generation'], state['compiled_fingerprint'],
             tuple(signature))
    return previous, token


def _owned_path(path: Path, root: Path):
    return path.is_relative_to(root) and path.resolve() == path


def _managed_paths(root: Path, *paths: Path):
    marker = root / MARKER
    return marker.is_file() and not marker.is_symlink() and all(_owned_path(path, root) for path in paths)


@contextmanager
def _staged_file(path, body):
    with tempfile.NamedTemporaryFile(prefix=path.name+'.', dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            yield temporary
        finally:
            temporary.unlink(missing_ok=True)


@dataclass(frozen=True)
class DeferredCache:
    cfg: compiler.ShardRunConfig
    root: Path
    token: tuple
    source: bytes
    payload: dict
    changes: tuple[dict, ...] = ()

    @property
    def generation(self):
        return self.token[1]

    @property
    def input_signature(self):
        return self.token[3]

    def persist(self):
        """Install the full projections only while this generation still owns the receipt."""
        paths = self.cfg.snapshot_path, self.cfg.cache_path
        if not _managed_paths(self.root, self.cfg.lock_path, *paths):
            raise ValueError('Unsafe managed compiler cache path')
        payload = self.payload.copy()
        payload['semantic_hash'] = semantic_digest(payload['old_map'].items(),
                                                   metadata=payload['runtime_metadata'])
        payload[receipts.SEARCH_FINGERPRINT] = receipts.search_fingerprint(payload[receipts.SEARCH_ENTRIES])
        body = pickle.dumps(payload, protocol=pickle.HIGHEST_PROTOCOL)
        with (_staged_file(paths[0], self.source) as source_file,
              _staged_file(paths[1], body) as cache_file,
              pending.render_lock(self.cfg)):
            current, token = _generation(self.cfg)
            if token != self.token or tuple(receipts.input_signature(self.cfg.po_path)) != self.token[3]:
                return False
            if not current.get(receipts.CACHE_DEFERRED):
                return True
            if not _managed_paths(self.root, *paths):
                raise ValueError('Unsafe managed compiler cache destination')
            os.replace(source_file, paths[0])
            os.replace(cache_file, paths[1])
            receipts.fsync_directory(self.cfg.cache_dir)
            if tuple(receipts.input_signature(self.cfg.po_path)) != self.token[3]:
                return False
            current['semantic_fingerprint'] = payload['semantic_hash']
            current[receipts.SEARCH_FINGERPRINT] = payload[receipts.SEARCH_FINGERPRINT]
            del current[receipts.CACHE_DEFERRED]
            receipts.durable_json(receipts.receipt_path(self.cfg), current)
            return True


class IncrementalCompiler:
    """Retain the proven catalogue and its mappings for the coordinator thread."""

    def __init__(self, config):
        self.cfg = config
        self.root = managed_root(config.build.project_root, config.build.build_root)
        self.invalidate()

    def invalidate(self):
        self.state = self.cache = self.token = None
        self.messages = self.search_positions = None

    def prime(self):
        """Read a completed conventional generation and seed the in-memory state."""
        self.invalidate()
        cfg = replace(self.cfg)
        if (not cfg.is_translated or not cfg.no_touch_rst or cfg.force_rebuild
                or not _managed_paths(self.root, cfg.cache_path, cfg.lock_path, cfg.shard_lc_dir)):
            return False
        try:
            with pending.render_lock(cfg):
                previous, token = _generation(cfg)
                if not token or previous.get(receipts.CACHE_DEFERRED):
                    return False
                cache = compiler._read_cache(cfg.cache_path)
                if (cache is None or compiler._partial_cache_inputs(cache) is None
                        or any(cache.get(field) != previous.get(receipt_field) for field, receipt_field in (
                            ('raw_hash', 'input_fingerprint'), ('semantic_hash', 'semantic_fingerprint'),
                            ('layout_hash', 'layout_fingerprint'), (receipts.INPUT, 'input_signature'),
                            (receipts.SEARCH_FINGERPRINT, receipts.SEARCH_FINGERPRINT),
                        )) or cache.get(fragment_owners.FILENAME, False) != cfg.published_includes):
                    return False
                data, signature = _read_source(cfg.po_path)
                if tuple(signature) != token[3] or sha256(data).hexdigest() != token[2]:
                    return False
                state = CatalogueState.load(data)
                messages = compiler._index_messages_by_id(state.catalog)
                entries = entries_from_catalog(state.catalog)
                if (cache['old_map'] != {key: compiler._msgstr_of(msg) for key, msg in messages.items()}
                        or cache[receipts.SEARCH_ENTRIES] != entries
                        or set(cache['doc_hashes']) != compiler._existing_shard_slugs(cfg.shard_lc_dir)):
                    return False
                positions = {}
                for index, entry in enumerate(entries):
                    ids = entry.msgid if entry.msgid_plural is None else (entry.msgid, entry.msgid_plural)
                    positions[message_key(ids, entry.msgctxt)] = index
                self.state, self.cache, self.token = state, cache, token
                self.messages, self.search_positions = messages, positions
                return True
        except (OSError, ValueError, KeyError):
            return False

    def compile(self):
        """Return a deferred cache job, or request conventional compilation."""
        if self.token is None:
            return None
        cfg = replace(self.cfg)
        try:
            if not _managed_paths(self.root, cfg.lock_path, cfg.shard_lc_dir):
                raise ValueError('Unsafe managed compiler output path')
            with pending.render_lock(cfg):
                result = self._compile_locked(cfg)
        except BaseException:
            self.invalidate()
            raise
        if result is None:
            self.invalidate()
        return result

    def _compile_locked(self, cfg):
        _, token = _generation(cfg)
        if token != self.token or self.cache.get(fragment_owners.FILENAME) != cfg.published_includes:
            return None
        try:
            source, signature = _read_source(cfg.po_path)
            delta = self.state.inspect(source)
        except (Unsupported, UnicodeError, OSError):
            return None
        if delta is None:
            return None
        multidoc = os.environ.get(ENV_MIHR_MULTIDOC) == '1'
        ownership = compiler._build_msgid_to_docs(tuple(change.before for change in delta.changes), cfg)
        edits, by_document, changed_messages, values = [], {}, {}, {}
        for change in delta.changes:
            if not all(compiler._is_effective_translation(entry) for entry in (change.before, change.after)):
                return None
            identity = compiler._msgid_of(change.before)
            old_value = compiler._msgstr_of(change.before)
            new_value = compiler._msgstr_of(change.after)
            docs = self.cache['msgid_to_docs'].get(identity)
            if (not docs or old_value == new_value or self.cache['old_map'].get(identity) != old_value
                    or ownership.get(identity) != docs):
                return None
            for slug in docs:
                by_document.setdefault(slug, set()).add(identity)
            edit = {'identity': identity, 'before': old_value, 'after': new_value}
            if multidoc:
                edit['documents'] = sorted(docs)
            edits.append(edit)
            changed_messages[identity] = change.after
            values[identity] = new_value
        if (multidoc and len(by_document) > MAX_MIHR_DOCUMENTS
                or not multidoc and len(edits) > 1 and len(by_document) != 1):
            return None
        shard_bytes, doc_hashes = {}, {}
        updated_messages = ChainMap(changed_messages, self.messages)
        for slug, changed_ids in sorted(by_document.items()):
            target = compiler._shard_target_path(cfg, slug)
            ids = self.cache['doc_to_msgids'].get(slug, ())
            if (not receipts.safe_slug(slug) or not changed_ids.issubset(ids)
                    or not _owned_path(target, self.root) or not target.is_file()
                    or not compiler._rst_path_for_slug(cfg, slug).is_file()):
                return None
            original = compiler._build_doc_shard(self.state.catalog, ids, self.messages)
            if target.read_bytes() != compiler._serialize_catalog_to_bytes(original):
                return None
            updated = compiler._build_doc_shard(self.state.catalog, ids, updated_messages)
            shard_bytes[target] = compiler._serialize_catalog_to_bytes(updated)
            doc_hashes[slug] = compiler._hash_sub_catalog(updated)

        entries = self.cache[receipts.SEARCH_ENTRIES].copy()
        synchronized = os.environ.get(ENV_MIHR_SYNC_FIND) == '1'
        for edit, entry in zip(edits, entries_from_catalog(changed_messages.values()), strict=True):
            entries[self.search_positions[edit['identity']]] = entry
            if synchronized and multidoc:
                edit['locations'] = entry.locations
        raw_hash = sha256(source).hexdigest()
        with receipts.transaction(cfg, self.cache, warm=True) as receipt:
            if receipt.interrupted or receipt.signature != signature:
                return None
            receipt.prepare(by_document, 'incremental', raw_hash)
            for target, body in shard_bytes.items():
                compiler._write_shard_if_changed(target, body, durable=True)
            payload = {**self.cache, 'raw_hash': raw_hash, 'semantic_hash': None,
                       'po_size': signature[2], 'po_mtime_ns': signature[3],
                       'old_map': {**self.cache['old_map'], **values},
                       'doc_hashes': {**self.cache['doc_hashes'], **doc_hashes},
                       receipts.INPUT: signature, receipts.SEARCH_ENTRIES: entries,
                       receipts.SEARCH_FINGERPRINT: None}
            completed = receipt.finish(payload, scoped_changes=edits)
        state = completed[pending.FIELD]
        token = (state['epoch'], state['compiled_generation'], raw_hash, tuple(signature))
        self.state.accept(delta)
        self.messages.update(changed_messages)
        self.cache, self.token = payload, token
        return DeferredCache(cfg, self.root, token, source, payload, tuple(edits))
