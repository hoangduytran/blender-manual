"""The shard compiler's pipeline: cache tiers 1-3, then partial or full tier 4.

    main
      -> parse_args                 one ShardRunConfig from the build snapshot
      -> main_shard                 validate PO, create dirs, take the language lock
      -> shard_locked_body          cache tiers 1 (stat), 2 (raw hash), 3 (semantic/layout hash)
      -> shard_tier4_run            partial or full regeneration
         -> shard_tier4_partial_run update only affected indexes and shards
         -> catalog_to_shards       full entry/document partition fallback
         -> emit_shards             write changed bytes, delete stale shards
"""

from __future__ import annotations

import argparse
import dataclasses
import fcntl
import os
import sys
import time
from pathlib import Path

from sphinx_intl.catalog import load_po

from common.build_config import BuildConfigError, MultiLanguageBuildConfig  # type: ignore[import-not-found]
from common.page_mapping import effective_translations, entry_documents, translation_changes  # type: ignore[import-not-found]
from common.page_mapping import include_source_stamp
from incremental.run_config import ShardRunConfig
from incremental.shards import (
    ORPHAN_SLUG,
    apply_changed_msgid_doc_moves,
    build_doc_hashes,
    catalog_to_shards,
    copy_doc_index,
    delete_stale_global_mo,
    emit_shards,
    hash_catalog,
    hash_shard_layout,
    index_messages_by_id,
    runtime_metadata_fingerprint,
    rst_path_for_slug,
    shard_target_path,
    write_or_delete_doc_shard,
    write_or_delete_orphan_shard,
)
from incremental.state import (
    CacheKey,
    build_shard_cache_payload,
    partial_cache_inputs,
    purge_legacy_sidecars,
    purge_stale_environment_pickle,
    read_cache,
    refresh_cache_stats,
    sha256_file,
    write_cache,
    write_po_snapshot,
)
from incremental.touch import (
    touch_rsts_for_doc_hash_diff,
    touch_rsts_for_doc_slugs,
    touch_rsts_for_snapshot_diff,
)

UNVERIFIED_INCLUDE_STAMP = "unverified"


def parse_args(argv: list[str] | None = None) -> ShardRunConfig:
    """Parse CLI arguments and return this run's view of the build config.

    ``--build-config`` (what the launcher passes) is the normal path. Without
    it the same resolver reads the environment, so a hand-run
    ``smart_mo_compile.py --language vi`` sees exactly the configuration a
    ``make`` build would. There are no path arguments any more: every path is
    derived from the build root by the canonical record.
    """
    ap = argparse.ArgumentParser(
        description="Compile a language's PO into per-document MO shards.",
    )
    ap.add_argument("--language", required=True,
                    help="Locale code (e.g. vi). The source language is a no-op.")
    ap.add_argument("--build-config", default=None,
                    help="Build configuration snapshot written by the launcher.")
    ap.add_argument("--build-root", default=None,
                    help="Without --build-config: build root to resolve from (default: build).")
    ap.add_argument("--force-rebuild", action="store_true",
                    help="Bypass tier 1/2/3 short-circuits and always run tier 4.")
    ap.add_argument("--touch-rst", action="store_true",
                    help="Bump affected RST mtimes after shard updates (default: rely on i18n_shards).")
    ap.add_argument("--verbose", action="store_true",
                    help="Per-shard / per-tier diagnostic logging.")
    ap.add_argument("--quiet", action="store_true",
                    help="Suppress the summary line")
    parsed = ap.parse_args(argv)

    if parsed.build_config:
        build = MultiLanguageBuildConfig.from_json(parsed.build_config)
    else:
        overrides: dict = {"languages": [parsed.language]}
        if parsed.build_root:
            overrides["build_root"] = parsed.build_root
        build = MultiLanguageBuildConfig.from_environment(
            os.environ, Path(__file__).resolve().parents[2], **overrides
        )
    options = build.translation
    options = dataclasses.replace(
        options,
        force_rebuild=options.force_rebuild or parsed.force_rebuild,
        no_touch_rst=False if parsed.touch_rst else options.no_touch_rst,
        verbose=options.verbose or parsed.verbose,
        quiet=options.quiet or parsed.quiet,
    )
    build = dataclasses.replace(build, translation=options)
    return ShardRunConfig.from_build_config(build, parsed.language)


def main() -> int:
    """Dispatch one locale build and return its process exit status.

    The source language has no translation pipeline, so nothing to compile.
    Other languages delegate all filesystem and cache work to `main_shard`.
    """
    try:
        config_record = parse_args()
    except BuildConfigError as exc:
        sys.stderr.write(f"smart_mo_compile: {exc}\n")
        return 2

    if not config_record.is_translated:
        if not config_record.quiet:
            print(f"smart_mo_compile: {config_record.language} is the source language, nothing to do")
        return 0

    return main_shard(config_record)


def cached_outputs_intact(config_record: ShardRunConfig, cache: dict) -> bool:
    """True iff every shard the cache recorded exists and every page it names still exists.

    The cheap tiers trust the cache only while its outputs and inputs are on
    disk: a deleted shard (someone wiped one ``.mo``, or the whole
    ``build/.i18n_shards``) or a deleted page must force tier 4, which
    rewrites the missing shard or removes the dead one, even when the PO is
    unchanged. One stat per page.
    """
    return _cached_output_problem(config_record, cache) is None


def _cached_output_problem(config_record: ShardRunConfig, cache: dict) -> str | None:
    if not config_record.shard_lc_dir.is_dir():
        return "shard directory missing"
    slugs = cache.get(CacheKey.DOC_HASHES)
    if not isinstance(slugs, dict):
        return "shard index unavailable"
    for slug in slugs:
        if not shard_target_path(config_record, slug).is_file():
            return f"missing MO shard for {slug}"
        if slug != ORPHAN_SLUG and not rst_path_for_slug(config_record, slug).is_file():
            return f"missing source document for cached domain {slug}"
    return None


PoGeneration = tuple[int, int, int, int, int]


def _po_generation(path: Path) -> PoGeneration:
    info = path.stat()
    return info.st_mtime_ns, info.st_size, info.st_ctime_ns, info.st_dev, info.st_ino


def _same_po_generation(path: Path, before: PoGeneration) -> bool:
    try:
        return _po_generation(path) == before
    except FileNotFoundError:
        return False


def _publish_compiled_cache(config_record, payload, generation, runtime_metadata):
    payload[CacheKey.PO_GENERATION] = generation
    payload[CacheKey.RUNTIME_METADATA] = runtime_metadata
    if not _same_po_generation(config_record.po_path, generation) and not config_record.quiet:
        print("smart_mo_compile: PO changed during compilation; newer generation not marked compiled")
    write_cache(config_record.cache_path, payload)


def shard_tier1_hit(config_record: ShardRunConfig, cache: dict | None, generation: PoGeneration) -> bool:
    """Match the same input generation and require written shard metadata."""
    return (cache is not None and CacheKey.RUNTIME_METADATA in cache
            and cache.get(CacheKey.PO_GENERATION) == generation
            and cached_outputs_intact(config_record, cache))


def shard_tier2_hit(
    config_record: ShardRunConfig, cache: dict | None, raw_hash: str,
) -> bool:
    """True iff the raw bytes hash matches the cache and its outputs are intact."""
    if cache is None or CacheKey.RUNTIME_METADATA not in cache:
        return False
    if cache.get(CacheKey.RAW_HASH) != raw_hash:
        return False
    return cached_outputs_intact(config_record, cache)


def shard_tier3_hit(
    config_record: ShardRunConfig, cache: dict | None,
    semantic_hash: str, layout_hash: str, runtime_metadata,
) -> bool:
    """True iff semantic/layout hashes match the cache and its outputs are intact."""
    if cache is None:
        return False
    if cache.get(CacheKey.INCLUDE_SOURCE_STAMP) == UNVERIFIED_INCLUDE_STAMP:
        return False
    if cache.get(CacheKey.SEMANTIC_HASH) != semantic_hash:
        return False
    if cache.get(CacheKey.RUNTIME_METADATA) != runtime_metadata:
        return False
    if cache.get(CacheKey.LAYOUT_HASH) != layout_hash:
        return False
    return cached_outputs_intact(config_record, cache)


def log_shard_tier4(
    config_record: ShardRunConfig, written: int, skipped: int,
    deleted: int, orphans: int, elapsed: float,
) -> None:
    """Emit the single-line tier-4 summary (verbose mode reuses the same line)."""
    if config_record.quiet:
        return
    print(
        f"smart_mo_compile: tier 4 (shard): wrote={written} skipped={skipped} "
        f"deleted={deleted} orphans={orphans} elapsed={elapsed:.2f}s"
    )


def log_shard_tier4_partial(
    config_record: ShardRunConfig, *, written: int, skipped: int, deleted: int,
    orphans: int, touched: int, changed: int, elapsed: float,
) -> None:
    """Emit the single-line partial tier-4 summary."""
    if config_record.quiet:
        return
    print(
        f"smart_mo_compile: tier 4 (shard): partial wrote={written} "
        f"skipped={skipped} deleted={deleted} touched={touched} "
        f"msgids={changed} orphans={orphans} elapsed={elapsed:.2f}s"
    )


def shard_tier4_partial_run(
    config_record: ShardRunConfig, *, catalog, cache: dict | None,
    current_map: dict[str, str], raw_hash: str, semantic_hash: str,
    layout_hash: str, current_docs: dict[str, set[str]], include_stamp: str | None,
    generation: PoGeneration, runtime_metadata,
) -> bool:
    """Try the cache-guided partial tier-4 path.

    Returns True when the partial path handled the update, False when the
    caller should fall back to the full shard rebuild. The partial path is
    designed for the translator hot loop: one or a few PO msgstr edits with
    stable `#:` locations and an existing v3 cache from a prior full run.

    Routine order:
      1. validate cached translation and relationship indexes;
      2. diff effective translations and resolve changed PO locations;
      3. update copied indexes and touch affected RST files;
      4. write/delete affected doc and orphan shards only;
      5. commit the new snapshot and cache.

    Returning False occurs before shard or cache mutation.
    """
    cache_inputs = partial_cache_inputs(cache)
    if (cache is None or cache_inputs is None
            or cache.get(CacheKey.RUNTIME_METADATA) != runtime_metadata
            or cache.get(CacheKey.INCLUDE_SOURCE_STAMP) == UNVERIFIED_INCLUDE_STAMP
            or cache.get(CacheKey.LAYOUT_HASH) != layout_hash
            or not config_record.shard_lc_dir.is_dir()):
        return False

    old_map, old_msgid_to_docs, old_doc_to_msgids, old_doc_hashes = cache_inputs
    changed_msgids = translation_changes(current_map, old_map)
    if not changed_msgids:
        return False

    start = time.monotonic()
    current_changed_docs = {mid: current_docs[mid] for mid in changed_msgids if mid in current_docs}
    new_msgid_to_docs = copy_doc_index(old_msgid_to_docs)
    new_doc_to_msgids = copy_doc_index(old_doc_to_msgids)
    new_doc_hashes = dict(old_doc_hashes)
    affected_docs, orphan_changed = apply_changed_msgid_doc_moves(
        changed_msgids=changed_msgids,
        current_map=current_map,
        old_msgid_to_docs=old_msgid_to_docs,
        current_changed_docs=current_changed_docs,
        new_msgid_to_docs=new_msgid_to_docs,
        new_doc_to_msgids=new_doc_to_msgids,
    )
    if not config_record.quiet:
        print(f"smart_mo_compile: selected PARTIAL: effective changes={len(changed_msgids)} "
              f"referenced document domains={len(affected_docs)} orphan={orphan_changed}")

    touched = 0
    if not config_record.no_touch_rst:
        touched = touch_rsts_for_doc_slugs(
            affected_docs, config_record, len(changed_msgids),
        )

    msg_by_id = index_messages_by_id(catalog)
    written = skipped = deleted = 0
    for slug in sorted(affected_docs):
        doc_msgids = set(new_doc_to_msgids.get(slug, set()))
        result = write_or_delete_doc_shard(
            catalog=catalog,
            slug=slug,
            doc_msgids=doc_msgids,
            msg_by_id=msg_by_id,
            config_record=config_record,
        )
        written += result.written
        skipped += result.skipped
        deleted += result.deleted
        if result.semantic_hash is None:
            new_doc_hashes.pop(slug, None)
        else:
            new_doc_hashes[slug] = result.semantic_hash

    orphan_ids = {
        mid for mid in current_map
        if mid not in new_msgid_to_docs
    }
    if orphan_changed:
        result = write_or_delete_orphan_shard(
            catalog=catalog,
            orphan_ids=orphan_ids,
            msg_by_id=msg_by_id,
            config_record=config_record,
        )
        written += result.written
        skipped += result.skipped
        deleted += result.deleted
        if result.semantic_hash is None:
            new_doc_hashes.pop(ORPHAN_SLUG, None)
        else:
            new_doc_hashes[ORPHAN_SLUG] = result.semantic_hash

    delete_stale_global_mo(config_record.legacy_mo_path)
    write_po_snapshot(catalog, config_record.snapshot_path)

    payload = build_shard_cache_payload(
        po_mtime_ns=generation[0],
        po_size=generation[1],
        raw_hash=raw_hash,
        semantic_hash=semantic_hash,
        layout_hash=layout_hash,
        new_map=current_map,
        msgid_to_docs=new_msgid_to_docs,
        doc_to_msgids=new_doc_to_msgids,
        doc_hashes=new_doc_hashes,
    )
    payload[CacheKey.INCLUDE_SOURCE_STAMP] = _validated_include_stamp(config_record, include_stamp)
    _publish_compiled_cache(config_record, payload, generation, runtime_metadata)
    log_shard_tier4_partial(
        config_record,
        written=written,
        skipped=skipped,
        deleted=deleted,
        orphans=len(orphan_ids),
        touched=touched,
        changed=len(changed_msgids),
        elapsed=time.monotonic() - start,
    )
    return True


def _validated_include_stamp(config_record: ShardRunConfig, before: str | None) -> str | None:
    """Never mark routing current if its inputs changed before publication."""
    if include_source_stamp(config_record.srcdir) != before:
        if not config_record.quiet:
            print("smart_mo_compile: include inputs changed; revalidate routing on next run")
        return UNVERIFIED_INCLUDE_STAMP
    return before


def shard_tier4_run(
    config_record: ShardRunConfig, *, cache: dict | None, catalog,
    current_map: dict[str, str], raw_hash: str, semantic_hash: str,
    layout_hash: str, current_docs: dict[str, set[str]], include_stamp: str | None,
    generation: PoGeneration, runtime_metadata,
) -> int:
    """Tier 4 of the shard path: load PO, split into shards, write/skip/delete.

    All work is content-addressed: shards whose bytes are byte-identical on
    disk are skipped without touching mtime, so unchanged docs are never
    invalidated. The legacy global .mo (if any) is unlinked.

    The RST-touch step runs BEFORE the snapshot/cache is refreshed. Order
    matters: calculate changed shards -> touch affected RSTs -> emit shards ->
    write fresh snapshot -> update cache. If interrupted, the old cache stays
    stale and the touch is idempotent on the next run.
    """
    start = time.monotonic()

    if (not config_record.force_rebuild and shard_tier4_partial_run(
            config_record, catalog=catalog, cache=cache,
            current_map=current_map, raw_hash=raw_hash,
            semantic_hash=semantic_hash, layout_hash=layout_hash, current_docs=current_docs,
            include_stamp=include_stamp, generation=generation, runtime_metadata=runtime_metadata)):
        return 0
    if config_record.force_rebuild:
        reason = "explicit --force-rebuild"
    elif cache is None:
        reason = "missing, unreadable, or incompatible cache"
    elif partial_cache_inputs(cache) is None:
        reason = "cached translation or document indexes unavailable"
    elif cache.get(CacheKey.INCLUDE_SOURCE_STAMP) == UNVERIFIED_INCLUDE_STAMP:
        reason = "include routing previously unverified"
    elif CacheKey.RUNTIME_METADATA not in cache:
        reason = "cache lacks runtime MO metadata (one-time verification)"
    elif cache.get(CacheKey.RUNTIME_METADATA) != runtime_metadata:
        reason = "runtime MO metadata changed"
    elif cache.get(CacheKey.LAYOUT_HASH) != layout_hash:
        reason = f"routing fingerprint changed ({cache.get(CacheKey.LAYOUT_HASH)} -> {layout_hash})"
    elif not config_record.shard_lc_dir.is_dir():
        reason = "shard directory missing"
    else:
        problem = _cached_output_problem(config_record, cache)
        reason = "no effective message delta"
        if problem is not None:
            reason += f"; {problem}"
    if not config_record.quiet:
        print(f"smart_mo_compile: selected FULL: {reason}")

    shards, msgid_to_docs, doc_to_msgids, orphan_count = catalog_to_shards(
        catalog, config_record, msgid_to_docs=current_docs,
    )
    doc_hashes = build_doc_hashes(shards)

    if not config_record.no_touch_rst:
        # Sphinx only discovers catalog dependencies from .po files, while our
        # runtime shard tree is generated .mo-only. Touching affected source
        # files keeps live rebuilds working even when a Sphinx version does not
        # register those generated .mo files as dependencies.
        touched = touch_rsts_for_doc_hash_diff(
            doc_hashes, cache, config_record,
        )
        if touched is None:
            touch_rsts_for_snapshot_diff(catalog, config_record)

    written, skipped, deleted = emit_shards(shards, config_record)
    delete_stale_global_mo(config_record.legacy_mo_path)

    write_po_snapshot(catalog, config_record.snapshot_path)

    payload = build_shard_cache_payload(
        po_mtime_ns=generation[0],
        po_size=generation[1],
        raw_hash=raw_hash,
        semantic_hash=semantic_hash,
        layout_hash=layout_hash,
        new_map=current_map,
        msgid_to_docs=msgid_to_docs,
        doc_to_msgids=doc_to_msgids,
        doc_hashes=doc_hashes,
    )
    payload[CacheKey.INCLUDE_SOURCE_STAMP] = _validated_include_stamp(config_record, include_stamp)
    _publish_compiled_cache(config_record, payload, generation, runtime_metadata)
    log_shard_tier4(config_record, written, skipped, deleted, orphan_count,
                     time.monotonic() - start)
    return 0


def main_shard(config_record: ShardRunConfig) -> int:
    """Validate one locale and serialize its cache/shard update with a lock.

    A missing PO is a supported no-op. Otherwise this routine creates build
    state directories, takes `<cache_dir>/<lang>.lock`, and delegates all
    cache decisions to `shard_locked_body`. The per-language lock prevents
    overlapping autobuild triggers from publishing inconsistent artifacts.
    """
    if not config_record.po_path.is_file():
        if not config_record.quiet:
            print(
                f"smart_mo_compile: no .po at {config_record.po_path}, "
                "skipping"
            )
        return 0

    config_record.cache_dir.mkdir(parents=True, exist_ok=True)
    config_record.shard_root.mkdir(parents=True, exist_ok=True)

    with open(config_record.lock_path, "w") as lock_fp:
        fcntl.flock(lock_fp.fileno(), fcntl.LOCK_EX)
        return shard_locked_body(config_record)


def shard_locked_body(config_record: ShardRunConfig) -> int:
    """Evaluate cache tiers in cost order while holding the language lock.

    Tier 1 compares stat metadata; tier 2 hashes raw PO bytes; tier 3 parses
    the catalog and hashes effective translations plus their shard layout.
    Each hit refreshes only cache fields learned at that tier. A miss
    delegates the already-loaded catalog and hashes to tier 4, avoiding
    duplicate work.

    On the first v3-cache run, stale global-MO doctree state and legacy PO
    sidecars are removed before tier evaluation.
    """
    generation = _po_generation(config_record.po_path)
    po_mtime_ns, po_size = generation[:2]
    cache = read_cache(config_record.cache_path)
    include_stamp = include_source_stamp(config_record.srcdir)
    routing_unchanged = cache is not None and cache.get(CacheKey.INCLUDE_SOURCE_STAMP) == include_stamp
    first_shard_run = cache is None
    if first_shard_run:
        purge_stale_environment_pickle(
            config_record.doctree_dir, quiet=config_record.quiet,
        )
        purge_legacy_sidecars(
            config_record.po_path, quiet=config_record.quiet,
        )

    if (not config_record.force_rebuild and routing_unchanged
            and shard_tier1_hit(
                config_record, cache, generation,
            )):
        if not _same_po_generation(config_record.po_path, generation):
            print("smart_mo_compile: PO changed while validating cached outputs; retry compilation",
                  file=sys.stderr)
            return 1
        if not config_record.quiet:
            print("smart_mo_compile: PO unchanged (tier 1: mtime+size, shard)")
        return 0

    raw_hash = sha256_file(config_record.po_path)
    if not _same_po_generation(config_record.po_path, generation):
        print("smart_mo_compile: PO changed while hashing; retry compilation", file=sys.stderr)
        return 1
    if (not config_record.force_rebuild and routing_unchanged
            and shard_tier2_hit(config_record, cache, raw_hash)):
        if not _same_po_generation(config_record.po_path, generation):
            print("smart_mo_compile: PO changed while validating cached outputs; retry compilation",
                  file=sys.stderr)
            return 1
        assert cache is not None  # narrowed by shard_tier2_hit
        refreshed = refresh_cache_stats(cache, po_mtime_ns, po_size)
        refreshed[CacheKey.PO_GENERATION] = generation
        write_cache(config_record.cache_path, refreshed)
        if not config_record.quiet:
            print("smart_mo_compile: PO unchanged (tier 2: raw hash, shard)")
        return 0

    catalog = load_po(str(config_record.po_path))
    if not _same_po_generation(config_record.po_path, generation):
        print("smart_mo_compile: PO changed while loading; retry compilation", file=sys.stderr)
        return 1
    runtime_metadata = runtime_metadata_fingerprint(catalog)
    current_map = effective_translations(catalog)
    semantic_hash = hash_catalog(catalog)
    current_docs = entry_documents(catalog, config_record.srcdir, config_record.po_dir)
    layout_hash = hash_shard_layout(catalog, config_record, msgid_to_docs=current_docs)
    if (not config_record.force_rebuild
            and shard_tier3_hit(
                config_record, cache, semantic_hash, layout_hash, runtime_metadata,
            )):
        assert cache is not None  # narrowed by shard_tier3_hit
        refreshed = refresh_cache_stats(cache, po_mtime_ns, po_size)
        refreshed[CacheKey.RAW_HASH] = raw_hash
        refreshed[CacheKey.PO_GENERATION] = generation
        refreshed[CacheKey.LAYOUT_HASH] = layout_hash
        refreshed[CacheKey.INCLUDE_SOURCE_STAMP] = _validated_include_stamp(config_record, include_stamp)
        if not _same_po_generation(config_record.po_path, generation):
            print("smart_mo_compile: PO changed while validating cached outputs; retry compilation",
                  file=sys.stderr)
            return 1
        write_cache(config_record.cache_path, refreshed)
        if not config_record.quiet:
            print("smart_mo_compile: PO unchanged (tier 3: semantic/layout hash, shard)")
        return 0

    return shard_tier4_run(
        config_record, cache=cache, catalog=catalog,
        current_map=current_map, raw_hash=raw_hash,
        semantic_hash=semantic_hash, layout_hash=layout_hash, current_docs=current_docs,
        include_stamp=include_stamp, generation=generation, runtime_metadata=runtime_metadata,
    )

