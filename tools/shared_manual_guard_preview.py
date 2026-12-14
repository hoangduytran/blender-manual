"""Actual-Manual adapter for the verified Stage 4D fixture guard.

Enabled only by an explicit Sphinx tag, in a dedicated marked Stage 5 root.
A successful build must leave a receipt proving both guarded copy hooks ran.
"""
from pathlib import Path

from shared_direct_urls_preview import install, page_context
from shared_resources_preview import atomic_json

ROOT = 'build-resource-stage5-managed'
MARKER = '.stage5-manual-v1'
RECEIPT = '.stage5-guard-receipt.json'


def check_scope(app):
    out = Path(app.builder.outdir)
    root = out.parent
    marker = root / MARKER
    if (root.name != ROOT or root.is_symlink() or out.is_symlink()
            or not marker.is_file() or marker.is_symlink()
            or app.config.shared_assets_enabled
            or out.name != (app.config.language or 'en')):
        raise RuntimeError('Stage 5 guard refused unexpected output or active legacy extension')
    return out


def install_manual_guard(app):
    out = check_scope(app)
    receipt = out / RECEIPT
    if receipt.is_symlink():
        raise RuntimeError('Unsafe guard receipt')
    receipt.unlink(missing_ok=True)
    install(app)
    builder = app.builder
    counts = {'image_guard_calls': 0, 'static_guard_calls': 0}
    def count(original, key):
        def wrapped():
            original()
            counts[key] += 1
        return wrapped
    builder.copy_image_files = count(builder.copy_image_files, 'image_guard_calls')
    builder.copy_static_files = count(builder.copy_static_files, 'static_guard_calls')
    app._stage5_guard_counts = counts


def finish(app, exception):
    if exception is not None:
        return
    out = check_scope(app)
    counts = app._stage5_guard_counts
    if not all(counts.values()):
        raise RuntimeError(f'Stage 5 copy guard did not execute: {counts}')
    atomic_json(out / RECEIPT, counts)


def setup(app):
    app.connect('builder-inited', install_manual_guard, priority=9999)
    app.connect('html-page-context', page_context, priority=9999)
    app.connect('build-finished', finish, priority=9999)
    return {'version': '0.1', 'parallel_read_safe': True, 'parallel_write_safe': True}
