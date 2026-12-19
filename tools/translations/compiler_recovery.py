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

from common.semantic_identity import message_key, message_value, semantic_digest
from common.durability import sync_fd
from translations import compiler_receipt as receipts
from translations import pending_invalidations as pending


FIELD = receipts.INCREMENTAL_RECOVERY
VERSION = 1
MAX_GENERATIONS = 16
MAX_BYTES = 128 * 1024
_HEX = re.compile(r'[0-9a-f]{64}')


def _encode(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':')).encode()


def _hash(value):
    return sha256(value).hexdigest()


def _root_identity(cfg):
    root = cfg.build.build_root
    st = root.stat()
    return [str(root), st.st_dev, st.st_ino]


def _baseline_path(cfg, digest):
    if not isinstance(digest, str) or not _HEX.fullmatch(digest):
        raise ValueError('Invalid compiler recovery baseline name')
    return cfg.cache_dir / f'{cfg.language}.recovery-baseline-{digest}.pkl'


def _regular_signature(path):
    st = path.lstat()
    if not S_ISREG(st.st_mode) or path.resolve() != path:
        raise ValueError('Compiler recovery requires an owned regular file')
    return receipts._file_signature(st)


def seed_data(cfg):
    """Capture the full legacy projection during ordinary watcher priming."""
    target = cfg.cache_path
    signature = _regular_signature(target)
    body = target.read_bytes()
    if _regular_signature(target) != signature:
        raise ValueError('Compiler projection changed during recovery priming')
    return _hash(body), signature


def baseline(cfg, token, cache, seed, write):
    """Retain a verified legacy inode or install a new immutable projection."""
    if seed is None:
        body = pickle.dumps(cache, protocol=pickle.HIGHEST_PROTOCOL)
        digest = _hash(body)
        target = _baseline_path(cfg, digest)
        if not target.exists():
            write(target, body, durable=True)
    else:
        digest, signature = seed
        target = _baseline_path(cfg, digest)
        if _regular_signature(cfg.cache_path) != signature:
            raise ValueError('Legacy projection changed before recovery started')
        if not target.exists():
            with cfg.cache_path.open('rb') as stream:
                if receipts._file_signature(os.fstat(stream.fileno())) != signature:
                    raise ValueError('Compiler projection changed before archive creation')
                sync_fd(stream.fileno())
            os.link(cfg.cache_path, target, follow_symlinks=False)
            receipts.fsync_directory(target.parent)
    file_signature = _regular_signature(target)
    if (seed is None or file_signature[:2] != signature[:2]) and _hash(target.read_bytes()) != digest:
        raise ValueError('Compiler recovery baseline does not match its checksum')
    return {'digest': digest, 'file': file_signature, 'generation': token[1], 'raw': token[2]}


def extend(cfg, token, previous, anchor, raw, edits, hashes, shards, generation):
    if previous is None:
        body = {'version': VERSION, 'root': _root_identity(cfg), 'language': cfg.language,
                'epoch': token[0], 'baseline': anchor, 'deltas': []}
    else:
        body = {key: value for key, value in previous.items() if key != 'checksum'}
    frame = {'generation': generation, 'before': token[2], 'raw': raw, 'changes': edits,
             'shards': {doc: [hashes[doc], _hash(content)] for doc, content in shards.items()}}
    body['deltas'] = [*body['deltas'], frame]
    encoded = _encode(body)
    if len(encoded) > MAX_BYTES or len(body['deltas']) > MAX_GENERATIONS:
        return None
    return {**body, 'checksum': _hash(encoded)}


def fingerprint(recovery):
    return 'recovery:' + recovery['checksum']


def _checked_chain(cfg, receipt):
    if (receipt.get('status') != 'compiled' or receipt.get(receipts.CACHE_DEFERRED)
            or receipt.get(receipts.RECOVERY_FORMAT) != VERSION):
        raise ValueError('No completed compiler recovery generation')
    recovery = dict(receipt[FIELD])
    checksum = recovery.pop('checksum')
    encoded = _encode(recovery)
    deltas = recovery['deltas']
    state, damaged = pending.load(receipt)
    if (damaged or len(encoded) > MAX_BYTES or _hash(encoded) != checksum
            or recovery['version'] != VERSION or recovery['root'] != _root_identity(cfg)
            or recovery['language'] != cfg.language or recovery['epoch'] != state['epoch']
            or not 1 <= len(deltas) <= MAX_GENERATIONS
            or deltas[-1]['generation'] != state['compiled_generation']
            or deltas[-1]['raw'] != state['compiled_fingerprint']
            or deltas[-1]['raw'] != receipt['input_fingerprint']
            or receipt[receipts.SEARCH_FINGERPRINT] != 'recovery:' + checksum):
        raise ValueError('Compiler recovery receipt does not match the accepted generation')
    anchor = recovery['baseline']
    return anchor, verify_baseline(cfg, anchor), deltas


def verify_baseline(cfg, anchor):
    target = _baseline_path(cfg, anchor['digest'])
    # Creating/removing another hard link can change ctime without touching bytes.
    if _regular_signature(target)[:4] != anchor['file'][:4]:
        raise ValueError('Compiler recovery baseline file changed')
    return target


def _entry_key(entry):
    msgid = entry.msgid if entry.msgid_plural is None else (entry.msgid, entry.msgid_plural)
    return message_key(msgid, entry.msgctxt)


def _entry_with_translation(entry, row):
    if (message_value(entry.msgstr if entry.msgid_plural is None else entry.msgstr_plural) != row['before']
            or [list(location) for location in entry.locations] != row['locations']
            or 'fuzzy' in entry.flags):
        raise ValueError('Compiler recovery source record differs from its baseline')
    value = row['after']
    if entry.msgid_plural is None:
        if value.startswith('\0'):
            value = json.loads(value[1:])
        if not isinstance(value, str) or not value:
            raise ValueError('Invalid compiler recovery singular translation')
        return replace(entry, msgstr=value)
    forms = json.loads(value[1:]) if value.startswith('\0') else None
    if (not isinstance(forms, list) or len(forms) != len(entry.msgstr_plural)
            or not all(isinstance(form, str) for form in forms) or not any(forms)):
        raise ValueError('Invalid compiler recovery plural translation')
    return replace(entry, msgstr=forms[0], msgstr_plural=tuple(forms))


def _apply(frame, cache, positions):
    entries = cache[receipts.SEARCH_ENTRIES]
    owners = set()
    seen = set()
    for row in frame['changes']:
        identity = row['identity']
        documents = set(row['documents'])
        index = positions[identity]
        if (identity in seen or not documents or set(cache['msgid_to_docs'][identity]) != documents
                or cache['old_map'][identity] != row['before'] or row['before'] == row['after']):
            raise ValueError('Compiler recovery identity or document ownership changed')
        seen.add(identity)
        owners.update(documents)
        entries[index] = _entry_with_translation(entries[index], row)
        cache['old_map'][identity] = row['after']
    if not seen or owners != frame['shards'].keys():
        raise ValueError('Compiler recovery shard scope differs from its changes')
    for doc, (semantic_hash, digest) in frame['shards'].items():
        if not receipts.safe_slug(doc) or not _HEX.fullmatch(digest):
            raise ValueError('Invalid compiler recovery shard proof')
        cache['doc_hashes'][doc] = semantic_hash


def verify_reference(cfg, receipt):
    """Check the bounded receipt and its archive metadata without loading the projection."""
    if FIELD in receipt or receipts.RECOVERY_FORMAT in receipt:
        _checked_chain(cfg, receipt)


def replay(cfg, receipt, *, canonical=False):
    """Read and verify the compact recovery data before admitting cache hits."""
    anchor, path, deltas = _checked_chain(cfg, receipt)
    payload = path.read_bytes()
    if _hash(payload) != anchor['digest']:
        raise ValueError('Compiler recovery baseline checksum mismatch')
    try:
        cache = pickle.loads(payload)
    except (ImportError, AttributeError, EOFError, pickle.UnpicklingError) as exc:
        raise ValueError('Incompatible compiler recovery projection encoding') from exc
    if (cache['version'] != 4 or cache['raw_hash'] != anchor['raw']
            or cache['layout_hash'] != receipt['layout_fingerprint']):
        raise ValueError('Incompatible compiler recovery baseline')
    entries = cache[receipts.SEARCH_ENTRIES]
    positions = {_entry_key(entry): index for index, entry in enumerate(entries)}
    generation, raw = anchor['generation'], anchor['raw']
    latest = cache.get(receipts.RECOVERY_SHARDS, {})
    if not isinstance(latest, dict):
        raise ValueError('Invalid consolidated compiler recovery proofs')
    for frame in deltas:
        if frame['generation'] != generation + 1 or frame['before'] != raw or not _HEX.fullmatch(frame['raw']):
            raise ValueError('Discontinuous compiler recovery generations')
        _apply(frame, cache, positions)
        latest.update({doc: proof[1] for doc, proof in frame['shards'].items()})
        generation, raw = frame['generation'], frame['raw']
    for doc, digest in latest.items():
        if not receipts.safe_slug(doc) or doc not in cache['doc_hashes'] or not _HEX.fullmatch(digest):
            raise ValueError('Invalid consolidated compiler recovery shard proof')
        target = cfg.shard_lc_dir / (doc + '.mo')
        signature = _regular_signature(target)
        if _hash(target.read_bytes()) != digest or _regular_signature(target) != signature:
            raise ValueError('Compiler recovery MO bytes differ from the accepted generation')
    signature = receipt['input_signature']
    cache.update(raw_hash=raw, po_size=signature[2], po_mtime_ns=signature[3],
                 semantic_hash=(semantic_digest(cache['old_map'].items(), metadata=cache['runtime_metadata'])
                                if canonical else receipt['semantic_fingerprint']))
    cache[receipts.RECOVERY_SHARDS] = latest
    cache[receipts.INPUT] = signature
    cache[receipts.SEARCH_FINGERPRINT] = receipt[receipts.SEARCH_FINGERPRINT]
    return cache


REPLAY_ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError,
                 EOFError, pickle.UnpicklingError)


def discard_superseded(cfg, active):
    """Reachable baselines survive until the latest receipt has been synced."""
    keep = _baseline_path(cfg, active['baseline']['digest']) if active else None
    changed = False
    prefix = f'{cfg.language}.recovery-baseline-'
    name = re.compile(r'[0-9a-f]{64}\.pkl(?:\.[a-z0-9_]{8})?')
    for path in cfg.cache_dir.glob(f'{prefix}*.pkl*'):
        if (path != keep and name.fullmatch(path.name.removeprefix(prefix))
                and not path.is_symlink() and path.is_file()):
            path.unlink()
            changed = True
    if changed:
        receipts.fsync_directory(cfg.cache_dir)
