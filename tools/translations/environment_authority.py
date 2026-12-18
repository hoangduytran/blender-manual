"""Receipt-pinned environment selection and the managed native Sphinx boundary."""

import json
import os
from pathlib import Path
import sys

from translations.environment_git import EnvironmentGit
from translations.private_git import fsync_path


RECEIPT_PIN = 'environment_git'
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
    expected = dict(epoch=rendered['epoch'], generation=rendered['rendered_generation'],
                    fingerprint=rendered['rendered_fingerprint'])
    # A partial pin (per-document fallback): the eligible part of the compiled
    # generation, its refused documents still pending for native Sphinx.
    partial = dict(epoch=rendered['epoch'], generation=rendered['compiled_generation'],
                   fingerprint=rendered['compiled_fingerprint'])
    if (not isinstance(pin, dict)
            or pin.get('compiler') not in ((expected, partial) if rendered.get('pending') else (expected,))
            or not isinstance(pin.get('revision'), str) or not isinstance(pin.get('parent'), str)):
        raise ValueError('The environment pin does not identify the acknowledged generation')
    EnvironmentGit._oid(pin['revision'])
    return pin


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
            store = store_for_pin(cfg, pin)
            store.verify_authoritative(pin)
            store.materialize(pin['revision'], path)
            return json.dumps(_version(path))
        except Exception as exc:
            drop_native(path)
            print(f'MIHR Git environment requires a fresh native build for {cfg.language}: {exc}', flush=True)
            return None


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
