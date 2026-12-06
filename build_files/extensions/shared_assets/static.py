"""``_static`` and per-file reconciliation of a language's output against the shared tree."""

from __future__ import annotations

import filecmp
from pathlib import Path

from sphinx.util.osutil import ensuredir

from common.shared_resources import atomic_copy  # type: ignore[import-not-found]

from .linking import iter_files, link_or_copy
from .paths import is_active
from .progress import log_asset_step, logger


def publish_subdir(out_dir: Path, shared_dir: Path, *, language_owned: frozenset[Path] = frozenset()) -> int:
    """English (the producer) publishes its output into the shared tree; it never links.

    English's own output files stay real (Sphinx writes them natively); every file that is not
    language-owned and is missing from, or different in, *shared_dir* is copied there atomically.
    This also refreshes Sphinx's own static files (``doctools.js``, ``pygments.css``) after a
    Sphinx or style change, and theme files after an edit. A directory link (English ``_images``)
    and link entries are skipped: nothing to publish. Returns the number of files published.
    """
    if not out_dir.is_dir() or out_dir.is_symlink():
        return 0
    published = 0
    files = [(f, rel) for f, rel in iter_files(out_dir) if not f.is_symlink() and rel not in language_owned]
    total = len(files)
    for index, (out_file, rel) in enumerate(files, 1):
        shared_file = shared_dir / rel
        if shared_file.is_file() and not shared_file.is_symlink() and filecmp.cmp(out_file, shared_file, shallow=False):
            continue
        ensuredir(shared_file.parent)
        atomic_copy(out_file, shared_file)
        published += 1
        log_asset_step(out_dir.name, "shared-publish", index, total, rel, src=out_file, dst=shared_file)
    logger.info("shared_assets: %s published %d file(s) to the shared tree (of %d, language-owned %d)",
                out_dir.name, published, total, len(language_owned))
    return published


def seed_or_link(
    out_file: Path,
    shared_file: Path,
    mode: str,
    *,
    subdir: str = "",
    rel: Path | str | None = None,
    index: int = 0,
    total: int = 0,
) -> str | None:
    """A non-English language reconciles one real output file against the shared tree.

    - shared copy identical          -> replace out_file with a link to shared
    - shared copy missing or differs -> keep out_file real (never written into shared:
                                        build/shared is English's)
    """
    display_rel = rel if rel is not None else out_file.name
    if shared_file.exists() and filecmp.cmp(out_file, shared_file, shallow=False):
        log_asset_step(subdir, "shared-reuse", index, total, display_rel, src=shared_file, dst=out_file)
        out_file.unlink()
        method = link_or_copy(shared_file, out_file, mode)
        log_asset_step(subdir, "build-link", index, total, display_rel, src=shared_file, dst=out_file,
                       method=method)
        return method
    log_asset_step(subdir, "local-keep", index, total, display_rel, src=out_file)
    return None  # this language's own bytes, or a shared copy English has not published


def dedup_subdir(
    out_dir: Path,
    shared_dir: Path,
    mode: str,
    *,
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
