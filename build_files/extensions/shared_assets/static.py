"""``_static`` and per-file reconciliation of a language's output against the shared tree."""

from __future__ import annotations

import filecmp
import shutil
from pathlib import Path

from sphinx.util.osutil import ensuredir

from .linking import iter_files, link_or_copy
from .paths import html_static_sources
from .progress import log_asset_step, logger


def sync_shared_theme_static(app, shared_static: Path) -> int:
    """Refresh shared ``_static`` theme assets from the html_static_path source.

    Makes live theme edits deterministic and language-agnostic: when a source
    asset (e.g. ``build_files/theme/css/theme_overrides.css``) changes, the shared
    copy is updated directly from source. Every language links to the shared tree,
    so the edit reaches them all without relying on Sphinx writing a changed file
    through a per-language symlink. Returns the number of files refreshed.

    Only language-independent html_static_path assets are touched. Generated,
    genuinely per-language ``_static`` files (``documentation_options.js`` etc.)
    are not under html_static_path and are left to the per-language dedup.
    """
    refreshed = 0
    for src_abs, rel in html_static_sources(app):
        shared_file = shared_static / rel
        if shared_file.exists() and filecmp.cmp(src_abs, shared_file, shallow=False):
            continue
        ensuredir(shared_file.parent)
        if shared_file.exists() or shared_file.is_symlink():
            shared_file.unlink()
        shutil.copy2(src_abs, shared_file)
        refreshed += 1
    return refreshed


def seed_or_link(
    out_file: Path,
    shared_file: Path,
    mode: str,
    *,
    force_shared: bool = False,
    subdir: str = "",
    rel: Path | str | None = None,
    index: int = 0,
    total: int = 0,
) -> str | None:
    """Reconcile a single real output file against the shared tree.

    - shared copy missing  -> copy out_file into shared, then link out_file to it
    - shared copy identical -> replace out_file with a link to shared
    - shared copy differs   -> link to shared when force_shared, else keep real
    """
    display_rel = rel if rel is not None else out_file.name
    if not shared_file.exists():
        ensuredir(shared_file.parent)
        shutil.copy2(out_file, shared_file)
        log_asset_step(
            subdir,
            "shared-copy",
            index,
            total,
            display_rel,
            src=out_file,
            dst=shared_file,
        )
        out_file.unlink()
        method = link_or_copy(shared_file, out_file, mode)
        log_asset_step(
            subdir,
            "build-link",
            index,
            total,
            display_rel,
            src=shared_file,
            dst=out_file,
            method=method,
        )
        return method
    files_match = filecmp.cmp(out_file, shared_file, shallow=False)
    if force_shared or files_match:
        log_asset_step(
            subdir,
            "shared-reuse",
            index,
            total,
            display_rel,
            src=shared_file,
            dst=out_file,
        )
        out_file.unlink()
        method = link_or_copy(shared_file, out_file, mode)
        log_asset_step(
            subdir,
            "build-link",
            index,
            total,
            display_rel,
            src=shared_file,
            dst=out_file,
            method=method,
        )
        return method
    log_asset_step(
        subdir,
        "local-keep",
        index,
        total,
        display_rel,
        src=out_file,
    )
    return None  # genuinely per-language, keep as-is


def dedup_subdir(
    out_dir: Path,
    shared_dir: Path,
    mode: str,
    *,
    force_shared: bool = False,
) -> None:
    """Per-file sharing of *out_dir* against *shared_dir* (e.g. ``_static``)."""
    if not out_dir.is_dir() or out_dir.is_symlink():
        return
    linked = kept = 0
    files = [
        (out_file, rel)
        for out_file, rel in iter_files(out_dir)
        if not out_file.is_symlink()
    ]
    total = len(files)
    for index, (out_file, rel) in enumerate(files, 1):
        result = seed_or_link(
            out_file,
            shared_dir / rel,
            mode,
            force_shared=force_shared,
            subdir=out_dir.name,
            rel=rel,
            index=index,
            total=total,
        )
        if result is None:
            kept += 1
        else:
            linked += 1
    logger.info(
        "shared_assets: %s share (linked=%d, per-language=%d, force_shared=%s)",
        out_dir.name,
        linked,
        kept,
        force_shared,
    )


def materialize_symlinked_dir(out_dir: Path, shared_dir: Path, mode: str) -> None:
    """Turn a whole-dir symlink into a real dir of per-file links to shared.

    Needed before applying overrides to a dir that is currently a single symlink
    to the shared tree (the ``_images`` case), so individual files can diverge.
    """
    if not out_dir.is_symlink():
        return
    out_dir.unlink()
    ensuredir(out_dir)
    files = list(iter_files(shared_dir))
    total = len(files)
    for index, (shared_file, rel) in enumerate(files, 1):
        target = out_dir / rel
        ensuredir(target.parent)
        method = link_or_copy(shared_file, target, mode)
        log_asset_step(
            out_dir.name,
            "build-link",
            index,
            total,
            rel,
            src=shared_file,
            dst=target,
            method=method,
        )
