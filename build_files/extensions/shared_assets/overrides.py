"""Per-language overrides and additions from ``locale/<lang>/<subdir>``."""

from __future__ import annotations

import filecmp
import shutil
from pathlib import Path

from sphinx.util.osutil import ensuredir

from .linking import iter_files
from .progress import log_asset_step, logger
from .static import materialize_symlinked_dir


def language_owned_paths(override_dir: Path, out_dir: Path) -> frozenset[Path]:
    """Override paths whose output file already holds this language's own bytes.

    An output file equal to its ``locale/<lang>/<subdir>`` override was put there
    by an earlier build of this language (an override or an added file). It must
    never seed or link into the shared tree, or the next language built would
    pick up this language's asset. An output file that differs from its override
    is the base Sphinx just wrote from source, and may be shared as usual.
    """
    if not override_dir.is_dir():
        return frozenset()
    return frozenset(
        rel for override_file, rel in iter_files(override_dir)
        if (out_dir / rel).is_file() and filecmp.cmp(override_file, out_dir / rel, shallow=False)
    )


def apply_overrides(
    override_dir: Path,
    out_dir: Path,
    shared_dir: Path,
    *,
    copy_new: bool,
    mode: str,
) -> None:
    """Copy ``locale/<lang>/<subdir>`` files over the shared links.

    Each override is ``unlink``-ed first, then the real bytes are copied in, so a
    copy can never write through a symlink into the shared base.
    """
    if not override_dir.is_dir():
        return

    # Compatibility with older builds that used a whole-directory _images
    # symlink: expand it first so only overridden files diverge.
    if out_dir.is_symlink():
        materialize_symlinked_dir(out_dir, shared_dir, mode)

    applied = added = skipped = 0
    files = list(iter_files(override_dir))
    total = len(files)
    for index, (override_file, rel) in enumerate(files, 1):
        target = out_dir / rel
        has_shared = (shared_dir / rel).exists()
        if not has_shared and not copy_new:
            logger.warning(
                "shared_assets: orphan override (no shared base) skipped: %s", rel
            )
            log_asset_step(
                out_dir.name,
                "override-skip",
                index,
                total,
                rel,
                src=override_file,
                dst=target,
            )
            skipped += 1
            continue
        if target.exists() or target.is_symlink():
            target.unlink()  # drop the shared symlink before writing real bytes
        ensuredir(target.parent)
        shutil.copy2(override_file, target)
        log_asset_step(
            out_dir.name,
            "override-copy",
            index,
            total,
            rel,
            src=override_file,
            dst=target,
        )
        if has_shared:
            applied += 1
        else:
            added += 1
    if applied or added or skipped:
        logger.info(
            "shared_assets: %s overrides (replaced=%d, added=%d, skipped=%d)",
            out_dir.name,
            applied,
            added,
            skipped,
        )
