"""Logging, progress and phase-timing output of the shared_assets extension."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

from sphinx.util import logging

from common.utils import format_duration  # type: ignore[import-not-found]

from .paths import is_active

logger = logging.getLogger("shared_assets")

# Per-file asset operations (one or two lines per image/static file) are logged
# only at -vv (verbosity >= 2). The Makefile always passes -v (verbosity 1) for
# Sphinx's own progress output, so the threshold is -vv to keep the default build
# quiet and fast — thousands of INFO lines is a real wall-clock cost on large
# image sets (~6.2k lines for 3107 images). Set once in main at builder-inited.
_PER_FILE_LOG_MIN_VERBOSITY = 2
_per_file_verbosity = 0


def set_per_file_verbosity(value: int) -> None:
    global _per_file_verbosity
    _per_file_verbosity = value


def _per_file_logging_enabled() -> bool:
    return _per_file_verbosity >= _PER_FILE_LOG_MIN_VERBOSITY


@dataclass(frozen=True)
class ImageCopyStats:
    total: int = 0
    copied: int = 0
    already_shared: int = 0
    linked: int = 0
    local: int = 0


def format_image_copy_timing(stats: ImageCopyStats) -> str:
    return (
        f"images={stats.total} copied={stats.copied} "
        f"already-shared={stats.already_shared} linked={stats.linked} local={stats.local}"
    )


def _progress_text(index: int, total: int) -> str:
    """Return one stable percentage label for per-file progress traces."""
    if total <= 0:
        return "[0/0 100.00%]"
    width = len(str(total))
    percent = (index / total) * 100.0
    return f"[{index:>{width}}/{total} {percent:6.2f}%]"


def log_asset_step(
    subdir: str,
    action: str,
    index: int,
    total: int,
    rel: Path | str,
    *,
    src: Path | str | None = None,
    dst: Path | str | None = None,
    method: str | None = None,
) -> None:
    """Log one file-level shared-assets operation through Sphinx logging.

    Suppressed unless the build is verbose (-v/-vv); summary counts are logged
    separately by the callers and always shown.
    """
    if not _per_file_logging_enabled():
        return
    route = ""
    if src is not None and dst is not None:
        route = f" {src} -> {dst}"
    elif src is not None:
        route = f" {src}"
    elif dst is not None:
        route = f" {dst}"
    if method is not None:
        route = f"{route} via={method}"
    logger.info(
        "shared_assets: %s %s %s %s%s",
        subdir,
        action,
        _progress_text(index, total),
        rel,
        route,
    )


def elapsed_since_start(app) -> str:
    started = getattr(app, "_shared_build_started", None)
    if started is None:
        return "n/a"
    return format_duration(perf_counter() - started)


def on_env_before_read_docs(app, env, docnames) -> None:
    if not is_active(app):
        return
    app._shared_read_started = perf_counter()
    logger.info(
        "shared_assets: READING phase — %d of %d documents need (re)reading "
        "(quiet under -j auto); +%s since start",
        len(docnames),
        len(env.found_docs),
        elapsed_since_start(app),
    )


def on_env_updated(app, _env):
    if not is_active(app):
        return []
    started = getattr(app, "_shared_read_started", None)
    if started is not None:
        logger.info(
            "shared_assets: READING done in %s; resolving references next",
            format_duration(perf_counter() - started),
        )
    return []


def on_env_check_consistency(app, env) -> None:
    if not is_active(app):
        return
    n_docs = len(getattr(env, "all_docs", {}) or {})
    # builder.images is still empty here (filled during writing); env.images is
    # the set of distinct referenced images collected during reading.
    n_images = len(getattr(env, "images", {}) or {})
    logger.info(
        "shared_assets: WRITING phase — %d output documents to write, then "
        "%d images to copy/link into the shared tree; +%s since start",
        n_docs,
        n_images,
        elapsed_since_start(app),
    )
