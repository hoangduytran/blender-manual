"""Selective MO compilation: split the PO into one MO shard per document.

Shards live under ``<shard_root>/<lang>/LC_MESSAGES/<docname>.mo``. With
``gettext_compact = False`` in conf.py Sphinx loads each document's
translations from its own shard, so rewriting one shard invalidates only the
documents that use its entries. Every RST gets a shard (header-only when
untranslated); effective entries with no resolvable page go to
``__orphan__.mo``. A shard is rewritten only when its runtime contents change.
"""

from __future__ import annotations

import gettext
import hashlib
import io
import struct
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from babel.messages.catalog import Catalog
from babel.messages.mofile import write_mo

from common.page_mapping import (  # type: ignore[import-not-found]
    doc_slug,
    doc_source,
    documents_to_entries,
    entry_documents,
    entry_key,
    is_effective_translation,
    msgstr_text,
)
from incremental.run_config import ShardRunConfig
from incremental.state import atomic_write_bytes, unlink_quiet

# Special slug for msgids with no resolvable `#:` location -- their shard is
# loaded by Sphinx but referenced by no doc, so its mtime invalidates nothing.
ORPHAN_SLUG = "__orphan__"
_NON_RUNTIME_MO_HEADERS = {"last-translator", "language-team", "po-revision-date", "pot-creation-date"}


def hash_catalog(catalog) -> str:
    """blake2b over sorted (msgid, msgstr) pairs of effective translations only.

    Stability properties this gives us:
      - PO header churn (e.g. POT-Creation-Date bumps) does NOT change the hash.
      - Toggling `fuzzy` on/off for an unaffected msgid does NOT change it.
      - The hash matches what is in the compiled .mo, so a PO -> MO -> PO
        round trip is stable.

    blake2b is used (not sha256) for speed on the 15 MB Vietnamese catalog and
    because we only need collision resistance for cache invalidation, not for
    cryptographic security.
    """
    h = hashlib.blake2b(digest_size=32)
    pairs = []
    for message in catalog:                                  # Babel iteration already skips obsolete entries.
        if not is_effective_translation(message):
            continue
        pairs.append((entry_key(message), msgstr_text(message)))
    pairs.sort()                                             # Deterministic order across runs / Babel versions.
    for msgid, msgstr in pairs:
        h.update(msgid.encode("utf-8"))
        h.update(b"\x00")                                    # NUL separator (cannot appear inside the strings).
        h.update(msgstr.encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()


def hash_shard_layout(
    catalog, config_record: ShardRunConfig, *, msgid_to_docs: dict[str, set[str]] | None = None,
) -> str:
    """Hash the effective msgid -> document-slug mapping for shard placement.

    In the monolithic PO, `#:` location comments look like translator metadata,
    but this helper uses them as build data: they decide which per-document
    `.mo` shard receives each msgid. Header churn and line-number-only changes
    still collapse away, but moving an effective translation to another RST
    invalidates the hash and forces a full shard layout refresh.
    """
    if msgid_to_docs is None:
        msgid_to_docs = entry_documents(catalog, config_record.srcdir, config_record.po_dir)
    h = hashlib.blake2b(digest_size=32)
    rows: list[tuple[str, tuple[str, ...]]] = []
    for message in catalog:
        if not is_effective_translation(message):
            continue
        msgid = entry_key(message)
        rows.append((msgid, tuple(sorted(msgid_to_docs.get(msgid, ())))))
    rows.sort()
    for msgid, slugs in rows:
        h.update(msgid.encode("utf-8"))
        h.update(b"\x00")
        for slug in slugs:
            h.update(slug.encode("utf-8"))
            h.update(b"\x00")
        h.update(b"\x00")
    return h.hexdigest()


def index_messages_by_id(catalog) -> dict[str, object]:
    """Build `{collapsed-msgid: Message}` for effective translations only."""
    return {entry_key(m): m for m in catalog if is_effective_translation(m)}


def copy_message_into(sub_catalog, message) -> None:
    """Add `message` (a babel Message) to `sub_catalog` preserving its fields.

    Locations/flags/comments/context are forwarded verbatim so the shard's
    .mo is a faithful subset of the source catalog.
    """
    sub_catalog.add(
        id=message.id,
        string=message.string,
        locations=message.locations or (),
        flags=set(message.flags or ()),
        auto_comments=list(message.auto_comments or ()),
        user_comments=list(message.user_comments or ()),
        context=message.context,
    )


def new_sub_catalog(source_catalog):
    """Create an empty sub-catalog that inherits the source catalog headers.

    Inheriting `mime_headers` is what carries `Plural-Forms`,
    `Content-Type`, `Language`, etc. into the shard's .mo so `ngettext()`
    callsites keep working.
    """
    if Catalog is None:
        raise RuntimeError("babel.messages.catalog.Catalog is unavailable")
    sub = Catalog(locale=source_catalog.locale)
    sub.mime_headers = source_catalog.mime_headers
    return sub


def collect_rst_slugs(config_record: ShardRunConfig) -> set[str]:
    """Return doc slugs for every `.rst` under `srcdir` (recursive)."""
    srcdir_r = config_record.srcdir
    out: set[str] = set()
    for rst in srcdir_r.rglob("*.rst"):
        slug = doc_slug(rst, srcdir_r)
        if slug is not None:
            out.add(slug)
    return out


def populate_translated_shards(
    catalog, doc_to_msgids: dict[str, set[str]], msg_by_id: dict[str, object],
) -> dict[str, object]:
    """Build the {slug: sub-catalog} map for slugs that have translations."""
    shards: dict[str, object] = {}
    for slug, msgids in doc_to_msgids.items():
        sub = new_sub_catalog(catalog)
        for mid in sorted(msgids):
            message = msg_by_id.get(mid)
            if message is not None:
                copy_message_into(sub, message)
        shards[slug] = sub
    return shards


def add_empty_shards_for_untranslated(
    catalog, shards: dict[str, object], config_record: ShardRunConfig,
) -> None:
    """Insert header-only shards for every RST that has no translations.

    Without these, `gettext_compact = False` triggers a `catalog not found`
    warning per untranslated doc. Empty shards are byte-stable, so once
    written they hit the skip-on-identical-bytes branch forever after.
    """
    for slug in collect_rst_slugs(config_record):
        if slug not in shards:
            shards[slug] = new_sub_catalog(catalog)


def add_orphan_shard(
    catalog, shards: dict[str, object], msgid_to_docs: dict[str, set[str]],
    msg_by_id: dict[str, object],
) -> int:
    """Collect msgids with no resolvable doc and stash them in the orphan shard.

    Returns the number of orphan msgids collected. The orphan shard is
    loaded by Sphinx but referenced by no doc, so its mtime invalidates
    nothing -- it just keeps the translations reachable at runtime.
    """
    orphan_ids = [mid for mid in msg_by_id.keys() if mid not in msgid_to_docs]
    if not orphan_ids:
        return 0
    sub = new_sub_catalog(catalog)
    for mid in sorted(orphan_ids):
        copy_message_into(sub, msg_by_id[mid])
    shards[ORPHAN_SLUG] = sub
    return len(orphan_ids)


def catalog_to_shards(
    catalog, config_record: ShardRunConfig, *, msgid_to_docs: dict[str, set[str]] | None = None,
) -> tuple[dict[str, object], dict[str, set[str]], dict[str, set[str]], int]:
    """Split `catalog` into one sub-Catalog per doc slug.

    Returns `(shards, msgid_to_docs, doc_to_msgids, orphan_count)`.

    Every RST under `srcdir` gets a shard (empty if untranslated). msgids
    with no resolvable `#:` location land in the `__orphan__` shard.
    """
    if msgid_to_docs is None:
        msgid_to_docs = entry_documents(catalog, config_record.srcdir, config_record.po_dir)
    doc_to_msgids = documents_to_entries(msgid_to_docs)
    msg_by_id = index_messages_by_id(catalog)

    shards = populate_translated_shards(catalog, doc_to_msgids, msg_by_id)
    add_empty_shards_for_untranslated(catalog, shards, config_record)
    orphan_count = add_orphan_shard(catalog, shards, msgid_to_docs, msg_by_id)
    return shards, msgid_to_docs, doc_to_msgids, orphan_count


def serialize_catalog_to_bytes(catalog) -> bytes:
    """Return the canonical .mo binary for `catalog` (in-memory)."""
    buf = io.BytesIO()
    write_mo(buf, catalog)
    return buf.getvalue()


def shard_target_path(config_record: ShardRunConfig, slug: str) -> Path:
    """Return the on-disk path for the shard identified by `slug`."""
    return config_record.shard_lc_dir / f"{slug}.mo"


def existing_shard_slugs(lc_dir: Path) -> set[str]:
    """Return the slug for every `.mo` currently under `lc_dir`."""
    if not lc_dir.is_dir():
        return set()
    out: set[str] = set()
    for mo in lc_dir.rglob("*.mo"):
        rel = mo.relative_to(lc_dir)
        out.add(PurePosixPath(rel.with_suffix("").as_posix()).as_posix())
    return out


def _runtime_catalog(data: bytes) -> tuple[dict, dict]:
    catalog = gettext.GNUTranslations(io.BytesIO(data))
    # GNU gettext's decoded keys preserve both context and plural indices.
    messages = {key: value for key, value in catalog._catalog.items() if key != ""}
    headers = _runtime_headers(catalog)
    return messages, headers


def _runtime_headers(catalog: gettext.GNUTranslations) -> dict[str, str]:
    return {key: value for key, value in catalog.info().items() if key not in _NON_RUNTIME_MO_HEADERS}


def runtime_metadata_fingerprint(catalog) -> tuple[tuple[str, str], ...]:
    """Use the same metadata gettext actually reads from an emitted shard."""
    header_only = serialize_catalog_to_bytes(new_sub_catalog(catalog))
    return tuple(sorted(_runtime_headers(gettext.GNUTranslations(io.BytesIO(header_only))).items()))


def write_shard_if_changed(target: Path, new_bytes: bytes) -> bool:
    """Replace a shard unless its messages and runtime headers are unchanged.

    Keep the byte-equality fast path. On a mismatch, ignore only translator
    and timestamp metadata; never ignore plural rules or encoding changes.
    """
    if target.is_file():
        try:
            existing = target.read_bytes()
        except OSError:
            existing = None
        if existing == new_bytes:
            return False
        if existing is not None:
            try:
                if _runtime_catalog(existing) == _runtime_catalog(new_bytes):
                    return False
            except (OSError, ValueError, LookupError, struct.error):
                pass  # Replace an unreadable existing shard.
    target.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(target, new_bytes)
    return True


def unlink_stale_shards(
    lc_dir: Path, desired_slugs: set[str],
) -> int:
    """Remove on-disk shards whose slug is not in `desired_slugs`.

    Returns the count of unlinked files. The orphan shard is never deleted
    here -- it is always in `desired_slugs` when it is in use.
    """
    if not lc_dir.is_dir():
        return 0
    deleted = 0
    for slug in existing_shard_slugs(lc_dir) - desired_slugs:
        path = lc_dir / f"{slug}.mo"
        try:
            path.unlink()
            deleted += 1
        except OSError as exc:
            sys.stderr.write(
                f"smart_mo_compile: could not unlink stale shard {path}: {exc}\n"
            )
    return deleted


def emit_shards(
    shards: dict[str, object], config_record: ShardRunConfig,
) -> tuple[int, int, int]:
    """Write/skip every shard and remove stale ones.

    Returns `(written, skipped, deleted)`. Byte-identical shards are
    skipped without touching mtime (the rule that makes Sphinx see no
    invalidation for unchanged docs).
    """
    config_record.shard_lc_dir.mkdir(parents=True, exist_ok=True)

    written = 0
    skipped = 0
    for slug, sub in shards.items():
        target = shard_target_path(config_record, slug)
        new_bytes = serialize_catalog_to_bytes(sub)
        if write_shard_if_changed(target, new_bytes):
            written += 1
        else:
            skipped += 1

    deleted = unlink_stale_shards(
        config_record.shard_lc_dir, set(shards.keys()),
    )
    return written, skipped, deleted


def delete_stale_global_mo(mo_path: Path) -> None:
    """Remove a legacy monolithic `blender_manual.mo` if present.

    Once the shard path is active, the global .mo is dead weight and risks
    confusing Sphinx if `locale_dirs` is ever misconfigured. The file is
    gitignored, so deletion is safe.
    """
    if mo_path.is_file():
        try:
            mo_path.unlink()
        except OSError as exc:
            sys.stderr.write(
                f"smart_mo_compile: could not unlink legacy {mo_path}: {exc}\n"
            )


def hash_sub_catalog(catalog) -> str:
    """Stable hash for a shard sub-catalog (alias of `hash_catalog`)."""
    return hash_catalog(catalog)


def build_doc_hashes(shards: dict[str, object]) -> dict[str, str]:
    """Build the persisted `{slug: semantic shard hash}` bookkeeping map.

    Partial runs copy unchanged values forward and replace entries for shards
    they rewrite or delete, keeping cache state aligned with the shard tree.
    """
    return {slug: hash_sub_catalog(sub) for slug, sub in shards.items()}


def rst_path_for_slug(config_record: ShardRunConfig, slug: str) -> Path:
    """Return the RST path for a Sphinx doc slug."""
    return doc_source(config_record.srcdir, slug)


def build_doc_shard(catalog, doc_msgids: set[str], msg_by_id: dict[str, object]):
    """Build one doc shard from a msgid set and current effective messages."""
    sub = new_sub_catalog(catalog)
    for mid in sorted(doc_msgids):
        message = msg_by_id.get(mid)
        if message is not None:
            copy_message_into(sub, message)
    return sub


def copy_doc_index(index: dict[str, set[str]]) -> dict[str, set[str]]:
    """Deep-copy a `{str: set[str]}` index."""
    return {k: set(v) for k, v in index.items()}


def apply_changed_msgid_doc_moves(
    *, changed_msgids: set[str], current_map: dict[str, str],
    old_msgid_to_docs: dict[str, set[str]],
    current_changed_docs: dict[str, set[str]],
    new_msgid_to_docs: dict[str, set[str]],
    new_doc_to_msgids: dict[str, set[str]],
) -> tuple[set[str], bool]:
    """Apply changed msgids to mutable copies of both relationship indexes.

    For each msgid, remove stale doc edges, add current edges, and drop the
    msgid entirely when its translation is no longer effective. Both old and
    current doc slugs are returned because either side may need its shard
    rewritten. `orphan_changed` requests a separate orphan-shard refresh.

    Returns `(affected_doc_slugs, orphan_changed)`. The caller owns the copied
    indexes; the cache loaded from disk is not mutated.
    """
    affected_docs: set[str] = set()
    orphan_changed = False
    for mid in changed_msgids:
        old_docs = set(old_msgid_to_docs.get(mid, set()))
        current_docs = set(current_changed_docs.get(mid, set()))
        index_docs = current_docs if mid in current_map else set()
        current_orphan = mid in current_map and not current_docs
        affected_docs.update(old_docs)
        affected_docs.update(current_docs)

        if old_docs:
            for slug in old_docs - index_docs:
                msgids = new_doc_to_msgids.get(slug)
                if msgids is not None:
                    msgids.discard(mid)
                    if not msgids:
                        new_doc_to_msgids.pop(slug, None)

        if mid in current_map and index_docs:
            new_msgid_to_docs[mid] = index_docs
            for slug in index_docs:
                new_doc_to_msgids.setdefault(slug, set()).add(mid)
        else:
            new_msgid_to_docs.pop(mid, None)

        if current_orphan or (mid not in current_map and not old_docs):
            orphan_changed = True
    return affected_docs, orphan_changed


@dataclass(frozen=True)
class ShardWriteResult:
    """Outcome of syncing one shard (a document shard or the orphan shard).

    Replaces the former cryptic `(written, skipped, deleted, semantic_hash)`
    4-tuple. At most one of the three counts is 1 and the rest are 0, so the
    partial-run loop can add them straight into its running totals:

      * ``written``  -- the shard's bytes changed and were atomically replaced;
      * ``skipped``  -- the shard was byte-identical, so its mtime is untouched;
      * ``deleted``  -- a stale shard with no remaining content was unlinked.

    A run that finds nothing to delete reports all three as 0.

    ``semantic_hash`` is the blake2b of the emitted sub-catalog, or ``None``
    when no shard remains (deleted, or never existed). The caller stores the
    hash under the slug, or drops the slug from its doc-hash index on ``None``.
    """

    written: int = 0
    skipped: int = 0
    deleted: int = 0
    semantic_hash: str | None = None


def write_or_delete_doc_shard(
    *, catalog, slug: str, doc_msgids: set[str], msg_by_id: dict[str, object],
    config_record: ShardRunConfig,
) -> ShardWriteResult:
    """Bring one document shard into sync with the current catalog.

    A removed RST with no remaining msgids deletes its stale shard. Otherwise
    a header-only or translated shard is emitted and identical bytes preserve
    the existing mtime. See :class:`ShardWriteResult` for the returned fields.
    """
    target = shard_target_path(config_record, slug)
    rst_exists = rst_path_for_slug(config_record, slug).is_file()
    if not rst_exists and not doc_msgids:
        if unlink_quiet(target):
            return ShardWriteResult(deleted=1)
        return ShardWriteResult()

    sub = build_doc_shard(catalog, doc_msgids, msg_by_id)
    new_bytes = serialize_catalog_to_bytes(sub)
    if write_shard_if_changed(target, new_bytes):
        return ShardWriteResult(written=1, semantic_hash=hash_sub_catalog(sub))
    return ShardWriteResult(skipped=1, semantic_hash=hash_sub_catalog(sub))


def write_or_delete_orphan_shard(
    *, catalog, orphan_ids: set[str], msg_by_id: dict[str, object],
    config_record: ShardRunConfig,
) -> ShardWriteResult:
    """Bring `__orphan__.mo` into sync with unlocated effective msgids.

    Empty input removes the old orphan shard. Otherwise the function writes
    or skips it using the same byte-identity rule as document shards. See
    :class:`ShardWriteResult` for the returned fields.
    """
    target = shard_target_path(config_record, ORPHAN_SLUG)
    if not orphan_ids:
        if unlink_quiet(target):
            return ShardWriteResult(deleted=1)
        return ShardWriteResult()
    sub = new_sub_catalog(catalog)
    for mid in sorted(orphan_ids):
        message = msg_by_id.get(mid)
        if message is not None:
            copy_message_into(sub, message)
    new_bytes = serialize_catalog_to_bytes(sub)
    if write_shard_if_changed(target, new_bytes):
        return ShardWriteResult(written=1, semantic_hash=hash_sub_catalog(sub))
    return ShardWriteResult(skipped=1, semantic_hash=hash_sub_catalog(sub))

