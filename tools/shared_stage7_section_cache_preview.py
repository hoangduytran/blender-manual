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
from pathlib import Path


def identity(p):
    s = p.stat()
    return [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns]


def cached_sections(rst_root, cache_path, scanner, section_type, *, version, dirty=None):
    rst_root = Path(rst_root).resolve()
    cache_path = Path(cache_path)
    if cache_path.is_symlink() or cache_path.parent.is_symlink():
        raise ValueError('Unsafe section cache path')
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = cache_path.with_suffix('.lock')
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            old = json.loads(cache_path.read_text())
        except (OSError, ValueError):
            old = {}
        if not isinstance(old, dict) or old.get('root') != str(rst_root) or old.get('version') != version or not isinstance(old.get('files'), dict):
            old = {}
        # Full validation on startup, schema change, or standalone invocation.
        # During a live session the native watcher supplies only dirty paths.
        incremental = dirty is not None and bool(old)
        if incremental:
            try:
                for name, item in old['files'].items():
                    if not name.startswith(rst_root.name+'/') or not isinstance(item['signature'],list): raise ValueError('Invalid cached record')
                    [section_type(**r) for r in item['ranges']]
            except (TypeError,ValueError,KeyError): incremental=False
        result, files = {}, dict(old['files']) if incremental else {}
        scanned = reused = 0
        if incremental:
            paths=set()
            for name in sorted(set(dirty)):
                rel=Path(name)
                directory = name.endswith('/')
                if rel.is_absolute() or not rel.parts or '..' in rel.parts or (not directory and rel.suffix!='.rst'):
                    raise ValueError('Unsafe dirty RST path')
                path=rst_root/rel
                key = path.relative_to(rst_root.parent).as_posix()
                if directory:
                    for previous in [entry for entry in files if entry.startswith(key + '/')]:
                        del files[previous]
                    if path.is_dir() and path.resolve() == path:
                        paths.update(path.rglob('*.rst'))
                else:
                    files.pop(key,None)
                    if path.is_file(): paths.add(path)
            paths = sorted(paths)
        else:
            paths=sorted(rst_root.rglob('*.rst'))
        for path in paths:
            name = path.relative_to(rst_root.parent).as_posix()
            try:
                sig = identity(path)
            except FileNotFoundError:
                continue
            prior = old.get('files', {}).get(name)
            try:
                if not isinstance(prior, dict) or prior.get('signature') != sig:
                    raise ValueError('stale')
                ranges = [section_type(**r) for r in prior['ranges']]
                reused += 1
            except (TypeError, ValueError, KeyError):
                ranges = scanner(path)
                scanned += 1
                # Do not bless a result if the source changed during scanning.
                if identity(path) != sig:
                    raise RuntimeError(f'RST changed during heading scan: {path}')
            files[name] = {'signature':sig, 'ranges':[dataclasses.asdict(r) for r in ranges]}
        for name,item in files.items():
            result[name]=[section_type(**r) for r in item['ranges']]
        if incremental: reused += len(files)-len(paths)
        new = {'root':str(rst_root),'version':version,'files':files}
        if old != new or not cache_path.is_file():
            fd, tmp = tempfile.mkstemp(prefix='.stage7-sections-', dir=cache_path.parent)
            try:
                with os.fdopen(fd,'w',encoding='utf-8') as out:
                    json.dump(new,out,ensure_ascii=False,sort_keys=True,separators=(',',':'))
                os.replace(tmp,cache_path)
            finally:
                Path(tmp).unlink(missing_ok=True)
        print('STAGE7 search_sections '+json.dumps({'scanned':scanned,'reused':reused,'files':len(files),'full_metadata_scan':not incremental}),flush=True)
        return result


def build_live_sections(config, out_path, *, dirty=None):
    from search import section_map
    from search.searchable_record import SectionRange
    from shared_resource_only_preview import MARKER, managed_root
    root = config.build_root
    rst_root = config.source_dir
    marker = root / MARKER
    if not marker.exists() and not marker.is_symlink():
        return section_map.build_section_map(rst_root), False
    root = managed_root(config.project_root, root)
    out = out_path.parent
    if out.parent != root or out.is_symlink() or out.resolve() != out:
        raise ValueError(f'Unsafe managed search destination: {out}')
    # Include scanner and constants source versions so a code edit invalidates.
    import common.constants as constants
    h = hashlib.sha256()
    for source in (Path(__file__), Path(section_map.__file__), Path(constants.__file__)):
        h.update(source.read_bytes())
    if dirty is None and 'BF_STAGE7_SECTION_DIRTY' in os.environ:
        dirty=json.loads(os.environ['BF_STAGE7_SECTION_DIRTY'])
        if not isinstance(dirty,list) or not all(isinstance(x,str) for x in dirty): raise ValueError('Invalid dirty source list')
    return cached_sections(rst_root, root/'.stage7-search-sections.json', section_map._scan_rst, SectionRange, version=h.hexdigest(),dirty=dirty), True
