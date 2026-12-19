#!/usr/bin/env python3
# Apache License, Version 2.0
"""Compile one large translation catalog into incremental per-document shards.

Reader orientation
------------------
Blender's translators maintain one GNU gettext PO file per language, for
example::

    locale/vi/LC_MESSAGES/blender_manual.po

The PO is human-editable source data. Sphinx renders translated HTML from
compiled binary MO catalogs. This module is the bridge between those forms:
it keeps the monolithic PO as the translator-facing source of truth, but
publishes one generated MO file per Sphinx document for runtime builds.

The surrounding build invokes this module before Sphinx. A normal build runs
it once; ``sphinx-autobuild`` runs it as a pre-build hook whenever a watched
RST or PO changes. English is the source language and is therefore a no-op.

Evidence used by this explanation
---------------------------------
The legacy behavior below is derived from the examined baseline checkout, not
from benchmark estimates or an assumed Sphinx implementation:

* its ``requirements.txt`` pins Sphinx 9.1.0 and sphinx-autobuild 2025.8.25;
* its ``Makefile`` defines ``livehtml`` as one direct sphinx-autobuild command
  with no ``--watch`` or ``--pre-build`` arguments;
* its ``manual/conf.py`` sets ``locale_dirs = ["../locale/"]`` and
  ``gettext_compact = "blender_manual"`` and does not override
  ``gettext_auto_build``;
* Sphinx 9.1.0 supplies the default ``gettext_auto_build = True`` and the
  relevant behavior in ``Builder.compile_update_catalogs()``,
  ``Environment.find_files()``, ``_has_doc_changed()``, and
  ``CatalogInfo.is_outdated()/write_mo()``; and
* sphinx-autobuild 2025.8.25 constructs its watched set as the source
  directory plus explicit ``--watch`` directories.

The replacement behavior is derived from this module, the current ``Makefile``
and ``manual/conf.py``, and ``build_files/extensions/i18n_shards.py``. Function
names are included below so each claim has a direct review route.

Shortcomings of the legacy Sphinx setup
---------------------------------------
The baseline manual build used these settings and no separate compiler::

    locale_dirs = ["../locale/"]
    gettext_compact = "blender_manual"
    # gettext_auto_build retained Sphinx's default value: True

The examined Vietnamese PO in that checkout is 15,595,446 bytes. The following
limitations follow directly from the configuration and pinned dependency code.

1. PO edits are invisible to the live watcher.

   The baseline passes ``./manual`` as sphinx-autobuild's source directory and
   supplies no ``--watch`` argument. sphinx-autobuild 2025.8.25 builds
   ``watch_dirs`` from that source directory plus explicit ``--watch`` values;
   therefore ``locale/vi/LC_MESSAGES/blender_manual.po`` is not in the watched
   set and saving it is not itself a watcher event.

2. One catalog change invalidates the whole manual.

   ``gettext_compact = "blender_manual"`` maps every document to the same
   ``blender_manual.mo`` domain. Sphinx 9.1.0
   ``Environment.find_files()`` iterates over every found document, computes
   that document's domain, and calls ``note_dependency()`` with the matching MO.
   Its outdated-file check then compares every recorded dependency mtime with
   the document's last-read time. With one shared domain, the same MO path is
   recorded and checked for every document.

3. Sphinx's automatic compiler understands timestamps, not meaning.

   Sphinx 9.1.0 ``CatalogInfo.is_outdated()`` returns true when the MO is absent
   or its mtime is older than the PO mtime. It performs no byte or semantic
   comparison. Consequently a newer PO timestamp is sufficient to select the
   catalog for ``compile_update_catalogs()``; whether a ``msgstr`` changed is
   not part of that decision.

4. Selected updates read and write the monolithic catalog.

   ``CatalogInfo.write_mo()`` opens and parses the selected PO, then opens
   ``blender_manual.mo`` and serializes the resulting catalog. Because the
   configured domain is global, that code has no per-document catalog files to
   select or preserve independently.

5. The pinned writer has neither a temporary-file commit nor a locale lock.

   ``CatalogInfo.mo_path`` places the MO beside its PO in
   ``locale/<lang>/LC_MESSAGES``. ``CatalogInfo.write_mo()`` opens that final
   path directly with ``open(..., "wb")`` and writes to it. The Sphinx method
   contains no temporary path, ``os.replace()``, or per-language file lock.

Design used here
----------------
The replacement keeps translation authoring and runtime delivery separate.
The canonical monolithic PO remains the input used by the repository's
``make gettext`` and ``tools/translations/update_po.py`` workflows. Runtime
catalogs are generated build products under::

    build/.i18n_shards/locale/<lang>/LC_MESSAGES/<document-slug>.mo

The implementation addresses the legacy problems as follows.

1. Run before Sphinx and explicitly watch translation input.

   The current Make targets call this module before one-shot builds and pass it
   through ``sphinx-autobuild --pre-build`` for live builds. Those live recipes
   also pass ``--watch locale/<lang>/LC_MESSAGES`` and explicit ``--ignore``
   globs for MO, hash, lock, shard-root, and cache-root outputs. These command
   arguments place the PO in the watched set and generated outputs in the
   ignored set.

2. Give each document its own gettext domain.

   Runtime ``conf.py`` sets ``gettext_compact = False``. Sphinx then maps a
   document such as ``modeling/meshes/introduction`` to a catalog with the same
   slug. This module resolves each PO ``#:`` source location back to an RST,
   converts it to that slug, and copies the effective message into the matching
   sub-catalog. ``i18n_shards._env_get_outdated()`` checks the shard path
   derived from each found docname, rather than a shared global MO path.

   Every RST receives a shard, including a header-only shard when the page has
   no translated messages; this is implemented by
   ``_add_empty_shards_for_untranslated()``. Effective messages with no safe,
   resolvable RST location are kept in ``__orphan__.mo``. The extension only
   asks for shard paths derived from ``env.found_docs``, so the orphan shard is
   not assigned as a dependency of every page.

3. Make this module the only runtime MO writer.

   Runtime ``conf.py`` sets ``gettext_auto_build = False`` and searches the
   generated shard root before the canonical locale tree. In Sphinx 9.1.0,
   ``Builder.compile_catalogs()`` returns immediately when that setting is
   false. A stale legacy ``blender_manual.mo`` is removed by
   ``_delete_stale_global_mo()`` after shard emission.

4. Avoid work progressively, from cheap metadata checks to targeted writes.

   The per-language cache is evaluated in increasing cost order:

   * Tier 1 compares PO ``mtime_ns`` and size and verifies that the shard tree
     still exists. A hit performs no PO content read or PO parse; the cache
     file itself has already been read by ``_read_cache()``.
   * Tier 2 computes a raw SHA-256. A hit handles a touched but byte-identical
     PO by refreshing only the cached stat fields.
   * Tier 3 parses the PO and compares two BLAKE2 hashes. The semantic hash
     contains only effective ``msgid``/``msgstr`` pairs; headers, comments,
     empty translations, and fuzzy translations do not masquerade as runtime
     content. The layout hash separately records ``msgid``-to-document routing,
     so moving a message between RST files cannot be mistaken for no change.
   * Tier 4 regenerates catalogs after a cache miss, or unconditionally when
     ``--force-rebuild`` requests bypassing tiers 1 through 3.

   A valid cache also stores the previous effective translation map and both
   ``msgid -> documents`` and ``document -> msgids`` indexes. When
   ``_partial_cache_inputs()`` validates those structures and the layout hash
   is unchanged, ``_shard_tier4_partial_run()`` diffs changed msgids, combines
   their old and current document edges, and rewrites or deletes only those
   document shards plus the orphan shard when necessary. A failed validation,
   changed layout hash, or missing shard directory returns ``False`` to
   ``_shard_tier4_run()``, which performs the full split.

5. Preserve mtimes when output bytes are unchanged.

   Each sub-catalog is serialized in memory and compared with its existing MO.
   ``_write_shard_if_changed()`` returns without opening the destination when
   the byte strings match. The shard mtime therefore remains unchanged for
   byte-identical serialized output and advances when atomic replacement writes
   different bytes.

6. Detect generated-MO changes without touching RSTs in live mode.

   Sphinx 9.1.0 ``Environment.find_files()`` obtains catalog paths from
   ``CatalogRepository.catalogs``; that repository enumerates PO files. This
   runtime shard tree contains generated MO files only, so the current
   ``i18n_shards`` extension performs the missing check explicitly: it compares
   each found document's shard mtime with ``env.all_docs[docname]`` and returns
   only documents whose shard is newer.

   Live targets pass ``--no-touch-rst`` because the PO watcher already starts
   Sphinx and the extension supplies per-shard invalidation. The watched source
   directory includes those RST files, so changing an RST mtime is itself an
   additional watcher event. One-shot recipes do not pass ``--no-touch-rst``;
   their fallback touches only RSTs selected by changed msgids or document
   shard hashes. A normalized PO snapshot and cached document hashes provide
   the baselines for that fallback.

7. Publish a consistent per-language state.

   A POSIX advisory lock serializes concurrent compiler runs for one language.
   ``_atomic_write_bytes()`` uses ``mkstemp`` followed by ``os.replace()`` for
   MO shards and cache data; ``_write_po_snapshot()`` uses the same temporary
   file and replace pattern. In both full and partial paths, the calls are
   ordered as shard updates, legacy-MO removal, snapshot write, then cache
   write. On a run where ``_read_cache()`` returns ``None``, stale doctree state
   and obsolete sidecars are removed before cache-tier evaluation.

Runtime route for reviewers
---------------------------
The orchestration path is deliberately linear::

    main
      -> _parse_args                  create one ShardRunConfig
      -> _main_shard                  validate PO, create dirs, acquire lock
      -> _shard_locked_body           evaluate cache tiers 1 through 3
      -> _shard_tier4_run             select partial or full regeneration
         -> _shard_tier4_partial_run  update only affected indexes and shards
         -> _catalog_to_shards        full msgid/document partition fallback
         -> _emit_shards              write changed bytes, delete stale shards

Transient catalogs, maps, and hashes remain local to the operation that owns
them. Parsed options and all derived paths live in the same ``ShardRunConfig``
instance passed through the pipeline.

Persistent artifacts
--------------------
With the current Make arguments and CLI defaults, generated state lives under
the build directory alongside the Sphinx doctrees::

    <cache_dir>/<lang>.pkl
        Stat fields, raw/semantic/layout hashes, translation baseline,
        msgid/document indexes, and per-document shard hashes.

    <cache_dir>/<lang>.po.snapshot
        Normalized previous PO used by the RST-touch fallback.

    <cache_dir>/<lang>.lock
        Per-language advisory lock file.

    <shard_root>/<lang>/LC_MESSAGES/<document-slug>.mo
        Generated runtime catalogs consumed by Sphinx.

The monolithic PO is the translator input and shard MOs are generated runtime
output. In both regeneration paths, ``_write_cache()`` is called after shard
and snapshot writes; its atomic replacement leaves either the previous cache
bytes or the newly assembled payload, rather than an in-place partial pickle.
"""

# `from __future__ import annotations` keeps type hints (e.g. `int | None`) as
# strings at runtime, so the file imports cleanly on Python 3.9 as well as 3.10+.
from __future__ import annotations

import argparse   # CLI argument parsing (--language, --srcdir, etc.).
import fcntl      # POSIX advisory file lock (LOCK_EX) -- serialises concurrent runs.
import hashlib    # blake2b for the semantic hash; sha256 for the raw-bytes tier.
import io         # BytesIO for in-memory shard composition (byte-compare before write).
import json
import os         # os.utime (mtime stamping), os.replace (atomic rename), os.fdopen.
import pickle     # tiered-cache file format (mtime + hashes + old_map).
from functools import cached_property
import sys        # sys.stderr / sys.exit / __name__ entry point.
import tempfile   # mkstemp / NamedTemporaryFile for atomic writes to .mo, .hash, .cache.
import time       # tier-4 wall-time logging.
import dataclasses  # dataclasses.replace() on the frozen build config
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath  # PurePosixPath for shard slug normalisation.

# Cache schema version. v3 adds `layout_hash`, because `#:` locations are
# runtime-significant in shard mode: they decide which document owns a msgid.
# v2 caches are still accepted and upgraded lazily; rejecting them would force
# a full Sphinx environment reread on the next live build.
# (The version itself is compiler_keys.CACHE_VERSION, shared with the receipt.)
_LEGACY_CACHE_VERSIONS = {2, 3}
# First schema versions that carry each optional cache field.
_LAYOUT_HASH_SINCE = 3
_RUNTIME_META_SINCE = 4
# Read size for streaming a file through SHA-256.
_HASH_CHUNK_BYTES = 8192


# tools/ on sys.path so the canonical build configuration is importable when
# this file runs as a script (python3 tools/translations/smart_mo_compile.py).
_TOOLS_DIR = Path(__file__).resolve().parents[1]
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))
from common.semantic_identity import (  # noqa: E402
    effective_translation, message_key, message_value, mo_context,
    runtime_metadata, semantic_digest, snapshot_contexts,
)
from translations import compiler_receipt as _receipt  # noqa: E402
from translations import fragment_owners  # noqa: E402
# CacheKey moved to compiler_keys (shared with the receipt); it stays importable
# from here for callers and for pickles written by older builds that name it here.
from translations.compiler_keys import (  # noqa: E402
    CACHE_VERSION, CacheKey, CompilationMode, MutationKind, PendingStateKey,
)

_CACHE_COMPAT_VERSIONS = {CACHE_VERSION}
# Msgids with no resolvable `#:` location go to the `_receipt.ORPHAN` shard: it is
# loaded by Sphinx but referenced by no doc, so its mtime invalidates nothing.

# The watcher's source events when it passed none (a JSON list), and the
# suffix of an event that names a whole folder of sources.
_NO_SOURCE_EVENTS = "[]"
_FOLDER_EVENT_SUFFIX = "/"
from common.constants import ENV_FLAG_ON, RST_SUFFIX  # noqa: E402
from common.durability import sync_fd  # noqa: E402
from common.po_catalog import write_po_atomic  # noqa: E402
from common.build_config import (  # noqa: E402
    BuildConfigError,
    LanguageBuildConfig,
    MultiLanguageBuildConfig,
)


@dataclass(frozen=True)
class ShardRunConfig:
    """One language's view of the canonical build configuration for a shard run.

    Not a configuration *source*. It is derived from
    :class:`~common.build_config.MultiLanguageBuildConfig` by
    :meth:`from_build_config` and exposes the per-language paths and the
    translation options under the names the pipeline below uses. Its
    predecessor (``ShardRunConfig``) parsed its own path arguments and scraped
    ``manual/conf.py`` -- a second interpretation of the build's inputs that
    could disagree with the Makefile and with Sphinx. Now the launcher resolves
    every input once and hands this script the snapshot (``--build-config``).
    """

    build: MultiLanguageBuildConfig
    record: LanguageBuildConfig

    @classmethod
    def from_build_config(
        cls, build: MultiLanguageBuildConfig, language: str
    ) -> "ShardRunConfig":
        return cls(build=build, record=build.for_language(language))

    # --- identity -----------------------------------------------------------
    @property
    def language(self) -> str:
        return self.record.language

    @property
    def is_translated(self) -> bool:
        return self.record.is_translated

    @property
    def domain(self) -> str:
        return self.record.domain

    # --- invocation-wide paths --------------------------------------------
    @property
    def srcdir(self) -> Path:
        return self.build.source_dir

    @cached_property
    def published_includes(self):
        english = self.build.for_language("en").doctree_dir
        owners = fragment_owners.read(english)
        return fragment_owners.read(self.doctree_dir) if owners is None else owners

    @cached_property
    def included_sources(self):
        if self.published_includes is not None:
            return self.published_includes
        return fragment_owners.discover(self.srcdir)

    @property
    def locale_dir(self) -> Path:
        return self.build.locale_root

    # --- per-language paths -----------------------------------------------
    @property
    def doctree_dir(self) -> Path:
        return self.record.doctree_dir

    @property
    def cache_dir(self) -> Path:
        return self.record.translation_cache_dir

    @property
    def shard_root(self) -> Path:
        return self.record.translation_shard_root

    @property
    def po_dir(self) -> Path:
        return self.record.po_dir

    @property
    def po_path(self) -> Path:
        assert self.record.po_path is not None
        return self.record.po_path

    @property
    def legacy_mo_path(self) -> Path:
        return self.record.legacy_mo_path

    @property
    def cache_path(self) -> Path:
        return self.record.cache_path

    @property
    def lock_path(self) -> Path:
        return self.record.lock_path

    @property
    def snapshot_path(self) -> Path:
        return self.record.snapshot_path

    @property
    def shard_lc_dir(self) -> Path:
        return self.record.shard_lc_dir

    # --- translation options ----------------------------------------------
    @property
    def force_rebuild(self) -> bool:
        return self.build.translation.force_rebuild

    @property
    def no_touch_rst(self) -> bool:
        return self.build.translation.no_touch_rst

    @property
    def catalogue_in_git(self) -> bool:
        """The private MIHR repository holds the persisted catalogue; no full copy is kept.

        True for LiveHTML with private Git and ``no_touch_rst`` (owner review of
        P44): LiveHTML captures the catalogue's exact bytes before each render
        and commits them as the build's published snapshot, and the only reader
        of the copy (the RST touch step) is disabled by ``no_touch_rst``.
        Otherwise the copy at :attr:`snapshot_path` is the baseline.
        """
        return self.build.live and self.build.environment_git and self.no_touch_rst

    @property
    def verbose(self) -> bool:
        return self.build.translation.verbose

    @property
    def quiet(self) -> bool:
        return self.build.translation.quiet



# All PO/MO I/O lives behind these two imports.
#   - sphinx_intl.catalog.load_po: thin wrapper over babel that matches the
#     rest of this repo's translation tooling (see tools/translations/update_po.py).
#   - babel.messages.mofile.write_mo: sphinx-intl does not expose a .mo
#     writer, so we fall back to babel directly for the binary catalog.
try:
    from sphinx_intl.catalog import load_po
    from babel.messages.mofile import write_mo
except ImportError as exc:
    # Hard fail with a precise install hint -- the script is useless without these.
    sys.stderr.write(
        "smart_mo_compile.py: sphinx-intl and babel are required "
        "(both are Sphinx-related dependencies of this repo). "
        "Install with: pip install sphinx-intl babel\n"
    )
    sys.stderr.write(f"  ImportError: {exc}\n")
    sys.exit(2)


# ---------------------------------------------------------------------------
# Small helpers for normalising Babel Message fields.
# ---------------------------------------------------------------------------

def _msgstr_of(message) -> str:
    """Canonical translation value, including every plural slot."""
    return message_value(message.string)

def _msgid_of(message) -> str:
    """Canonical gettext identity, including context and all source forms."""
    return message_key(message.id, message.context)

def _is_effective_translation(message) -> bool:
    """Ignore headers, fuzzy entries and wholly empty translations."""
    return effective_translation(message)

# ---------------------------------------------------------------------------
# Hashing the catalog content and building msgid->msgstr maps.
# ---------------------------------------------------------------------------

def _hash_catalog(catalog) -> str:
    """Hash effective identities, translations and runtime gettext metadata."""
    pairs = [(_msgid_of(m), _msgstr_of(m)) for m in catalog
             if _is_effective_translation(m)]
    return semantic_digest(pairs, metadata=runtime_metadata(catalog))

def _hash_shard_layout(current_map, msgid_to_docs) -> str:
    """Hash the effective msgid -> document-slug mapping for shard placement.

    In the monolithic PO, `#:` location comments look like translator metadata,
    but this helper uses them as build data: they decide which per-document
    `.mo` shard receives each msgid. Header churn and line-number-only changes
    still collapse away, but moving an effective translation to another RST
    invalidates the hash and forces a full shard layout refresh.
    """
    return semantic_digest((msgid, tuple(sorted(msgid_to_docs.get(msgid, ()))))
                           for msgid in current_map)


def _msgid_to_translation(catalog) -> dict[str, str]:
    """Build `{msgid: msgstr}` for effective (non-empty, non-fuzzy) translations.

    Used to diff the previously-compiled .mo against the current .po. Both
    sides go through this filter so the diff is symmetric -- an entry that
    is fuzzy in the PO is treated as "missing" on both sides, not as "added".
    """
    out: dict[str, str] = {}
    for message in catalog:
        if not _is_effective_translation(message):
            continue
        out[_msgid_of(message)] = _msgstr_of(message)
    return out


# ---------------------------------------------------------------------------
# Mapping changed msgids back to the RST files that reference them.
# ---------------------------------------------------------------------------

def _resolve_location(
    filename: str, config_record: ShardRunConfig,
) -> Path | None:
    """Resolve a `#:` location to a source or a previously owned missing include.

    Background: sphinx-build's gettext builder writes the .pot at
    `build/gettext/blender_manual.pot` with `#:` paths relative to
    `build/gettext/` -- e.g. `../../manual/foo.rst`. sphinx-intl then merges
    that .pot into `locale/<lang>/LC_MESSAGES/blender_manual.po` and preserves
    the `#:` strings verbatim. The result is that the `#:` paths in the .po
    are no longer meaningful relative to the .po's own directory; resolving
    `locale/vi/LC_MESSAGES/../../manual/foo.rst` lands at `locale/manual/foo.rst`,
    which does not exist.

    Strategy: ignore the leading `..` segments and look for `srcdir.name`
    (e.g. "manual") inside the path components. Anything AFTER that marker
    is the path-from-srcdir. This works regardless of how many `..` levels
    the .pot was written from.
    """
    srcdir = config_record.srcdir
    po_dir = config_record.po_dir
    p = Path(filename)
    srcdir_name = srcdir.name       # The basename to search for (e.g. "manual").
    parts = p.parts

    # Absolute paths are unusual but handle them defensively.
    if p.is_absolute():
        try:
            r = p.resolve()
        except (OSError, FileNotFoundError):
            return None
        try:
            relative = r.relative_to(srcdir).as_posix()
        except ValueError:
            return None
        if r.is_file() or _is_missing_owned_include(r, relative, config_record):
            return r
        return None

    # Primary candidates: srcdir-name-anchored. The genuine srcdir marker is the
    # FIRST occurrence after the leading `..` segments, but a doc path may
    # legitimately repeat srcdir_name (e.g. manual/contribute/manual/guides/...).
    # Emit a candidate for every occurrence, left-to-right, so the true anchor
    # (leftmost) is tried first; the resolution loop below keeps whichever
    # candidate actually exists under srcdir. (A rightmost-wins + break here
    # would pick the inner "manual", build a non-existent tail, and orphan every
    # doc under manual/contribute/manual/.)
    candidates: list[Path] = []
    for i, part in enumerate(parts):
        if part == srcdir_name:
            tail = parts[i + 1:]                          # Components after the marker.
            if tail:
                candidates.append(srcdir.joinpath(*tail))

    # Fallback candidates for unusual layouts (single .po hand-edited, etc.).
    candidates.append(po_dir / p)            # Naive: relative to .po file.
    candidates.append(srcdir / p)            # Relative to srcdir.
    candidates.append(srcdir.parent / p)     # Relative to repo root.

    # Prefer a real source. A previously owned missing include can still
    # receive edits in its owner's shard before the source is restored.
    missing_owner = None
    for cand in candidates:
        try:
            cand_r = cand.resolve()
        except OSError:
            continue
        try:
            relative = cand_r.relative_to(srcdir).as_posix()
        except ValueError:
            continue
        if cand_r.is_file():
            return cand_r
        if missing_owner is None and _is_missing_owned_include(cand_r, relative, config_record):
            missing_owner = cand_r
    return missing_owner


def _is_missing_owned_include(path: Path, relative: str, config_record: ShardRunConfig) -> bool:
    """Whether *path* is a published include, recorded with owners, whose source is gone."""
    is_published_include = relative in (config_record.published_includes or {})
    return is_published_include and not path.exists()


def _document_paths(path: Path, config_record: ShardRunConfig) -> set[Path]:
    if path.suffix == RST_SUFFIX:
        return {path}
    relative = path.relative_to(config_record.srcdir).as_posix()
    return {config_record.srcdir / (doc + RST_SUFFIX)
            for doc in config_record.included_sources.get(relative, ())}


def _msgid_to_locations(
    catalog, config_record: ShardRunConfig,
) -> dict[str, set[Path]]:
    """Build `{msgid: {rst_path, ...}}` for every catalog entry with `#:` lines.

    Only msgids that resolve to at least one RST under `srcdir` are included;
    entries with no resolvable locations are silently dropped (the caller
    treats "no locations" as "no docs to invalidate", which is the safe answer
    -- the .mo still gets the new translation; the affected docs will rebuild
    next time their own RST mtime changes).
    """
    out: dict[str, set[Path]] = {}
    resolved_by_filename: dict[str, set[Path]] = {}
    for message in catalog:
        if not message.id:                                       # Skip header.
            continue
        msgid = _msgid_of(message)
        paths: set[Path] = set()
        receipt = _receipt.active()
        records_unresolved = receipt is not None and _is_effective_translation(message)
        if records_unresolved and not message.locations:
            receipt.unresolved(msgid, "")
        for filename, _lineno in message.locations or ():        # `_lineno` not needed; mtime touch is per-file.
            if filename not in resolved_by_filename:
                resolved = _resolve_location(filename, config_record)
                resolved_by_filename[filename] = (
                    _document_paths(resolved, config_record) if resolved is not None else set()
                )
            documents = resolved_by_filename[filename]
            if documents:
                paths.update(documents)
            elif records_unresolved:
                receipt.unresolved(msgid, filename)
        if paths:
            out[msgid] = paths
    return out


# ---------------------------------------------------------------------------
# Snapshot-based RST touching.
#
# Sphinx's per-doc gettext dependency (one doc -> one shard .mo) usually
# invalidates exactly the affected docs when smart_mo_compile rewrites a
# shard. In practice that signal can be missed -- e.g. when sphinx-autobuild
# rebuilds before the shard mtime has propagated through the doctree
# pickle, or when the build env was populated before the shard tree
# existed. To make that case self-healing, every tier-4 run also bumps the
# mtime of every RST referenced by a msgid whose effective translation
# differs from the previous run's persisted snapshot.
#
# The legacy source-touch path keeps its normalized snapshot. Receipt-backed
# rendering already has the exact saved PO bytes from the raw-hash check.
# ---------------------------------------------------------------------------


def _write_po_snapshot(catalog, snapshot_path: Path, *, durable=False) -> None:
    """Atomically persist `catalog` as a normalised .po reference (``common.po_catalog``).

    Unwrapped lines, as ``msgmerge --no-wrap``: the wide width keeps the
    text representation stable across runs; babel's default 76-column wrap
    would produce spurious whole-file diffs.
    """
    write_po_atomic(snapshot_path, snapshot_contexts(catalog), durable=durable)


def retire_po_snapshot(config_record: ShardRunConfig) -> None:
    """Remove a full catalogue copy left by an earlier build without private Git.

    With :attr:`ShardRunConfig.catalogue_in_git` the copy is no longer
    updated, so a stale one must not survive to be diffed against later.
    It is derived data (a copy of a catalogue the repository also holds).
    """
    path = config_record.snapshot_path
    if path.is_file() and not path.is_symlink():
        path.unlink()
        _receipt.fsync_directory(path.parent)


def _publish_po_snapshot(config_record, catalog, source_bytes: bytes | None) -> None:
    if config_record.catalogue_in_git:
        retire_po_snapshot(config_record)
        return
    receipt = _receipt.active()
    durable = receipt is not None and receipt.replacing_recovery
    if source_bytes is None:
        _write_po_snapshot(catalog, config_record.snapshot_path, durable=durable)
    elif durable:
        _atomic_write_bytes(config_record.snapshot_path, source_bytes, durable=True)
    else:
        _atomic_write_bytes(config_record.snapshot_path, source_bytes)


def _changed_msgids_vs_snapshot(current_catalog, snapshot_catalog) -> set[str]:
    """Compare effective identities in both directions, including removals."""
    return _changed_msgids_from_maps(
        _msgid_to_translation(current_catalog), _msgid_to_translation(snapshot_catalog))

def _touch_rst_paths(paths: set[Path]) -> None:
    """Bump mtime on each RST path in `paths`."""
    now = time.time()
    for p in paths:
        try:
            os.utime(p, (now, now))
        except OSError as exc:
            sys.stderr.write(
                f"smart_mo_compile: could not touch {p}: {exc}\n"
            )


def _log_rst_touch(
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


def _touch_rsts_for_msgids(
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
    loc_map = _msgid_to_locations(catalog, config_record)
    paths: set[Path] = set()
    missing = 0
    for mid in msgids:
        per = loc_map.get(mid)
        if per:
            paths.update(per)
        else:
            missing += 1
    _touch_rst_paths(paths)
    return paths, missing


def _touch_rsts_for_snapshot_diff(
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
    changed = _changed_msgids_vs_snapshot(catalog, snapshot_catalog)
    current_locations = _msgid_to_locations(catalog, config_record)
    previous_locations = _msgid_to_locations(snapshot_catalog, config_record)
    effective_keys = set(_msgid_to_translation(catalog)) | set(_msgid_to_translation(snapshot_catalog))
    changed.update(mid for mid in effective_keys
                   if current_locations.get(mid, set()) != previous_locations.get(mid, set()))
    if not changed:
        if not config_record.quiet:
            print(
                "smart_mo_compile: snapshot diff empty "
                "(no msgstrs changed vs snapshot)"
            )
        return 0
    paths = set()
    missing = 0
    for mid in changed:
        refs = current_locations.get(mid, set()) | previous_locations.get(mid, set())
        if refs:
            paths.update(refs)
        else:
            missing += 1
    _touch_rst_paths(paths)
    _log_rst_touch(paths, len(changed), missing, config_record)
    return len(paths)


# ---------------------------------------------------------------------------
# Atomic file writes -- so a crash mid-write never leaves a torn .mo / .hash.
# ---------------------------------------------------------------------------

def _atomic_write_bytes(path: Path, data: bytes, *, durable: bool = False, sync_parent: bool = True) -> None:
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
            if durable:
                f.flush()
                sync_fd(f.fileno())
        os.replace(tmp, path)
        if durable and sync_parent:
            _receipt.fsync_directory(path.parent)
    except Exception:
        # On any failure (write error, permission, disk full), clean up the
        # tempfile so it does not get gitignore-leaked or confuse a later run.
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------------------
# Tiered cache: mtime+size -> raw sha256 -> semantic blake2b -> slow path.
# Cache file lives at <po>.cache and contains a single pickled dict.
# ---------------------------------------------------------------------------

def _sha256_file(path: Path, chunk_size: int = _HASH_CHUNK_BYTES) -> str:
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


def _read_cache(cache_path: Path, *, allow_legacy: bool = False) -> dict | None:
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
        with open(cache_path, "rb") as f:
            data = pickle.load(f)
    except Exception:
        # Corrupted pickle, truncated file, permission error -- treat as no cache.
        return None
    if not isinstance(data, dict):
        return None
    version = data.get(CacheKey.VERSION)
    if not isinstance(version, int):
        return None
    is_accepted_legacy = allow_legacy and version in _LEGACY_CACHE_VERSIONS
    if version not in _CACHE_COMPAT_VERSIONS and not is_accepted_legacy:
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
    has_layout_hash = version >= _LAYOUT_HASH_SINCE
    has_runtime_meta = version >= _RUNTIME_META_SINCE
    if has_layout_hash:
        required.append(CacheKey.LAYOUT_HASH)
    if has_runtime_meta:
        required.append(CacheKey.RUNTIME_META)
    if not all(k in data for k in required):
        return None
    mapping_keys = (CacheKey.OLD_MAP, CacheKey.MSGID_TO_DOCS, CacheKey.DOC_TO_MSGIDS, CacheKey.DOC_HASHES)
    if any(not isinstance(data[key], dict) for key in mapping_keys):
        return None
    if has_runtime_meta and not isinstance(data[CacheKey.RUNTIME_META], str):
        return None
    return data


def _write_cache(cache_path: Path, payload: dict) -> None:
    """Atomically write advisory cache state; log failures without aborting.

    Shards remain authoritative. A missing or corrupt cache only makes the
    next invocation take the full tier-4 path.
    """
    try:
        receipt = _receipt.active()
        if receipt is not None and cache_path == receipt.cfg.cache_path:
            payload = receipt.before_cache(payload)
        data = pickle.dumps(payload, protocol=pickle.HIGHEST_PROTOCOL)
        if receipt is not None and receipt.replacing_recovery:
            _atomic_write_bytes(cache_path, data, durable=True)
        else:
            _atomic_write_bytes(cache_path, data)
        if receipt is not None and cache_path == receipt.cfg.cache_path:
            receipt.committed = payload
    except Exception as exc:
        if _receipt.active() is not None:
            raise
        sys.stderr.write(f"smart_mo_compile: could not write cache {cache_path}: {exc}\n")


# ---------------------------------------------------------------------------
# Shard-mode helpers. Runtime builds no longer produce a global MO.
#
# Shards = one .mo per doc slug under
#   <shard_root>/<lang>/LC_MESSAGES/<slug>.mo
# With `gettext_compact = False` in conf.py, Sphinx looks up each doc's
# translations under its own slug, so touching one shard invalidates only
# the docs that actually reference its msgids.
# ---------------------------------------------------------------------------

# Babel Catalog is imported here (and not at module top) because it is only
# needed for the shard-mode code path. Keeping the top-level imports lean
# matches the existing legacy code (which uses load_po / read_mo / write_mo).
# This is *not* an inline import in the forbidden sense -- it is module-scope.
try:
    from babel.messages.catalog import Catalog
except ImportError:  # pragma: no cover - covered by the top-level import guard.
    Catalog = None  # type: ignore[assignment]


def _doc_slug(rst_path: Path, srcdir: Path) -> str:
    """Return the Sphinx doc slug for an RST file under `srcdir`.

    Mirrors `sphinx/util/i18n.py:docname_to_domain()` with
    `gettext_compact = False`: POSIX-style forward-slash separators with
    the `.rst` suffix stripped.

    Examples
    --------
    srcdir=/repo/manual, rst=/repo/manual/modeling/meshes/intro.rst
    -> "modeling/meshes/intro"
    """
    rel = rst_path.resolve().relative_to(srcdir.resolve())
    return PurePosixPath(rel.with_suffix("").as_posix()).as_posix()


def _slug_from_resolved(resolved_rst: Path, srcdir_resolved: Path) -> str | None:
    """Cheap variant of `_doc_slug` that assumes both paths are already resolved.

    Returns None if `resolved_rst` is outside `srcdir_resolved` (defensive).
    """
    try:
        rel = resolved_rst.relative_to(srcdir_resolved)
    except ValueError:
        return None
    return PurePosixPath(rel.with_suffix("").as_posix()).as_posix()


def _build_msgid_to_docs(
    catalog, config_record: ShardRunConfig,
) -> dict[str, set[str]]:
    """Build `{msgid: set of doc slugs that reference it}`.

    Iterates the per-msgid `#:` location table and converts each resolved
    RST path into a doc slug. msgids with no resolvable locations are
    omitted (the caller treats them as orphans).
    """
    loc_map = _msgid_to_locations(catalog, config_record)
    srcdir_r = config_record.srcdir
    slugs_by_path = {path: _slug_from_resolved(path, srcdir_r)
                     for path in {path for paths in loc_map.values() for path in paths}}
    out: dict[str, set[str]] = {}
    for msgid, paths in loc_map.items():
        slugs = {slug for path in paths if (slug := slugs_by_path[path]) is not None}
        if slugs:
            out[msgid] = slugs
    return out


def _build_doc_to_msgids(msgid_to_docs: dict[str, set[str]]) -> dict[str, set[str]]:
    """Invert `_build_msgid_to_docs` into `{doc slug: set of msgids}`."""
    out: dict[str, set[str]] = {}
    for msgid, slugs in msgid_to_docs.items():
        for slug in slugs:
            out.setdefault(slug, set()).add(msgid)
    return out


def _index_messages_by_id(catalog) -> dict[str, object]:
    """Build `{collapsed-msgid: Message}` for effective translations only."""
    return {_msgid_of(m): m for m in catalog if _is_effective_translation(m)}


def _copy_message_into(sub_catalog, message) -> None:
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
        context=mo_context(message.context),
    )


def _new_sub_catalog(source_catalog):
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


def _collect_rst_slugs(config_record: ShardRunConfig) -> set[str]:
    """Return document slugs from the watched layout or native discovery."""
    receipt = _receipt.active()
    if receipt is not None and receipt.source_slugs is not None:
        return receipt.source_slugs
    srcdir_r = config_record.srcdir
    out: set[str] = set()
    for rst in srcdir_r.rglob("*.rst"):
        slug = _slug_from_resolved(rst, srcdir_r)
        if slug is not None:
            out.add(slug)
    return out


def _populate_translated_shards(
    catalog, doc_to_msgids: dict[str, set[str]], msg_by_id: dict[str, object],
) -> dict[str, object]:
    """Build the {slug: sub-catalog} map for slugs that have translations."""
    shards: dict[str, object] = {}
    for slug, msgids in doc_to_msgids.items():
        sub = _new_sub_catalog(catalog)
        for mid in sorted(msgids):
            message = msg_by_id.get(mid)
            if message is not None:
                _copy_message_into(sub, message)
        shards[slug] = sub
    return shards


def _add_empty_shards_for_untranslated(
    catalog, shards: dict[str, object], config_record: ShardRunConfig,
) -> None:
    """Insert header-only shards for every RST that has no translations.

    Without these, `gettext_compact = False` triggers a `catalog not found`
    warning per untranslated doc. Empty shards are byte-stable, so once
    written they hit the skip-on-identical-bytes branch forever after.
    """
    for slug in _collect_rst_slugs(config_record):
        if slug not in shards:
            shards[slug] = _new_sub_catalog(catalog)


def _add_orphan_shard(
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
    sub = _new_sub_catalog(catalog)
    for mid in sorted(orphan_ids):
        _copy_message_into(sub, msg_by_id[mid])
    shards[_receipt.ORPHAN] = sub
    return len(orphan_ids)


def _catalog_to_shards(
    catalog, config_record: ShardRunConfig, msgid_to_docs, msg_by_id,
) -> tuple[dict[str, object], dict[str, set[str]], dict[str, set[str]], int]:
    """Split `catalog` into one sub-Catalog per doc slug.

    Returns `(shards, msgid_to_docs, doc_to_msgids, orphan_count)`.

    Every RST under `srcdir` gets a shard (empty if untranslated). msgids
    with no resolvable `#:` location land in the `__orphan__` shard.
    """
    doc_to_msgids = _build_doc_to_msgids(msgid_to_docs)

    shards = _populate_translated_shards(catalog, doc_to_msgids, msg_by_id)
    _add_empty_shards_for_untranslated(catalog, shards, config_record)
    orphan_count = _add_orphan_shard(catalog, shards, msgid_to_docs, msg_by_id)
    return shards, msgid_to_docs, doc_to_msgids, orphan_count


def _serialize_catalog_to_bytes(catalog) -> bytes:
    """Return the canonical .mo binary for `catalog` (in-memory)."""
    buf = io.BytesIO()
    write_mo(buf, catalog)
    return buf.getvalue()


def _shard_target_path(config_record: ShardRunConfig, slug: str) -> Path:
    """Return the on-disk path for the shard identified by `slug`."""
    return config_record.shard_lc_dir / f"{slug}.mo"


def _existing_shard_slugs(lc_dir: Path) -> set[str]:
    """Return the slug for every `.mo` currently under `lc_dir`."""
    if not lc_dir.is_dir():
        return set()
    out: set[str] = set()
    for mo in lc_dir.rglob("*.mo"):
        rel = mo.relative_to(lc_dir)
        out.add(PurePosixPath(rel.with_suffix("").as_posix()).as_posix())
    return out


def _write_shard_if_changed(target: Path, new_bytes: bytes, *, durable: bool = False,
                            sync_parent: bool = True) -> bool:
    """Atomic-replace `target` with `new_bytes` iff its contents differ.

    Returns True when a write occurred, False when the file was already
    byte-identical (the "Never Rewrite Identical Files" rule). With
    *durable* and not *sync_parent*, the file is synced but its directory is
    left to the caller, which syncs each directory once for a batch before
    acknowledging it.
    """
    if target.is_file():
        try:
            existing = target.read_bytes()
        except OSError:
            existing = None
        if existing == new_bytes:
            return False
    target.parent.mkdir(parents=True, exist_ok=True)
    existed = target.is_file()
    slug = _receipt.before_mutation(target)
    if durable:
        _atomic_write_bytes(target, new_bytes, durable=True, sync_parent=sync_parent)
    else:
        _atomic_write_bytes(target, new_bytes)
    _receipt.record_mutation(MutationKind.MODIFIED if existed else MutationKind.CREATED, slug)
    return True


def _unlink_stale_shards(
    lc_dir: Path, desired_slugs: set[str], *, existing_slugs: set[str] | None = None,
) -> int:
    """Remove on-disk shards whose slug is not in `desired_slugs`.

    Returns the count of unlinked files. The orphan shard is never deleted
    here -- it is always in `desired_slugs` when it is in use.
    """
    if not lc_dir.is_dir():
        return 0
    from incremental_build.document_removals import unlink_artifact

    deleted = 0
    existing = _existing_shard_slugs(lc_dir) if existing_slugs is None else existing_slugs
    for slug in existing - desired_slugs:
        path = lc_dir / f"{slug}.mo"
        try:
            if lc_dir.resolve() != lc_dir:
                raise ValueError(f"Unsafe shard directory: {lc_dir}")
            recorded_slug = _receipt.before_mutation(path)
            if unlink_artifact(lc_dir, f"{slug}.mo"):
                _receipt.record_mutation(MutationKind.REMOVED, recorded_slug)
                deleted += 1
        except OSError as exc:
            if _receipt.active() is not None:
                raise
            sys.stderr.write(
                f"smart_mo_compile: could not unlink stale shard {path}: {exc}\n"
            )
    return deleted


def _emit_shards(
    shards: dict[str, object], config_record: ShardRunConfig, *, existing_slugs: set[str] | None = None,
    retained_slugs: frozenset[str] = frozenset(),
) -> tuple[int, int, int]:
    """Write/skip every shard and remove stale ones.

    Returns `(written, skipped, deleted)`. Byte-identical shards are
    skipped without touching mtime (the rule that makes Sphinx see no
    invalidation for unchanged docs).
    """
    config_record.shard_lc_dir.mkdir(parents=True, exist_ok=True)

    written = 0
    skipped = len(retained_slugs)
    for slug, sub in shards.items():
        if slug in retained_slugs:
            continue
        target = _shard_target_path(config_record, slug)
        new_bytes = _serialize_catalog_to_bytes(sub)
        if _write_shard_if_changed(target, new_bytes):
            written += 1
        else:
            skipped += 1

    deleted = _unlink_stale_shards(
        config_record.shard_lc_dir, set(shards.keys()), existing_slugs=existing_slugs,
    )
    return written, skipped, deleted


def _delete_stale_global_mo(mo_path: Path) -> None:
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


def _unlink_quiet(path: Path) -> bool:
    """Unlink `path` if it exists; swallow OSError. Returns True on actual removal."""
    if not path.is_file():
        return False
    try:
        slug = _receipt.before_mutation(path)
        path.unlink()
        _receipt.record_mutation(MutationKind.REMOVED, slug)
        return True
    except OSError as exc:
        if _receipt.active() is not None and slug is not None:
            raise
        sys.stderr.write(
            f"smart_mo_compile: could not unlink {path}: {exc}\n"
        )
        return False


def _purge_legacy_sidecars(po_path: Path, *, quiet: bool) -> None:
    """Unlink obsolete sidecar files adjacent to the canonical PO.

    An earlier compiler wrote `<po>.cache`, `<po>.hash`, and `<po>.lock`
    next to `blender_manual.po`. The current cache and lock live under
    `<cache_dir>`, and the `.hash` sidecar is no longer used. The files are
    gitignored, so removal does not remove tracked translation input.
    """
    removed: list[str] = []
    for ext in ("cache", "hash", "lock"):
        sidecar = po_path.with_name(po_path.name + f".{ext}")
        if _unlink_quiet(sidecar):
            removed.append(sidecar.name)
    if removed and not quiet:
        print(
            "smart_mo_compile: removed stale legacy sidecar(s): "
            + ", ".join(removed)
        )


def _purge_stale_environment_pickle(doctree_dir: Path, *, quiet: bool) -> bool:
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


def _hash_sub_catalog(catalog) -> str:
    """Stable hash for a shard sub-catalog (alias of `_hash_catalog`)."""
    return _hash_catalog(catalog)


def _build_doc_hashes(shards: dict[str, object]) -> dict[str, str]:
    """Build the persisted `{slug: semantic shard hash}` bookkeeping map.

    Partial runs copy unchanged values forward and replace entries for shards
    they rewrite or delete, keeping cache state aligned with the shard tree.
    """
    return {slug: _hash_sub_catalog(sub) for slug, sub in shards.items()}


def _cache_str_set_map(cache: dict, key: str) -> dict[str, set[str]] | None:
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


def _cache_str_map(cache: dict, key: str) -> dict[str, str] | None:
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


def _changed_msgids_from_maps(
    current_map: dict[str, str], old_map: dict[str, str],
) -> set[str]:
    """Return added, changed, or removed effective runtime translations.

    `_msgid_to_translation` excludes empty and fuzzy entries, so clearing a
    msgstr or marking it fuzzy appears here as removal from `current_map`.
    """
    changed = {
        msgid for msgid, msgstr in current_map.items()
        if old_map.get(msgid) != msgstr
    }
    changed.update(msgid for msgid in old_map if msgid not in current_map)
    return changed


def _rst_path_for_slug(config_record: ShardRunConfig, slug: str) -> Path:
    """Return the RST path for a Sphinx doc slug."""
    return (
        config_record.srcdir
        / (slug + RST_SUFFIX)
    )


def _build_doc_shard(catalog, doc_msgids: set[str], msg_by_id: dict[str, object]):
    """Build one doc shard from a msgid set and current effective messages."""
    sub = _new_sub_catalog(catalog)
    for mid in sorted(doc_msgids):
        message = msg_by_id.get(mid)
        if message is not None:
            _copy_message_into(sub, message)
    return sub


def _copy_doc_index(index: dict[str, set[str]]) -> dict[str, set[str]]:
    """Deep-copy a `{str: set[str]}` index."""
    return {k: set(v) for k, v in index.items()}


def _partial_cache_inputs(
    cache: dict | None,
) -> tuple[dict[str, str], dict[str, set[str]], dict[str, set[str]], dict[str, str]] | None:
    """Return the four validated indexes required by partial regeneration.

    The tuple is `(old_map, msgid_to_docs, doc_to_msgids, doc_hashes)`. If any
    field is absent or malformed, returning None prevents partial mutation of
    incomplete state and makes the caller perform a full rebuild.
    """
    if cache is None:
        return None
    old_map = _cache_str_map(cache, CacheKey.OLD_MAP)
    msgid_to_docs = _cache_str_set_map(cache, CacheKey.MSGID_TO_DOCS)
    doc_to_msgids = _cache_str_set_map(cache, CacheKey.DOC_TO_MSGIDS)
    doc_hashes = _cache_str_map(cache, CacheKey.DOC_HASHES)
    if None in (old_map, msgid_to_docs, doc_to_msgids, doc_hashes):
        return None
    return old_map, msgid_to_docs, doc_to_msgids, doc_hashes


def _apply_changed_msgid_doc_moves(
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


def _touch_rsts_for_doc_slugs(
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
            _rst_path_for_slug(config_record, slug) for slug in slugs
        )
        if path.is_file()
    }
    missing = max(0, len(slugs) - len(paths))
    _touch_rst_paths(paths)
    _log_rst_touch(
        paths, changed_count, missing, config_record, unit=unit,
    )
    return len(paths)


def _changed_doc_slugs_from_hashes(
    current_doc_hashes: dict[str, str], cache: dict | None,
) -> set[str] | None:
    """Return doc slugs whose emitted shard hash differs from cached state.

    None means the cache does not carry trustworthy doc-hash data, usually a
    first run after cache deletion or schema upgrade. The caller can then rely
    on the environment-pickle purge to force a full read.
    """
    old_doc_hashes = _cache_str_map(cache, CacheKey.DOC_HASHES) if cache else None
    if old_doc_hashes is None:
        return None
    changed = {
        slug for slug, shard_hash in current_doc_hashes.items()
        if old_doc_hashes.get(slug) != shard_hash
    }
    changed.update(slug for slug in old_doc_hashes if slug not in current_doc_hashes)
    changed.discard(_receipt.ORPHAN)
    return changed


def _touch_rsts_for_doc_hash_diff(
    current_doc_hashes: dict[str, str], cache: dict | None,
    config_record: ShardRunConfig,
) -> int | None:
    """Touch RSTs whose generated document shard differs from cached state."""
    changed_slugs = _changed_doc_slugs_from_hashes(current_doc_hashes, cache)
    if changed_slugs is None:
        return None
    if not changed_slugs:
        if not config_record.quiet:
            print(
                "smart_mo_compile: shard diff empty "
                "(no generated document shards changed)"
            )
        return 0
    return _touch_rsts_for_doc_slugs(
        changed_slugs, config_record, len(changed_slugs),
        unit="changed doc shard(s)",
    )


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


def _write_or_delete_doc_shard(
    *, catalog, slug: str, doc_msgids: set[str], msg_by_id: dict[str, object],
    config_record: ShardRunConfig,
) -> ShardWriteResult:
    """Bring one document shard into sync with the current catalog.

    A removed RST with no remaining msgids deletes its stale shard. Otherwise
    a header-only or translated shard is emitted and identical bytes preserve
    the existing mtime. See :class:`ShardWriteResult` for the returned fields.
    """
    target = _shard_target_path(config_record, slug)
    rst_exists = _rst_path_for_slug(config_record, slug).is_file()
    if not rst_exists and not doc_msgids:
        if _unlink_quiet(target):
            return ShardWriteResult(deleted=1)
        return ShardWriteResult()

    sub = _build_doc_shard(catalog, doc_msgids, msg_by_id)
    new_bytes = _serialize_catalog_to_bytes(sub)
    if _write_shard_if_changed(target, new_bytes):
        return ShardWriteResult(written=1, semantic_hash=_hash_sub_catalog(sub))
    return ShardWriteResult(skipped=1, semantic_hash=_hash_sub_catalog(sub))


def _write_or_delete_orphan_shard(
    *, catalog, orphan_ids: set[str], msg_by_id: dict[str, object],
    config_record: ShardRunConfig,
) -> ShardWriteResult:
    """Bring `__orphan__.mo` into sync with unlocated effective msgids.

    Empty input removes the old orphan shard. Otherwise the function writes
    or skips it using the same byte-identity rule as document shards. See
    :class:`ShardWriteResult` for the returned fields.
    """
    target = _shard_target_path(config_record, _receipt.ORPHAN)
    if not orphan_ids:
        if _unlink_quiet(target):
            return ShardWriteResult(deleted=1)
        return ShardWriteResult()
    sub = _new_sub_catalog(catalog)
    for mid in sorted(orphan_ids):
        message = msg_by_id.get(mid)
        if message is not None:
            _copy_message_into(sub, message)
    new_bytes = _serialize_catalog_to_bytes(sub)
    if _write_shard_if_changed(target, new_bytes):
        return ShardWriteResult(written=1, semantic_hash=_hash_sub_catalog(sub))
    return ShardWriteResult(skipped=1, semantic_hash=_hash_sub_catalog(sub))


# ---------------------------------------------------------------------------
# CLI entry point.
# ---------------------------------------------------------------------------

def _parse_args(argv: list[str] | None = None) -> ShardRunConfig:
    """Parse CLI arguments and return this run's view of the build config.

    ``--build-config`` (what the launcher passes) is the normal path. Without
    it the same resolver reads the environment, so a hand-run
    ``smart_mo_compile.py --language vi`` sees exactly the configuration a
    ``make`` build would. There are no path arguments any more: every path is
    derived from the build root by the canonical record.
    """
    ap = argparse.ArgumentParser(
        description=__doc__.splitlines()[1] if __doc__ else "",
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
    Other languages delegate all filesystem and cache work to `_main_shard`.
    """
    try:
        config_record = _parse_args()
    except BuildConfigError as exc:
        sys.stderr.write(f"smart_mo_compile: {exc}\n")
        return 2

    if not config_record.is_translated:
        if not config_record.quiet:
            print(f"smart_mo_compile: {config_record.language} is the source language, nothing to do")
        return 0

    return _main_shard(config_record)



# ---------------------------------------------------------------------------
# Shard-mode entry point used by every translated runtime build.
# ---------------------------------------------------------------------------


def _shard_tier1_hit(
    config_record: ShardRunConfig, cache: dict | None, mtime_ns: int, size: int,
) -> bool:
    """True iff the cached stat() pair matches the current PO *and* shards exist.

    Adds an existence check for the shard tree on top of the legacy tier-1
    rule: a missing shard root (e.g. someone wiped `build/.i18n_shards`)
    must force tier 4, even with a valid cache.
    """
    if cache is None:
        return False
    if cache.get(fragment_owners.FILENAME, False) != config_record.published_includes:
        return False
    if not _receipt.cache_ready(cache, exact=True):
        return False
    if cache.get(CacheKey.PO_MTIME_NS) != mtime_ns or cache.get(CacheKey.PO_SIZE) != size:
        return False
    return config_record.shard_lc_dir.is_dir()


def _shard_tier2_hit(
    config_record: ShardRunConfig, cache: dict | None, raw_hash: str,
) -> bool:
    """True iff the raw bytes hash matches the cache *and* shards exist."""
    if cache is None:
        return False
    if cache.get(fragment_owners.FILENAME, False) != config_record.published_includes:
        return False
    if not _receipt.cache_ready(cache):
        return False
    if cache.get(CacheKey.RAW_HASH) != raw_hash:
        return False
    return config_record.shard_lc_dir.is_dir()


def _shard_tier3_hit(
    config_record: ShardRunConfig, cache: dict | None,
    semantic_hash: str, layout_hash: str,
) -> bool:
    """True iff semantic/layout hashes match the cache *and* shards exist."""
    if cache is None:
        return False
    if _receipt.force_reconcile():
        return False
    if cache.get(CacheKey.SEMANTIC_HASH) != semantic_hash:
        return False
    if cache.get(CacheKey.LAYOUT_HASH) != layout_hash:
        return False
    return config_record.shard_lc_dir.is_dir()


def _refresh_cache_stats(cache: dict, mtime_ns: int, size: int) -> dict:
    """Return a copy of `cache` with refreshed tier-1 (mtime+size) fields."""
    out = dict(cache)
    out[CacheKey.PO_MTIME_NS.value] = mtime_ns
    out[CacheKey.PO_SIZE.value] = size
    return out


def _build_shard_cache_payload(
    *, po_mtime_ns: int, po_size: int, raw_hash: str, semantic_hash: str,
    layout_hash: str, new_map: dict[str, str],
    msgid_to_docs: dict[str, set[str]], doc_to_msgids: dict[str, set[str]],
    doc_hashes: dict[str, str], runtime_metadata_value: str,
) -> dict:
    """Assemble the complete v4 cache committed after a successful tier 4.

    `old_map` is the effective translation baseline for the next PO diff;
    `layout_hash` tracks PO `#:` placement data that affects shard routing;
    the two relationship indexes drive partial shard selection; `doc_hashes`
    records the resulting shard state. Callers collect fresh PO stat fields
    after writing the snapshot so tier 1 represents the completed run.
    """
    # Plain-string keys (`.value`): the payload is pickled.
    return {
        CacheKey.VERSION.value: CACHE_VERSION,
        CacheKey.PO_MTIME_NS.value: po_mtime_ns,
        CacheKey.PO_SIZE.value: po_size,
        CacheKey.RAW_HASH.value: raw_hash,
        CacheKey.SEMANTIC_HASH.value: semantic_hash,
        CacheKey.LAYOUT_HASH.value: layout_hash,
        CacheKey.OLD_MAP.value: new_map,
        CacheKey.MSGID_TO_DOCS.value: msgid_to_docs,
        CacheKey.DOC_TO_MSGIDS.value: doc_to_msgids,
        CacheKey.DOC_HASHES.value: doc_hashes,
        CacheKey.RUNTIME_META.value: runtime_metadata_value,
    }


def _log_shard_tier4(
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


def _log_shard_tier4_partial(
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


def _shard_tier4_partial_run(
    config_record: ShardRunConfig, *, catalog, cache: dict | None,
    current_map: dict[str, str], msgid_to_docs, msg_by_id,
    raw_hash: str, semantic_hash: str,
    layout_hash: str, source_bytes: bytes | None = None,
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
    if _receipt.force_reconcile():
        return False
    cache_inputs = _partial_cache_inputs(cache)
    if cache_inputs is None:
        return False
    if cache.get(CacheKey.LAYOUT_HASH) != layout_hash:
        return False
    if cache.get(CacheKey.RUNTIME_META) != runtime_metadata(catalog):
        return False
    if not config_record.shard_lc_dir.is_dir():
        return False

    old_map, old_msgid_to_docs, old_doc_to_msgids, old_doc_hashes = cache_inputs
    changed_msgids = _changed_msgids_from_maps(current_map, old_map)
    if not changed_msgids:
        return False

    start = time.monotonic()
    new_msgid_to_docs = _copy_doc_index(old_msgid_to_docs)
    new_doc_to_msgids = _copy_doc_index(old_doc_to_msgids)
    new_doc_hashes = dict(old_doc_hashes)
    affected_docs, orphan_changed = _apply_changed_msgid_doc_moves(
        changed_msgids=changed_msgids,
        current_map=current_map,
        old_msgid_to_docs=old_msgid_to_docs,
        current_changed_docs=msgid_to_docs,
        new_msgid_to_docs=new_msgid_to_docs,
        new_doc_to_msgids=new_doc_to_msgids,
    )

    _receipt.prepare(affected_docs | ({_receipt.ORPHAN} if orphan_changed else set()),
                     CompilationMode.PARTIAL, raw_hash)
    touched = 0
    if not config_record.no_touch_rst:
        touched = _touch_rsts_for_doc_slugs(
            affected_docs, config_record, len(changed_msgids),
        )

    written = skipped = deleted = 0
    for slug in sorted(affected_docs):
        doc_msgids = set(new_doc_to_msgids.get(slug, set()))
        result = _write_or_delete_doc_shard(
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
        result = _write_or_delete_orphan_shard(
            catalog=catalog,
            orphan_ids=orphan_ids,
            msg_by_id=msg_by_id,
            config_record=config_record,
        )
        written += result.written
        skipped += result.skipped
        deleted += result.deleted
        if result.semantic_hash is None:
            new_doc_hashes.pop(_receipt.ORPHAN, None)
        else:
            new_doc_hashes[_receipt.ORPHAN] = result.semantic_hash

    _delete_stale_global_mo(config_record.legacy_mo_path)
    _publish_po_snapshot(config_record, catalog, source_bytes)

    po_stat_after = config_record.po_path.stat()
    payload = _build_shard_cache_payload(
        po_mtime_ns=po_stat_after.st_mtime_ns,
        po_size=po_stat_after.st_size,
        raw_hash=raw_hash,
        semantic_hash=semantic_hash,
        layout_hash=layout_hash,
        new_map=current_map,
        msgid_to_docs=new_msgid_to_docs,
        doc_to_msgids=new_doc_to_msgids,
        doc_hashes=new_doc_hashes,
        runtime_metadata_value=runtime_metadata(catalog),
    )
    _write_cache(config_record.cache_path, payload)
    _log_shard_tier4_partial(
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


def _shard_tier4_run(
    config_record: ShardRunConfig, *, cache: dict | None, catalog,
    current_map: dict[str, str], msgid_to_docs, msg_by_id,
    raw_hash: str, semantic_hash: str,
    layout_hash: str, source_layout_changed: bool = False, source_bytes: bytes | None = None,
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

    may_patch_shards = not source_layout_changed and not config_record.force_rebuild
    if may_patch_shards:
        patched = _shard_tier4_partial_run(
            config_record, catalog=catalog, cache=cache, msgid_to_docs=msgid_to_docs,
            msg_by_id=msg_by_id,
            current_map=current_map, raw_hash=raw_hash,
            semantic_hash=semantic_hash, layout_hash=layout_hash, source_bytes=source_bytes)
        if patched:
            return 0

    shards, msgid_to_docs, doc_to_msgids, orphan_count = _catalog_to_shards(
        catalog, config_record, msgid_to_docs, msg_by_id,
    )
    doc_hashes = _build_doc_hashes(shards)
    receipt = _receipt.active()
    existing_slugs = receipt.existing_slugs if receipt is not None else None
    if existing_slugs is None:
        existing_slugs = _existing_shard_slugs(config_record.shard_lc_dir)
    retained = frozenset()
    may_keep_unchanged_shards = (source_layout_changed and not config_record.force_rebuild
                                 and not _receipt.force_reconcile())
    if may_keep_unchanged_shards:
        old_hashes = cache[CacheKey.DOC_HASHES]
        retained = frozenset(slug for slug in existing_slugs if slug in doc_hashes
                             and old_hashes.get(slug) == doc_hashes[slug])
    planned = (set(shards) | existing_slugs) - retained
    _receipt.prepare(planned, CompilationMode.FULL, raw_hash)

    if not config_record.no_touch_rst:
        # Sphinx only discovers catalog dependencies from .po files, while our
        # runtime shard tree is generated .mo-only. Touching affected source
        # files keeps live rebuilds working even when a Sphinx version does not
        # register those generated .mo files as dependencies.
        touched = _touch_rsts_for_doc_hash_diff(
            doc_hashes, cache, config_record,
        )
        if touched is None:
            _touch_rsts_for_snapshot_diff(catalog, config_record)

    written, skipped, deleted = _emit_shards(shards, config_record,
                                            existing_slugs=existing_slugs, retained_slugs=retained)
    _delete_stale_global_mo(config_record.legacy_mo_path)

    _publish_po_snapshot(config_record, catalog, source_bytes)

    po_stat_after = config_record.po_path.stat()
    payload = _build_shard_cache_payload(
        po_mtime_ns=po_stat_after.st_mtime_ns,
        po_size=po_stat_after.st_size,
        raw_hash=raw_hash,
        semantic_hash=semantic_hash,
        layout_hash=layout_hash,
        new_map=current_map,
        msgid_to_docs=msgid_to_docs,
        doc_to_msgids=doc_to_msgids,
        doc_hashes=doc_hashes,
        runtime_metadata_value=runtime_metadata(catalog),
    )
    _write_cache(config_record.cache_path, payload)
    _log_shard_tier4(config_record, written, skipped, deleted, orphan_count,
                     time.monotonic() - start)
    return 0


def _main_shard(config_record: ShardRunConfig) -> int:
    """Validate one locale and serialize its cache/shard update with a lock.

    A missing PO is a supported no-op. Otherwise this routine creates build
    state directories, takes `<cache_dir>/<lang>.lock`, and delegates all
    cache decisions to `_shard_locked_body`. The per-language lock prevents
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
        return _shard_locked_body(replace(config_record))


def _shard_locked_body(config_record: ShardRunConfig) -> int:
    """Run and publish a compiler receipt while the existing lock is held."""
    from translations import compiler_recovery as recovery

    previous, _ = _receipt.read_previous(_receipt.receipt_path(config_record), config_record.language)
    saved_recovery = (previous or {}).get(recovery.FIELD)
    has_recovery_format = _receipt.RECOVERY_FORMAT in (previous or {})
    if saved_recovery is None and not has_recovery_format:
        cache = _read_cache(config_record.cache_path, allow_legacy=True)
    else:
        try:
            cache = recovery.replay(config_record, previous, canonical=True)
        except recovery.REPLAY_ERRORS as exc:
            cache = None
            print(f'smart_mo_compile: compiler recovery rejected: {exc}')
    # Reject malformed historical maps as a semantic baseline even when the
    # outer cache schema appears valid.
    if _is_current_cache(cache) and _partial_cache_inputs(cache) is None:
        cache = None
    baseline = cache if _is_current_cache(cache) else None
    with _receipt.transaction(config_record, baseline) as receipt:
        # A missing individual shard must not take the unchanged-PO fast path.
        # Inventory once per compiler invocation, never on watcher idle ticks.
        if baseline is not None:
            if not receipt.path.exists():
                receipt.corrupt = receipt.interrupted = True
            expected = set(baseline[CacheKey.DOC_HASHES])
            scoped = _tracked_shard_inventory(config_record, receipt, expected)
            if scoped is not None:
                receipt.source_slugs, receipt.existing_slugs = scoped
                print("smart_mo_compile: reused watched source and MO inventories")
            else:
                receipt.existing_slugs = _existing_shard_slugs(config_record.shard_lc_dir)
            mismatch = expected ^ receipt.existing_slugs
            if mismatch:
                receipt.interrupted = True
                receipt.recovery.update(mismatch - {_receipt.ORPHAN})
                print(f"smart_mo_compile: reconciling {len(mismatch)} missing/stale shard(s)")
        status = _shard_locked_body_impl(config_record, cache)
        if status == 0:
            keep_recovery = baseline is not None and (receipt.committed is None or receipt.reused_recovery)
            kept = saved_recovery if keep_recovery else None
            receipt.finish(receipt.committed if receipt.committed is not None else baseline, recovery=kept)
            had_recovery = bool(saved_recovery) or has_recovery_format
            if kept is None and had_recovery:
                recovery.discard_superseded(config_record, None)
        return status


def _is_current_cache(cache: dict | None) -> bool:
    """Whether *cache* exists and has the current schema version."""
    return cache is not None and cache.get(CacheKey.VERSION) == CACHE_VERSION


def _source_events() -> object:
    """The watcher's source events (JSON from the environment); an empty list when none."""
    from common.build_commands import ENV_SOURCE_EVENTS

    return json.loads(os.environ.get(ENV_SOURCE_EVENTS, _NO_SOURCE_EVENTS))


def _tracked_shard_inventory(cfg, receipt, expected):
    """Reuse the compiled layout only for an exact, trusted watcher batch."""
    from common.build_commands import ENV_RECONCILE_SHARD_SOURCES, ENV_TRACKED_DOCUMENTS

    is_tracked_batch = os.environ.get(ENV_TRACKED_DOCUMENTS) == ENV_FLAG_ON
    reconciles_all_sources = os.environ.get(ENV_RECONCILE_SHARD_SOURCES) == ENV_FLAG_ON
    is_trusted_compilation = (cfg.no_touch_rst and not cfg.force_rebuild
                              and not receipt.interrupted and receipt.previous_compilation)
    if not (is_tracked_batch and is_trusted_compilation) or reconciles_all_sources:
        return None
    events = _source_events()
    is_event_list = isinstance(events, list) and bool(events) and all(isinstance(name, str) for name in events)
    if not is_event_list:
        return None
    sources = expected - {_receipt.ORPHAN}
    affected = set(receipt.state[PendingStateKey.PENDING])
    for name in events:
        if not _receipt.safe_slug(name):
            return None
        relative = Path(name)
        if relative.suffix != RST_SUFFIX:
            continue
        path = cfg.srcdir / relative
        is_linked_or_folder = path.resolve() != path or path.is_dir()
        if is_linked_or_folder:
            return None
        slug = relative.with_suffix("").as_posix()
        affected.add(slug)
        if path.is_file():
            sources.add(slug)
        else:
            sources.discard(slug)
    for slug in affected:
        shard = _shard_target_path(cfg, slug)
        matches_layout = not shard.is_symlink() and shard.is_file() == (slug in expected)
        if not matches_layout:
            return None
    return sources, expected


def _source_layout_changed(config_record, cache):
    """Check the source names owned by the compiler before accepting a PO hit."""
    from common.build_commands import ENV_RECONCILE_SHARD_SOURCES

    if cache is None or not config_record.no_touch_rst:
        return False
    full = os.environ.get(ENV_RECONCILE_SHARD_SOURCES) == ENV_FLAG_ON
    events = _source_events()
    has_source_changes = full or bool(events)
    if not has_source_changes:
        return False
    known = set(cache[CacheKey.DOC_HASHES]) - {_receipt.ORPHAN}
    receipt = _receipt.active()
    if receipt is not None and receipt.source_slugs is not None:
        return known != receipt.source_slugs
    if full:
        return known != _collect_rst_slugs(config_record)
    for event in events:
        relative = Path(event)
        is_relative_inside = bool(relative.parts) and not relative.is_absolute() and os.pardir not in relative.parts
        if not is_relative_inside:
            raise ValueError(f"Unsafe compiler source event: {event}")
        path = config_record.srcdir / relative
        if event.endswith(_FOLDER_EVENT_SUFFIX):
            present = {_doc_slug(rst, config_record.srcdir) for rst in path.rglob(f"*{RST_SUFFIX}")}
            if present != {doc for doc in known if doc.startswith(event)}:
                return True
        elif relative.suffix == RST_SUFFIX:
            is_known_document = relative.with_suffix("").as_posix() in known
            if is_known_document != path.is_file():
                return True
    return False


def _shard_locked_body_impl(config_record: ShardRunConfig, cache: dict | None) -> int:
    """Evaluate cache tiers in cost order while holding the language lock.

    Tier 1 compares stat metadata; tier 2 hashes raw PO bytes; tier 3 parses
    the catalog and hashes effective translations plus their shard layout.
    Each hit refreshes only cache fields learned at that tier. A miss
    delegates the already-loaded catalog and hashes to tier 4, avoiding
    duplicate work.

    On the first v3-cache run, stale global-MO doctree state and legacy PO
    sidecars are removed before tier evaluation.
    """
    po_stat = config_record.po_path.stat()
    po_mtime_ns = po_stat.st_mtime_ns
    po_size = po_stat.st_size
    migrating_identity = cache is not None and cache.get(CacheKey.VERSION) != CACHE_VERSION
    if migrating_identity:
        # Legacy maps omitted msgctxt. Never trust any tier or partial index.
        # Reconcile shard bytes without deleting the Sphinx environment.
        cache = None
        if not config_record.quiet:
            print("smart_mo_compile: semantic identity migration; reconciling all shards")
    first_shard_run = cache is None
    receipt = _receipt.active()
    has_previous_compilation = bool(receipt and receipt.previous_compilation)
    should_purge_legacy_state = first_shard_run and not migrating_identity and not has_previous_compilation
    if should_purge_legacy_state:
        _purge_stale_environment_pickle(
            config_record.doctree_dir, quiet=config_record.quiet,
        )
        _purge_legacy_sidecars(
            config_record.po_path, quiet=config_record.quiet,
        )

    source_layout_changed = _source_layout_changed(config_record, cache)
    may_use_cache_tiers = not source_layout_changed and not config_record.force_rebuild
    if may_use_cache_tiers and _shard_tier1_hit(config_record, cache, po_mtime_ns, po_size):
        if not config_record.quiet:
            print("smart_mo_compile: PO unchanged (tier 1: mtime+size, shard)")
        return 0

    replacing_recovery = receipt is not None and receipt.replacing_recovery
    needs_source_bytes = config_record.no_touch_rst or replacing_recovery
    source_bytes = config_record.po_path.read_bytes() if needs_source_bytes else None
    raw_hash = (hashlib.sha256(source_bytes).hexdigest() if source_bytes is not None
                else _sha256_file(config_record.po_path))
    if may_use_cache_tiers and _shard_tier2_hit(config_record, cache, raw_hash):
        assert cache is not None  # narrowed by _shard_tier2_hit
        refreshed = _refresh_cache_stats(cache, po_mtime_ns, po_size)
        if replacing_recovery:
            # Replay already proved the archived projection and affected MOs.
            # The master has the same bytes with a new filesystem identity.
            refreshed[_receipt.INPUT] = receipt.signature
            receipt.committed = refreshed
            receipt.reused_recovery = True
        else:
            _write_cache(config_record.cache_path, refreshed)
        if not config_record.quiet:
            print("smart_mo_compile: PO unchanged (tier 2: raw hash, shard)")
        return 0

    catalog = load_po(str(config_record.po_path))
    msg_by_id = _index_messages_by_id(catalog)
    current_map = {identity: _msgstr_of(message) for identity, message in msg_by_id.items()}
    semantic_hash = semantic_digest(current_map.items(), metadata=runtime_metadata(catalog))
    receipt = _receipt.active()
    if receipt is not None:
        from search.po_parser import entries_from_catalog
        receipt.search_entries = entries_from_catalog(catalog)
        receipt.start_references()
    try:
        msgid_to_docs = _build_msgid_to_docs(catalog, config_record)
        layout_hash = _hash_shard_layout(current_map, msgid_to_docs)
    finally:
        if receipt is not None: receipt.end_references()
    if may_use_cache_tiers and _shard_tier3_hit(config_record, cache, semantic_hash, layout_hash):
        assert cache is not None  # narrowed by _shard_tier3_hit
        refreshed = _refresh_cache_stats(cache, po_mtime_ns, po_size)
        refreshed[CacheKey.RAW_HASH.value] = raw_hash
        refreshed[CacheKey.LAYOUT_HASH.value] = layout_hash
        if replacing_recovery:
            _publish_po_snapshot(config_record, catalog, source_bytes)
        _write_cache(config_record.cache_path, refreshed)
        if not config_record.quiet:
            print("smart_mo_compile: PO unchanged (tier 3: semantic/layout hash, shard)")
        return 0

    return _shard_tier4_run(
        config_record, cache=cache, catalog=catalog,
        current_map=current_map, msgid_to_docs=msgid_to_docs, msg_by_id=msg_by_id, raw_hash=raw_hash,
        semantic_hash=semantic_hash, layout_hash=layout_hash,
        source_layout_changed=source_layout_changed, source_bytes=source_bytes,
    )


# Standard `python file.py` entry point. argparse handles --help; we propagate
# the int return code via sys.exit so shell `&&` chains work as expected.
if __name__ == "__main__":
    sys.exit(main())
