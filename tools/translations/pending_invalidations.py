"""Generation-safe render work in the existing per-language compiler receipt.

The receipt is the single durable record: preparation, compilation and
render acknowledgement each replace it atomically. No second PO baseline.
Compiler calls already hold the language lock. Render callers must hold the
same lock across the actual rendering and acknowledgement (see render_lock).

This module owns that lock and the render-side receipt rewrite. The pending
state itself (schema, validation, every transition) is compiler_receipt's
pending-state model (CP8 C5d).
"""
from __future__ import annotations
from contextlib import contextmanager
from dataclasses import dataclass
import fcntl
import os
import re
import time

from common import durability
from common.durability import OPEN_FILE_MODE
from common.constants import DEFAULT_LANGUAGE, LOCK_SUFFIX, MS_PER_SECOND
from translations.compiler_keys import (
    PIN_COMPLETE, PIN_PARTIAL, RECEIPT_PIN, PendingStateKey as Key, ReceiptField, ReceiptStatus)
from translations.compiler_receipt import (
    CACHE_DEFERRED, acknowledge_pending, load_pending, read_previous, receipt_path, reopen_pending)
from translations.mihr_keys import PinKey

_LANGUAGE_PATTERN = re.compile(r'[A-Za-z0-9_-]+')
_LOCK_PATH_ATTRIBUTE = 'lock_path'
# Lock waits at least this long (ms) are logged (owner 17:19 UTC measurement).
_LOGGED_LOCK_WAIT_MS = 1


@dataclass(frozen=True)
class RenderTicket:
    language: str
    epoch: str
    generation: int
    fingerprint: str
    documents: tuple[str, ...]


def _read(cfg):
    previous, corrupt = read_previous(receipt_path(cfg), cfg.language)
    if corrupt or previous is None or previous.get(ReceiptField.STATUS) != ReceiptStatus.COMPILED:
        raise RuntimeError('No completed compiler receipt; compile/reconcile before rendering')
    if ReceiptField.INVALIDATION_STATE not in previous:
        raise RuntimeError('Pending state not migrated; run compiler first')
    state, damaged = load_pending(previous)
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
    previous, state = _read(cfg)
    state, rendered_whole_ticket = acknowledge_pending(state, token, cfg.language, documents,
                                                       pinned=environment_pin is not None, partial=partial)
    pending = state[Key.PENDING]
    previous[ReceiptField.INVALIDATION_STATE.value] = state
    previous[ReceiptField.UNCONSUMED_INTENT_DOCUMENTS.value] = sorted(pending)
    if fragment_base is not None and not pending:
        previous[ReceiptField.MIHR_FRAGMENT_BASE.value] = fragment_base
    else:
        previous.pop(ReceiptField.MIHR_FRAGMENT_BASE, None)
    if environment_pin is not None:
        previous[RECEIPT_PIN] = (
            {**environment_pin, PinKey.KIND.value: PIN_PARTIAL, PinKey.PENDING.value: sorted(pending)} if partial
            else {**environment_pin, PinKey.KIND.value: PIN_COMPLETE})
    elif native_environment and rendered_whole_ticket and not pending:
        previous.pop(RECEIPT_PIN, None)
    durability.durable_json(receipt_path(cfg), previous)
    return True


def reopen_locked(cfg, documents):
    """Make *documents* pending again at the compiled generation (the caller holds :func:`render_lock`).

    Used when recovery falls back to an environment older than their
    acknowledgement: their published pages were rendered against an
    environment that is no longer the one recovery continues from, so
    native Sphinx renders them again. Pending work is only ever added here.
    """
    previous, state = _read(cfg)
    added, state = reopen_pending(state, documents)
    if not added:
        return set()
    previous[ReceiptField.INVALIDATION_STATE.value] = state
    previous[ReceiptField.UNCONSUMED_INTENT_DOCUMENTS.value] = sorted(state[Key.PENDING])
    previous.pop(ReceiptField.MIHR_FRAGMENT_BASE, None)
    durability.durable_json(receipt_path(cfg), previous)
    return added


def acknowledge(cfg, token, documents, *, success, native_environment=False):
    with render_lock(cfg):
        return acknowledge_locked(cfg, token, documents, success=success, native_environment=native_environment)
