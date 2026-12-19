"""Reuse search heading scans for unchanged RST files in opt-in live builds.

JSON cache, never pickle. Existing scanner remains the source of truth.
Only used from the integrated index_builder; no independent watcher.
"""
from __future__ import annotations
import dataclasses
import fcntl
import hashlib
import json
import os
import tempfile
from enum import StrEnum
from pathlib import Path

from common.build_config import dirty_search_sources
from common.constants import RST_SUFFIX

LOCK_SUFFIX = '.lock'
LOCK_FILE_MODE = 0o600
CACHE_FILENAME = '.stage7-search-sections.json'
CACHE_TEMP_PREFIX = '.stage7-sections-'
DIRECTORY_SUFFIX = '/'
PARENT_DIRECTORY = '..'
RST_GLOB = '*' + RST_SUFFIX
COMPACT_JSON_SEPARATORS = (',', ':')


class CacheField(StrEnum):
    """Keys of the JSON heading cache and of its per-file records."""

    ROOT = 'root'
    VERSION = 'version'
    FILES = 'files'
    SIGNATURE = 'signature'
    RANGES = 'ranges'


class ScanMetric(StrEnum):
    """Keys of the ``STAGE7 search_sections`` log record."""

    SCANNED = 'scanned'
    REUSED = 'reused'
    FILES = 'files'
    FULL_METADATA_SCAN = 'full_metadata_scan'


def _is_current_cache(old, rst_root, version):
    """A cache written for this source root and scanner version."""
    return (isinstance(old, dict) and old.get(CacheField.ROOT) == str(rst_root)
            and old.get(CacheField.VERSION) == version and isinstance(old.get(CacheField.FILES), dict))


def _is_safe_dirty_path(rel, is_directory):
    """A relative, non-empty path without '..', naming a directory or an RST file."""
    if rel.is_absolute() or not rel.parts or PARENT_DIRECTORY in rel.parts:
        return False
    return is_directory or rel.suffix == RST_SUFFIX


def identity(p):
    s = p.stat()
    return [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns]


def cached_sections(rst_root, cache_path, scanner, section_type, *, version, dirty=None):
    rst_root = Path(rst_root).resolve()
    cache_path = Path(cache_path)
    if cache_path.is_symlink() or cache_path.parent.is_symlink():
        raise ValueError('Unsafe section cache path')
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = cache_path.with_suffix(LOCK_SUFFIX)
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, LOCK_FILE_MODE)
    with os.fdopen(fd, 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            old = json.loads(cache_path.read_text())
        except (OSError, ValueError):
            old = {}
        if not _is_current_cache(old, rst_root, version):
            old = {}
        # Full validation on startup, schema change, or standalone invocation.
        # During a live session the native watcher supplies only dirty paths.
        incremental = dirty is not None and bool(old)
        if incremental:
            try:
                for name, item in old[CacheField.FILES].items():
                    is_valid_record = (name.startswith(rst_root.name + DIRECTORY_SUFFIX)
                                       and isinstance(item[CacheField.SIGNATURE], list))
                    if not is_valid_record: raise ValueError('Invalid cached record')
                    [section_type(**r) for r in item[CacheField.RANGES]]
            except (TypeError,ValueError,KeyError): incremental=False
        result, files = {}, dict(old[CacheField.FILES]) if incremental else {}
        scanned = reused = 0
        if incremental:
            paths=set()
            for name in sorted(set(dirty)):
                rel=Path(name)
                directory = name.endswith(DIRECTORY_SUFFIX)
                if not _is_safe_dirty_path(rel, directory):
                    raise ValueError('Unsafe dirty RST path')
                path=rst_root/rel
                key = path.relative_to(rst_root.parent).as_posix()
                if directory:
                    for previous in [entry for entry in files if entry.startswith(key + DIRECTORY_SUFFIX)]:
                        del files[previous]
                    is_real_directory = path.is_dir() and path.resolve() == path
                    if is_real_directory:
                        paths.update(path.rglob(RST_GLOB))
                else:
                    files.pop(key,None)
                    if path.is_file(): paths.add(path)
            paths = sorted(paths)
        else:
            paths=sorted(rst_root.rglob(RST_GLOB))
        for path in paths:
            name = path.relative_to(rst_root.parent).as_posix()
            try:
                sig = identity(path)
            except FileNotFoundError:
                continue
            prior = old.get(CacheField.FILES, {}).get(name)
            try:
                is_unchanged = isinstance(prior, dict) and prior.get(CacheField.SIGNATURE) == sig
                if not is_unchanged:
                    raise ValueError('stale')
                ranges = [section_type(**r) for r in prior[CacheField.RANGES]]
                reused += 1
            except (TypeError, ValueError, KeyError):
                ranges = scanner(path)
                scanned += 1
                # Do not bless a result if the source changed during scanning.
                if identity(path) != sig:
                    raise RuntimeError(f'RST changed during heading scan: {path}')
            files[name] = {CacheField.SIGNATURE: sig, CacheField.RANGES: [dataclasses.asdict(r) for r in ranges]}
        for name,item in files.items():
            result[name]=[section_type(**r) for r in item[CacheField.RANGES]]
        if incremental: reused += len(files)-len(paths)
        new = {CacheField.ROOT: str(rst_root), CacheField.VERSION: version, CacheField.FILES: files}
        needs_write = old != new or not cache_path.is_file()
        if needs_write:
            fd, tmp = tempfile.mkstemp(prefix=CACHE_TEMP_PREFIX, dir=cache_path.parent)
            try:
                with os.fdopen(fd,'w',encoding='utf-8') as out:
                    json.dump(new,out,ensure_ascii=False,sort_keys=True,separators=COMPACT_JSON_SEPARATORS)
                os.replace(tmp,cache_path)
            finally:
                Path(tmp).unlink(missing_ok=True)
        metrics = {ScanMetric.SCANNED: scanned, ScanMetric.REUSED: reused, ScanMetric.FILES: len(files),
                   ScanMetric.FULL_METADATA_SCAN: not incremental}
        print('STAGE7 search_sections '+json.dumps(metrics),flush=True)
        return result


def build_live_sections(config, out_path, *, dirty=None):
    from search import section_map
    from search.searchable_record import SectionRange
    from resources.prepared_tree import MARKER, managed_root
    root = config.build_root
    rst_root = config.source_dir
    marker = root / MARKER
    is_unmanaged_root = not marker.exists() and not marker.is_symlink()
    if is_unmanaged_root:
        return section_map.build_section_map(rst_root), False
    root = managed_root(config.project_root, root)
    out = out_path.parent
    is_managed_destination = out.parent == root and not out.is_symlink() and out.resolve() == out
    if not is_managed_destination:
        raise ValueError(f'Unsafe managed search destination: {out}')
    # Include scanner and constants source versions so a code edit invalidates.
    import common.constants as constants
    h = hashlib.sha256()
    for source in (Path(__file__), Path(section_map.__file__), Path(constants.__file__)):
        h.update(source.read_bytes())
    if dirty is None:
        dirty = dirty_search_sources(os.environ)
    return cached_sections(rst_root, root/CACHE_FILENAME, section_map._scan_rst, SectionRange, version=h.hexdigest(),dirty=dirty), True
