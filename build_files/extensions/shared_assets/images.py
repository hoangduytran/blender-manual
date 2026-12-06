"""``_images``: build-time sharing through a patched ``copy_image_files`` (builder-inited)."""

from __future__ import annotations

import filecmp
from pathlib import Path
from time import perf_counter

from sphinx.environment.adapters.asset import ImageAdapter
from sphinx.locale import __
from sphinx.util.display import status_iterator
from sphinx.util.osutil import copyfile, ensuredir

from common.utils import format_duration, timing  # type: ignore[import-not-found]

from .linking import iter_files, link_or_copy, remove
from .paths import is_active, shared_root
from .progress import ImageCopyStats, format_image_copy_timing, log_asset_step, logger, set_per_file_verbosity


def patched_copy_image_files(
    builder,
    shared_images: Path,
    out_images: Path,
    mode: str,
    configured_at: float | None = None,
):
    """Replacement for ``builder.copy_image_files`` that skips shared files.

    Writes only images not already present in the shared tree, then makes the
    per-language output file a link to the shared copy. This keeps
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
        ensuredir(shared_images)
        ensuredir(out_images)
        copied = skipped = linked = 0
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
            if shared_target.exists() and filecmp.cmp(src_path, shared_target, shallow=False):
                skipped += 1
                log_asset_step(
                    "_images",
                    "shared-reuse",
                    index,
                    total,
                    rel,
                    dst=shared_target,
                )
            else:
                ensuredir(shared_target.parent)
                try:
                    # sphinx's copyfile aborts if the destination exists, so drop a
                    # stale shared copy first (the content-changed refresh case).
                    if shared_target.exists():
                        shared_target.unlink()
                    copyfile(src_path, shared_target)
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
                except Exception as err:  # pragma: no cover - mirrors Sphinx logging
                    logger.warning("shared_assets: cannot copy image '%s': %s", src, err)
                    continue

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
            "(copied=%d, already-shared=%d, linked=%d)",
            copied,
            skipped,
            linked,
        )
        return ImageCopyStats(
            total=total,
            copied=copied,
            already_shared=skipped,
            linked=linked,
        )

    return copy_image_files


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

    ensuredir(shared_images)
    # Do NOT wipe an existing real _images directory: incremental rebuilds
    # (sphinx-autobuild / live) only re-read changed docs, so the patched
    # copy_image_files only re-links *those* images. Wiping here would drop every
    # link for unchanged docs and leave images broken until a full rebuild. Only
    # collapse a legacy whole-dir symlink into a real dir; the per-file reconcile
    # in copy_image_files handles everything else.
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
