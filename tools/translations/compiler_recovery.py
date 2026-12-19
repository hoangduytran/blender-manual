"""Bounded compiler recovery stored in the existing per-language receipt.

The master PO still supplies exact source bytes. Recovery projects its accepted
translation changes from an immutable compiler baseline, and checks the MO
files before admitting that projection to a native cache tier.
"""
from dataclasses import replace
from hashlib import sha256
import json
import os
import pickle
import re
from stat import S_ISREG

from common.semantic_identity import FUZZY_FLAG, message_key, message_value, semantic_digest
from common import durability
from common.constants import MO_SUFFIX
from common.durability import file_stamp, sync_directory, sync_fd
from common.utils import canonical_json
from translations import compiler_receipt as receipts
from translations import pending_invalidations as pending
from translations.catalogue_capture import IdentityField
from translations.compiler_keys import (
    CACHE_VERSION, CacheKey, ChangeKey, PendingStateKey, ReceiptField, ReceiptStatus, RecoveryKey,
)


FIELD = receipts.INCREMENTAL_RECOVERY
VERSION = 1
MAX_GENERATIONS = 16
MAX_BYTES = 128 * 1024
SHA256_HEX_LENGTH = 64
_HEX = re.compile(rf'[0-9a-f]{{{SHA256_HEX_LENGTH}}}')
# Search fingerprint of a receipt whose projection is a recovery chain.
FINGERPRINT_PREFIX = 'recovery:'
# Baseline archive: ``<language>.recovery-baseline-<sha256>.pkl`` (plus a
# temporary writer's ``.<8 characters>`` suffix while it is written).
_BASELINE_INFIX = '.recovery-baseline-'
_BASELINE_SUFFIX = '.pkl'
_BASELINE_NAME = re.compile(rf'[0-9a-f]{{{SHA256_HEX_LENGTH}}}\.pkl(?:\.[a-z0-9_]{{8}})?')
# A change value starting with NUL holds JSON (a plural's forms, or an escaped singular).
_JSON_VALUE_PREFIX = '\0'


def _hash(value):
    return sha256(value).hexdigest()


def _root_identity(cfg):
    root = cfg.build.build_root
    st = root.stat()
    return [str(root), st.st_dev, st.st_ino]


def _baseline_path(cfg, digest):
    is_digest = isinstance(digest, str) and _HEX.fullmatch(digest) is not None
    if not is_digest:
        raise ValueError('Invalid compiler recovery baseline name')
    return cfg.cache_dir / f'{cfg.language}{_BASELINE_INFIX}{digest}{_BASELINE_SUFFIX}'


def _regular_signature(path):
    st = path.lstat()
    is_unlinked_regular_file = S_ISREG(st.st_mode) and path.resolve() == path
    if not is_unlinked_regular_file:
        raise ValueError('Compiler recovery requires an owned regular file')
    return list(file_stamp(st))


def seed_data(cfg):
    """Capture the full legacy projection during ordinary watcher priming."""
    target = cfg.cache_path
    signature = _regular_signature(target)
    body = target.read_bytes()
    if _regular_signature(target) != signature:
        raise ValueError('Compiler projection changed during recovery priming')
    return _hash(body), signature


def baseline(cfg, token, cache, seed):
    """Retain a verified legacy inode or install a new immutable projection."""
    if seed is None:
        body = pickle.dumps(cache, protocol=pickle.HIGHEST_PROTOCOL)
        digest = _hash(body)
        target = _baseline_path(cfg, digest)
        if not target.exists():
            durability.replace_file(target, body)
    else:
        digest, signature = seed
        target = _baseline_path(cfg, digest)
        if _regular_signature(cfg.cache_path) != signature:
            raise ValueError('Legacy projection changed before recovery started')
        if not target.exists():
            with cfg.cache_path.open('rb') as stream:
                if list(file_stamp(os.fstat(stream.fileno()))) != signature:
                    raise ValueError('Compiler projection changed before archive creation')
                sync_fd(stream.fileno())
            os.link(cfg.cache_path, target, follow_symlinks=False)
            sync_directory(target.parent)
    file_signature = _regular_signature(target)
    is_same_file = seed is not None and file_signature[:IdentityField.SIZE] == signature[:IdentityField.SIZE]
    if not is_same_file and _hash(target.read_bytes()) != digest:
        raise ValueError('Compiler recovery baseline does not match its checksum')
    return {RecoveryKey.DIGEST: digest, RecoveryKey.FILE: file_signature,
            RecoveryKey.GENERATION: token.generation, RecoveryKey.RAW: token.fingerprint}


def extend(cfg, token, previous, anchor, raw, edits, hashes, shards, generation):
    if previous is None:
        body = {RecoveryKey.VERSION: VERSION, RecoveryKey.ROOT: _root_identity(cfg),
                RecoveryKey.LANGUAGE: cfg.language, RecoveryKey.EPOCH: token.epoch,
                RecoveryKey.BASELINE: anchor, RecoveryKey.DELTAS: []}
    else:
        body = {key: value for key, value in previous.items() if key != RecoveryKey.CHECKSUM}
    frame = {RecoveryKey.GENERATION: generation, RecoveryKey.BEFORE: token.fingerprint, RecoveryKey.RAW: raw,
             RecoveryKey.CHANGES: edits,
             RecoveryKey.SHARDS: {doc: [hashes[doc], _hash(content)] for doc, content in shards.items()}}
    body[RecoveryKey.DELTAS] = [*body[RecoveryKey.DELTAS], frame]
    encoded = canonical_json(body)
    exceeds_bound = len(encoded) > MAX_BYTES or len(body[RecoveryKey.DELTAS]) > MAX_GENERATIONS
    if exceeds_bound:
        return None
    return {**body, RecoveryKey.CHECKSUM: _hash(encoded)}


def fingerprint(recovery):
    return FINGERPRINT_PREFIX + recovery[RecoveryKey.CHECKSUM]


def _is_recovery_receipt(receipt):
    """Whether *receipt* is a completed generation whose projection is a recovery chain."""
    return (receipt.get(ReceiptField.STATUS) == ReceiptStatus.COMPILED
            and not receipt.get(receipts.CACHE_DEFERRED)
            and receipt.get(receipts.RECOVERY_FORMAT) == VERSION)


def _chain_matches(cfg, receipt, recovery, checksum, encoded, state):
    """Whether the recovery chain is intact and ends at the receipt's accepted generation."""
    deltas = recovery[RecoveryKey.DELTAS]
    is_intact = len(encoded) <= MAX_BYTES and _hash(encoded) == checksum
    if not is_intact:
        return False  # before reading fields of a record that may be damaged
    is_own_chain = (recovery[RecoveryKey.VERSION] == VERSION
                    and recovery[RecoveryKey.ROOT] == _root_identity(cfg)
                    and recovery[RecoveryKey.LANGUAGE] == cfg.language
                    and recovery[RecoveryKey.EPOCH] == state[PendingStateKey.EPOCH])
    if not (is_own_chain and 1 <= len(deltas) <= MAX_GENERATIONS):
        return False
    latest = deltas[-1]
    return (latest[RecoveryKey.GENERATION] == state[PendingStateKey.COMPILED_GENERATION]
            and latest[RecoveryKey.RAW] == state[PendingStateKey.COMPILED_FINGERPRINT]
            and latest[RecoveryKey.RAW] == receipt[ReceiptField.INPUT_FINGERPRINT]
            and receipt[receipts.SEARCH_FINGERPRINT] == FINGERPRINT_PREFIX + checksum)


def _checked_chain(cfg, receipt):
    if not _is_recovery_receipt(receipt):
        raise ValueError('No completed compiler recovery generation')
    recovery = dict(receipt[FIELD])
    checksum = recovery.pop(RecoveryKey.CHECKSUM)
    encoded = canonical_json(recovery)
    deltas = recovery[RecoveryKey.DELTAS]
    state, damaged = pending.load(receipt)
    if damaged or not _chain_matches(cfg, receipt, recovery, checksum, encoded, state):
        raise ValueError('Compiler recovery receipt does not match the accepted generation')
    anchor = recovery[RecoveryKey.BASELINE]
    return anchor, verify_baseline(cfg, anchor), deltas


def verify_baseline(cfg, anchor):
    target = _baseline_path(cfg, anchor[RecoveryKey.DIGEST])
    # Creating/removing another hard link can change ctime without touching bytes.
    unchanged = IdentityField.CHANGED_NS
    if _regular_signature(target)[:unchanged] != anchor[RecoveryKey.FILE][:unchanged]:
        raise ValueError('Compiler recovery baseline file changed')
    return target


def _entry_key(entry):
    msgid = entry.msgid if entry.msgid_plural is None else (entry.msgid, entry.msgid_plural)
    return message_key(msgid, entry.msgctxt)


def _decoded_value(value):
    """A change value, with JSON decoded when it starts with :data:`_JSON_VALUE_PREFIX`; *value* otherwise."""
    if value.startswith(_JSON_VALUE_PREFIX):
        return json.loads(value[len(_JSON_VALUE_PREFIX):])
    return value


def _is_plural_translation(forms, form_count):
    """Whether *forms* is a list of *form_count* strings with at least one translated."""
    if not isinstance(forms, list) or len(forms) != form_count:
        return False
    return all(isinstance(form, str) for form in forms) and any(forms)


def _entry_with_translation(entry, row):
    is_singular = entry.msgid_plural is None
    current_value = message_value(entry.msgstr if is_singular else entry.msgstr_plural)
    current_locations = [list(location) for location in entry.locations]
    matches_baseline = (current_value == row[ChangeKey.BEFORE]
                        and current_locations == row[ChangeKey.LOCATIONS]
                        and FUZZY_FLAG not in entry.flags)
    if not matches_baseline:
        raise ValueError('Compiler recovery source record differs from its baseline')
    value = row[ChangeKey.AFTER]
    if is_singular:
        value = _decoded_value(value)
        if not isinstance(value, str) or not value:
            raise ValueError('Invalid compiler recovery singular translation')
        return replace(entry, msgstr=value)
    forms = _decoded_value(value) if value.startswith(_JSON_VALUE_PREFIX) else None
    if not _is_plural_translation(forms, len(entry.msgstr_plural)):
        raise ValueError('Invalid compiler recovery plural translation')
    return replace(entry, msgstr=forms[0], msgstr_plural=tuple(forms))


def _apply(frame, cache, positions):
    entries = cache[receipts.SEARCH_ENTRIES]
    old_map = cache[CacheKey.OLD_MAP]
    owners = set()
    seen = set()
    for row in frame[RecoveryKey.CHANGES]:
        identity = row[ChangeKey.IDENTITY]
        documents = set(row[ChangeKey.DOCUMENTS])
        index = positions[identity]
        before, after = row[ChangeKey.BEFORE], row[ChangeKey.AFTER]
        is_new_identity = identity not in seen and bool(documents)
        keeps_ownership = is_new_identity and set(cache[CacheKey.MSGID_TO_DOCS][identity]) == documents
        is_accepted_change = keeps_ownership and old_map[identity] == before and before != after
        if not is_accepted_change:
            raise ValueError('Compiler recovery identity or document ownership changed')
        seen.add(identity)
        owners.update(documents)
        entries[index] = _entry_with_translation(entries[index], row)
        old_map[identity] = after
    shard_proofs = frame[RecoveryKey.SHARDS]
    if not seen or owners != shard_proofs.keys():
        raise ValueError('Compiler recovery shard scope differs from its changes')
    for doc, (semantic_hash, digest) in shard_proofs.items():
        is_valid_proof = receipts.safe_slug(doc) and _HEX.fullmatch(digest) is not None
        if not is_valid_proof:
            raise ValueError('Invalid compiler recovery shard proof')
        cache[CacheKey.DOC_HASHES][doc] = semantic_hash


def verify_reference(cfg, receipt):
    """Check the bounded receipt and its archive metadata without loading the projection."""
    has_recovery_state = FIELD in receipt or receipts.RECOVERY_FORMAT in receipt
    if has_recovery_state:
        _checked_chain(cfg, receipt)


def _follows(frame, generation, raw):
    """Whether *frame* is the generation right after (*generation*, *raw*)."""
    return (frame[RecoveryKey.GENERATION] == generation + 1 and frame[RecoveryKey.BEFORE] == raw
            and _HEX.fullmatch(frame[RecoveryKey.RAW]) is not None)


def _verify_shard_bytes(cfg, doc, digest):
    """Require the MO shard of *doc* to hold the bytes with SHA-256 *digest*, stable while read."""
    target = cfg.shard_lc_dir / (doc + MO_SUFFIX)
    signature = _regular_signature(target)
    matches_proof = _hash(target.read_bytes()) == digest and _regular_signature(target) == signature
    if not matches_proof:
        raise ValueError('Compiler recovery MO bytes differ from the accepted generation')


def replay(cfg, receipt, *, canonical=False):
    """Read and verify the compact recovery data before admitting cache hits."""
    anchor, path, deltas = _checked_chain(cfg, receipt)
    payload = path.read_bytes()
    if _hash(payload) != anchor[RecoveryKey.DIGEST]:
        raise ValueError('Compiler recovery baseline checksum mismatch')
    try:
        cache = pickle.loads(payload)
    except (ImportError, AttributeError, EOFError, pickle.UnpicklingError) as exc:
        raise ValueError('Incompatible compiler recovery projection encoding') from exc
    is_anchor_projection = (cache[CacheKey.VERSION] == CACHE_VERSION
                            and cache[CacheKey.RAW_HASH] == anchor[RecoveryKey.RAW]
                            and cache[CacheKey.LAYOUT_HASH] == receipt[ReceiptField.LAYOUT_FINGERPRINT])
    if not is_anchor_projection:
        raise ValueError('Incompatible compiler recovery baseline')
    entries = cache[receipts.SEARCH_ENTRIES]
    positions = {_entry_key(entry): index for index, entry in enumerate(entries)}
    generation, raw = anchor[RecoveryKey.GENERATION], anchor[RecoveryKey.RAW]
    latest = cache.get(receipts.RECOVERY_SHARDS, {})
    if not isinstance(latest, dict):
        raise ValueError('Invalid consolidated compiler recovery proofs')
    for frame in deltas:
        if not _follows(frame, generation, raw):
            raise ValueError('Discontinuous compiler recovery generations')
        _apply(frame, cache, positions)
        latest.update({doc: mo_digest for doc, (_semantic_hash, mo_digest) in frame[RecoveryKey.SHARDS].items()})
        generation, raw = frame[RecoveryKey.GENERATION], frame[RecoveryKey.RAW]
    for doc, digest in latest.items():
        is_valid_proof = (receipts.safe_slug(doc) and doc in cache[CacheKey.DOC_HASHES]
                          and _HEX.fullmatch(digest) is not None)
        if not is_valid_proof:
            raise ValueError('Invalid consolidated compiler recovery shard proof')
        _verify_shard_bytes(cfg, doc, digest)
    signature = receipt[ReceiptField.INPUT_SIGNATURE]
    if canonical:
        semantic_hash = semantic_digest(cache[CacheKey.OLD_MAP].items(), metadata=cache[CacheKey.RUNTIME_META])
    else:
        semantic_hash = receipt[ReceiptField.SEMANTIC_FINGERPRINT]
    cache.update(raw_hash=raw, po_size=signature[IdentityField.SIZE],
                 po_mtime_ns=signature[IdentityField.MODIFIED_NS], semantic_hash=semantic_hash)
    cache[receipts.RECOVERY_SHARDS] = latest
    cache[receipts.INPUT] = signature
    cache[receipts.SEARCH_FINGERPRINT] = receipt[receipts.SEARCH_FINGERPRINT]
    return cache


REPLAY_ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError,
                 EOFError, pickle.UnpicklingError)


def discard_superseded(cfg, active):
    """Reachable baselines survive until the latest receipt has been synced."""
    keep = _baseline_path(cfg, active[RecoveryKey.BASELINE][RecoveryKey.DIGEST]) if active else None
    changed = False
    prefix = f'{cfg.language}{_BASELINE_INFIX}'
    for path in cfg.cache_dir.glob(f'{prefix}*{_BASELINE_SUFFIX}*'):
        is_baseline_file = (_BASELINE_NAME.fullmatch(path.name.removeprefix(prefix)) is not None
                            and not path.is_symlink() and path.is_file())
        if path != keep and is_baseline_file:
            path.unlink()
            changed = True
    if changed:
        sync_directory(cfg.cache_dir)
