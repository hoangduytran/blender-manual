"""7B-02: compiler-side receipt and write-ahead intent, not a render acknowledgement.

Uses the existing semantic cache as the only translation baseline. The caller
holds the existing per-language compiler lock for the whole transaction.
A prepared record is durable before any shard write/delete; a failed run
leaves that record available for conservative reconciliation on restart.
"""
from __future__ import annotations
from contextlib import contextmanager
from contextvars import ContextVar
import errno
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
import tempfile
from common.constants import ENV_LIVEHTML_MIHR, ENV_MIHR_MULTIDOC, mihr_document_limit
from common.durability import sync_fd
from translations import pending_invalidations as pending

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
ORPHAN = '__orphan__'
_ACTIVE = ContextVar('compiler_receipt', default=None)


def input_signature(path):
    return _file_signature(path.stat())


def _file_signature(st):
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns]


def receipt_path(cfg):
    return cfg.cache_dir / f'{cfg.language}.compile-receipt.json'


def safe_slug(slug):
    p = PurePosixPath(slug)
    return bool(slug and not p.is_absolute() and all(x not in ('', '.', '..') for x in slug.split('/')) and '\\' not in slug and '\x00' not in slug)


def durable_json(path, value):
    """Atomic replace with file fsync; directory fsync where supported."""
    data = (json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'))+'\n').encode()
    if path.is_symlink():
        raise RuntimeError(f'Linked compiler receipt refused: {path}')
    if path.is_file() and path.read_bytes() == data:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=path.name+'.', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data); f.flush(); sync_fd(f.fileno())
        os.replace(name, path)
        fsync_directory(path.parent)
    finally:
        Path(name).unlink(missing_ok=True)


UNRESOLVED_RECORD_VERSION = 1
UNRESOLVED_CLASSES = ('in_scope', 'excluded', 'missing', 'invalid', 'uncertain')
SOURCE_SUFFIXES = ('.rst', '.inc', '.txt', '.frag')
# One verified summary per language and process: unchanged rows (the same list
# object carried from the previous cache) are neither serialized nor hashed
# nor read again while the record's file identity is unchanged.
_UNRESOLVED_MEMO = {}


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
            return 'uncertain'
        parts = PurePosixPath(reference).parts
        if self.srcdir_name not in parts or not reference.endswith(SOURCE_SUFFIXES):
            return 'invalid'
        tail = parts[len(parts) - 1 - parts[::-1].index(self.srcdir_name) + 1:]
        if not tail or '..' in tail:
            return 'invalid'
        relative = '/'.join(tail)
        if relative in self.sources:
            return 'in_scope'
        if not self.partial or tail[0] in self.roots:
            # A full build, or a selected root (copied whole): absent means missing.
            return 'missing'
        if self.inventory is None:
            return 'uncertain'
        return 'excluded' if relative in self.inventory else 'missing'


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
        return ReferenceScope('manual', frozenset(), False, None)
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
            data = json.loads(layout.source_inventory.read_text(encoding='utf-8'))
            inventory = frozenset(data['files'])
        except (OSError, ValueError, KeyError, TypeError):
            inventory = None
    return ReferenceScope(Path(srcdir).name, sources, partial, inventory, layout.test_source_dirs)


def unresolved_record_name(language, digest):
    return f'{language}.unresolved-{digest[:32]}.json'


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
    if memo is not None and memo[0] is rows:
        summary = memo[1]
        try:
            identity = _file_identity(cfg.cache_dir / summary['record'])
        except OSError:
            identity = None
        if identity is not None and identity == summary['identity']:
            return dict(summary, reused=True, serialized_bytes=0, read_bytes=0, written_bytes=0)
    scope = reference_scope(cfg)
    counts = dict.fromkeys(UNRESOLVED_CLASSES, 0)
    for row in rows:
        counts[scope.classify(row['reference'])] += 1
    data = (json.dumps({'version': UNRESOLVED_RECORD_VERSION, 'rows': rows}, ensure_ascii=True,
                       sort_keys=True, separators=(',', ':')) + '\n').encode()
    digest = hashlib.sha256(data).hexdigest()
    name = unresolved_record_name(cfg.language, digest)
    path = cfg.cache_dir / name
    read = 0
    reused = False
    if path.is_file() and not path.is_symlink() and path.stat().st_size == len(data):
        existing = path.read_bytes()
        read = len(existing)
        reused = hashlib.sha256(existing).hexdigest() == digest
    if not reused:
        _durable_bytes(path, data)
    summary = {'record': name, 'sha256': digest, 'count': len(rows), 'bytes': len(data),
               'classes': counts, 'partial_scope': scope.partial,
               'full_inventory': scope.inventory is not None, 'identity': _file_identity(path)}
    _UNRESOLVED_MEMO[key] = (rows, summary)
    return dict(summary, reused=reused, serialized_bytes=len(data), read_bytes=read,
                written_bytes=0 if reused else len(data))


def load_unresolved(cache_dir, summary):
    """The verified rows of a receipt's unresolved-reference summary."""
    if isinstance(summary, list):  # receipts written before the separate record
        return summary
    if not isinstance(summary, dict) or not safe_slug(summary.get('record', '')) or '/' in summary['record']:
        raise RuntimeError('Invalid unresolved-reference summary')
    path = Path(cache_dir) / summary['record']
    data = path.read_bytes()
    if path.is_symlink() or hashlib.sha256(data).hexdigest() != summary.get('sha256'):
        raise RuntimeError(f'Unresolved-reference record does not match its receipt: {path}')
    record = json.loads(data)
    if record.get('version') != UNRESOLVED_RECORD_VERSION or len(record['rows']) != summary.get('count'):
        raise RuntimeError(f'Unresolved-reference record does not match its receipt: {path}')
    return record['rows']


def retire_unresolved(cfg, keep):
    """Remove this language's superseded records once the receipt naming *keep* is durable.

    *keep* is a name or a set of names: the live receipt's record and any record
    still named by retained recovery state. Nothing else reads these records.
    """
    keep = {keep} if isinstance(keep, str) else set(keep)
    prefix = f'{cfg.language}.unresolved-'
    for path in cfg.cache_dir.glob(prefix + '*.json'):
        if path.name not in keep and not path.is_symlink() and path.is_file():
            path.unlink()


def _durable_bytes(path, data):
    if path.is_symlink():
        raise RuntimeError(f'Linked compiler record refused: {path}')
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=path.name + '.', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data); f.flush(); sync_fd(f.fileno())
        os.replace(name, path)
        fsync_directory(path.parent)
    finally:
        Path(name).unlink(missing_ok=True)


def fsync_directory(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        sync_fd(fd)
    except OSError as exc:
        if exc.errno not in (errno.EINVAL, errno.ENOTSUP):
            raise
    finally:
        os.close(fd)


def read_previous(path, language):
    if path.is_symlink(): raise RuntimeError(f'Linked compiler receipt refused: {path}')
    if not path.exists(): return None, False
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if data.get('schema') != SCHEMA or data.get('language') != language:
            raise ValueError('receipt schema/language')
        if data.get('status') not in ('prepared', 'compiled'):
            raise ValueError('receipt status')
        for field in ('planned_shards', 'recovery_documents', 'unconsumed_intent_documents'):
            if not isinstance(data.get(field), list) or not all(isinstance(s,str) and safe_slug(s) for s in data[field]):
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
    candidates = set(delta(cache_map(old,'doc_hashes'), cache_map(new,'doc_hashes'))) - {ORPHAN}
    before, after = cache_map(old,'old_map'), cache_map(new,'old_map')
    old_docs, new_docs = cache_map(old,'doc_to_msgids'), cache_map(new,'doc_to_msgids')
    metadata_changed = old.get('runtime_metadata') != new.get('runtime_metadata')
    result = set()
    for doc in candidates:
        a = {k:before[k] for k in old_docs.get(doc, ()) if k in before}
        b = {k:after[k] for k in new_docs.get(doc, ()) if k in after}
        if a != b or (metadata_changed and (a or b)):
            result.add(doc)
    return result


class Receipt:
    def __init__(self, cfg, old, *, warm=False):
        self.cfg, self.old = cfg, old
        self.path = receipt_path(cfg)
        self.signature = input_signature(cfg.po_path)
        previous, corrupt = read_previous(self.path, cfg.language)
        self.previous_compilation = previous is not None and previous['status'] == 'compiled'
        self.search_ack = (previous or {}).get(SEARCH_ACK)
        self.previous_recovery = (previous or {}).get(INCREMENTAL_RECOVERY)
        self.replacing_recovery = bool(self.previous_recovery or RECOVERY_FORMAT in (previous or {}))
        self.previous_search = (previous or {}).get(SEARCH_FINGERPRINT)
        self.fragment_base = (previous or {}).get(pending.FRAGMENT_BASE)
        from translations.environment_authority import RECEIPT_COMPLETED, RECEIPT_PIN
        # Carried to the next receipt; receipt_pin and completed_pin decide whether each still applies.
        self.environment_pins = {key: (previous or {})[key] for key in (RECEIPT_PIN, RECEIPT_COMPLETED)
                                 if key in (previous or {})}
        summary = (previous or {}).get('unresolved_source_references')
        # The previous receipt's record stays until a later receipt supersedes
        # this one: a reader holding the previous receipt can still verify it.
        self.previous_unresolved = summary.get('record') if isinstance(summary, dict) else None
        self.search_entries = None
        self.recovery = set((previous or {}).get('recovery_documents', []))
        # Checkpoint 02 has no render acknowledgement API. Preserve earlier
        # intent across later cache hits or compilations until 03 consumes it.
        self.unconsumed = set((previous or {}).get('unconsumed_intent_documents', []))
        self.interrupted = corrupt or (previous or {}).get('status') == 'prepared'
        if self.interrupted:
            self.recovery.update((previous or {}).get('planned_shards', []))
        self.recovery.discard(ORPHAN)
        self.unconsumed.discard(ORPHAN)
        self.state, damaged = pending.load(previous, cache_map(old, 'doc_hashes'))
        if damaged or (previous is None and old is not None and INPUT in old):
            self.interrupted = True
            corrupt = True
            self.recovery.update(self.unconsumed)
        self.unconsumed = set(self.state['pending']) | self.unconsumed
        # Completed recovery is historical; pending state, not this report,
        # carries forward unfinished rendering.
        if previous is not None and previous['status'] == 'compiled' and not corrupt:
            self.recovery.clear()
        if self.previous_compilation and not warm and (
            previous.get(CACHE_DEFERRED)
            or cache_map(old, 'raw_hash') != previous.get('input_fingerprint')
        ):
            # A completed MO generation can precede its advisory cache. Reject
            # every old cache tier, even if the source returned to the old bytes.
            self.interrupted = True
            self.recovery.update(set(previous['planned_shards']) - {ORPHAN})
        self.track_pending_mo = os.environ.get(ENV_LIVEHTML_MIHR) == '1'
        self.track_multidoc_mo = self.track_pending_mo and os.environ.get(ENV_MIHR_MULTIDOC) == '1'
        if self.previous_compilation:
            documents = self.state['pending']
            signatures = self.pending_mos(documents)
            expected = previous.get(PENDING_MO)
            if self.track_multidoc_mo and len(documents) <= mihr_document_limit():
                expected = expected if isinstance(expected, dict) else {}
                mismatches = {doc for doc in documents if signatures.get(doc) != expected.get(doc)}
            else:
                mismatches = set(signatures) if signatures and expected != signatures else set()
            if mismatches:
                self.interrupted = True
                self.recovery.update(mismatches)
        self.corrupt = corrupt
        self.prepared_state = None
        self.existing_slugs = None
        self.source_slugs = None
        self.planned = None
        self.mode = None
        self.mutations = {'created': set(), 'modified': set(), 'removed': set()}
        self.references = None
        self.collecting = False
        self.committed = None
        self.reused_recovery = False

    def pending_mo(self, document):
        path = self.cfg.shard_lc_dir / (document + '.mo')
        if path.is_symlink():
            raise RuntimeError(f'Linked compiler shard refused: {path}')
        try:
            if self.track_multidoc_mo:
                st = path.lstat()
                if path.resolve() != path or not stat.S_ISREG(st.st_mode):
                    raise RuntimeError(f'Invalid compiler shard refused: {path}')
                return _file_signature(st)
            return input_signature(path)
        except FileNotFoundError:
            return None

    def pending_mos(self, documents):
        if (not self.track_pending_mo or len(documents) > mihr_document_limit()
                or (len(documents) != 1 and not self.track_multidoc_mo)):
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
        return [{'identity': k, 'reference': p} for k,p in sorted(self.references)]

    def base(self):
        return dict(schema=SCHEMA, language=self.cfg.language,
                    **{SEARCH_ACK: self.search_ack},
                    **self.environment_pins,
                    input_signature=self.signature, render_status='not_tracked',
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
        durable_json(self.path, dict(self.base(), status='prepared', **retained,
                         **{pending.FIELD: self.prepared_state},
                         compilation_mode=mode, input_fingerprint=raw_hash,
                         affected_documents=sorted(self.planned - {ORPHAN}),
                         unconsumed_intent_documents=sorted(self.prepared_state['pending']),
                         reconciliation_required=True))

    def slug(self, target):
        try: rel = target.relative_to(self.cfg.shard_lc_dir)
        except ValueError: return None
        if rel.suffix != '.mo': return None
        slug = rel.with_suffix('').as_posix()
        if self.planned is None or slug not in self.planned:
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
            if (not self.interrupted and self.previous_search and self.old is not None
                    and self.previous_search == self.old.get(SEARCH_FINGERPRINT)
                    and self.search_entries == self.old.get(SEARCH_ENTRIES)):
                result[SEARCH_FINGERPRINT] = self.previous_search
            else:
                result[SEARCH_FINGERPRINT] = search_fingerprint(self.search_entries)
        return result

    def finish(self, cache, *, scoped_changes=None, recovery=None):
        self.check_input()
        if not isinstance(cache,dict) or not cache.get('raw_hash') or cache.get('version') != 4:
            raise RuntimeError('Compiler cache unavailable after successful compilation')
        if cache.get(INPUT) != self.signature:
            raise RuntimeError('Compiler cache does not acknowledge the observed PO input')
        if scoped_changes is None:
            old, new = cache_map(self.old,'old_map'), cache_map(cache,'old_map')
            changed = ([{'identity': k, 'before': old.get(k), 'after': new.get(k)}
                        for k in delta(old,new)] if self.old is not None else None)
            docs = document_delta(self.old, cache) if self.old is not None else None
        else:
            changed = scoped_changes
            docs = self.planned
        physical = set.union(*self.mutations.values()) - {ORPHAN}
        affected = (docs or set()) | physical | self.recovery
        if self.old is None and self.planned is not None:
            affected.update(self.planned - {ORPHAN})
        state = pending.complete(self.state, cache['raw_hash'], affected,
                                 prepared=self.prepared_state)
        rec = dict(self.base(), status='compiled', input_fingerprint=cache['raw_hash'],
                   **{pending.FIELD: state},
                   **{SEARCH_FINGERPRINT: cache.get(SEARCH_FINGERPRINT, cache['raw_hash'])},
                   semantic_fingerprint=cache['semantic_hash'], layout_fingerprint=cache['layout_hash'],
                   compilation_mode=self.mode or 'cache_hit',
                   semantic_baseline_known=self.old is not None,
                   changed_effective_translations=changed,
                   changed_effective_translation_count=None if changed is None else len(changed),
                   semantic_changed_documents=None if docs is None else sorted(docs),
                   effective_document_translations_changed=None if docs is None else bool(docs),
                   affected_documents=sorted(affected),
                   unconsumed_intent_documents=sorted(state['pending']),
                   mo_shards={k:sorted(v) for k,v in self.mutations.items()},
                   unresolved_source_references=write_unresolved(self.cfg, cache.get(UNRESOLVED, [])),
                   recovery_status='reconciled_interruption' if self.interrupted else ('baseline_unknown' if self.old is None else 'normal'),
                   reconciliation_required=bool(self.recovery or self.old is None))
        if self.track_pending_mo and self.fragment_base is not None and not self.interrupted:
            rec[pending.FRAGMENT_BASE] = self.fragment_base
        signatures = self.pending_mos(state['pending'])
        if signatures:
            rec[PENDING_MO] = signatures
        if recovery is not None:
            rec[RECOVERY_FORMAT] = recovery['version']
            rec[INCREMENTAL_RECOVERY] = recovery
        elif scoped_changes is not None:
            rec[CACHE_DEFERRED] = True
        durable_json(self.path, rec)
        retire_unresolved(self.cfg, {rec['unresolved_source_references']['record'], self.previous_unresolved} - {None})
        print('COMPILER_RECEIPT '+json.dumps({'path':str(self.path), 'language':self.cfg.language,
            'status':'compiled','input_fingerprint':rec['input_fingerprint'],
            'affected_document_count':len(affected), 'mutations':{k:len(v) for k,v in self.mutations.items()},
            'render_status':'not_tracked',
            'unresolved_io':{k: rec['unresolved_source_references'][k]
                             for k in ('serialized_bytes','read_bytes','written_bytes')}}, sort_keys=True), flush=True)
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
    encode = json.JSONEncoder(ensure_ascii=True, separators=(',', ':')).encode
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
