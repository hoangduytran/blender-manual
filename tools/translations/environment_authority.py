"""Receipt-pinned environment selection and the managed native Sphinx boundary."""

import json
import os
from pathlib import Path
import sys
import time

from common import durability
from common.durability import durable_version, file_version
from common.constants import ENVIRONMENT_PICKLE, MS_PER_SECOND
from translations.compiler_keys import (
    PIN_COMPLETE, PIN_EDIT, PIN_PARTIAL, RECEIPT_COMPLETED, RECEIPT_PIN, PendingStateKey)
from translations.environment_git import EnvironmentGit, for_language
from translations.mihr_keys import CompilerKey, PinKey
from translations.private_git import fsync_path


GUARD_FILE = '.mihr-environment-git'
# The contents of the guard file.
_GUARD_SCHEMA = {'schema': 1}
NATIVE_SEED = 'BF_MIHR_GIT_NATIVE_SEED'
# Attribute of the Sphinx application on which guard_sphinx records why the
# recovery seed was not used (read by render_acknowledgement.stop_if_seed_discarded).
SEED_DISCARD_REASON_ATTR = '_mihr_seed_discard_reason'
# The fields that name a pin's commit for one compiler generation.
_PIN_IDENTITY = (PinKey.PARENT, PinKey.REVISION, PinKey.COMPILER)


def _identity(epoch, generation, fingerprint) -> dict:
    """A compiler generation identity, as pins and environment commits record it."""
    return {CompilerKey.EPOCH.value: epoch, CompilerKey.GENERATION.value: generation,
            CompilerKey.FINGERPRINT.value: fingerprint}


def _names_commit(pin) -> bool:
    """Whether *pin* names a parent repository and a revision as strings."""
    return isinstance(pin.get(PinKey.REVISION), str) and isinstance(pin.get(PinKey.PARENT), str)


def compiler_identity(ticket):
    return _identity(ticket.epoch, ticket.generation, ticket.fingerprint)


def make_pin(store, revision, ticket):
    return {PinKey.PARENT.value: str(store.parent), PinKey.REVISION.value: revision,
            PinKey.COMPILER.value: compiler_identity(ticket)}


def store_for_pin(cfg, pin):
    return EnvironmentGit(Path(pin[PinKey.PARENT]), cfg.build.project_root, cfg.build.build_root, cfg.language)


def receipt_pin(receipt):
    if not receipt or RECEIPT_PIN not in receipt:
        return None
    from translations.pending_invalidations import FIELD

    pin = receipt[RECEIPT_PIN]
    rendered = receipt[FIELD]
    if not isinstance(pin, dict) or not _names_commit(pin):
        raise ValueError('Invalid environment pin')
    # A pin without a kind predates partial pins: it is a complete one.
    kind = pin.get(PinKey.KIND, PIN_COMPLETE)
    if kind == PIN_COMPLETE:
        valid = pin.get(PinKey.COMPILER) == rendered_identity(rendered)
    elif kind == PIN_PARTIAL:
        valid = _partial_pin_valid(pin, rendered)
    elif kind == PIN_EDIT:
        valid = _edit_pin_valid(pin, rendered)
        if valid:
            EnvironmentGit._oid(pin[PinKey.BASE][PinKey.REVISION])
    else:
        valid = False
    if not valid:
        raise ValueError(f'The {kind} environment pin does not identify the acknowledged generation')
    EnvironmentGit._oid(pin[PinKey.REVISION])
    return pin


def _partial_pin_valid(pin, rendered) -> bool:
    """A partial pin: the eligible part of the compiled generation (per-document fallback).

    Valid only while exactly its refused documents are pending, and only for
    the source versions it was rendered from (checked by prepare_native,
    which can read the sources).
    """
    compiled = _identity(rendered[PendingStateKey.EPOCH], rendered[PendingStateKey.COMPILED_GENERATION],
                         rendered[PendingStateKey.COMPILED_FINGERPRINT])
    if pin.get(PinKey.COMPILER) != compiled:
        return False
    pending = rendered[PendingStateKey.PENDING]
    names_pending = bool(pending) and pin.get(PinKey.PENDING) == sorted(pending)
    return names_pending and isinstance(pin.get(PinKey.SOURCES), dict)


def _edit_pin_valid(pin, rendered) -> bool:
    """An edit pin: as a complete pin, it stays valid while a later catalogue generation is pending.

    (Review of e485d97a: native Sphinx renders that generation from it.)
    """
    identity = rendered_identity(rendered)
    base = pin.get(PinKey.BASE)
    if pin.get(PinKey.COMPILER) != identity:
        return False
    has_sources = isinstance(pin.get(PinKey.SOURCES), dict) and bool(pin[PinKey.SOURCES])
    if not has_sources or not isinstance(base, dict):
        return False
    is_complete_base = base.get(PinKey.KIND) == PIN_COMPLETE and base.get(PinKey.COMPILER) == identity
    return is_complete_base and _names_commit(base)


def same_pin(first, second):
    """Whether two pins name the same commit for the same compiler generation (kind and scope aside)."""
    if first is None or second is None:
        return first is second
    return all(first.get(key) == second.get(key) for key in _PIN_IDENTITY)


def rendered_identity(rendered):
    return _identity(rendered[PendingStateKey.EPOCH], rendered[PendingStateKey.RENDERED_GENERATION],
                     rendered[PendingStateKey.RENDERED_FINGERPRINT])


def completed_pin(receipt):
    """The last completed environment, if it names the rendered generation; ``None`` otherwise."""
    from translations.pending_invalidations import FIELD

    pin = (receipt or {}).get(RECEIPT_COMPLETED)
    is_complete_pin = isinstance(pin, dict) and pin.get(PinKey.KIND) == PIN_COMPLETE
    if not is_complete_pin or pin.get(PinKey.COMPILER) != rendered_identity(receipt[FIELD]):
        return None
    has_native_signature = isinstance(pin.get(PinKey.NATIVE_SIGNATURE), list)
    if not _names_commit(pin) or not has_native_signature:
        return None
    EnvironmentGit._oid(pin[PinKey.REVISION])
    return pin


def record_completed(cfg, store, revision):
    """After a complete native render, record its Git commit as the completed pin.

    *revision* is the commit ``EnvironmentGit.bootstrap`` returned for the
    native pickle just acknowledged; it is retained under a pin ref so that
    retention keeps it. Nothing is recorded while documents are pending: the
    pickle would then not be the rendered generation's.
    """
    from translations.compiler_receipt import read_previous, receipt_path
    from translations.pending_invalidations import FIELD, render_lock

    with render_lock(cfg):
        receipt, corrupt = read_previous(receipt_path(cfg), cfg.language)
        if corrupt or not receipt or receipt[FIELD][PendingStateKey.PENDING] or RECEIPT_PIN in receipt:
            return None
        signature = store.retain_revision(revision)
        pin = {PinKey.KIND.value: PIN_COMPLETE, PinKey.PARENT.value: str(store.parent),
               PinKey.REVISION.value: revision, PinKey.COMPILER.value: rendered_identity(receipt[FIELD]),
               PinKey.NATIVE_SIGNATURE.value: signature}
        if receipt.get(RECEIPT_COMPLETED) != pin:
            receipt[RECEIPT_COMPLETED] = pin
            durability.durable_json(receipt_path(cfg), receipt)
        return pin


def protected_revisions(cfg):
    """Commits retention must keep for this language: the receipt pin and the completed pin."""
    from translations.compiler_receipt import read_previous, receipt_path

    receipt, corrupt = read_previous(receipt_path(cfg), cfg.language)
    if corrupt or not receipt:
        return set()
    revisions = set()
    for read in (receipt_pin, completed_pin):
        try:
            pin = read(receipt)
        except (KeyError, ValueError):
            continue
        if pin is not None:
            revisions.add(pin[PinKey.REVISION])
            if pin.get(PinKey.KIND) == PIN_EDIT:
                revisions.add(pin[PinKey.BASE][PinKey.REVISION])
    return revisions


def read_pin(cfg):
    from translations.compiler_receipt import read_previous, receipt_path

    previous, _ = read_previous(receipt_path(cfg), cfg.language)
    return receipt_pin(previous)


def edit_pin_base_locked(cfg, token, parent):
    """Check that an English edit may be pinned: the receipt, its base and its earlier sources (lock held).

    *token* must be the acknowledged generation with nothing pending, and
    the receipt must still name *parent*, the pin the edit's environment
    was recovered from (``None``: the native environment, whose completed
    pin is then the base). Raises otherwise.

    Returns:
        ``(receipt, base, earlier)``: the receipt as read, the pin the edit
        is committed over, and the sources of the edits already pinned over
        that base (``{}`` for the first edit).

    Lock: the caller holds the language's render lock
    (``pending_invalidations.render_lock``) and keeps it until the pin is
    recorded (:func:`record_edit_pin_locked`), so the receipt checked here is
    the one written there. The receipt and its validated pending state are
    read through ``pending_invalidations.render_snapshot_locked``, which owns
    that read; nothing is written.
    """
    from translations.pending_invalidations import FIELD, render_snapshot_locked

    previous, _ = render_snapshot_locked(cfg)
    state = previous[FIELD]
    if not _is_settled_acknowledgement(token, cfg, state):
        raise RuntimeError('An edit pin needs the acknowledged generation with nothing pending')
    current = receipt_pin(previous)
    is_edit_base_kind = current is None or current.get(PinKey.KIND) in (PIN_COMPLETE, PIN_EDIT)
    if not same_pin(current, parent) or not is_edit_base_kind:
        raise RuntimeError('The environment pin changed since the edit started')
    if current is None:
        base = completed_pin(previous)
        if base is None:
            raise RuntimeError('An edit of the native environment needs its completed pin')
        return previous, base, {}
    if current.get(PinKey.KIND) == PIN_EDIT:
        return previous, current[PinKey.BASE], current[PinKey.SOURCES]
    return previous, {**current, PinKey.KIND.value: PIN_COMPLETE}, {}


def _is_settled_acknowledgement(token, cfg, state) -> bool:
    """Whether *token* is the acknowledged generation of this epoch with nothing pending.

    *state* is the receipt's validated pending state (``pending_invalidations.FIELD``).
    """
    is_same_language = token.language == cfg.language and token.epoch == state[PendingStateKey.EPOCH]
    has_nothing_pending = not token.documents and not state[PendingStateKey.PENDING]
    is_rendered_generation = (token.generation == state[PendingStateKey.COMPILED_GENERATION]
                              and token.generation == state[PendingStateKey.RENDERED_GENERATION])
    is_rendered_fingerprint = (token.fingerprint == state[PendingStateKey.COMPILED_FINGERPRINT]
                               and token.fingerprint == state[PendingStateKey.RENDERED_FINGERPRINT])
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

    Returns:
        The edit pin as recorded in the receipt.

    Lock: the caller holds the language's render lock
    (``pending_invalidations.render_lock``) from :func:`edit_pin_base_locked`
    to this call. The receipt is rewritten whole with
    ``common.durability.durable_json``, as :func:`record_completed` does, so a
    crash leaves either the old receipt or the new one.
    """
    from translations.compiler_receipt import receipt_path
    from translations.pending_invalidations import FRAGMENT_BASE

    previous, base, earlier = edit_pin_base_locked(cfg, token, parent)
    has_page_versions = bool(sources) and all(isinstance(versions, dict) and versions for versions in sources.values())
    if not has_page_versions:
        raise ValueError('An edit pin needs the source versions of its pages')
    previous[RECEIPT_PIN] = {**pin, PinKey.KIND.value: PIN_EDIT,
                             PinKey.SOURCES.value: {**earlier, **sources}, PinKey.BASE.value: base}
    previous.pop(FRAGMENT_BASE, None)
    receipt_pin(previous)  # the record it writes must read back as valid
    durability.durable_json(receipt_path(cfg), previous)
    return previous[RECEIPT_PIN]


def needs_edit_preparation(cfg) -> bool:
    """Whether the language's environment must be prepared natively before an English edit.

    Under authoritative environment Git the environment is the receipt pin's
    (the renderer recovers it and verifies the pin again under the render
    lock); only a guarded native pickle without a usable complete or edit
    pin must be prepared. *cfg* is the language's ``ShardRunConfig``.

    Lock: none. The receipt is read without the render lock, as
    :func:`read_pin` reads it: the answer only decides whether an edit is
    attempted, and the renderer checks the pin again under the lock.
    """
    if not needs_native_preparation(cfg):
        return False
    if not cfg.build.environment_git_authoritative:
        return True
    try:
        pin = read_pin(cfg)
    except (KeyError, ValueError):
        return True
    return pin is None or pin.get(PinKey.KIND) == PIN_PARTIAL


BOOTSTRAP_REMEDY = ('To continue without Git persistence, stop LiveHTML, unset BF_LIVEHTML_ENVIRONMENT_GIT '
                    'and BF_LIVEHTML_ENVIRONMENT_GIT_AUTHORITATIVE, and run a native build. It restores the '
                    'receipt-pinned environment when it verifies, or rebuilds the language natively.')


class EnvironmentGitStartupError(RuntimeError):
    """Authoritative Git persistence cannot start for a language."""


def report_bootstrap_failure(config, code, exc, *, startup):
    """Refuse an authoritative start on unusable storage; report the failure on stdout otherwise.

    Authoritative mode keeps acknowledged translations only in the private
    Git store, so starting with a store that cannot be verified or prepared
    would leave every later commit failing closed behind a single log line.

    The report is one stdout line, ``<LEVEL>: <message>``: a contract that
    ``tests/conductor/soak.py`` (``summary['restart']['unavailable']``) reads.
    Its stderr copy is gone (C5 logging L3f, the Conductor's ruling (b) on
    LOG-2, keeping the severity).
    """
    message = f'LiveHTML environment Git unavailable for {code}: {exc}'
    if config.environment_git_authoritative and startup:
        raise EnvironmentGitStartupError(f'{message}. {BOOTSTRAP_REMEDY}') from exc
    level = 'ERROR' if config.environment_git_authoritative else 'WARNING'
    print(f'{level}: {message}', flush=True)  # stdout-contract: tests/conductor/soak.py:431


def retain(store, code, protected):
    """Maintain *store* at startup without deleting any pin, keeping *protected*, then refresh its pack lookup.

    *store* is the language's ``EnvironmentGit``, *code* the language named
    in the log lines, and *protected* the revisions retention must keep
    (:func:`protected_revisions`, plus the receipt pin's). Moved from the
    watcher's ``run_live`` (CP8 C4c).

    Lock: none here. ``EnvironmentGit.retain`` and ``EnvironmentGit.maintain``
    take the store's own locks; retention must run while no renderer reads
    the store, so it is only called at startup (:func:`bootstrap`).
    """
    report = store.retain(protected)
    if report is not None:
        print(f'LiveHTML environment Git retention {code}: {json.dumps(report, sort_keys=True)}', flush=True)
    if store.maintain():
        print(f'LiveHTML environment Git pack lookup updated for {code}', flush=True)


def compact(config, shards):
    """Bound each translated language's store pack count between renders (one pack per save).

    *config* is the session's ``MultiLanguageBuildConfig`` and *shards* maps
    each translated language to its ``ShardRunConfig``, built once by the
    watcher (English has no receipt, so no pins). The store is the receipt
    pin's, or the language's own when there is no pin; a store that does not
    exist yet is skipped. Moved from the watcher's ``run_live`` (CP8 C4c).

    Threads and locks: the watcher runs this on its background compaction
    thread, at most one run at a time, while the coordinator thread keeps
    rendering. The receipt is read without the render lock (it is replaced
    atomically, and compaction retires no history, so either pin's store is
    safe to compact). ``EnvironmentGit.compact`` merges the small packs under
    the repository's shared lock plus its maintenance lock
    (``MihrRepository.merge_small_packs``), beside writers, so a save's Git
    commit does not wait for the merge. Only the removal of stale temporary
    pack files takes the exclusive repository lock, briefly, and the store's
    own lock is taken only to read the retained commits back afterwards.
    """
    for code, shard in shards.items():
        pin = read_pin(shard)
        store = store_for_pin(shard, pin) if pin is not None else for_language(config, code)
        if not store.repo.is_dir():
            continue
        report = store.compact()
        if report is not None:
            print(f'LiveHTML environment Git compaction {code}: {json.dumps(report, sort_keys=True)}',
                  flush=True)


def bootstrap(config, code, shard, *, startup):
    """Record or verify *code*'s environment Git baseline after a native render; report a failure.

    *config* is the session's ``MultiLanguageBuildConfig`` and *shard* the
    language's ``ShardRunConfig``, built once by the watcher (``None`` for
    English: no receipt, so no pins; only its baseline is kept). *startup*
    is true until the startup generation is visible
    (``LanguageRenders.startup_search``).

    - A guarded native cache with a receipt pin: the pinned commit is
      verified; nothing is committed.
    - Otherwise the native pickle is committed as the language's baseline,
      or the unchanged baseline is reused. Under authoritative environment
      Git a store that cannot be read is repaired, and the commit is
      recorded as the completed pin (:func:`record_completed`).
    - At *startup*, the store is maintained (refs packed, packs rewritten)
      without deleting any pin or history, after checking the pinned
      revisions are retained (:func:`retain`).

    Any failure goes to :func:`report_bootstrap_failure`, which raises
    :class:`EnvironmentGitStartupError` only at *startup* under
    authoritative environment Git, and otherwise logs. Moved from the
    watcher's ``run_live`` (CP8 C4c).

    Threads and locks: called on the watcher's coordinator thread (startup,
    after a native render, at idle and at shutdown). ``EnvironmentGit.bootstrap``
    takes the store's lock, and :func:`record_completed` the language's
    render lock (``pending_invalidations.render_lock``).
    """
    started = time.monotonic()
    try:
        record = config.for_language(code)
        if shard is not None and guarded(record.doctree_dir):
            pin = read_pin(shard)
            if pin is not None:
                store = store_for_pin(shard, pin)
                store.verify_authoritative(pin)
                if startup:
                    retain(store, code, {pin['revision']} | protected_revisions(shard))
            return
        store = for_language(config, code)
        native = record.doctree_dir / ENVIRONMENT_PICKLE
        try:
            revision, size = store.bootstrap(native)
        except (OSError, ValueError, RuntimeError):
            if not config.environment_git_authoritative:
                raise
            revision, size = store.bootstrap(native, repair=True)
        work = dict(store.work)  # before record_completed starts another store operation
        completed = (record_completed(shard, store, revision)
                     if shard is not None and config.environment_git_authoritative else None)
        action = 'prepared' if size else 'reused'
        elapsed = (time.monotonic() - started) * MS_PER_SECOND
        print(f'LiveHTML environment Git {action} {code} {revision} ({size} bytes, {elapsed:.1f} ms'
              f'{", completed pin" if completed else ""}) work {json.dumps(work, sort_keys=True)}',
              flush=True)
        if startup:
            retain(store, code, protected_revisions(shard) if shard is not None else ())
    except Exception as exc:  # noqa: BLE001 - reported by policy: raised at authoritative startup, else logged
        report_bootstrap_failure(config, code, exc, startup=startup)


def guarded(folder):
    return os.path.lexists(folder / GUARD_FILE)


def needs_native_preparation(cfg):
    if guarded(cfg.doctree_dir):
        return True
    from translations.compiler_receipt import read_previous, receipt_path

    previous, _ = read_previous(receipt_path(cfg), cfg.language)
    return previous is not None and RECEIPT_PIN in previous


def mark(folder):
    """Persist the native-cache guard before invalidating the old pickle."""

    marker = folder / GUARD_FILE
    if not guarded(folder):
        durability.durable_json(marker, _GUARD_SCHEMA)
    elif marker.is_symlink() or not marker.is_file():
        raise ValueError('Invalid Git environment guard')


def drop_native(path):
    if os.path.lexists(path):
        path.unlink()
        fsync_path(path.parent, directory=True)


def prepare_native(cfg):
    """Return the pinned materialization token or select a fresh native build."""
    from translations.pending_invalidations import render_lock

    path = cfg.doctree_dir / ENVIRONMENT_PICKLE
    with render_lock(cfg):
        mark(cfg.doctree_dir)
        try:
            pin = read_pin(cfg)
            if pin is None:
                raise ValueError('No valid receipt-pinned Git environment')
            if pin.get(PinKey.KIND) == PIN_EDIT:
                _materialize_edit(cfg, pin, path)
                return json.dumps(file_version(path))
            if pin.get(PinKey.KIND) == PIN_PARTIAL:
                _verify_sources(cfg, pin)
            store = store_for_pin(cfg, pin)
            store.verify_authoritative(pin)
            store.materialize(pin[PinKey.REVISION], path)
            print(f'MIHR Git environment {pin.get(PinKey.KIND, PIN_COMPLETE)} pin materialized for {cfg.language}',
                  flush=True)
            return json.dumps(file_version(path))
        except Exception as exc:
            reason = exc
        # The pin is missing, damaged or stale (a second save superseded a
        # partial one): the last completed environment, with every pending
        # document rendered natively from it.
        try:
            completed = _read_completed(cfg)
            if completed is not None:
                store = store_for_pin(cfg, completed)
                store.verify_completed(completed)
                reopened = _reopen_since_completed(cfg)
                store.materialize(completed[PinKey.REVISION], path)
                print(f'MIHR Git environment completed pin materialized for {cfg.language} ({reason}); '
                      f'documents rendered again: {sorted(reopened)}', flush=True)
                return json.dumps(file_version(path))
        except Exception as exc:
            reason = f'{reason}; completed pin: {exc}'
        drop_native(path)
        print(f'MIHR Git environment requires a fresh native build for {cfg.language}: {reason}', flush=True)
        return None


def verify_base(cfg, base):
    """Verify an edit pin's base: a complete receipt pin, or a completed (native baseline) pin."""
    store = store_for_pin(cfg, base)
    if PinKey.NATIVE_SIGNATURE in base:
        store.verify_completed(base)
    else:
        store.verify_authoritative(base)
    return store


def _materialize_edit(cfg, pin, path):
    """An edit pin while its sources match; otherwise its base (nothing is reopened: nothing was pending)."""
    try:
        _verify_sources(cfg, pin)
        store = store_for_pin(cfg, pin)
        store.verify_authoritative(pin)
        store.materialize(pin[PinKey.REVISION], path)
        print(f'MIHR Git environment edit pin materialized for {cfg.language}', flush=True)
    except Exception as exc:
        # The base predates the edit: native Sphinx reads the edited pages
        # again, since their sources are newer than its read times.
        base = pin[PinKey.BASE]
        store = verify_base(cfg, base)
        store.materialize(base[PinKey.REVISION], path)
        print(f'MIHR Git environment edit pin base materialized for {cfg.language} ({exc}); '
              f'pages read again: {sorted(pin[PinKey.SOURCES])}', flush=True)


def _reopen_since_completed(cfg):
    """Documents acknowledged after the completed generation become pending again.

    The completed environment predates them, so their pages, doctrees and
    Find records (published from the abandoned partial environment) must be
    rendered again from it; otherwise the environment would describe them as
    they were before the save. They are exactly the eligible documents of
    the partial pin (only one partial pin can follow a completed one: a
    stale partial pin refuses the next MIHR commit). A receipt pin whose
    scope cannot be read refuses the completed fallback.
    """
    from translations.compiler_receipt import read_previous, receipt_path
    from translations.pending_invalidations import reopen_locked

    receipt, _ = read_previous(receipt_path(cfg), cfg.language)
    pin = receipt.get(RECEIPT_PIN)
    if pin is None:
        return set()
    is_partial_pin = isinstance(pin, dict) and pin.get(PinKey.KIND, PIN_COMPLETE) == PIN_PARTIAL
    if not is_partial_pin or not isinstance(pin.get(PinKey.SOURCES), dict):
        raise ValueError('The documents acknowledged after the completed environment are unknown')
    return reopen_locked(cfg, pin[PinKey.SOURCES])


def _read_completed(cfg):
    from translations.compiler_receipt import read_previous, receipt_path

    receipt, corrupt = read_previous(receipt_path(cfg), cfg.language)
    return None if corrupt else completed_pin(receipt)


def source_versions(root, names):
    """The version of each named source file under *root*: the source evidence of pins and MIHR proofs.

    Parameters:
        root: the source directory.
        names: source paths relative to *root*.

    Returns:
        ``{name: previous_version(root / name)}``; ``None`` for a file that does not exist.

    Raises:
        RuntimeError: *names* is empty, or a name is not an owned relative path (``safe_slug``).
    """
    from translations.compiler_receipt import safe_slug

    has_only_owned_names = bool(names) and all(isinstance(name, str) and safe_slug(name) for name in names)
    if not has_only_owned_names:
        raise RuntimeError('Unowned MIHR source dependency')
    return {name: durability.previous_version(root / name) for name in names}


def _verify_sources(cfg, pin):
    """A partial or edit pin is valid only for the source versions its pages were rendered from."""
    for doc, versions in pin[PinKey.SOURCES].items():
        if versions and source_versions(cfg.srcdir, versions) != versions:
            raise ValueError(f'The sources of {doc} changed after the {pin.get(PinKey.KIND)} environment pin')


def guard_sphinx(app, _config):
    """Keep an unverified pickle out of the native loader during recovery.

    When the seed is not used, records why on *app* (``SEED_DISCARD_REASON_ATTR``):
    the guard refused a pickle that is not the materialized seed (it also
    prints that), or Sphinx discarded the seed while loading it (an older
    environment version, a moved source directory, an unpickling error),
    which Sphinx itself only logs as "failed: <error>".
    """

    if not guarded(Path(app.doctreedir)):
        return

    load = app._load_existing_env
    create_fresh = app._create_fresh_env

    def create_after_failed_load():
        # Sphinx's loader calls this inside the ``except`` block of its failure.
        error = sys.exception()
        if error is not None:
            setattr(app, SEED_DISCARD_REASON_ATTR, f'Sphinx discarded it: {type(error).__name__}: {error}')
        return create_fresh()

    def load_verified(path):
        try:
            is_seed = os.environ.get(NATIVE_SEED) == json.dumps(file_version(Path(path)))
            refusal = 'the environment file is not the materialized seed'
        except (OSError, RuntimeError, ValueError) as exc:
            is_seed, refusal = False, f'the environment file could not be checked: {exc}'
        if not is_seed:
            print(f'MIHR native recovery guard refused {path}: {refusal}', flush=True)
            setattr(app, SEED_DISCARD_REASON_ATTR, f'the native recovery guard refused it: {refusal}')
            return create_fresh()
        app._create_fresh_env = create_after_failed_load
        try:
            return load(path)
        finally:
            app._create_fresh_env = create_fresh

    app._load_existing_env = load_verified


def retire_native_guard(cfg):
    """Remove the guard only after a complete native acknowledgement."""
    from translations.compiler_receipt import read_previous, receipt_path
    from translations.pending_invalidations import FIELD, render_lock

    with render_lock(cfg):
        receipt, corrupt = read_previous(receipt_path(cfg), cfg.language)
        if corrupt or not receipt or RECEIPT_PIN in receipt or receipt[FIELD][PendingStateKey.PENDING]:
            return False
        durable_version(cfg.doctree_dir / ENVIRONMENT_PICKLE)
        (cfg.doctree_dir / GUARD_FILE).unlink(missing_ok=True)
        fsync_path(cfg.doctree_dir, directory=True)
        return True
