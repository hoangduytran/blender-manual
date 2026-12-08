"""Persistent incremental state: the per-language tier cache, the PO snapshot, purges.

The cache (``<cache_dir>/<lang>.pkl``) is advisory: shards are authoritative,
and a missing, corrupt or foreign cache only makes the next run take the full
tier-4 path. Every write is a temporary file followed by ``os.replace``.

Keys are written as plain strings. Caches written before ``tools/incremental``
existed pickled them as ``__main__.CacheKey`` (the compiler ran as a script);
:func:`read_cache` maps that class to :class:`CacheKey`, so an upgrade does not
discard those caches (which would purge ``environment.pickle`` and force a
full Sphinx re-read of every document).
"""

from __future__ import annotations

import enum
import hashlib
import io
import os
import pickle
import sys
import tempfile
from pathlib import Path

from sphinx_intl.catalog import dump_po

# Cache schema version. v3 adds `layout_hash`, because `#:` locations are
# runtime-significant in shard mode: they decide which document owns a msgid.
# v2 caches are still accepted and upgraded lazily; rejecting them would force
# a full Sphinx environment reread on the next live build.
CACHE_VERSION = 3
CACHE_COMPAT_VERSIONS = {CACHE_VERSION, 2}


class CacheKey(str, enum.Enum):
    """Field names of the per-language tier-cache pickle (`<cache_dir>/<lang>.pkl`).

    A str-enum so members double as the dict keys themselves: `cache[CacheKey.VERSION]`
    and `cache.get(CacheKey.VERSION)` need no `.value`, and because
    `CacheKey.VERSION == "version"` (with an identical hash), a pickle written
    with plain-string keys by an older build still validates and reads back
    here unchanged. Grouping the keys also keeps the read, validate, refresh,
    and write paths spelling every field the same way.
    """

    VERSION = "version"            # schema version int; gated by CACHE_COMPAT_VERSIONS
    PO_MTIME_NS = "po_mtime_ns"    # tier 1: PO st_mtime_ns
    PO_SIZE = "po_size"            # tier 1: PO st_size
    RAW_HASH = "raw_hash"          # tier 2: sha256 of raw PO bytes
    SEMANTIC_HASH = "semantic_hash"  # tier 3: blake2b of effective msgid/msgstr pairs
    LAYOUT_HASH = "layout_hash"    # tier 3: blake2b of msgid -> document routing (v3+)
    INCLUDE_SOURCE_STAMP = "include_source_stamp"  # fragment routing inputs
    PO_GENERATION = "po_generation"  # stat identity of the compiled input
    RUNTIME_METADATA = "runtime_metadata"  # gettext-visible shard metadata
    OLD_MAP = "old_map"            # effective translation baseline for the next diff
    MSGID_TO_DOCS = "msgid_to_docs"  # index: msgid -> document slugs
    DOC_TO_MSGIDS = "doc_to_msgids"  # index: document slug -> msgids
    DOC_HASHES = "doc_hashes"      # per-document emitted shard hashes


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write `data` to `path` atomically via tempfile + os.replace.

    os.replace is atomic on POSIX (single rename(2) syscall), so readers
    either see the old file or the new file -- never a half-written one.
    The tempfile lives in the same directory as the target so the rename
    cannot cross filesystem boundaries (which would defeat atomicity).
    """
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except Exception:
        # On any failure (write error, permission, disk full), clean up the
        # tempfile so it does not get gitignore-leaked or confuse a later run.
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def sha256_file(path: Path, chunk_size: int = 8192) -> str:
    """sha256 over the raw bytes of `path`, streaming in `chunk_size` chunks.

    Used by tier 2 as a fast (~50 ms on the 15 MB Vietnamese PO) "did the
    content change at all?" check, before falling through to the expensive
    `load_po` + semantic hash. sha256 is chosen over blake2b only because
    it's the more common file-content hash; the choice is not load-bearing.
    """
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(chunk_size):
            h.update(chunk)
    return h.hexdigest()


class _CacheUnpickler(pickle.Unpickler):
    """Reads caches whose keys were pickled as ``CacheKey`` of any module.

    Before tools/incremental the compiler ran as a script, so its keys were
    ``__main__.CacheKey``; that class no longer exists under ``__main__``.
    """

    def find_class(self, module: str, name: str):
        if name == "CacheKey":
            return CacheKey
        return super().find_class(module, name)


def read_cache(cache_path: Path) -> dict | None:
    """Load and validate the pickled tier cache, or return None.

    Returns None (silent fall-through) on any of:
      - cache file missing
      - read/unpickle error (corrupted)
      - missing/mismatched `version` key
      - missing any required field

    NEVER raises -- a bad cache must not break the build.
    """
    if not cache_path.is_file():
        return None
    try:
        data = _CacheUnpickler(io.BytesIO(cache_path.read_bytes())).load()
    except Exception:
        # Corrupted pickle, truncated file, permission error -- treat as no cache.
        return None
    if not isinstance(data, dict):
        return None
    version = data.get(CacheKey.VERSION)
    if version not in CACHE_COMPAT_VERSIONS:
        # Schema mismatch (older or future version) -- treat as no cache.
        return None
    required = [
        CacheKey.PO_MTIME_NS,
        CacheKey.PO_SIZE,
        CacheKey.RAW_HASH,
        CacheKey.SEMANTIC_HASH,
        CacheKey.OLD_MAP,
        CacheKey.MSGID_TO_DOCS,
        CacheKey.DOC_TO_MSGIDS,
        CacheKey.DOC_HASHES,
    ]
    if version >= 3:
        required.append(CacheKey.LAYOUT_HASH)
    if not all(k in data for k in required):
        return None
    if not isinstance(data[CacheKey.OLD_MAP], dict):
        return None
    return data


def write_cache(cache_path: Path, payload: dict) -> None:
    """Atomically write advisory cache state; log failures without aborting.

    Shards remain authoritative. A missing or corrupt cache only makes the
    next invocation take the full tier-4 path.
    """
    try:
        plain = {str(getattr(key, "value", key)): value for key, value in payload.items()}
        data = pickle.dumps(plain, protocol=pickle.HIGHEST_PROTOCOL)
        atomic_write_bytes(cache_path, data)
    except Exception as exc:
        sys.stderr.write(f"smart_mo_compile: could not write cache {cache_path}: {exc}\n")


def cache_str_set_map(cache: dict, key: str) -> dict[str, set[str]] | None:
    """Decode a cached string-to-string-set index, or reject the whole field.

    Older pickles may contain lists or tuples, so values are normalized to
    sets. Any non-string key/member returns None and forces a full rebuild.
    Empty value sets are omitted because the indexes store relationships only.
    """
    raw = cache.get(key)
    if not isinstance(raw, dict):
        return None
    out: dict[str, set[str]] = {}
    for k, values in raw.items():
        if not isinstance(k, str):
            return None
        if not isinstance(values, (set, list, tuple)):
            return None
        value_set: set[str] = set()
        for value in values:
            if not isinstance(value, str):
                return None
            value_set.add(value)
        if value_set:
            out[k] = value_set
    return out


def cache_str_map(cache: dict, key: str) -> dict[str, str] | None:
    """Decode a cached string-to-string map, or return None on bad schema.

    Partial regeneration trusts these fields only after every key and value
    has been validated. None tells the caller to use the full tier-4 path.
    """
    raw = cache.get(key)
    if not isinstance(raw, dict):
        return None
    out: dict[str, str] = {}
    for k, value in raw.items():
        if not isinstance(k, str) or not isinstance(value, str):
            return None
        out[k] = value
    return out


def partial_cache_inputs(
    cache: dict | None,
) -> tuple[dict[str, str], dict[str, set[str]], dict[str, set[str]], dict[str, str]] | None:
    """Return the four validated indexes required by partial regeneration.

    The tuple is `(old_map, msgid_to_docs, doc_to_msgids, doc_hashes)`. If any
    field is absent or malformed, returning None prevents partial mutation of
    incomplete state and makes the caller perform a full rebuild.
    """
    if cache is None:
        return None
    old_map = cache_str_map(cache, CacheKey.OLD_MAP)
    msgid_to_docs = cache_str_set_map(cache, CacheKey.MSGID_TO_DOCS)
    doc_to_msgids = cache_str_set_map(cache, CacheKey.DOC_TO_MSGIDS)
    doc_hashes = cache_str_map(cache, CacheKey.DOC_HASHES)
    if old_map is None or msgid_to_docs is None or doc_to_msgids is None or doc_hashes is None:
        return None
    return old_map, msgid_to_docs, doc_to_msgids, doc_hashes


def refresh_cache_stats(cache: dict, mtime_ns: int, size: int) -> dict:
    """Return a copy of `cache` with refreshed tier-1 (mtime+size) fields."""
    out = dict(cache)
    out[CacheKey.PO_MTIME_NS] = mtime_ns
    out[CacheKey.PO_SIZE] = size
    return out


def build_shard_cache_payload(
    *, po_mtime_ns: int, po_size: int, raw_hash: str, semantic_hash: str,
    layout_hash: str, new_map: dict[str, str],
    msgid_to_docs: dict[str, set[str]], doc_to_msgids: dict[str, set[str]],
    doc_hashes: dict[str, str],
) -> dict:
    """Assemble the complete v3 cache committed after a successful tier 4.

    `old_map` is the effective translation baseline for the next PO diff;
    `layout_hash` tracks PO `#:` placement data that affects shard routing;
    the two relationship indexes drive partial shard selection; `doc_hashes`
    records the resulting shard state. PO stat fields describe the input
    generation used to produce the shards, not a later save.
    """
    return {
        CacheKey.VERSION: CACHE_VERSION,
        CacheKey.PO_MTIME_NS: po_mtime_ns,
        CacheKey.PO_SIZE: po_size,
        CacheKey.RAW_HASH: raw_hash,
        CacheKey.SEMANTIC_HASH: semantic_hash,
        CacheKey.LAYOUT_HASH: layout_hash,
        CacheKey.OLD_MAP: new_map,
        CacheKey.MSGID_TO_DOCS: msgid_to_docs,
        CacheKey.DOC_TO_MSGIDS: doc_to_msgids,
        CacheKey.DOC_HASHES: doc_hashes,
    }


def write_po_snapshot(catalog, snapshot_path: Path) -> None:
    """Atomically persist `catalog` as a normalised .po reference.

    Uses sphinx_intl.catalog.dump_po(width=4096) so long msgid/msgstr lines
    are not wrapped -- mirrors `msgmerge --no-wrap`. The wide width keeps
    the text representation stable across runs; without it babel's
    default 76-column wrap would produce spurious whole-file diffs.
    """
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(
        prefix=snapshot_path.name + ".", dir=str(snapshot_path.parent),
    )
    os.close(fd)
    try:
        dump_po(tmp, catalog, width=4096)
        os.replace(tmp, snapshot_path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def unlink_quiet(path: Path) -> bool:
    """Unlink `path` if it exists; swallow OSError. Returns True on actual removal."""
    if not path.is_file():
        return False
    try:
        path.unlink()
        return True
    except OSError as exc:
        sys.stderr.write(
            f"smart_mo_compile: could not unlink {path}: {exc}\n"
        )
        return False


def purge_legacy_sidecars(po_path: Path, *, quiet: bool) -> None:
    """Unlink obsolete sidecar files adjacent to the canonical PO.

    An earlier compiler wrote `<po>.cache`, `<po>.hash`, and `<po>.lock`
    next to `blender_manual.po`. The current cache and lock live under
    `<cache_dir>`, and the `.hash` sidecar is no longer used. The files are
    gitignored, so removal does not remove tracked translation input.
    """
    removed: list[str] = []
    for ext in ("cache", "hash", "lock"):
        sidecar = po_path.with_name(po_path.name + f".{ext}")
        if unlink_quiet(sidecar):
            removed.append(sidecar.name)
    if removed and not quiet:
        print(
            "smart_mo_compile: removed stale legacy sidecar(s): "
            + ", ".join(removed)
        )


def purge_stale_environment_pickle(doctree_dir: Path, *, quiet: bool) -> bool:
    """Unlink `environment.pickle` carrying legacy global-.mo dependencies.

    The legacy code path registered every doc as depending on
    `blender_manual.mo`. After the shard flip, those entries in
    `environment.pickle` point at the (now unused) global .mo and Sphinx
    keeps treating every doc as outdated. Wiping the pickle forces a
    one-time environment rebuild; subsequent runs are no-ops because the
    presence of `<cache_dir>/<lang>.pkl` gates this purge to first-run only.

    Returns True if the pickle was unlinked (for logging by the caller).
    """
    pickle_path = doctree_dir / "environment.pickle"
    if not pickle_path.is_file():
        return False
    try:
        pickle_path.unlink()
    except OSError as exc:
        sys.stderr.write(
            f"smart_mo_compile: could not purge {pickle_path}: {exc}\n"
        )
        return False
    if not quiet:
        print(
            "smart_mo_compile: purged stale environment.pickle "
            "(legacy global-mo dependency)"
        )
    return True

