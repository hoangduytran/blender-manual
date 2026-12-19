"""Actual-Manual adapter for the verified Stage 4D fixture guard.

Enabled only by an explicit Sphinx tag, in a dedicated marked Stage 5 root.
A successful build must leave a receipt proving both guarded copy hooks ran.
"""
from enum import StrEnum
from pathlib import Path

from common.constants import DEFAULT_LANGUAGE, SphinxEvent
from resources.direct_urls import install, page_context
from resources.images import atomic_json
from resources.resource_names import LATE_LISTENER_PRIORITY, extension_metadata

ROOT = 'build-resource-stage5-managed'
MARKER = '.stage5-manual-v1'
RECEIPT = '.stage5-guard-receipt.json'


class GuardCount(StrEnum):
    """Receipt keys: how often each guarded copy hook ran."""

    IMAGE = 'image_guard_calls'
    STATIC = 'static_guard_calls'


def check_scope(app):
    out = Path(app.builder.outdir)
    root = out.parent
    marker = root / MARKER
    is_marked_stage5_root = (root.name == ROOT and not root.is_symlink() and not out.is_symlink()
                             and marker.is_file() and not marker.is_symlink())
    is_this_language = out.name == (app.config.language or DEFAULT_LANGUAGE)
    if not is_marked_stage5_root or app.config.shared_assets_enabled or not is_this_language:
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
    counts = {GuardCount.IMAGE.value: 0, GuardCount.STATIC.value: 0}
    def count(original, key):
        def wrapped():
            original()
            counts[key] += 1
        return wrapped
    builder.copy_image_files = count(builder.copy_image_files, GuardCount.IMAGE)
    builder.copy_static_files = count(builder.copy_static_files, GuardCount.STATIC)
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
    app.connect(SphinxEvent.BUILDER_INITED, install_manual_guard, priority=LATE_LISTENER_PRIORITY)
    app.connect(SphinxEvent.HTML_PAGE_CONTEXT, page_context, priority=LATE_LISTENER_PRIORITY)
    app.connect(SphinxEvent.BUILD_FINISHED, finish, priority=LATE_LISTENER_PRIORITY)
    return extension_metadata()
