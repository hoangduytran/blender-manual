"""7B-02: compiler-side receipt and write-ahead intent, not a render acknowledgement.

Uses the existing semantic cache as the only translation baseline. The caller
holds the existing per-language compiler lock for the whole transaction.
A prepared record is durable before any shard write/delete; a failed run
leaves that record available for conservative reconciliation on restart.
"""
from __future__ import annotations
from contextlib import contextmanager
from contextvars import ContextVar
from enum import StrEnum
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
from typing import Any

from common.constants import (
    COMPACT_JSON_SEPARATORS, ENV_FLAG_ON, ENV_LIVEHTML_MIHR, FILE_ENCODING, JSON_LINE_END, JSON_SUFFIX,
    MO_SUFFIX, RST_SOURCE_DIR, mihr_document_limit,
)
from common import durability
from common.utils import canonical_json
from translations import pending_invalidations as pending
from translations.compiler_keys import (
    CACHE_VERSION, ORPHAN, CacheKey, ChangeKey, CompilationMode, MutationKind, PendingStateKey, ReceiptField,
    ReceiptStatus, RecoveryKey,
)

SCHEMA = 1
INPUT = 'receipt_input_signature'
UNRESOLVED = 'receipt_unresolved_references'
SEARCH_ENTRIES = 'search_entries'
SEARCH_FINGERPRINT = 'search_fingerprint'
SEARCH_ACK = 'search_index_acknowledgement'
CACHE_DEFERRED = 'cache_deferred'
INCREMENTAL_RECOVERY = 'incremental_recovery'
RECOVERY_FORMAT = 'compiler_recovery_format'
RECOVERY_SHARDS = 'recovery_baseline_shards'
PENDING_MO = 'pending_mo_signature'
_ACTIVE = ContextVar('compiler_receipt', default=None)
RECEIPT_SUFFIX = '.compile-receipt.json'
# Path segments a shard slug must not contain (empty, current or parent folder),
# and characters it must not contain (a Windows separator, a NUL).
_UNSAFE_SLUG_SEGMENTS = frozenset({'', os.curdir, os.pardir})
_UNSAFE_SLUG_CHARACTERS = ('\\', '\x00')
_POSIX_SEPARATOR = '/'
# Hex digits of the record digest kept in an unresolved-reference record's name.
_RECORD_NAME_DIGEST_LENGTH = 32
# Name of an unresolved-reference record: ``<language>.unresolved-<digest>.json``.
_UNRESOLVED_RECORD_INFIX = '.unresolved-'
# Receipt ``render_status``: the compiler never acknowledges rendering.
_RENDER_NOT_TRACKED = 'not_tracked'


class UnresolvedClass(StrEnum):
    """What one build can say about a catalogue reference (see :meth:`ReferenceScope.classify`)."""

    IN_SCOPE = 'in_scope'
    EXCLUDED = 'excluded'
    MISSING = 'missing'
    INVALID = 'invalid'
    UNCERTAIN = 'uncertain'


class UnresolvedKey(StrEnum):
    """Fields of the unresolved-reference record, its rows and the receipt's summary of it."""

    VERSION = 'version'
    ROWS = 'rows'
    IDENTITY = 'identity'
    REFERENCE = 'reference'
    RECORD = 'record'
    SHA256 = 'sha256'
    COUNT = 'count'
    BYTES = 'bytes'
    CLASSES = 'classes'
    PARTIAL_SCOPE = 'partial_scope'
    FULL_INVENTORY = 'full_inventory'


class UnresolvedIo(StrEnum):
    """I/O counters of one unresolved-record write, reported in the summary and log line."""

    SERIALIZED_BYTES = 'serialized_bytes'
    READ_BYTES = 'read_bytes'
    WRITTEN_BYTES = 'written_bytes'


_RECEIPT_LOG_PREFIX = 'COMPILER_RECEIPT '


class _ReceiptLogField(StrEnum):
    """Fields of the ``COMPILER_RECEIPT`` log line that are not receipt fields."""

    PATH = 'path'
    AFFECTED_DOCUMENT_COUNT = 'affected_document_count'
    MUTATIONS = 'mutations'
    RENDER_STATUS = 'render_status'
    UNRESOLVED_IO = 'unresolved_io'


class RecoveryStatus(StrEnum):
    """Receipt ``recovery_status``: how the generation relates to its predecessor."""

    RECONCILED_INTERRUPTION = 'reconciled_interruption'
    BASELINE_UNKNOWN = 'baseline_unknown'
    NORMAL = 'normal'


def input_signature(path):
    return list(durability.file_stamp(path.stat()))


def receipt_path(cfg):
    return cfg.cache_dir / f'{cfg.language}{RECEIPT_SUFFIX}'


def safe_slug(slug):
    is_absolute = PurePosixPath(slug).is_absolute()
    if not slug or is_absolute:
        return False
    has_unsafe_segment = any(part in _UNSAFE_SLUG_SEGMENTS for part in slug.split(_POSIX_SEPARATOR))
    has_unsafe_character = any(character in slug for character in _UNSAFE_SLUG_CHARACTERS)
    return not has_unsafe_segment and not has_unsafe_character


UNRESOLVED_RECORD_VERSION = 1
UNRESOLVED_CLASSES = tuple(member.value for member in UnresolvedClass)
SOURCE_SUFFIXES = ('.rst', '.inc', '.txt', '.frag')
# One verified summary per language and process: unchanged rows (the same list
# object carried from the previous cache) are neither serialized nor hashed
# nor read again while the record's file identity is unchanged.
_UNRESOLVED_MEMO = {}
# Positions in a memo entry: the rows object and its verified summary.
_MEMO_ROWS = 0
_MEMO_SUMMARY = 1


class ReferenceScope:
    """What one build can say about a catalogue reference's document.

    *sources*: every source file of this build (relative POSIX paths under the
    source directory, supporting documents and includes included). *inventory*:
    every source file of the full Manual, for a build that declares a partial
    scope; ``None`` when that is unknown. *roots*: the partial scope's selected
    top-level directories, which are copied whole.
    """

    def __init__(self, srcdir_name, sources, partial, inventory, roots=()):
        self.srcdir_name, self.sources, self.partial, self.inventory = srcdir_name, sources, partial, inventory
        self.roots = frozenset(roots)

    def classify(self, reference):
        """``in_scope``: the file exists in this build (it is no document owner, such
        as an include). ``excluded``: a partial build left out a file that exists in
        the full Manual: intentionally absent, not broken. ``missing``: the file
        exists nowhere (a real diagnostic). ``invalid``: the path names no source
        file. ``uncertain``: no ``#:`` location, or a partial build without the full
        inventory; conservative invalidation applies."""
        if not reference:
            return UnresolvedClass.UNCERTAIN
        parts = PurePosixPath(reference).parts
        names_source_file = self.srcdir_name in parts and reference.endswith(SOURCE_SUFFIXES)
        if not names_source_file:
            return UnresolvedClass.INVALID
        tail = parts[len(parts) - 1 - parts[::-1].index(self.srcdir_name) + 1:]
        if not tail or os.pardir in tail:
            return UnresolvedClass.INVALID
        relative = _POSIX_SEPARATOR.join(tail)
        if relative in self.sources:
            return UnresolvedClass.IN_SCOPE
        is_whole_root = not self.partial or tail[0] in self.roots
        if is_whole_root:
            # A full build, or a selected root (copied whole): absent means missing.
            return UnresolvedClass.MISSING
        if self.inventory is None:
            return UnresolvedClass.UNCERTAIN
        return UnresolvedClass.EXCLUDED if relative in self.inventory else UnresolvedClass.MISSING


def _source_files(srcdir):
    root = Path(srcdir)
    if not root.is_dir():
        return frozenset()
    return frozenset(path.relative_to(root).as_posix() for path in root.rglob('*')
                     if path.suffix in SOURCE_SUFFIXES and path.is_file())


def reference_scope(cfg):
    """This build's :class:`ReferenceScope`; never raises."""
    srcdir = getattr(cfg, 'srcdir', None)
    if srcdir is None:
        return ReferenceScope(RST_SOURCE_DIR, frozenset(), False, None)
    sources = _source_files(srcdir)
    try:
        from common.build_config import project_layout, project_root_for

        layout = project_layout(project_root_for(srcdir, Path(srcdir).parent))
    except Exception:  # noqa: BLE001 - classification only; never blocks a receipt
        return ReferenceScope(Path(srcdir).name, sources, False, None)
    partial = bool(layout.test_mode and layout.test_source_dirs)
    inventory = None
    if partial and layout.source_inventory is not None:
        try:
            data = json.loads(layout.source_inventory.read_text(encoding=FILE_ENCODING))
            inventory = frozenset(data['files'])
        except (OSError, ValueError, KeyError, TypeError):
            inventory = None
    return ReferenceScope(Path(srcdir).name, sources, partial, inventory, layout.test_source_dirs)


def unresolved_record_name(language, digest):
    return f'{language}{_UNRESOLVED_RECORD_INFIX}{digest[:_RECORD_NAME_DIGEST_LENGTH]}{JSON_SUFFIX}'


def _file_identity(path):
    st = path.lstat()
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns] if stat.S_ISREG(st.st_mode) else None


def write_unresolved(cfg, rows):
    """Store the unresolved-reference diagnostics apart from the receipt.

    The record is content addressed and written only when its content is new.
    Within one process, the same unchanged rows (the list carried over from the
    previous cache) reuse the summary verified when it was written, while the
    record's file identity (device, inode, size, mtime) is unchanged: no
    serialization, hashing or reading per save. The receipt keeps a summary
    with the record's name, SHA-256 and per-class counts, and
    :func:`load_unresolved` verifies the content whenever recovery reads it.
    """
    key = (cfg.language, str(cfg.cache_dir))
    memo = _UNRESOLVED_MEMO.get(key)
    rows_unchanged = memo is not None and memo[_MEMO_ROWS] is rows
    if rows_unchanged:
        summary = memo[_MEMO_SUMMARY]
        try:
            identity = _file_identity(cfg.cache_dir / summary[UnresolvedKey.RECORD])
        except OSError:
            identity = None
        record_unchanged = identity is not None and identity == summary[UnresolvedKey.IDENTITY]
        if record_unchanged:
            return dict(summary, reused=True, serialized_bytes=0, read_bytes=0, written_bytes=0)
    scope = reference_scope(cfg)
    counts = dict.fromkeys(UNRESOLVED_CLASSES, 0)
    for row in rows:
        counts[scope.classify(row[UnresolvedKey.REFERENCE])] += 1
    record = {UnresolvedKey.VERSION: UNRESOLVED_RECORD_VERSION, UnresolvedKey.ROWS: rows}
    data = canonical_json(record) + JSON_LINE_END.encode()
    digest = hashlib.sha256(data).hexdigest()
    name = unresolved_record_name(cfg.language, digest)
    path = cfg.cache_dir / name
    read = 0
    reused = False
    may_be_same_record = path.is_file() and not path.is_symlink() and path.stat().st_size == len(data)
    if may_be_same_record:
        existing = path.read_bytes()
        read = len(existing)
        reused = hashlib.sha256(existing).hexdigest() == digest
    if not reused:
        if path.is_symlink():
            raise RuntimeError(f'Linked compiler record refused: {path}')
        path.parent.mkdir(parents=True, exist_ok=True)
        durability.replace_file(path, data)
    summary = {UnresolvedKey.RECORD: name, UnresolvedKey.SHA256: digest, UnresolvedKey.COUNT: len(rows),
               UnresolvedKey.BYTES: len(data), UnresolvedKey.CLASSES: counts,
               UnresolvedKey.PARTIAL_SCOPE: scope.partial,
               UnresolvedKey.FULL_INVENTORY: scope.inventory is not None,
               UnresolvedKey.IDENTITY: _file_identity(path)}
    _UNRESOLVED_MEMO[key] = (rows, summary)
    return dict(summary, reused=reused, **{UnresolvedIo.SERIALIZED_BYTES.value: len(data),
                                           UnresolvedIo.READ_BYTES.value: read,
                                           UnresolvedIo.WRITTEN_BYTES.value: 0 if reused else len(data)})


def load_unresolved(cache_dir, summary):
    """The verified rows of a receipt's unresolved-reference summary."""
    if isinstance(summary, list):  # receipts written before the separate record
        return summary
    is_summary = isinstance(summary, dict)
    is_record_name = (is_summary and safe_slug(summary.get(UnresolvedKey.RECORD, ''))
                      and _POSIX_SEPARATOR not in summary[UnresolvedKey.RECORD])
    if not is_record_name:
        raise RuntimeError('Invalid unresolved-reference summary')
    path = Path(cache_dir) / summary[UnresolvedKey.RECORD]
    data = path.read_bytes()
    matches_digest = not path.is_symlink() and hashlib.sha256(data).hexdigest() == summary.get(UnresolvedKey.SHA256)
    if not matches_digest:
        raise RuntimeError(f'Unresolved-reference record does not match its receipt: {path}')
    record = json.loads(data)
    matches_summary = (record.get(UnresolvedKey.VERSION) == UNRESOLVED_RECORD_VERSION
                       and len(record[UnresolvedKey.ROWS]) == summary.get(UnresolvedKey.COUNT))
    if not matches_summary:
        raise RuntimeError(f'Unresolved-reference record does not match its receipt: {path}')
    return record[UnresolvedKey.ROWS]


def retire_unresolved(cfg, keep):
    """Remove this language's superseded records once the receipt naming *keep* is durable.

    *keep* is a name or a set of names: the live receipt's record and any record
    still named by retained recovery state. Nothing else reads these records.
    """
    keep = {keep} if isinstance(keep, str) else set(keep)
    prefix = f'{cfg.language}{_UNRESOLVED_RECORD_INFIX}'
    for path in cfg.cache_dir.glob(f'{prefix}*{JSON_SUFFIX}'):
        is_superseded_record = path.name not in keep and not path.is_symlink() and path.is_file()
        if is_superseded_record:
            path.unlink()


# Receipt fields that hold lists of shard slugs.
_SLUG_LIST_FIELDS = (ReceiptField.PLANNED_SHARDS, ReceiptField.RECOVERY_DOCUMENTS,
                     ReceiptField.UNCONSUMED_INTENT_DOCUMENTS)


def _is_slug_list(value):
    return isinstance(value, list) and all(isinstance(slug, str) and safe_slug(slug) for slug in value)


def read_previous(path, language):
    if path.is_symlink(): raise RuntimeError(f'Linked compiler receipt refused: {path}')
    if not path.exists(): return None, False
    try:
        data = json.loads(path.read_text(encoding=FILE_ENCODING))
        is_own_receipt = data.get(ReceiptField.SCHEMA) == SCHEMA and data.get(ReceiptField.LANGUAGE) == language
        if not is_own_receipt:
            raise ValueError('receipt schema/language')
        if data.get(ReceiptField.STATUS) not in tuple(ReceiptStatus):
            raise ValueError('receipt status')
        for field in _SLUG_LIST_FIELDS:
            if not _is_slug_list(data.get(field)):
                raise ValueError(field)
        return data, False
    except (OSError, ValueError, TypeError, AttributeError):
        return None, True


def cache_map(cache, key):
    return (cache or {}).get(key, {})


def delta(old, new):
    if old is new: return []
    return sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))


def document_delta(old, new):
    """Only effective document translations, not header-only MO creation."""
    candidates = set(delta(cache_map(old, CacheKey.DOC_HASHES), cache_map(new, CacheKey.DOC_HASHES))) - {ORPHAN}
    before, after = cache_map(old, CacheKey.OLD_MAP), cache_map(new, CacheKey.OLD_MAP)
    old_docs, new_docs = cache_map(old, CacheKey.DOC_TO_MSGIDS), cache_map(new, CacheKey.DOC_TO_MSGIDS)
    metadata_changed = old.get(CacheKey.RUNTIME_META) != new.get(CacheKey.RUNTIME_META)
    result = set()
    for doc in candidates:
        a = {k:before[k] for k in old_docs.get(doc, ()) if k in before}
        b = {k:after[k] for k in new_docs.get(doc, ()) if k in after}
        has_translations = bool(a or b)
        if a != b or (metadata_changed and has_translations):
            result.add(doc)
    return result


class Receipt:
    def __init__(self, cfg, old, *, warm=False):
        self.cfg, self.old = cfg, old
        self.path = receipt_path(cfg)
        self.signature = input_signature(cfg.po_path)
        previous, corrupt = read_previous(self.path, cfg.language)
        known = previous or {}
        self.previous_compilation = previous is not None and previous[ReceiptField.STATUS] == ReceiptStatus.COMPILED
        self.search_ack = known.get(SEARCH_ACK)
        self.previous_recovery = known.get(INCREMENTAL_RECOVERY)
        self.replacing_recovery = bool(self.previous_recovery or RECOVERY_FORMAT in known)
        self.previous_search = known.get(SEARCH_FINGERPRINT)
        self.fragment_base = known.get(pending.FRAGMENT_BASE)
        from translations.environment_authority import RECEIPT_COMPLETED, RECEIPT_PIN
        # Carried to the next receipt; receipt_pin and completed_pin decide whether each still applies.
        self.environment_pins = {key: known[key] for key in (RECEIPT_PIN, RECEIPT_COMPLETED) if key in known}
        summary = known.get(ReceiptField.UNRESOLVED_SOURCE_REFERENCES)
        # The previous receipt's record stays until a later receipt supersedes
        # this one: a reader holding the previous receipt can still verify it.
        self.previous_unresolved = summary.get(UnresolvedKey.RECORD) if isinstance(summary, dict) else None
        self.search_entries = None
        self.recovery = set(known.get(ReceiptField.RECOVERY_DOCUMENTS, []))
        # Checkpoint 02 has no render acknowledgement API. Preserve earlier
        # intent across later cache hits or compilations until 03 consumes it.
        self.unconsumed = set(known.get(ReceiptField.UNCONSUMED_INTENT_DOCUMENTS, []))
        self.interrupted = corrupt or known.get(ReceiptField.STATUS) == ReceiptStatus.PREPARED
        if self.interrupted:
            self.recovery.update(known.get(ReceiptField.PLANNED_SHARDS, []))
        self.recovery.discard(ORPHAN)
        self.unconsumed.discard(ORPHAN)
        self.state, damaged = pending.load(previous, cache_map(old, CacheKey.DOC_HASHES))
        lost_receipt_of_cache = previous is None and old is not None and INPUT in old
        if damaged or lost_receipt_of_cache:
            self.interrupted = True
            corrupt = True
            self.recovery.update(self.unconsumed)
        self.unconsumed = set(self.state[PendingStateKey.PENDING]) | self.unconsumed
        # Completed recovery is historical; pending state, not this report,
        # carries forward unfinished rendering.
        if self.previous_compilation and not corrupt:
            self.recovery.clear()
        cache_lags_compilation = self.previous_compilation and (
            previous.get(CACHE_DEFERRED)
            or cache_map(old, CacheKey.RAW_HASH) != previous.get(ReceiptField.INPUT_FINGERPRINT))
        if cache_lags_compilation and not warm:
            # A completed MO generation can precede its advisory cache. Reject
            # every old cache tier, even if the source returned to the old bytes.
            self.interrupted = True
            self.recovery.update(set(previous[ReceiptField.PLANNED_SHARDS]) - {ORPHAN})
        # Under MIHR each pending document's MO shard is stamped (PENDING_MO),
        # so a durable render proves the shards it read are the compiled ones.
        self.track_pending_mo = os.environ.get(ENV_LIVEHTML_MIHR) == ENV_FLAG_ON
        documents = self.state[PendingStateKey.PENDING]
        checks_pending_mo = (self.previous_compilation and self.track_pending_mo
                             and len(documents) <= mihr_document_limit())
        if checks_pending_mo:
            signatures = self.pending_mos(documents)
            expected = previous.get(PENDING_MO)
            # A shard whose stamp is missing or differs (an older receipt, or a
            # shard rewritten since) is recovered, not trusted.
            expected = expected if isinstance(expected, dict) else {}
            mismatches = {doc for doc in documents if signatures.get(doc) != expected.get(doc)}
            if mismatches:
                self.interrupted = True
                self.recovery.update(mismatches)
        self.corrupt = corrupt
        self.prepared_state = None
        self.existing_slugs = None
        self.source_slugs = None
        self.planned = None
        self.mode = None
        self.mutations = {kind.value: set() for kind in MutationKind}
        self.references = None
        self.collecting = False
        self.committed = None
        self.reused_recovery = False

    def pending_mo(self, document):
        """The stamp of *document*'s MO shard (``durability.file_stamp`` as a list), or ``None``.

        ``None`` when the shard is absent, is a link, lies under a linked
        directory or is not a regular file: such a shard is not stamped, so no
        durable MIHR render can prove it (``MultiDocumentProof`` refuses it)
        while the native compiler and render still complete (review of C3e
        SF1, and of CP8 C3 §5 for a linked shard file). The watcher refuses a
        linked shard directory or shard file at session start.
        """
        path = self.cfg.shard_lc_dir / (document + MO_SUFFIX)
        try:
            st = path.lstat()
        except FileNotFoundError:
            return None
        # One decision for every link, the shard's own or a directory's above
        # it: an unproven shard, never a failed compile. ``lstat`` of a linked
        # shard is the link's, which is not a regular file.
        is_provable_shard = path.resolve() == path and stat.S_ISREG(st.st_mode)
        return list(durability.file_stamp(st)) if is_provable_shard else None

    def pending_mos(self, documents):
        """``{doc: stamp}`` (:meth:`pending_mo`) of the present shards of *documents*, or ``{}``.

        Stamped only under MIHR and for at most ``mihr_document_limit()``
        documents; a larger ticket is never a durable MIHR render.
        """
        is_tracked = self.track_pending_mo and len(documents) <= mihr_document_limit()
        if not is_tracked:
            return {}
        return {doc: signature for doc in sorted(documents) if (signature := self.pending_mo(doc)) is not None}

    def check_input(self):
        if input_signature(self.cfg.po_path) != self.signature:
            raise RuntimeError('PO changed during compilation; retry without acknowledging the newer input')

    def start_references(self):
        self.references = set(); self.collecting = True

    def end_references(self):
        self.collecting = False

    def unresolved(self, identity, filename):
        if self.collecting:
            self.references.add((identity, filename))

    def unresolved_rows(self):
        if self.references is None:
            return (self.old or {}).get(UNRESOLVED, [])
        # Plain-string keys (`.value`): the rows are pickled with the cache.
        return [{UnresolvedKey.IDENTITY.value: k, UnresolvedKey.REFERENCE.value: p}
                for k, p in sorted(self.references)]

    def base(self):
        return dict(schema=SCHEMA, language=self.cfg.language,
                    **{SEARCH_ACK: self.search_ack},
                    **self.environment_pins,
                    input_signature=self.signature, render_status=_RENDER_NOT_TRACKED,
                    planned_shards=sorted(self.planned or ()),
                    recovery_documents=sorted(self.recovery),
                    unconsumed_intent_documents=sorted(self.unconsumed))

    def prepare(self, slugs, mode, raw_hash):
        self.check_input()
        if self.planned is not None: raise RuntimeError('Duplicate compiler write plan')
        self.planned = set(slugs)
        if not all(safe_slug(s) for s in self.planned): raise ValueError('Unsafe shard slug in receipt')
        self.mode = mode
        # If earlier cache state was lost, every candidate is conservative
        # recovery work, not a claim of actual semantic change.
        if self.corrupt:
            self.recovery.update(self.planned - {ORPHAN})
        self.prepared_state = pending.prepare(self.state, raw_hash,
            self.planned | self.recovery)
        retained = {INCREMENTAL_RECOVERY: self.previous_recovery} if self.previous_recovery else {}
        durability.durable_json(self.path, dict(self.base(), status=ReceiptStatus.PREPARED.value, **retained,
                         **{pending.FIELD: self.prepared_state},
                         compilation_mode=mode, input_fingerprint=raw_hash,
                         affected_documents=sorted(self.planned - {ORPHAN}),
                         unconsumed_intent_documents=sorted(self.prepared_state[PendingStateKey.PENDING]),
                         reconciliation_required=True))

    def slug(self, target):
        try: rel = target.relative_to(self.cfg.shard_lc_dir)
        except ValueError: return None
        if rel.suffix != MO_SUFFIX: return None
        slug = rel.with_suffix('').as_posix()
        is_planned = self.planned is not None and slug in self.planned
        if not is_planned:
            raise RuntimeError(f'MO mutation without durable intent: {slug}')
        return slug

    def record(self, kind, slug):
        if slug is not None: self.mutations[kind].add(slug)

    def before_cache(self, payload):
        from translations.fragment_owners import FILENAME

        self.check_input()
        result = {**{getattr(k, "value", k): v for k,v in payload.items()},
                  INPUT: self.signature, UNRESOLVED: self.unresolved_rows(),
                  FILENAME: getattr(self.cfg, 'published_includes', None)}
        result.pop(RECOVERY_SHARDS, None)
        if self.search_entries is not None:
            result[SEARCH_ENTRIES] = self.search_entries
            if self._can_reuse_search_fingerprint():
                result[SEARCH_FINGERPRINT] = self.previous_search
            else:
                result[SEARCH_FINGERPRINT] = search_fingerprint(self.search_entries)
        return result

    def _can_reuse_search_fingerprint(self):
        """Whether the previous search fingerprint still describes these search entries."""
        if self.interrupted or not self.previous_search or self.old is None:
            return False
        return (self.previous_search == self.old.get(SEARCH_FINGERPRINT)
                and self.search_entries == self.old.get(SEARCH_ENTRIES))

    def finish(self, cache, *, scoped_changes=None, recovery=None):
        self.check_input()
        is_complete_cache = (isinstance(cache, dict) and bool(cache.get(CacheKey.RAW_HASH))
                             and cache.get(CacheKey.VERSION) == CACHE_VERSION)
        if not is_complete_cache:
            raise RuntimeError('Compiler cache unavailable after successful compilation')
        if cache.get(INPUT) != self.signature:
            raise RuntimeError('Compiler cache does not acknowledge the observed PO input')
        if scoped_changes is None:
            old, new = cache_map(self.old, CacheKey.OLD_MAP), cache_map(cache, CacheKey.OLD_MAP)
            changed = ([{ChangeKey.IDENTITY: k, ChangeKey.BEFORE: old.get(k), ChangeKey.AFTER: new.get(k)}
                        for k in delta(old,new)] if self.old is not None else None)
            docs = document_delta(self.old, cache) if self.old is not None else None
        else:
            changed = scoped_changes
            docs = self.planned
        physical = set.union(*self.mutations.values()) - {ORPHAN}
        affected = (docs or set()) | physical | self.recovery
        if self.old is None and self.planned is not None:
            affected.update(self.planned - {ORPHAN})
        raw_hash = cache[CacheKey.RAW_HASH]
        state = pending.complete(self.state, raw_hash, affected,
                                 prepared=self.prepared_state)
        if self.interrupted:
            recovery_status = RecoveryStatus.RECONCILED_INTERRUPTION
        elif self.old is None:
            recovery_status = RecoveryStatus.BASELINE_UNKNOWN
        else:
            recovery_status = RecoveryStatus.NORMAL
        rec: dict[str, Any] = dict(self.base(), status=ReceiptStatus.COMPILED.value, input_fingerprint=raw_hash,
                   **{pending.FIELD: state},
                   **{SEARCH_FINGERPRINT: cache.get(SEARCH_FINGERPRINT, raw_hash)},
                   semantic_fingerprint=cache[CacheKey.SEMANTIC_HASH],
                   layout_fingerprint=cache[CacheKey.LAYOUT_HASH],
                   compilation_mode=self.mode or CompilationMode.CACHE_HIT,
                   semantic_baseline_known=self.old is not None,
                   changed_effective_translations=changed,
                   changed_effective_translation_count=None if changed is None else len(changed),
                   semantic_changed_documents=None if docs is None else sorted(docs),
                   effective_document_translations_changed=None if docs is None else bool(docs),
                   affected_documents=sorted(affected),
                   unconsumed_intent_documents=sorted(state[PendingStateKey.PENDING]),
                   unresolved_source_references=write_unresolved(self.cfg, cache.get(UNRESOLVED, [])),
                   recovery_status=recovery_status.value,
                   reconciliation_required=bool(self.recovery or self.old is None))
        rec[ReceiptField.MO_SHARDS] = {k: sorted(v) for k, v in self.mutations.items()}
        keeps_fragment_base = (self.track_pending_mo and self.fragment_base is not None
                               and not self.interrupted)
        if keeps_fragment_base:
            rec[pending.FRAGMENT_BASE] = self.fragment_base
        signatures = self.pending_mos(state[PendingStateKey.PENDING])
        if signatures:
            rec[PENDING_MO] = signatures
        if recovery is not None:
            rec[RECOVERY_FORMAT] = recovery[RecoveryKey.VERSION]
            rec[INCREMENTAL_RECOVERY] = recovery
        elif scoped_changes is not None:
            rec[CACHE_DEFERRED] = True
        durability.durable_json(self.path, rec)
        unresolved = rec[ReceiptField.UNRESOLVED_SOURCE_REFERENCES]
        retire_unresolved(self.cfg, {unresolved[UnresolvedKey.RECORD], self.previous_unresolved} - {None})
        print(_RECEIPT_LOG_PREFIX + json.dumps({
            _ReceiptLogField.PATH: str(self.path), ReceiptField.LANGUAGE: self.cfg.language,
            ReceiptField.STATUS: ReceiptStatus.COMPILED,
            ReceiptField.INPUT_FINGERPRINT: rec[ReceiptField.INPUT_FINGERPRINT],
            _ReceiptLogField.AFFECTED_DOCUMENT_COUNT: len(affected),
            _ReceiptLogField.MUTATIONS: {k: len(v) for k, v in self.mutations.items()},
            _ReceiptLogField.RENDER_STATUS: _RENDER_NOT_TRACKED,
            _ReceiptLogField.UNRESOLVED_IO: {key: unresolved[key] for key in UnresolvedIo}},
            sort_keys=True), flush=True)
        return rec


@contextmanager
def transaction(cfg, old, *, warm=False):
    r = Receipt(cfg, old, warm=warm)
    token = _ACTIVE.set(r)
    try: yield r
    finally: _ACTIVE.reset(token)


def active(): return _ACTIVE.get()


def search_fingerprint(entries):
    fingerprint = hashlib.sha256()
    encode = json.JSONEncoder(ensure_ascii=True, separators=COMPACT_JSON_SEPARATORS).encode
    for entry in entries:
        fingerprint.update(encode(vars(entry)).encode())
    return fingerprint.hexdigest()


def cache_ready(cache, *, exact=False):
    r = active()
    if r is None: return True
    if r.interrupted or cache is None or UNRESOLVED not in cache or INPUT not in cache: return False
    return not exact or cache[INPUT] == r.signature


def force_reconcile():
    r = active(); return r is not None and r.interrupted


def prepare(slugs, mode, raw_hash):
    r = active()
    if r is not None: r.prepare(slugs, mode, raw_hash)


def before_mutation(target):
    r = active(); return r.slug(target) if r is not None else None


def record_mutation(kind, slug):
    r = active()
    if r is not None: r.record(kind, slug)
