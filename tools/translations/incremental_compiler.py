"""Managed translation-only compilation with a durable early render ticket."""
from __future__ import annotations

from collections import ChainMap
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, replace
from hashlib import sha256
import os
from pathlib import Path
import pickle
import tempfile

from common.constants import (
    ENV_FLAG_ON, ENV_INCREMENTAL_RECOVERY, ENV_LIVEHTML_MIHR, ENV_MIHR_SYNC_FIND, mihr_document_limit,
)
from common.semantic_identity import message_key, semantic_digest
from common import durability
from common.durability import sync_directory, sync_fd
from search.po_parser import entries_from_catalog
from resources.prepared_tree import MARKER, managed_root
from translations import compiler_receipt as receipts
from translations import catalogue_capture
from translations import compiler_recovery as recovery
from translations import fragment_owners
from translations import pending_invalidations as pending
from translations import smart_mo_compile as compiler
from translations.catalogue_capture import IdentityField
from translations.compiler_keys import (
    CacheKey, ChangeKey, CompilationMode, GenerationToken, PendingStateKey, ReceiptField, ReceiptStatus,
    RecoveryKey,
)
from translations.po_delta import CatalogueState, Unsupported


# Cache fields that must equal the receipt's record of the same generation.
_CACHE_RECEIPT_FIELDS = (
    (CacheKey.RAW_HASH, ReceiptField.INPUT_FINGERPRINT),
    (CacheKey.SEMANTIC_HASH, ReceiptField.SEMANTIC_FINGERPRINT),
    (CacheKey.LAYOUT_HASH, ReceiptField.LAYOUT_FINGERPRINT),
    (receipts.INPUT, ReceiptField.INPUT_SIGNATURE),
    (receipts.SEARCH_FINGERPRINT, receipts.SEARCH_FINGERPRINT),
)


def _read_source(path):
    """The catalogue's bytes and identity: the save's shared capture while it is still current."""
    try:
        capture = catalogue_capture.shared(path)
    except (RuntimeError, ValueError) as exc:
        raise Unsupported('PO changed while it was being read') from exc
    if receipts.input_signature(path) != list(capture.signature):
        raise Unsupported('PO changed while it was being read')
    return capture.data, list(capture.signature)


def _generation(cfg):
    previous, corrupt = receipts.read_previous(receipts.receipt_path(cfg), cfg.language)
    is_compiled = not corrupt and bool(previous) and previous[ReceiptField.STATUS] == ReceiptStatus.COMPILED
    if not is_compiled:
        return None, None
    state, damaged = pending.load(previous)
    signature = previous.get(ReceiptField.INPUT_SIGNATURE)
    is_file_identity = isinstance(signature, list) and len(signature) == len(IdentityField)
    if damaged or not is_file_identity:
        return None, None
    token = GenerationToken(state[PendingStateKey.EPOCH], state[PendingStateKey.COMPILED_GENERATION],
                            state[PendingStateKey.COMPILED_FINGERPRINT], tuple(signature))
    return previous, token


def _owned_path(path: Path, root: Path):
    return path.is_relative_to(root) and path.resolve() == path


def _managed_paths(root: Path, *paths: Path):
    marker = root / MARKER
    has_marker = marker.is_file() and not marker.is_symlink()
    return has_marker and all(_owned_path(path, root) for path in paths)


def _cache_matches_receipt(cache, receipt, cfg):
    """Whether *cache* is a complete projection of the generation *receipt* records."""
    if cache is None or compiler._partial_cache_inputs(cache) is None:
        return False
    if any(cache.get(field) != receipt.get(receipt_field) for field, receipt_field in _CACHE_RECEIPT_FIELDS):
        return False
    return cache.get(fragment_owners.FILENAME, False) == cfg.published_includes


def _cache_matches_catalogue(cache, messages, entries, cfg):
    """Whether *cache* holds exactly the catalogue's translations, search entries and shards."""
    current_map = {key: compiler._msgstr_of(msg) for key, msg in messages.items()}
    if cache[CacheKey.OLD_MAP] != current_map or cache[receipts.SEARCH_ENTRIES] != entries:
        return False
    return set(cache[CacheKey.DOC_HASHES]) == compiler._existing_shard_slugs(cfg.shard_lc_dir)


def _is_current_input(cfg, token):
    """Whether the catalogue still has the file identity recorded in *token*."""
    return tuple(receipts.input_signature(cfg.po_path)) == token.input_signature


@contextmanager
def _staged_file(path, body):
    with tempfile.NamedTemporaryFile(prefix=path.name+'.', dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(body)
            stream.flush()
            sync_fd(stream.fileno())
            stream.close()
            yield temporary
        finally:
            temporary.unlink(missing_ok=True)


@dataclass(frozen=True)
class DeferredCache:
    cfg: compiler.ShardRunConfig
    root: Path
    token: GenerationToken
    source: bytes | None
    payload: dict | None
    changes: tuple[dict, ...] = ()
    checksum: str | None = None

    @property
    def compact(self):
        return self.checksum is not None

    @property
    def generation(self):
        return self.token.generation

    @property
    def input_signature(self):
        return self.token.input_signature

    def persist(self):
        """Install the full projections only while this generation still owns the receipt."""
        if self.compact:
            with pending.render_lock(self.cfg):
                current, token = _generation(self.cfg)
                if token != self.token:
                    return False
                try:
                    recovery.verify_reference(self.cfg, current)
                    is_this_record = current[recovery.FIELD][RecoveryKey.CHECKSUM] == self.checksum
                    return is_this_record and _is_current_input(self.cfg, self.token)
                except recovery.REPLAY_ERRORS:
                    return False
        # With private Git the repository holds the catalogue; only the derived cache is written.
        copy = not self.cfg.catalogue_in_git
        paths = (self.cfg.snapshot_path, self.cfg.cache_path) if copy else (self.cfg.cache_path,)
        if not _managed_paths(self.root, self.cfg.lock_path, self.cfg.snapshot_path, self.cfg.cache_path):
            raise ValueError('Unsafe managed compiler cache path')
        payload = self.payload.copy()
        # Plain-string keys (`.value`): the payload is pickled.
        payload[CacheKey.SEMANTIC_HASH.value] = semantic_digest(payload[CacheKey.OLD_MAP].items(),
                                                                metadata=payload[CacheKey.RUNTIME_META])
        payload[receipts.SEARCH_FINGERPRINT] = receipts.search_fingerprint(payload[receipts.SEARCH_ENTRIES])
        body = pickle.dumps(payload, protocol=pickle.HIGHEST_PROTOCOL)
        with ExitStack() as stack:
            staged = [stack.enter_context(_staged_file(path, data))
                      for path, data in zip(paths, (self.source, body) if copy else (body,))]
            stack.enter_context(pending.render_lock(self.cfg))
            current, token = _generation(self.cfg)
            owns_receipt = token == self.token and _is_current_input(self.cfg, self.token)
            if not owns_receipt:
                return False
            if not current.get(receipts.CACHE_DEFERRED):
                return True
            if not _managed_paths(self.root, *paths):
                raise ValueError('Unsafe managed compiler cache destination')
            for temporary, path in zip(staged, paths):
                os.replace(temporary, path)
            if not copy:
                compiler.retire_po_snapshot(self.cfg)
            sync_directory(self.cfg.cache_dir)
            if not _is_current_input(self.cfg, self.token):
                return False
            current[ReceiptField.SEMANTIC_FINGERPRINT.value] = payload[CacheKey.SEMANTIC_HASH]
            current[receipts.SEARCH_FINGERPRINT] = payload[receipts.SEARCH_FINGERPRINT]
            del current[receipts.CACHE_DEFERRED]
            durability.durable_json(receipts.receipt_path(self.cfg), current)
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
        self.recovery = self.recovery_seed = None

    def prime(self):
        """Read a completed conventional generation and seed the in-memory state."""
        self.invalidate()
        cfg = replace(self.cfg)
        is_incremental_build = cfg.is_translated and cfg.no_touch_rst and not cfg.force_rebuild
        if not is_incremental_build or not _managed_paths(self.root, cfg.cache_path, cfg.lock_path, cfg.shard_lc_dir):
            return False
        try:
            with pending.render_lock(cfg):
                if cfg.catalogue_in_git:
                    # The session starts with the repository as the only persisted catalogue.
                    compiler.retire_po_snapshot(cfg)
                previous, token = _generation(cfg)
                if not token or previous.get(receipts.CACHE_DEFERRED):
                    return False
                saved_recovery = previous.get(recovery.FIELD)
                has_recovery_state = saved_recovery is not None or receipts.RECOVERY_FORMAT in previous
                if has_recovery_state:
                    if not self._recovery_enabled():
                        return False
                    cache = recovery.replay(cfg, previous)
                else:
                    cache = compiler._read_cache(cfg.cache_path)
                if not _cache_matches_receipt(cache, previous, cfg):
                    return False
                data, signature = _read_source(cfg.po_path)
                is_token_source = (tuple(signature) == token.input_signature
                                   and sha256(data).hexdigest() == token.fingerprint)
                if not is_token_source:
                    return False
                state = CatalogueState.load(data)
                messages = compiler._index_messages_by_id(state.catalog)
                entries = entries_from_catalog(state.catalog)
                if not _cache_matches_catalogue(cache, messages, entries, cfg):
                    return False
                positions = {}
                for index, entry in enumerate(entries):
                    ids = entry.msgid if entry.msgid_plural is None else (entry.msgid, entry.msgid_plural)
                    positions[message_key(ids, entry.msgctxt)] = index
                self.state, self.cache, self.token = state, cache, token
                needs_recovery_seed = self._recovery_enabled() and not saved_recovery
                if needs_recovery_seed:
                    self.recovery_seed = recovery.seed_data(cfg)
                self.recovery = saved_recovery
                self.messages, self.search_positions = messages, positions
                return True
        except recovery.REPLAY_ERRORS:
            return False

    @staticmethod
    def _recovery_enabled():
        is_recovery_on = os.environ.get(ENV_INCREMENTAL_RECOVERY) == ENV_FLAG_ON
        return is_recovery_on and os.environ.get(ENV_MIHR_SYNC_FIND) == ENV_FLAG_ON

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
        """Patch the MO shards of the PO's delta under the render lock; ``None`` leaves it to the native compiler.

        Under MIHR (``BF_LIVEHTML_MIHR``) each change row names its documents
        and a save may touch up to ``mihr_document_limit()`` documents;
        otherwise one message or one document.

        Returns:
            The ``DeferredCache`` of the committed generation, or ``None`` when
            nothing was written: another generation is retained, the PO is
            unreadable or has no effective change, a change is outside the
            scope above or not owned by its shards, a shard differs from the
            baseline, the receipt is interrupted or the PO changed while it was
            read, or a recovery record cannot be made.

        Raises:
            RuntimeError: the PO changed during compilation (``Receipt.check_input``).
            ValueError: a planned shard slug is unsafe, or the recovery baseline
                changed (``compiler_recovery.verify_baseline``).
            OSError: a shard, directory, recovery or receipt write failed.

            The caller (:meth:`compile`) invalidates this compiler on any of them;
            a write that began leaves the receipt prepared, which the native
            compiler recovers.
        """
        _, token = _generation(cfg)
        is_retained_generation = (token == self.token
                                  and self.cache.get(fragment_owners.FILENAME) == cfg.published_includes)
        if not is_retained_generation:
            return None
        try:
            source, signature = _read_source(cfg.po_path)
            delta = self.state.inspect(source)
        except (Unsupported, UnicodeError, OSError):
            return None
        if delta is None:
            return None
        # Under MIHR each change row names its documents (ChangeKey.DOCUMENTS),
        # which the MIHR lane needs for any count up to mihr_document_limit().
        mihr = os.environ.get(ENV_LIVEHTML_MIHR) == ENV_FLAG_ON
        ownership = compiler._build_msgid_to_docs(tuple(change.before for change in delta.changes), cfg)
        edits, by_document, changed_messages, values = [], {}, {}, {}
        for change in delta.changes:
            if not all(compiler._is_effective_translation(entry) for entry in (change.before, change.after)):
                return None
            identity = compiler._msgid_of(change.before)
            old_value = compiler._msgstr_of(change.before)
            new_value = compiler._msgstr_of(change.after)
            docs = self.cache[CacheKey.MSGID_TO_DOCS].get(identity)
            matches_baseline = (bool(docs) and self.cache[CacheKey.OLD_MAP].get(identity) == old_value
                                and ownership.get(identity) == docs)
            if not matches_baseline:
                return None
            if old_value == new_value:
                # CP-3 M4: the record's bytes changed but not its value (for
                # example trailing blanks after a quoted string). Nothing to
                # compile or render for it; the baseline still advances.
                continue
            for slug in docs:
                by_document.setdefault(slug, set()).add(identity)
            edit = {ChangeKey.IDENTITY: identity, ChangeKey.BEFORE: old_value, ChangeKey.AFTER: new_value}
            if mihr:
                edit[ChangeKey.DOCUMENTS] = sorted(docs)
            edits.append(edit)
            changed_messages[identity] = change.after
            values[identity] = new_value
        if not edits:
            return None                          # value-identical bytes only: conventional no-op check
        if mihr:
            fits_scope = len(by_document) <= mihr_document_limit()
        else:
            fits_scope = len(edits) <= 1 or len(by_document) == 1
        if not fits_scope:
            return None
        shard_bytes, doc_hashes = {}, {}
        updated_messages = ChainMap(changed_messages, self.messages)
        for slug, changed_ids in sorted(by_document.items()):
            target = compiler._shard_target_path(cfg, slug)
            ids = self.cache[CacheKey.DOC_TO_MSGIDS].get(slug, ())
            if not self._is_patchable_shard(cfg, slug, changed_ids, ids, target):
                return None
            original = compiler._build_doc_shard(self.state.catalog, ids, self.messages)
            if target.read_bytes() != compiler._serialize_catalog_to_bytes(original):
                return None
            updated = compiler._build_doc_shard(self.state.catalog, ids, updated_messages)
            shard_bytes[target] = compiler._serialize_catalog_to_bytes(updated)
            doc_hashes[slug] = compiler._hash_sub_catalog(updated)

        entries = list(entries_from_catalog(changed_messages.values()))
        synchronized = os.environ.get(ENV_MIHR_SYNC_FIND) == ENV_FLAG_ON
        if synchronized and mihr:
            for edit, entry in zip(edits, entries, strict=True):
                edit[ChangeKey.LOCATIONS] = entry.locations
        raw_hash = sha256(source).hexdigest()
        with receipts.transaction(cfg, self.cache, warm=True) as receipt:
            if receipt.interrupted or receipt.signature != signature:
                return None
            compact = self._recovery_enabled() and mihr
            next_sequence = receipt.state[PendingStateKey.SEQUENCE] + 1
            record = self._recovery_record(cfg, token, next_sequence, raw_hash,
                                           edits, doc_hashes, shard_bytes) if compact else None
            if compact and record is None:
                return None
            receipt.prepare(by_document, CompilationMode.INCREMENTAL, raw_hash)
            # Each MO file is synced as it is written; each directory once,
            # after all of them and before the receipt acknowledges them.
            # Every target's directory, not only the rewritten ones: a retry
            # after a kill skips an identical file whose rename may not be
            # durable yet (review of 6248bd934).
            for target, body in shard_bytes.items():
                compiler._write_shard_if_changed(target, body, durable=True, sync_parent=False)
            for parent in sorted({target.parent for target in shard_bytes}):
                sync_directory(parent)
            payload = self._updated_projection(signature, raw_hash, values, doc_hashes, edits, entries, record)
            completed = receipt.finish(payload, scoped_changes=edits, recovery=record)
            started_new_baseline = bool(record) and (
                not self.recovery or record[RecoveryKey.BASELINE] != self.recovery[RecoveryKey.BASELINE])
            if started_new_baseline:
                recovery.discard_superseded(cfg, record)
        state = completed[pending.FIELD]
        token = GenerationToken(state[PendingStateKey.EPOCH], state[PendingStateKey.COMPILED_GENERATION],
                                raw_hash, tuple(signature))
        self.state.accept(delta)
        self.messages.update(changed_messages)
        self.cache, self.token, self.recovery = payload, token, record
        return DeferredCache(cfg, self.root, token, None if compact else source,
                             None if compact else payload, tuple(edits),
                             record[RecoveryKey.CHECKSUM] if record else None)

    def _is_patchable_shard(self, cfg, slug, changed_ids, ids, target):
        """Whether the document's MO shard can be rewritten in place for *changed_ids*."""
        is_owned_message_set = receipts.safe_slug(slug) and changed_ids.issubset(ids)
        is_owned_shard = _owned_path(target, self.root) and target.is_file()
        return is_owned_message_set and is_owned_shard and compiler._rst_path_for_slug(cfg, slug).is_file()

    def _recovery_record(self, cfg, token, generation, raw_hash, edits, hashes, shard_bytes):
        shards = {target.relative_to(cfg.shard_lc_dir).with_suffix('').as_posix(): body
                  for target, body in shard_bytes.items()}
        prior = self.recovery
        if prior:
            recovery.verify_baseline(cfg, prior[RecoveryKey.BASELINE])
            record = recovery.extend(cfg, token, prior, None, raw_hash, edits, hashes, shards, generation)
            if record is not None:
                return record
        # Reclaim unreferenced baselines left by an interrupted consolidation.
        recovery.discard_superseded(cfg, prior)
        anchor = recovery.baseline(cfg, token, self.cache, self.recovery_seed if prior is None else None)
        record = recovery.extend(cfg, token, None, anchor, raw_hash, edits, hashes, shards, generation)
        if record is None:
            recovery.discard_superseded(cfg, prior)
        return record

    def _updated_projection(self, signature, raw_hash, values, hashes, edits, entries, recovery_record):
        # Legacy deferred jobs own their projections. Compact jobs use only their
        # generation token after commit, so its in-memory projection stays private.
        # The projection is pickled: keys written here are plain strings (`.value`).
        cache = self.cache
        if recovery_record is None:
            cache = {**cache, CacheKey.OLD_MAP.value: cache[CacheKey.OLD_MAP].copy(),
                     CacheKey.DOC_HASHES.value: cache[CacheKey.DOC_HASHES].copy(),
                     receipts.SEARCH_ENTRIES: cache[receipts.SEARCH_ENTRIES].copy()}
        for edit, entry in zip(edits, entries, strict=True):
            cache[receipts.SEARCH_ENTRIES][self.search_positions[edit[ChangeKey.IDENTITY]]] = entry
        cache[CacheKey.OLD_MAP].update(values)
        cache[CacheKey.DOC_HASHES].update(hashes)
        fingerprint = None
        if recovery_record is not None:
            proof = recovery_record[RecoveryKey.DELTAS][-1][RecoveryKey.SHARDS]
            mo_digests = {doc: mo_digest for doc, (_semantic_hash, mo_digest) in proof.items()}
            cache.setdefault(receipts.RECOVERY_SHARDS, {}).update(mo_digests)
            fingerprint = recovery.fingerprint(recovery_record)
        return {**cache, CacheKey.RAW_HASH.value: raw_hash, CacheKey.SEMANTIC_HASH.value: fingerprint,
                CacheKey.PO_SIZE.value: signature[IdentityField.SIZE],
                CacheKey.PO_MTIME_NS.value: signature[IdentityField.MODIFIED_NS],
                receipts.INPUT: signature, receipts.SEARCH_FINGERPRINT: fingerprint}
