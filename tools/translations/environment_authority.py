"""Receipt-pinned environment selection and the managed native Sphinx boundary."""

import json
import os
from pathlib import Path
import sys

from translations.environment_git import EnvironmentGit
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
NATIVE_SEED = 'BF_MIHR_GIT_NATIVE_SEED'


def compiler_identity(ticket):
    return dict(epoch=ticket.epoch, generation=ticket.generation, fingerprint=ticket.fingerprint)


def make_pin(store, revision, ticket):
    return dict(parent=str(store.parent), revision=revision, compiler=compiler_identity(ticket))


def store_for_pin(cfg, pin):
    return EnvironmentGit(Path(pin['parent']), cfg.build.project_root, cfg.build.build_root, cfg.language)


def receipt_pin(receipt):
    if not receipt or RECEIPT_PIN not in receipt:
        return None
    from translations.pending_invalidations import FIELD

    pin = receipt[RECEIPT_PIN]
    rendered = receipt[FIELD]
    if not isinstance(pin, dict) or not isinstance(pin.get('revision'), str) or not isinstance(pin.get('parent'), str):
        raise ValueError('Invalid environment pin')
    # A pin without a kind predates partial pins: it is a complete one.
    kind = pin.get('kind', PIN_COMPLETE)
    if kind == PIN_COMPLETE:
        valid = pin.get('compiler') == rendered_identity(rendered)
    elif kind == PIN_PARTIAL:
        # The eligible part of the compiled generation (per-document
        # fallback); valid only while exactly its refused documents are
        # pending, and only for the source versions it was rendered from
        # (checked by prepare_native, which can read the sources).
        valid = (pin.get('compiler') == dict(epoch=rendered['epoch'], generation=rendered['compiled_generation'],
                                             fingerprint=rendered['compiled_fingerprint'])
                 and bool(rendered['pending']) and pin.get('pending') == sorted(rendered['pending'])
                 and isinstance(pin.get('sources'), dict))
    elif kind == PIN_EDIT:
        identity = rendered_identity(rendered)
        base = pin.get('base')
        # As a complete pin, it stays valid while a later catalogue
        # generation is pending (review of e485d97a): native Sphinx renders
        # that generation from it.
        valid = (pin.get('compiler') == identity
                 and isinstance(pin.get('sources'), dict) and bool(pin['sources'])
                 and isinstance(base, dict) and base.get('kind') == PIN_COMPLETE
                 and base.get('compiler') == identity
                 and isinstance(base.get('revision'), str) and isinstance(base.get('parent'), str))
        if valid:
            EnvironmentGit._oid(base['revision'])
    else:
        valid = False
    if not valid:
        raise ValueError(f'The {kind} environment pin does not identify the acknowledged generation')
    EnvironmentGit._oid(pin['revision'])
    return pin


def same_pin(first, second):
    """Whether two pins name the same commit for the same compiler generation (kind and scope aside)."""
    if first is None or second is None:
        return first is second
    return all(first.get(key) == second.get(key) for key in ('parent', 'revision', 'compiler'))


def rendered_identity(rendered):
    return dict(epoch=rendered['epoch'], generation=rendered['rendered_generation'],
                fingerprint=rendered['rendered_fingerprint'])


def completed_pin(receipt):
    """The last completed environment, if it names the rendered generation; ``None`` otherwise."""
    from translations.pending_invalidations import FIELD

    pin = (receipt or {}).get(RECEIPT_COMPLETED)
    if (not isinstance(pin, dict) or pin.get('kind') != PIN_COMPLETE
            or pin.get('compiler') != rendered_identity(receipt[FIELD])
            or not isinstance(pin.get('revision'), str) or not isinstance(pin.get('parent'), str)
            or not isinstance(pin.get('native_signature'), list)):
        return None
    EnvironmentGit._oid(pin['revision'])
    return pin


def record_completed(cfg, store, revision):
    """After a complete native render, record its Git commit as the completed pin.

    *revision* is the commit ``EnvironmentGit.bootstrap`` returned for the
    native pickle just acknowledged; it is retained under a pin ref so that
    retention keeps it. Nothing is recorded while documents are pending: the
    pickle would then not be the rendered generation's.
    """
    from translations.compiler_receipt import durable_json, read_previous, receipt_path
    from translations.pending_invalidations import FIELD, render_lock

    with render_lock(cfg):
        receipt, corrupt = read_previous(receipt_path(cfg), cfg.language)
        if corrupt or not receipt or receipt[FIELD]['pending'] or RECEIPT_PIN in receipt:
            return None
        signature = store.retain_revision(revision)
        pin = dict(kind=PIN_COMPLETE, parent=str(store.parent), revision=revision,
                   compiler=rendered_identity(receipt[FIELD]), native_signature=signature)
        if receipt.get(RECEIPT_COMPLETED) != pin:
            receipt[RECEIPT_COMPLETED] = pin
            durable_json(receipt_path(cfg), receipt)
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
            revisions.add(pin['revision'])
            if pin.get('kind') == PIN_EDIT:
                revisions.add(pin['base']['revision'])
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
    from translations.compiler_receipt import durable_json

    marker = folder / GUARD_FILE
    if not guarded(folder):
        durable_json(marker, {'schema': 1})
    elif marker.is_symlink() or not marker.is_file():
        raise ValueError('Invalid Git environment guard')


def drop_native(path):
    if os.path.lexists(path):
        path.unlink()
        fsync_path(path.parent, directory=True)


def prepare_native(cfg):
    """Return the pinned materialization token or select a fresh native build."""
    from translations.mihr_reconciliation import _version
    from translations.pending_invalidations import render_lock

    path = cfg.doctree_dir / 'environment.pickle'
    with render_lock(cfg):
        mark(cfg.doctree_dir)
        try:
            pin = read_pin(cfg)
            if pin is None:
                raise ValueError('No valid receipt-pinned Git environment')
            if pin.get('kind') == PIN_EDIT:
                _materialize_edit(cfg, pin, path)
                return json.dumps(_version(path))
            if pin.get('kind') == PIN_PARTIAL:
                _verify_sources(cfg, pin)
            store = store_for_pin(cfg, pin)
            store.verify_authoritative(pin)
            store.materialize(pin['revision'], path)
            print(f'MIHR Git environment {pin.get("kind", PIN_COMPLETE)} pin materialized for {cfg.language}',
                  flush=True)
            return json.dumps(_version(path))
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
                store.materialize(completed['revision'], path)
                print(f'MIHR Git environment completed pin materialized for {cfg.language} ({reason}); '
                      f'documents rendered again: {sorted(reopened)}', flush=True)
                return json.dumps(_version(path))
        except Exception as exc:
            reason = f'{reason}; completed pin: {exc}'
        drop_native(path)
        print(f'MIHR Git environment requires a fresh native build for {cfg.language}: {reason}', flush=True)
        return None


def verify_base(cfg, base):
    """Verify an edit pin's base: a complete receipt pin, or a completed (native baseline) pin."""
    store = store_for_pin(cfg, base)
    if 'native_signature' in base:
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
        store.materialize(pin['revision'], path)
        print(f'MIHR Git environment edit pin materialized for {cfg.language}', flush=True)
    except Exception as exc:
        # The base predates the edit: native Sphinx reads the edited pages
        # again, since their sources are newer than its read times.
        store = verify_base(cfg, pin['base'])
        store.materialize(pin['base']['revision'], path)
        print(f'MIHR Git environment edit pin base materialized for {cfg.language} ({exc}); '
              f'pages read again: {sorted(pin["sources"])}', flush=True)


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
    if not isinstance(pin, dict) or pin.get('kind', PIN_COMPLETE) != PIN_PARTIAL or not isinstance(pin.get('sources'), dict):
        raise ValueError('The documents acknowledged after the completed environment are unknown')
    return reopen_locked(cfg, pin['sources'])


def _read_completed(cfg):
    from translations.compiler_receipt import read_previous, receipt_path

    receipt, corrupt = read_previous(receipt_path(cfg), cfg.language)
    return None if corrupt else completed_pin(receipt)


def _verify_sources(cfg, pin):
    """A partial or edit pin is valid only for the source versions its pages were rendered from."""
    from translations.mihr_reconciliation import source_versions

    for doc, versions in pin['sources'].items():
        if versions and source_versions(cfg.srcdir, versions) != versions:
            raise ValueError(f'The sources of {doc} changed after the {pin.get("kind")} environment pin')


def guard_sphinx(app, _config):
    """Keep an unverified pickle out of the native loader during recovery."""
    from translations.mihr_reconciliation import _version

    if not guarded(Path(app.doctreedir)):
        return

    load = app._load_existing_env

    def load_verified(path):
        try:
            if os.environ.get(NATIVE_SEED) == json.dumps(_version(Path(path))):
                return load(path)
        except (OSError, RuntimeError, ValueError):
            pass
        return app._create_fresh_env()

    app._load_existing_env = load_verified


def retire_native_guard(cfg):
    """Remove the guard only after a complete native acknowledgement."""
    from translations.compiler_receipt import read_previous, receipt_path
    from translations.mihr_reconciliation import _durable_version
    from translations.pending_invalidations import FIELD, render_lock

    with render_lock(cfg):
        receipt, corrupt = read_previous(receipt_path(cfg), cfg.language)
        if corrupt or not receipt or RECEIPT_PIN in receipt or receipt[FIELD]['pending']:
            return False
        _durable_version(cfg.doctree_dir / 'environment.pickle')
        (cfg.doctree_dir / GUARD_FILE).unlink(missing_ok=True)
        fsync_path(cfg.doctree_dir, directory=True)
        return True
