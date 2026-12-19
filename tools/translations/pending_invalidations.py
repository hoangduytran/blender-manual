"""Generation-safe render work in the existing per-language compiler receipt.

The receipt is the single durable record: preparation, compilation and
render acknowledgement each replace it atomically. No second PO baseline.
Compiler calls already hold the language lock. Render callers must hold the
same lock across the actual rendering and acknowledgement (see render_lock).
"""
from __future__ import annotations
from contextlib import contextmanager
from dataclasses import dataclass
from copy import deepcopy
import fcntl
import re
import time
import uuid

FIELD = 'invalidation_state'
FRAGMENT_BASE = 'mihr_fragment_base'
VERSION = 1


def _integer(v):
    return type(v) is int and v >= 0


def _slug(v):
    return (isinstance(v, str) and v != '__orphan__' and bool(v)
            and not v.startswith('/') and '\\' not in v and '\x00' not in v
            and all(x not in ('', '.', '..') for x in v.split('/')))


def _docs(values):
    result = set(values) - {'__orphan__'}
    if not all(_slug(x) for x in result):
        raise ValueError('Unsafe pending document slug')
    return result


def empty_state():
    return dict(schema=VERSION, epoch=uuid.uuid4().hex, sequence=0,
                compiled_generation=0, compiled_fingerprint=None,
                rendered_generation=0, rendered_fingerprint=None,
                pending={}, prepared_generation=None, observed_fingerprint=None)


def validate(state, status):
    if not isinstance(state, dict) or state.get('schema') != VERSION:
        raise ValueError('Missing or invalid pending schema')
    if not isinstance(state.get('epoch'), str) or not re.fullmatch('[0-9a-f]{32}', state['epoch']):
        raise ValueError('Invalid pending epoch')
    seq, compiled, rendered = (state.get(k) for k in ('sequence','compiled_generation','rendered_generation'))
    if not all(_integer(n) for n in (seq, compiled, rendered)) or not 0 <= rendered <= compiled <= seq:
        raise ValueError('Invalid generation order')
    prepared = state.get('prepared_generation')
    if status == 'prepared':
        if not _integer(prepared) or not compiled < prepared == seq:
            raise ValueError('Invalid prepared generation')
    elif status == 'compiled':
        if prepared is not None or compiled != seq:
            raise ValueError('Invalid compiled generation')
    else:
        raise ValueError('Invalid receipt status')
    for n, field in ((compiled,'compiled_fingerprint'),(rendered,'rendered_fingerprint')):
        value = state.get(field)
        if (n == 0 and value is not None) or (n > 0 and (not isinstance(value,str) or not value)):
            raise ValueError('Invalid generation fingerprint')
    if not isinstance(state.get('observed_fingerprint'),str) or not state['observed_fingerprint']:
        raise ValueError('Invalid observed fingerprint')
    if status == 'compiled' and state['observed_fingerprint'] != state['compiled_fingerprint']:
        raise ValueError('Observed/compiled fingerprint mismatch')
    pending = state.get('pending')
    if not isinstance(pending, dict) or any(not _slug(d) or not _integer(n) or not rendered < n <= seq for d,n in pending.items()):
        raise ValueError('Invalid pending document generations')
    return deepcopy(state)


def load(previous, baseline_docs=()):
    """Return state and whether damaged state needs full reconciliation.

    Schema-1 receipts from 02 had no rendering acknowledgement, so import
    all known baseline documents conservatively on that one-time migration.
    """
    if previous is not None and FIELD in previous:
        try:
            state = validate(previous[FIELD], previous['status'])
            if set(state['pending']) != set(previous['unconsumed_intent_documents']):
                raise ValueError('Pending/intent mismatch')
            if state['observed_fingerprint'] != previous['input_fingerprint']:
                raise ValueError('Pending/receipt fingerprint mismatch')
            return state, False
        except (ValueError, TypeError, KeyError):
            return empty_state(), True
    state = empty_state()
    if previous is not None:
        docs = _docs(set(baseline_docs) | set(previous.get('unconsumed_intent_documents', ())))
        if previous['status'] == 'prepared':
            docs |= _docs(previous.get('planned_shards', ()))
        # No trusted render watermark exists in schema 1. Keep all work in
        # the next generation; compilation will establish the fingerprint.
        state['pending'] = {d:1 for d in docs}
    return state, False


def prepare(state, fingerprint, docs):
    result = deepcopy(state)
    n = result['sequence'] + 1
    result.update(sequence=n, prepared_generation=n, observed_fingerprint=fingerprint)
    result['pending'].update({d:n for d in _docs(docs)})
    return result


def complete(state, fingerprint, affected, *, prepared=None):
    """Retain old intent; commit only actual new invalidations on success.

    A broad write plan is persisted before MO mutations. On uninterrupted
    success it is narrowed to actual affected documents. On restart, the
    prepared state is the prior state, so all potentially mutated docs survive.
    """
    result = deepcopy(state)
    changed = _docs(affected)
    if prepared is not None:
        n = prepared['sequence']
    elif (state['prepared_generation'] is not None or changed
          or state['compiled_fingerprint'] != fingerprint or not state['compiled_generation']):
        n = state['sequence'] + 1
    else:
        n = state['compiled_generation']
    # Migration may contain generation-1 work even though sequence was zero.
    if result['pending'] and max(result['pending'].values()) > n:
        raise RuntimeError('Pending generation exceeds compiled generation')
    result.update(sequence=n, compiled_generation=n, compiled_fingerprint=fingerprint,
                  prepared_generation=None, observed_fingerprint=fingerprint)
    result['pending'].update({d:n for d in changed})
    return validate(result, 'compiled')


@dataclass(frozen=True)
class RenderTicket:
    language: str
    epoch: str
    generation: int
    fingerprint: str
    documents: tuple[str, ...]


def _read(cfg):
    # Local import avoids a cycle: compiler_receipt owns atomic JSON I/O.
    from translations.compiler_receipt import receipt_path, read_previous
    previous, corrupt = read_previous(receipt_path(cfg), cfg.language)
    if corrupt or previous is None or previous.get('status') != 'compiled':
        raise RuntimeError('No completed compiler receipt; compile/reconcile before rendering')
    if FIELD not in previous:
        raise RuntimeError('Pending state not migrated; run compiler first')
    state, damaged = load(previous)
    if damaged:
        raise RuntimeError('Damaged pending state; run compiler reconciliation')
    return previous, state


@contextmanager
def render_lock(cfg):
    """Reuse compiler's existing per-language lock; hold across rendering.

    Stage 04 must call ticket_locked and acknowledge_locked inside this scope
    around Sphinx. It must not nest another acquisition of the same lock.
    """
    if cfg.language == 'en' or not re.fullmatch(r'[A-Za-z0-9_-]+',cfg.language):
        raise ValueError('Expected translated language')
    path = getattr(cfg, 'lock_path', cfg.cache_dir / (cfg.language+'.lock'))
    if path.is_symlink():
        raise RuntimeError('Linked language lock refused')
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a+b') as f:
        waiting = time.perf_counter()
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        waited = (time.perf_counter() - waiting) * 1000
        if waited >= 1:
            # Synchronization cost (owner 17:19 UTC measurement).
            print(f'Render lock {cfg.language} waited {waited:.1f} ms', flush=True)
        yield


def render_snapshot_locked(cfg, *, require_persisted_cache=False):
    """Read the compiler receipt and its validated ticket together under the language lock."""
    receipt, state = _read(cfg)
    if require_persisted_cache:
        from translations.compiler_receipt import CACHE_DEFERRED
        if receipt.get(CACHE_DEFERRED):
            raise RuntimeError('Compiled generation still needs its cache projection')
    token = RenderTicket(cfg.language, state['epoch'], state['compiled_generation'],
                         state['compiled_fingerprint'], tuple(sorted(state['pending'])))
    return receipt, token


def ticket_locked(cfg, *, require_persisted_cache=False):
    return render_snapshot_locked(cfg, require_persisted_cache=require_persisted_cache)[1]


def ticket(cfg, *, require_persisted_cache=False):
    with render_lock(cfg):
        return ticket_locked(cfg, require_persisted_cache=require_persisted_cache)


def acknowledge_locked(cfg, token, documents, *, success, fragment_base=None,
                       environment_pin=None, native_environment=False, partial=False):
    """A failed render acknowledges nothing; never erase newer generations.

    Caller must provide the exact successfully rendered ticket documents.
    The rendered watermark advances only after a complete successful ticket.
    Partial success can clear explicitly acknowledged old documents but does
    not assert that the complete generation rendered.

    An environment pin normally covers a state with nothing pending. With
    *partial* (per-document fallback, decision 3) it covers the eligible part
    of the current generation; the documents still pending are the refused
    ones of that generation, which native Sphinx renders next from this pin
    (and, after a restart, startup recovery does).
    """
    if success is not True:
        return False
    from translations.compiler_receipt import receipt_path, durable_json
    previous, state = _read(cfg)
    done = _docs(documents)
    if (token.language != cfg.language or token.epoch != state['epoch']
            or not _integer(token.generation) or token.generation < 1
            or token.generation > state['compiled_generation']
            or token.generation < state['rendered_generation']):
        raise RuntimeError('Stale or unrelated render ticket')
    if not done <= set(token.documents):
        raise ValueError('Acknowledgement outside render ticket')
    if token.generation == state['compiled_generation'] and token.fingerprint != state['compiled_fingerprint']:
        raise RuntimeError('Render ticket fingerprint mismatch')
    if environment_pin is not None and (token.generation != state['compiled_generation']
                                         or done != set(token.documents)
                                         or not done <= set(state['pending'])
                                         or (set(state['pending']) == done) == partial):
        # A complete pin leaves nothing pending; a partial one leaves the
        # refused documents of the same generation pending.
        raise RuntimeError('Git environment proof was superseded')
    for doc in done:
        if state['pending'].get(doc, token.generation+1) <= token.generation:
            del state['pending'][doc]
    if done == set(token.documents) and not any(n <= token.generation for n in state['pending'].values()):
        state['rendered_generation'] = token.generation
        state['rendered_fingerprint'] = token.fingerprint
    validate(state, 'compiled')
    previous[FIELD] = state
    previous['unconsumed_intent_documents'] = sorted(state['pending'])
    if fragment_base is not None and not state['pending']:
        previous[FRAGMENT_BASE] = fragment_base
    else:
        previous.pop(FRAGMENT_BASE, None)
    from translations.environment_authority import PIN_COMPLETE, PIN_PARTIAL, RECEIPT_PIN
    if environment_pin is not None:
        previous[RECEIPT_PIN] = dict(environment_pin, kind=PIN_PARTIAL, pending=sorted(state['pending'])) \
            if partial else dict(environment_pin, kind=PIN_COMPLETE)
    elif native_environment and done == set(token.documents) and not state['pending']:
        previous.pop(RECEIPT_PIN, None)
    durable_json(receipt_path(cfg), previous)
    return True


def edit_pin_base_locked(cfg, token, parent):
    """Check that an English edit may be pinned: the receipt, its base and its earlier sources (lock held).

    *token* must be the acknowledged generation with nothing pending, and
    the receipt must still name *parent*, the pin the edit's environment
    was recovered from (``None``: the native environment, whose completed
    pin is then the base). Raises otherwise.
    """
    from translations import environment_authority as authority

    previous, state = _read(cfg)
    if (token.language != cfg.language or token.epoch != state['epoch'] or token.documents
            or state['pending'] or token.generation != state['compiled_generation']
            or token.generation != state['rendered_generation']
            or token.fingerprint != state['compiled_fingerprint']
            or token.fingerprint != state['rendered_fingerprint']):
        raise RuntimeError('An edit pin needs the acknowledged generation with nothing pending')
    current = authority.receipt_pin(previous)
    if not authority.same_pin(current, parent) or (current is not None and current.get('kind') not in (
            authority.PIN_COMPLETE, authority.PIN_EDIT)):
        raise RuntimeError('The environment pin changed since the edit started')
    if current is None:
        base = authority.completed_pin(previous)
        if base is None:
            raise RuntimeError('An edit of the native environment needs its completed pin')
        return previous, base, {}
    if current.get('kind') == authority.PIN_EDIT:
        return previous, current['base'], current['sources']
    return previous, dict(current, kind=authority.PIN_COMPLETE), {}


def record_edit_pin_locked(cfg, token, parent, pin, sources):
    """Record an English edit's environment commit for the acknowledged generation (lock held).

    ENGLISH-RST §6h-4 (T2). An English edit keeps the compiler generation
    and leaves nothing pending, so it is not an acknowledgement: *pin*
    (``make_pin`` of the commit) is recorded as an edit pin under the
    conditions of :func:`edit_pin_base_locked`. *sources* maps each edited
    page to its source versions as published. Edits accumulate their
    sources over one base; a catalogue generation replaces the edit pin
    with a complete one.

    The fragment base names the environment before the edit, so the next
    catalogue generation renders natively and records a new one.
    """
    from translations.compiler_receipt import durable_json, receipt_path
    from translations import environment_authority as authority

    previous, base, earlier = edit_pin_base_locked(cfg, token, parent)
    if not sources or not all(isinstance(versions, dict) and versions for versions in sources.values()):
        raise ValueError('An edit pin needs the source versions of its pages')
    previous[authority.RECEIPT_PIN] = dict(pin, kind=authority.PIN_EDIT, sources={**earlier, **sources}, base=base)
    previous.pop(FRAGMENT_BASE, None)
    authority.receipt_pin(previous)  # the record it writes must read back as valid
    durable_json(receipt_path(cfg), previous)
    return previous[authority.RECEIPT_PIN]


def reopen_locked(cfg, documents):
    """Make *documents* pending again at the compiled generation (the caller holds :func:`render_lock`).

    Used when recovery falls back to an environment older than their
    acknowledgement: their published pages were rendered against an
    environment that is no longer the one recovery continues from, so
    native Sphinx renders them again. Pending work is only ever added here.
    """
    from translations.compiler_receipt import durable_json, receipt_path

    previous, state = _read(cfg)
    added = _docs(documents) - set(state['pending'])
    if not added:
        return set()
    state['pending'].update(dict.fromkeys(added, state['compiled_generation']))
    previous[FIELD] = validate(state, 'compiled')
    previous['unconsumed_intent_documents'] = sorted(state['pending'])
    previous.pop(FRAGMENT_BASE, None)
    durable_json(receipt_path(cfg), previous)
    return added


def acknowledge(cfg, token, documents, *, success, native_environment=False):
    with render_lock(cfg):
        return acknowledge_locked(cfg, token, documents, success=success, native_environment=native_environment)
