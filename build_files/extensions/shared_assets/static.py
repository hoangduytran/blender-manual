"""``_static`` and per-file reconciliation of a language's output against the shared tree."""

from __future__ import annotations

import filecmp
from pathlib import Path

from sphinx.util.osutil import ensuredir

from common.shared_resources import atomic_copy  # type: ignore[import-not-found]

from .linking import iter_files, link_or_copy
from .paths import html_static_sources, is_active
from .progress import log_asset_step, logger


def sync_shared_theme_static(app, shared_static: Path) -> int:
    """Refresh shared ``_static`` theme assets from the html_static_path source.

    Makes live theme edits deterministic and language-agnostic: when a source
    asset (e.g. ``build_files/theme/css/theme_overrides.css``) changes, the shared
    copy is updated directly from source. Every language links to the shared tree,
    so the edit reaches them all without relying on Sphinx writing a changed file
    through a per-language symlink. Returns the number of files refreshed.

    Only language-independent html_static_path assets are touched. Generated,
    per-language ``_static`` files (``documentation_options.js`` etc.) are not
    under html_static_path; ``dedup_subdir`` keeps them real per language.
    """
    refreshed = 0
    for src_abs, rel in html_static_sources(app):
        shared_file = shared_static / rel
        if shared_file.exists() and filecmp.cmp(src_abs, shared_file, shallow=False):
            continue
        ensuredir(shared_file.parent)
        if shared_file.is_symlink():
            shared_file.unlink()
        atomic_copy(src_abs, shared_file)
        refreshed += 1
    return refreshed


def seed_or_link(
    out_file: Path,
    shared_file: Path,
    mode: str,
    *,
    owner: bool,
    subdir: str = "",
    rel: Path | str | None = None,
    index: int = 0,
    total: int = 0,
) -> str | None:
    """Reconcile a single real output file against the shared tree.

    - shared copy missing  -> English (*owner*): copy out_file into shared, then link
                              out_file to it; any other language: keep out_file real
    - shared copy identical -> replace out_file with a link to shared
    - shared copy differs   -> English (*owner*): the shared copy is stale (e.g. a Sphinx
                              upgrade changed doctools.js); refresh it from out_file, then
                              link; any other language: keep out_file real
    """
    display_rel = rel if rel is not None else out_file.name
    missing = not shared_file.exists()
    if missing or (owner and not filecmp.cmp(out_file, shared_file, shallow=False)):
        if not owner:
            log_asset_step(subdir, "local-keep", index, total, display_rel, src=out_file)
            return None  # build/shared is English's: never seeded by another language
        ensuredir(shared_file.parent)
        atomic_copy(out_file, shared_file)
        log_asset_step(
            subdir,
            "shared-copy" if missing else "shared-refresh",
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
    if filecmp.cmp(out_file, shared_file, shallow=False):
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
    owner: bool,
    language_owned: frozenset[Path] = frozenset(),
) -> None:
    """Per-file sharing of *out_dir* against *shared_dir* (e.g. ``_static``).

    Files whose relative path is in *language_owned* (this language's override
    and added files from an earlier build, and Sphinx's per-language generated
    files) are never seeded into or linked to the shared tree: their bytes belong
    to this language only, whichever language happens to be built first.
    """
    if not out_dir.is_dir() or out_dir.is_symlink():
        return
    linked = kept = 0
    files = [
        (out_file, rel)
        for out_file, rel in iter_files(out_dir)
        if not out_file.is_symlink() and rel not in language_owned
    ]
    total = len(files)
    for index, (out_file, rel) in enumerate(files, 1):
        result = seed_or_link(
            out_file,
            shared_dir / rel,
            mode,
            owner=owner,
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
        "shared_assets: %s share (linked=%d, per-language=%d, language-owned=%d)",
        out_dir.name,
        linked,
        kept,
        len(language_owned),
    )


def detach_shared_links(out_dir: Path) -> int:
    """Unlink every file in *out_dir* that is a symlink or a hardlink.

    Sphinx rewrites all of ``_static`` on every build, overwriting in place.
    Writing to a linked file writes through into the shared tree (and so into
    every language), which is how one language's ``documentation_options.js``
    reached all others. Unlinking first makes Sphinx write real per-language
    files; ``dedup_subdir`` links the identical ones back at build-finished.
    Returns the number of links removed.
    """
    if not out_dir.is_dir() or out_dir.is_symlink():
        return 0
    detached = 0
    for out_file, _rel in list(iter_files(out_dir)):
        if out_file.is_symlink() or out_file.stat().st_nlink > 1:
            out_file.unlink()
            detached += 1
    return detached


def detach_before_copy_static_files(builder, out_static: Path):
    """Wrap ``builder.copy_static_files`` so links are detached right before it runs.

    Detaching at the last moment keeps the language's ``_static`` links in place
    while documents are read and written (a live server keeps serving them);
    only Sphinx's own static copy, which rewrites every file, sees real paths.
    """
    copy_static_files = builder.copy_static_files

    def wrapped(*args, **kwargs):
        detached = detach_shared_links(out_static)
        if detached:
            logger.info("shared_assets: _static detached %d shared link(s) before Sphinx writes", detached)
        return copy_static_files(*args, **kwargs)

    return wrapped


def on_builder_inited(app) -> None:
    if not is_active(app) or "_static" not in app.config.shared_assets_subdirs:
        return
    app.builder.copy_static_files = detach_before_copy_static_files(app.builder, Path(app.outdir) / "_static")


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
