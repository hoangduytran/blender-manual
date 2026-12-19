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
import os
import re
import time
import uuid

from common import durability
from common.durability import OPEN_FILE_MODE
from common.constants import DEFAULT_LANGUAGE, LOCK_SUFFIX, MS_PER_SECOND
from translations.compiler_keys import ORPHAN, PendingStateKey as Key, ReceiptField, ReceiptStatus
from translations.mihr_keys import PinKey

FIELD = 'invalidation_state'
FRAGMENT_BASE = 'mihr_fragment_base'
VERSION = 1
_SLUG_SEPARATOR = '/'
_UNSAFE_SLUG_CHARACTERS = ('\\', '\x00')
_UNSAFE_SLUG_SEGMENTS = frozenset({'', '.', '..'})
_EPOCH_PATTERN = re.compile('[0-9a-f]{32}')
_LANGUAGE_PATTERN = re.compile(r'[A-Za-z0-9_-]+')
_LOCK_PATH_ATTRIBUTE = 'lock_path'
# Lock waits at least this long (ms) are logged (owner 17:19 UTC measurement).
_LOGGED_LOCK_WAIT_MS = 1
# A schema-1 receipt's documents are imported as pending in this generation.
_MIGRATED_GENERATION = 1


def _integer(v):
    return type(v) is int and v >= 0


def _slug(v):
    if not isinstance(v, str) or v == ORPHAN or not v:
        return False
    is_absolute = v.startswith(_SLUG_SEPARATOR)
    has_unsafe_character = any(character in v for character in _UNSAFE_SLUG_CHARACTERS)
    has_unsafe_segment = any(x in _UNSAFE_SLUG_SEGMENTS for x in v.split(_SLUG_SEPARATOR))
    return not (is_absolute or has_unsafe_character or has_unsafe_segment)


def _docs(values):
    result = set(values) - {ORPHAN}
    if not all(_slug(x) for x in result):
        raise ValueError('Unsafe pending document slug')
    return result


def empty_state():
    return {Key.SCHEMA.value: VERSION, Key.EPOCH.value: uuid.uuid4().hex, Key.SEQUENCE.value: 0,
            Key.COMPILED_GENERATION.value: 0, Key.COMPILED_FINGERPRINT.value: None,
            Key.RENDERED_GENERATION.value: 0, Key.RENDERED_FINGERPRINT.value: None,
            Key.PENDING.value: {}, Key.PREPARED_GENERATION.value: None, Key.OBSERVED_FINGERPRINT.value: None}


def _valid_fingerprint(generation, value) -> bool:
    """No fingerprint before the first generation; a non-empty one after it."""
    if generation == 0:
        return value is None
    return isinstance(value, str) and bool(value)


def _validate_generations(state, status):
    """The sequence, compiled, rendered and prepared generations are in order for *status*."""
    seq, compiled, rendered = (state.get(k) for k in (Key.SEQUENCE, Key.COMPILED_GENERATION, Key.RENDERED_GENERATION))
    are_counters = all(_integer(n) for n in (seq, compiled, rendered))
    if not are_counters or not 0 <= rendered <= compiled <= seq:
        raise ValueError('Invalid generation order')
    prepared = state.get(Key.PREPARED_GENERATION)
    if status == ReceiptStatus.PREPARED:
        is_next_prepared = _integer(prepared) and compiled < prepared == seq
        if not is_next_prepared:
            raise ValueError('Invalid prepared generation')
    elif status == ReceiptStatus.COMPILED:
        if prepared is not None or compiled != seq:
            raise ValueError('Invalid compiled generation')
    else:
        raise ValueError('Invalid receipt status')
    return seq, compiled, rendered


def _valid_pending(pending, rendered, seq) -> bool:
    """Every pending document is a safe slug awaiting a generation after the rendered one."""
    if not isinstance(pending, dict):
        return False
    return all(_slug(d) and _integer(n) and rendered < n <= seq for d, n in pending.items())


def validate(state, status):
    if not isinstance(state, dict) or state.get(Key.SCHEMA) != VERSION:
        raise ValueError('Missing or invalid pending schema')
    epoch = state.get(Key.EPOCH)
    if not isinstance(epoch, str) or not _EPOCH_PATTERN.fullmatch(epoch):
        raise ValueError('Invalid pending epoch')
    seq, compiled, rendered = _validate_generations(state, status)
    for n, field in ((compiled, Key.COMPILED_FINGERPRINT), (rendered, Key.RENDERED_FINGERPRINT)):
        if not _valid_fingerprint(n, state.get(field)):
            raise ValueError('Invalid generation fingerprint')
    observed = state.get(Key.OBSERVED_FINGERPRINT)
    if not isinstance(observed, str) or not observed:
        raise ValueError('Invalid observed fingerprint')
    if status == ReceiptStatus.COMPILED and observed != state[Key.COMPILED_FINGERPRINT]:
        raise ValueError('Observed/compiled fingerprint mismatch')
    if not _valid_pending(state.get(Key.PENDING), rendered, seq):
        raise ValueError('Invalid pending document generations')
    return deepcopy(state)


def load(previous, baseline_docs=()):
    """Return state and whether damaged state needs full reconciliation.

    Schema-1 receipts from 02 had no rendering acknowledgement, so import
    all known baseline documents conservatively on that one-time migration.
    """
    if previous is not None and FIELD in previous:
        try:
            state = validate(previous[FIELD], previous[ReceiptField.STATUS])
            if set(state[Key.PENDING]) != set(previous[ReceiptField.UNCONSUMED_INTENT_DOCUMENTS]):
                raise ValueError('Pending/intent mismatch')
            if state[Key.OBSERVED_FINGERPRINT] != previous[ReceiptField.INPUT_FINGERPRINT]:
                raise ValueError('Pending/receipt fingerprint mismatch')
            return state, False
        except (ValueError, TypeError, KeyError):
            return empty_state(), True
    state = empty_state()
    if previous is not None:
        docs = _docs(set(baseline_docs) | set(previous.get(ReceiptField.UNCONSUMED_INTENT_DOCUMENTS, ())))
        if previous[ReceiptField.STATUS] == ReceiptStatus.PREPARED:
            docs |= _docs(previous.get(ReceiptField.PLANNED_SHARDS, ()))
        # No trusted render watermark exists in schema 1. Keep all work in
        # the next generation; compilation will establish the fingerprint.
        state[Key.PENDING.value] = dict.fromkeys(docs, _MIGRATED_GENERATION)
    return state, False


def prepare(state, fingerprint, docs):
    result = deepcopy(state)
    n = result[Key.SEQUENCE] + 1
    result.update({Key.SEQUENCE.value: n, Key.PREPARED_GENERATION.value: n,
                   Key.OBSERVED_FINGERPRINT.value: fingerprint})
    result[Key.PENDING].update(dict.fromkeys(_docs(docs), n))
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
        n = prepared[Key.SEQUENCE]
    elif _needs_new_generation(state, fingerprint, changed):
        n = state[Key.SEQUENCE] + 1
    else:
        n = state[Key.COMPILED_GENERATION]
    # Migration may contain generation-1 work even though sequence was zero.
    pending = result[Key.PENDING]
    if pending and max(pending.values()) > n:
        raise RuntimeError('Pending generation exceeds compiled generation')
    result.update({Key.SEQUENCE.value: n, Key.COMPILED_GENERATION.value: n, Key.COMPILED_FINGERPRINT.value: fingerprint,
                   Key.PREPARED_GENERATION.value: None, Key.OBSERVED_FINGERPRINT.value: fingerprint})
    pending.update(dict.fromkeys(changed, n))
    return validate(result, ReceiptStatus.COMPILED)


def _needs_new_generation(state, fingerprint, changed) -> bool:
    """Whether a compilation starts a new generation instead of confirming the compiled one."""
    was_prepared = state[Key.PREPARED_GENERATION] is not None
    catalogue_changed = state[Key.COMPILED_FINGERPRINT] != fingerprint
    never_compiled = not state[Key.COMPILED_GENERATION]
    return was_prepared or bool(changed) or catalogue_changed or never_compiled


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
    if corrupt or previous is None or previous.get(ReceiptField.STATUS) != ReceiptStatus.COMPILED:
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
    is_translated = cfg.language != DEFAULT_LANGUAGE and _LANGUAGE_PATTERN.fullmatch(cfg.language)
    if not is_translated:
        raise ValueError('Expected translated language')
    path = getattr(cfg, _LOCK_PATH_ATTRIBUTE, cfg.cache_dir / (cfg.language + LOCK_SUFFIX))
    if path.is_symlink():
        raise RuntimeError('Linked language lock refused')
    path.parent.mkdir(parents=True, exist_ok=True)
    # O_NOFOLLOW: a link created after the check above is refused too.
    with os.fdopen(os.open(path, os.O_CREAT | os.O_RDWR | os.O_APPEND | os.O_NOFOLLOW, OPEN_FILE_MODE), 'a+b') as f:
        waiting = time.perf_counter()
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        waited = (time.perf_counter() - waiting) * MS_PER_SECOND
        if waited >= _LOGGED_LOCK_WAIT_MS:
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
    token = RenderTicket(cfg.language, state[Key.EPOCH], state[Key.COMPILED_GENERATION],
                         state[Key.COMPILED_FINGERPRINT], tuple(sorted(state[Key.PENDING])))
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
    from translations.compiler_receipt import receipt_path
    previous, state = _read(cfg)
    done = _docs(documents)
    if not _ticket_current(token, cfg, state):
        raise RuntimeError('Stale or unrelated render ticket')
    if not done <= set(token.documents):
        raise ValueError('Acknowledgement outside render ticket')
    is_compiled_generation = token.generation == state[Key.COMPILED_GENERATION]
    if is_compiled_generation and token.fingerprint != state[Key.COMPILED_FINGERPRINT]:
        raise RuntimeError('Render ticket fingerprint mismatch')
    pending = state[Key.PENDING]
    if environment_pin is not None and not _pin_covers(token, state, done, partial=partial):
        raise RuntimeError('Git environment proof was superseded')
    for doc in done:
        if pending.get(doc, token.generation + 1) <= token.generation:
            del pending[doc]
    rendered_whole_ticket = done == set(token.documents)
    has_older_pending = any(n <= token.generation for n in pending.values())
    if rendered_whole_ticket and not has_older_pending:
        state[Key.RENDERED_GENERATION.value] = token.generation
        state[Key.RENDERED_FINGERPRINT.value] = token.fingerprint
    validate(state, ReceiptStatus.COMPILED)
    previous[FIELD] = state
    previous[ReceiptField.UNCONSUMED_INTENT_DOCUMENTS.value] = sorted(pending)
    if fragment_base is not None and not pending:
        previous[FRAGMENT_BASE] = fragment_base
    else:
        previous.pop(FRAGMENT_BASE, None)
    from translations.environment_authority import PIN_COMPLETE, PIN_PARTIAL, RECEIPT_PIN
    if environment_pin is not None:
        previous[RECEIPT_PIN] = (
            {**environment_pin, PinKey.KIND.value: PIN_PARTIAL, PinKey.PENDING.value: sorted(pending)} if partial
            else {**environment_pin, PinKey.KIND.value: PIN_COMPLETE})
    elif native_environment and rendered_whole_ticket and not pending:
        previous.pop(RECEIPT_PIN, None)
    durability.durable_json(receipt_path(cfg), previous)
    return True


def _ticket_current(token, cfg, state) -> bool:
    """Whether *token* names this language's epoch at a generation between the rendered and the compiled one."""
    is_same_language = token.language == cfg.language and token.epoch == state[Key.EPOCH]
    if not is_same_language:
        return False
    is_generation = _integer(token.generation) and token.generation >= 1
    if not is_generation:
        return False
    return state[Key.RENDERED_GENERATION] <= token.generation <= state[Key.COMPILED_GENERATION]


def _pin_covers(token, state, done, *, partial) -> bool:
    """Whether an environment pin covers this acknowledgement.

    A complete pin leaves nothing pending; a partial one leaves the refused
    documents of the same generation pending.
    """
    pending = set(state[Key.PENDING])
    is_compiled_ticket = token.generation == state[Key.COMPILED_GENERATION] and done == set(token.documents)
    if not is_compiled_ticket or not done <= pending:
        return False
    leaves_nothing_pending = pending == done
    return leaves_nothing_pending != partial


def edit_pin_base_locked(cfg, token, parent):
    """Check that an English edit may be pinned: the receipt, its base and its earlier sources (lock held).

    *token* must be the acknowledged generation with nothing pending, and
    the receipt must still name *parent*, the pin the edit's environment
    was recovered from (``None``: the native environment, whose completed
    pin is then the base). Raises otherwise.
    """
    from translations import environment_authority as authority

    previous, state = _read(cfg)
    if not _is_settled_acknowledgement(token, cfg, state):
        raise RuntimeError('An edit pin needs the acknowledged generation with nothing pending')
    current = authority.receipt_pin(previous)
    is_edit_base_kind = current is None or current.get(PinKey.KIND) in (authority.PIN_COMPLETE, authority.PIN_EDIT)
    if not authority.same_pin(current, parent) or not is_edit_base_kind:
        raise RuntimeError('The environment pin changed since the edit started')
    if current is None:
        base = authority.completed_pin(previous)
        if base is None:
            raise RuntimeError('An edit of the native environment needs its completed pin')
        return previous, base, {}
    if current.get(PinKey.KIND) == authority.PIN_EDIT:
        return previous, current[PinKey.BASE], current[PinKey.SOURCES]
    return previous, {**current, PinKey.KIND.value: authority.PIN_COMPLETE}, {}


def _is_settled_acknowledgement(token, cfg, state) -> bool:
    """Whether *token* is the acknowledged generation of this epoch with nothing pending."""
    is_same_language = token.language == cfg.language and token.epoch == state[Key.EPOCH]
    has_nothing_pending = not token.documents and not state[Key.PENDING]
    is_rendered_generation = (token.generation == state[Key.COMPILED_GENERATION]
                              and token.generation == state[Key.RENDERED_GENERATION])
    is_rendered_fingerprint = (token.fingerprint == state[Key.COMPILED_FINGERPRINT]
                               and token.fingerprint == state[Key.RENDERED_FINGERPRINT])
    return is_same_language and has_nothing_pending and is_rendered_generation and is_rendered_fingerprint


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
    from translations.compiler_receipt import receipt_path
    from translations import environment_authority as authority

    previous, base, earlier = edit_pin_base_locked(cfg, token, parent)
    has_page_versions = bool(sources) and all(isinstance(versions, dict) and versions for versions in sources.values())
    if not has_page_versions:
        raise ValueError('An edit pin needs the source versions of its pages')
    previous[authority.RECEIPT_PIN] = {**pin, PinKey.KIND.value: authority.PIN_EDIT,
                                       PinKey.SOURCES.value: {**earlier, **sources}, PinKey.BASE.value: base}
    previous.pop(FRAGMENT_BASE, None)
    authority.receipt_pin(previous)  # the record it writes must read back as valid
    durability.durable_json(receipt_path(cfg), previous)
    return previous[authority.RECEIPT_PIN]


def reopen_locked(cfg, documents):
    """Make *documents* pending again at the compiled generation (the caller holds :func:`render_lock`).

    Used when recovery falls back to an environment older than their
    acknowledgement: their published pages were rendered against an
    environment that is no longer the one recovery continues from, so
    native Sphinx renders them again. Pending work is only ever added here.
    """
    from translations.compiler_receipt import receipt_path

    previous, state = _read(cfg)
    added = _docs(documents) - set(state[Key.PENDING])
    if not added:
        return set()
    state[Key.PENDING].update(dict.fromkeys(added, state[Key.COMPILED_GENERATION]))
    previous[FIELD] = validate(state, ReceiptStatus.COMPILED)
    previous[ReceiptField.UNCONSUMED_INTENT_DOCUMENTS.value] = sorted(state[Key.PENDING])
    previous.pop(FRAGMENT_BASE, None)
    durability.durable_json(receipt_path(cfg), previous)
    return added


def acknowledge(cfg, token, documents, *, success, native_environment=False):
    with render_lock(cfg):
        return acknowledge_locked(cfg, token, documents, success=success, native_environment=native_environment)
