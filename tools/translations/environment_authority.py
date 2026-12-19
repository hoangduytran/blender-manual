"""Receipt-pinned environment selection and the managed native Sphinx boundary."""

import json
import os
from pathlib import Path
import sys

from common import durability
from common.durability import durable_version, file_version
from common.constants import ENVIRONMENT_PICKLE
from translations.compiler_keys import PendingStateKey
from translations.environment_git import EnvironmentGit
from translations.mihr_keys import CompilerKey, PinKey
from translations.private_git import fsync_path


RECEIPT_PIN = 'environment_git'
# The last completed environment (native Sphinx's pickle as committed to Git
# after a complete generation). Kept beside a partial RECEIPT_PIN so that a
# restart during the partial window, or after a second save made the partial
# pin stale, recovers from Git instead of rebuilding the language.
RECEIPT_COMPLETED = 'environment_git_completed'
PIN_COMPLETE, PIN_PARTIAL = 'complete', 'partial'
# An English edit published to a translation under authoritative environment
# Git (ENGLISH-RST §6h-4, T2): the acknowledged generation with the edited
# pages read again. Written only while nothing is pending; valid, like a
# complete pin, for the rendered generation, and used while its ``sources``
# still match; otherwise recovery starts from its ``base`` (the complete or
# completed pin it was committed from), and native Sphinx reads the edited
# pages again because their sources are newer than the base's read times.
PIN_EDIT = 'edit'
GUARD_FILE = '.mihr-environment-git'
# The contents of the guard file.
_GUARD_SCHEMA = {'schema': 1}
NATIVE_SEED = 'BF_MIHR_GIT_NATIVE_SEED'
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


BOOTSTRAP_REMEDY = ('To continue without Git persistence, stop LiveHTML, unset BF_LIVEHTML_ENVIRONMENT_GIT '
                    'and BF_LIVEHTML_ENVIRONMENT_GIT_AUTHORITATIVE, and run a native build. It restores the '
                    'receipt-pinned environment when it verifies, or rebuilds the language natively.')


class EnvironmentGitStartupError(RuntimeError):
    """Authoritative Git persistence cannot start for a language."""


def report_bootstrap_failure(config, code, exc, *, startup):
    """Refuse an authoritative start on unusable storage; warn on stderr otherwise.

    Authoritative mode keeps acknowledged translations only in the private
    Git store, so starting with a store that cannot be verified or prepared
    would leave every later commit failing closed behind a single log line.
    """
    message = f'LiveHTML environment Git unavailable for {code}: {exc}'
    if config.environment_git_authoritative and startup:
        raise EnvironmentGitStartupError(f'{message}. {BOOTSTRAP_REMEDY}') from exc
    level = 'ERROR' if config.environment_git_authoritative else 'WARNING'
    print(f'{level}: {message}', file=sys.stderr, flush=True)
    print(message, flush=True)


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
    """Keep an unverified pickle out of the native loader during recovery."""

    if not guarded(Path(app.doctreedir)):
        return

    load = app._load_existing_env

    def load_verified(path):
        try:
            if os.environ.get(NATIVE_SEED) == json.dumps(file_version(Path(path))):
                return load(path)
        except (OSError, RuntimeError, ValueError):
            pass
        return app._create_fresh_env()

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
