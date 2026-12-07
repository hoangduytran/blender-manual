"""``_images``: build-time sharing through a patched ``copy_image_files`` (builder-inited)."""

from __future__ import annotations

import filecmp
from pathlib import Path
from time import perf_counter

from sphinx.environment.adapters.asset import ImageAdapter
from sphinx.locale import __
from sphinx.util.display import status_iterator
from sphinx.util.osutil import ensuredir

from common.shared_resources import atomic_copy  # type: ignore[import-not-found]
from common.utils import format_duration, timing  # type: ignore[import-not-found]

from .linking import iter_files, link_or_copy, link_whole_dir, remove
from .paths import current_lang, is_active, override_root, owns_shared, shared_root
from .progress import ImageCopyStats, format_image_copy_timing, log_asset_step, logger, set_per_file_verbosity


def patched_copy_image_files(
    builder,
    shared_images: Path,
    out_images: Path,
    mode: str,
    configured_at: float | None = None,
    *,
    owner: bool,
):
    """Replacement for ``builder.copy_image_files`` that skips shared files.

    English (*owner*) writes the images missing from, or stale in, the shared tree.
    When its ``_images`` is one directory link to the shared tree (the normal English
    layout, see :func:`adopt_shared_images_dir`) that is all; otherwise (English with
    its own ``locale/en/_images`` overrides) it also links each output file to the
    shared copy. Any other language never writes
    build/shared: it links to a shared copy holding the source's bytes, and
    otherwise keeps a language-local copy of the source image. This keeps
    ``build/<lang>/_images`` as a real directory, so a locale override can replace
    one file without materialising the whole image tree.
    """

    def _stringify_image(src: str) -> str:
        try:
            return ImageAdapter(builder.env).get_original_image_uri(src)
        except AttributeError:
            return str(src)

    @timing(
        "shared_assets: _images copy/link phase",
        logger=logger,
        result_formatter=format_image_copy_timing,
    )
    def copy_image_files() -> ImageCopyStats:
        images = builder.images
        if not images:
            logger.info("shared_assets: _images copy phase skipped (no images)")
            return ImageCopyStats()
        if owner:
            ensuredir(shared_images)
        whole_dir = out_images.is_symlink()   # English: _images is build/shared/_images itself
        if not whole_dir:
            ensuredir(out_images)
        copied = skipped = linked = local = 0
        missing: list[str] = []
        verbosity = getattr(getattr(builder, "config", None), "verbosity", 0)
        total = len(images)
        if configured_at is not None:
            logger.info(
                "shared_assets: _images copy/link phase reached after %s since configuration",
                format_duration(perf_counter() - configured_at),
            )
        logger.info(
            "shared_assets: _images copy/link phase starting (images=%d)",
            total,
        )
        for index, src in enumerate(
            status_iterator(
                images,
                __("copying images... "),
                "brown",
                total,
                verbosity,
                stringify_func=_stringify_image,
            ),
            1,
        ):
            dest = images[src]
            rel = Path(dest)
            shared_target = shared_images / dest
            out_target = out_images / dest
            src_path = builder.srcdir / src
            # Content-aware: reuse the shared copy only when its bytes still match
            # the source. A changed/replaced image (same filename, new bytes) is
            # re-copied so live edits propagate to the shared tree and, via the
            # links below + self-heal, to every language. Images are the same
            # English source across languages, so re-copying identical bytes from
            # a later language is idempotent.
            if _same_bytes(src_path, shared_target):
                skipped += 1
                log_asset_step(
                    "_images",
                    "shared-reuse",
                    index,
                    total,
                    rel,
                    dst=shared_target,
                )
            elif not owner:
                # build/shared belongs to English: a missing or stale shared copy is
                # never repaired from here. This language keeps its own copy.
                if out_target.exists() or out_target.is_symlink():
                    remove(out_target)
                ensuredir(out_target.parent)
                atomic_copy(src_path, out_target)
                local += 1
                missing.append(str(rel))
                log_asset_step("_images", "local-copy", index, total, rel, src=src_path, dst=out_target)
                continue
            else:
                ensuredir(shared_target.parent)
                try:
                    # A temporary sibling and os.replace: a reader (another
                    # language's build, the server) never finds the file missing.
                    atomic_copy(src_path, shared_target)
                    copied += 1
                    log_asset_step(
                        "_images",
                        "shared-copy",
                        index,
                        total,
                        rel,
                        src=src_path,
                        dst=shared_target,
                    )
                except OSError as err:  # pragma: no cover - mirrors Sphinx logging
                    logger.warning("shared_assets: cannot copy image '%s': %s", src, err)
                    continue
            if whole_dir:
                continue   # out_target IS the shared file: nothing to link (never remove it)
            if out_target.exists() or out_target.is_symlink():
                remove(out_target)
            ensuredir(out_target.parent)
            method = link_or_copy(shared_target, out_target, mode)
            log_asset_step(
                "_images",
                "build-link",
                index,
                total,
                rel,
                src=shared_target,
                dst=out_target,
                method=method,
            )
            linked += 1
        logger.info(
            "shared_assets: images into shared tree "
            "(copied=%d, already-shared=%d, linked=%d, local=%d)",
            copied,
            skipped,
            linked,
            local,
        )
        if missing:
            logger.warning(
                "shared_assets: %d image(s) not in build/shared with the source's bytes "
                "(missing or stale; only the English build writes build/shared), kept "
                "language-local: %s",
                len(missing),
                ", ".join(missing[:10]) + (" ..." if len(missing) > 10 else ""),
            )
        return ImageCopyStats(
            total=total,
            copied=copied,
            already_shared=skipped,
            linked=linked,
            local=local,
        )

    return copy_image_files


def _same_bytes(src: Path, shared: Path) -> bool:
    """Whether *shared* exists and holds *src*'s bytes (False if it vanishes meanwhile)."""
    try:
        return shared.is_file() and filecmp.cmp(src, shared, shallow=False)
    except OSError:
        return False


def adopt_shared_images_dir(out_images: Path, shared_images: Path, mode: str) -> bool:
    """English layout: ``build/en/_images`` becomes one directory link to ``build/shared/_images``.

    English produces the shared images, so it needs no per-file links (3,000+ on the Manual)
    unless it has its own ``locale/en/_images`` overrides (the caller checks that). The HTML keeps
    its ``../_images/x.png`` paths. A per-file directory from an older layout is migrated: an
    English real file missing from the shared tree is copied there first (English is the owner),
    then the directory is replaced by the link. Returns False when no directory link can be made
    (link mode copy/hardlink, or a platform without directory symlinks); the caller then keeps
    the per-file layout.
    """
    if out_images.is_symlink():
        if out_images.resolve() == shared_images.resolve():
            return True
        out_images.unlink()
    elif out_images.is_dir():
        if mode not in ("auto", "symlink"):
            return False
        for out_file, rel in list(iter_files(out_images)):
            if not out_file.is_symlink() and not (shared_images / rel).exists():
                ensuredir((shared_images / rel).parent)
                atomic_copy(out_file, shared_images / rel)
        remove(out_images)
    if link_whole_dir(shared_images, out_images, mode):
        return True
    ensuredir(out_images)
    return False


def link_missing_shared_images(shared_images: Path, out_images: Path, mode: str) -> int:
    """Ensure every file in the shared tree has a per-file link in *out_images*.

    Self-heals incremental rebuilds: ``copy_image_files`` only re-links images
    referenced by the docs read this run, so on a sphinx-autobuild / live build
    (where only changed docs are read) the links for unchanged docs would be
    missing. This restores any link that is absent, leaving existing links and
    per-language override files (real bytes) untouched. No-op on the very first
    build, when the shared tree is not seeded yet.
    """
    healed = 0
    for shared_file, rel in iter_files(shared_images):
        target = out_images / rel
        if target.exists() or target.is_symlink():
            continue
        ensuredir(target.parent)
        link_or_copy(shared_file, target, mode)
        healed += 1
    return healed


def on_builder_inited(app) -> None:
    if not is_active(app):
        return
    set_per_file_verbosity(getattr(app.config, "verbosity", 0) or 0)
    if "_images" not in app.config.shared_assets_subdirs:
        return

    shared_images = shared_root(app) / "_images"
    out_images = Path(app.outdir) / "_images"
    mode = app.config.shared_assets_link_mode

    owner = owns_shared(app)
    if owner:
        ensuredir(shared_images)
    own_overrides = any(True for _ in iter_files(override_root(app) / current_lang(app) / "_images"))
    if owner and not own_overrides and adopt_shared_images_dir(out_images, shared_images, mode):
        logger.info("shared_assets: _images is the shared tree (one directory link): %s -> %s",
                    out_images, shared_images)
    else:
        # Per-file layout (every other language; English with its own overrides).
        # Do NOT wipe an existing real _images directory: incremental rebuilds
        # (sphinx-autobuild / live) only re-read changed docs, so the patched
        # copy_image_files only re-links *those* images. Wiping here would drop every
        # link for unchanged docs and leave images broken until a full rebuild. Only
        # collapse a whole-dir symlink into a real dir; the per-file reconcile in
        # copy_image_files handles everything else.
        if out_images.is_symlink():
            remove(out_images)
        ensuredir(out_images)

        healed = link_missing_shared_images(shared_images, out_images, mode)
        if healed:
            logger.info(
                "shared_assets: _images restored %d missing link(s) from shared tree "
                "(incremental/live self-heal)",
                healed,
            )

    app.builder.copy_image_files = patched_copy_image_files(
        app.builder,
        shared_images,
        out_images,
        app.config.shared_assets_link_mode,
        perf_counter(),
        owner=owner,
    )
    app._shared_build_started = perf_counter()
    logger.info(
        "shared_assets: _images sharing configured; timing armed until HTML finish "
        "copy/link phase: %s -> %s",
        out_images,
        shared_images,
    )
    logger.info(
        "shared_assets: next phase is READING sources (parallel -j auto workers run "
        "quietly here); progress resumes at the image copy/link phase near the end",
    )
