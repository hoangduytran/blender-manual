"""RST-touch fallback: bump the mtime of pages whose translations changed.

One-shot builds (no ``--no-touch-rst``) touch only the RSTs selected by changed
entries or changed document-shard hashes, for Sphinx versions that do not
register generated MO shards as dependencies. Live builds rely on the
``i18n_shards`` extension (incremental.outdated) instead.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from sphinx_intl.catalog import load_po

from common.page_mapping import effective_translations, entry_sources, translation_changes  # type: ignore[import-not-found]
from incremental.run_config import ShardRunConfig
from incremental.shards import ORPHAN_SLUG, rst_path_for_slug
from incremental.state import CacheKey, cache_str_map


def touch_rst_paths(paths: set[Path]) -> None:
    """Bump mtime on each RST path in `paths`."""
    now = time.time()
    for p in paths:
        try:
            os.utime(p, (now, now))
        except OSError as exc:
            sys.stderr.write(
                f"smart_mo_compile: could not touch {p}: {exc}\n"
            )


def log_rst_touch(
    paths: set[Path], changed_count: int, missing: int,
    config_record: ShardRunConfig, *, unit: str = "changed msgid(s)",
) -> None:
    """Emit the standard one-line RST touch summary."""
    if config_record.quiet:
        return
    first = next(iter(sorted(paths))) if paths else None
    try:
        first_rel = first.relative_to(config_record.srcdir.parent) if first else None
    except ValueError:
        first_rel = first
    first_hint = f" [first: {first_rel}]" if first_rel else ""
    missing_hint = f" ({missing} had no resolvable RST)" if missing else ""
    print(
        f"smart_mo_compile: touched {len(paths)} RST file(s) for "
        f"{changed_count} {unit}{missing_hint}{first_hint}"
    )


def touch_rsts_for_msgids(
    catalog, msgids: set[str], config_record: ShardRunConfig,
) -> tuple[set[Path], int]:
    """Bump mtime on every RST referenced by any msgid in `msgids`.

    Returns `(touched_paths, missing_msgids)` -- `missing_msgids` counts
    entries whose `#:` lines did not resolve to any file under `srcdir`
    (rare; usually a hand-added msgid with no location comment).

    The atime is also set to now -- preserving it would require an extra
    stat() per file and Sphinx only consults mtime anyway.
    """
    if not msgids:
        return set(), 0
    loc_map = entry_sources(catalog, config_record.srcdir, config_record.po_dir)
    paths: set[Path] = set()
    missing = 0
    for mid in msgids:
        per = loc_map.get(mid)
        if per:
            paths.update(per)
        else:
            missing += 1
    touch_rst_paths(paths)
    return paths, missing


def changed_msgids_vs_snapshot(current_catalog, snapshot_catalog) -> set[str]:
    """Entries whose effective translation was added or changed since the snapshot.

    Removed ones (cleared, marked fuzzy, deleted) are left out: their pages
    cannot be resolved from the current catalogue when the entry is gone, and
    this fallback only touches RSTs named by current entries.
    """
    current_map = effective_translations(current_catalog)
    changed = translation_changes(current_map, effective_translations(snapshot_catalog))
    return {key for key in changed if key in current_map}


def touch_rsts_for_snapshot_diff(
    catalog, config_record: ShardRunConfig,
) -> int:
    """Touch RSTs for every msgid that changed vs the snapshot.

    First run (no snapshot yet) is a no-op: there is no baseline to diff
    against and a mass touch would invalidate every doc for no reason. In
    every other case the helper prints exactly one line so the make
    livehtml terminal makes it obvious whether the touch step found work
    to do and which file it landed on. Returns the count of RST files
    touched.
    """
    if not config_record.snapshot_path.is_file():
        if not config_record.quiet:
            print(
                "smart_mo_compile: no snapshot yet, skipping RST touch "
                "(snapshot will be created at the end of this run)"
            )
        return 0
    try:
        snapshot_catalog = load_po(str(config_record.snapshot_path))
    except Exception as exc:
        # Corrupt snapshot -- log and skip; the fresh write below heals it.
        sys.stderr.write(
            "smart_mo_compile: could not load snapshot "
            f"{config_record.snapshot_path}: {exc}\n"
        )
        return 0
    changed = changed_msgids_vs_snapshot(catalog, snapshot_catalog)
    if not changed:
        if not config_record.quiet:
            print(
                "smart_mo_compile: snapshot diff empty "
                "(no msgstrs changed vs snapshot)"
            )
        return 0
    paths, missing = touch_rsts_for_msgids(catalog, changed, config_record)
    log_rst_touch(paths, len(changed), missing, config_record)
    return len(paths)


def touch_rsts_for_doc_slugs(
    slugs: set[str], config_record: ShardRunConfig, changed_count: int, *,
    unit: str = "changed msgid(s)",
) -> int:
    """Touch existing RSTs for changed slugs and return the touched count.

    Missing RSTs are reported through the standard summary; they can occur
    when a cached document was removed since the previous run.
    """
    paths = {
        path.resolve()
        for path in (
            rst_path_for_slug(config_record, slug) for slug in slugs
        )
        if path.is_file()
    }
    missing = max(0, len(slugs) - len(paths))
    touch_rst_paths(paths)
    log_rst_touch(
        paths, changed_count, missing, config_record, unit=unit,
    )
    return len(paths)


def changed_doc_slugs_from_hashes(
    current_doc_hashes: dict[str, str], cache: dict | None,
) -> set[str] | None:
    """Return doc slugs whose emitted shard hash differs from cached state.

    None means the cache does not carry trustworthy doc-hash data, usually a
    first run after cache deletion or schema upgrade. The caller can then rely
    on the environment-pickle purge to force a full read.
    """
    old_doc_hashes = cache_str_map(cache, CacheKey.DOC_HASHES) if cache else None
    if old_doc_hashes is None:
        return None
    changed = {
        slug for slug, shard_hash in current_doc_hashes.items()
        if old_doc_hashes.get(slug) != shard_hash
    }
    changed.update(slug for slug in old_doc_hashes if slug not in current_doc_hashes)
    changed.discard(ORPHAN_SLUG)
    return changed


def touch_rsts_for_doc_hash_diff(
    current_doc_hashes: dict[str, str], cache: dict | None,
    config_record: ShardRunConfig,
) -> int | None:
    """Touch RSTs whose generated document shard differs from cached state."""
    changed_slugs = changed_doc_slugs_from_hashes(current_doc_hashes, cache)
    if changed_slugs is None:
        return None
    if not changed_slugs:
        if not config_record.quiet:
            print(
                "smart_mo_compile: shard diff empty "
                "(no generated document shards changed)"
            )
        return 0
    return touch_rsts_for_doc_slugs(
        changed_slugs, config_record, len(changed_slugs),
        unit="changed doc shard(s)",
    )

