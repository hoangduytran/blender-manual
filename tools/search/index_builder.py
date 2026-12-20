"""Build the PO-based search index and write it as a gzip-compressed pickle.

CLI usage::

    python3 tools/search/index_builder.py \\
        --po    locale/vi/LC_MESSAGES/blender_manual.po \\
        --rst   manual/ \\
        --build build/vi/ \\
        --lang  vi

The output file is ``<build-dir>/searchindex.pkl.gz``.  It is written
atomically (temp file → os.replace) so a running server never reads a
partially-written file.
"""

from __future__ import annotations

import argparse
import gzip
import os
import pickle
import sys
import unicodedata
from pathlib import Path
from tempfile import NamedTemporaryFile

# Logging goes through Sphinx's logging wrapper.
from sphinx.util.logging import getLogger as _get_logger  # noqa: E402

_logger = _get_logger(__name__)

# Relative imports work when loaded as part of the package; when run as a
# standalone script (__package__ is None) we fall back to absolute imports
# after adding tools/ to sys.path.
if __package__:
    from .po_parser import POEntry, read_po_file
    from .search_keys import CHECKED_OWNERSHIP_VERSION, UNCHECKED_OWNERSHIP_VERSION, SearchAckField
    from .searchable_record import SearchableRecord
    from .section_map import SectionMap, build_section_map, resolve_section_key
else:
    _TOOLS = Path(__file__).resolve().parent.parent
    if str(_TOOLS) not in sys.path:
        sys.path.insert(0, str(_TOOLS))
    from search.po_parser import POEntry, read_po_file  # type: ignore[import]
    from search.search_keys import (  # type: ignore[import]
        CHECKED_OWNERSHIP_VERSION, UNCHECKED_OWNERSHIP_VERSION, SearchAckField,
    )
    from search.searchable_record import SearchableRecord  # type: ignore[import]
    from search.section_map import SectionMap, build_section_map, resolve_section_key  # type: ignore[import]

from common import durability
from common.durability import sync_directory, sync_fd
from common.process_logging import configure_process_logging
from common.scratch import OwnedScratch, discard_abandoned_scratch
from common.semantic_identity import message_key, search_forms, semantic_digest
from common.constants import (  # type: ignore[import-not-found]
    EMPTY_STRING,
    HTML_SUFFIX,
    RST_SUFFIX,
    SEARCH_INDEX_FILENAME,
    UnicodeNormForm,
)

# Code points from here on are not ASCII (dropped after tone stripping).
ASCII_LIMIT = 128
GZIP_COMPRESS_LEVEL = 6
# A fixed gzip header time keeps identical records byte-identical.
GZIP_FIXED_MTIME = 0
PATH_SEPARATOR = "/"
# Source events that can change section headings: RST files and directories.
HEADING_EVENT_SUFFIXES = (RST_SUFFIX, PATH_SEPARATOR)
NO_SOURCE_EVENTS = "[]"
EXIT_FAILURE = 1
UNCHANGED_INDEX_MESSAGE = "SEARCH unchanged; index not written"
# The owned stage folder (common.scratch.OwnedScratch) of each index write, beside the index (CP8 C5 L3c-2).
# Distinct from the earlier loose ".<index name>.*" temporaries, which carry no owner and are never removed here.
SEARCH_INDEX_STAGE_PREFIX = ".search-index-stage-"


# ---------------------------------------------------------------------------
# Tone normalisation (pre-computed at build time — see §18.3 of the plan)
# ---------------------------------------------------------------------------

# đ / Đ (U+0111 / U+0110, LATIN LETTER D WITH STROKE) do not decompose via
# NFD — they are base characters with a stroke modifier that has no combining
# form.  Pre-translate them to their ASCII equivalents before NFD stripping so
# "điều" → "dieu" instead of the incorrect "ieu".
_PRECOMPOSED = str.maketrans({"đ": "d", "Đ": "D"})


def _strip_tones(text: str) -> str:
    """Remove Vietnamese diacritic marks via NFD decomposition.

    NFD decomposes precomposed characters into base + combining marks.
    Stripping code-points above U+007F leaves only ASCII base letters,
    making tone-less queries (typed without IME) match accented text.

    Special case: đ/Đ are pre-translated to d/D before NFD because
    the stroke modifier has no Unicode combining form.
    """
    return EMPTY_STRING.join(
        c for c in unicodedata.normalize(UnicodeNormForm.NFD, text.translate(_PRECOMPOSED))
        if ord(c) < ASCII_LIMIT
    )


# ---------------------------------------------------------------------------
# RST path → HTML URL
# ---------------------------------------------------------------------------

def rst_to_html_page(
    rst_rel_path: str,
    lang: str,
    rst_prefix: str,
    rst_suffix: str,
    html_suffix: str,
) -> str:
    """Convert a PO location path to the HTML URL served by serve_docs.py.

    Input : ``"manual/editors/3dview/3d_cursor.rst"``
    Output: ``"/vi/editors/3dview/3d_cursor.html"``

    All three conversion strings (*rst_prefix*, *rst_suffix*, *html_suffix*)
    come from :class:`~translations.smart_mo_compile.ConfigRecord` so they are
    never hard-coded here.
    """
    stripped = rst_rel_path.removeprefix(rst_prefix)
    without_ext = stripped.removesuffix(rst_suffix)
    return f"/{lang}/{without_ext}{html_suffix}"


# ---------------------------------------------------------------------------
# Build pipeline
# ---------------------------------------------------------------------------

def _is_owned_location(path, section_map, rst_prefix, rst_suffix):
    """A non-RST location, or an RST source present in the section map."""
    if not path.endswith(rst_suffix):
        return True
    return rst_prefix + path.removeprefix(rst_prefix) in section_map


def build_records(
    entries: list[POEntry],
    section_map: SectionMap,
    lang: str,
    rst_prefix: str,
    rst_suffix: str,
    html_suffix: str,
    *,
    check_source_ownership: bool = False,
) -> list[SearchableRecord]:
    """Convert PO entries to SearchableRecord objects with pre-stripped fields.

    Each PO location becomes one HTML page URL (:func:`rst_to_html_page`) and
    one section key (:func:`~search.section_map.resolve_section_key`), kept in
    the same order as the locations. A plural entry yields one record per
    plural form (:func:`~common.semantic_identity.search_forms`); every record
    of an entry shares its ``semantic_key``. ``msgid_stripped`` and
    ``msgstr_stripped`` hold the tone-stripped text for accent-free queries.

    With *check_source_ownership*, RST locations whose source is not in
    *section_map* are dropped, and an entry that loses every location is left
    out entirely. An entry that had no locations to begin with is kept.

    Returns a new list; *entries* is not modified. Records are not merged here
    (see :func:`deduplicate_by_msgid`).
    """
    records: list[SearchableRecord] = []
    for entry in entries:
        html_pages: list[str] = []
        section_keys: list[str] = []

        locations = entry.locations
        if check_source_ownership:
            locations = [(path, line) for path, line in locations
                         if _is_owned_location(path, section_map, rst_prefix, rst_suffix)]
            has_lost_every_location = bool(entry.locations) and not locations
            if has_lost_every_location:
                continue

        for rst_rel_path, line_no in locations:
            html_pages.append(rst_to_html_page(rst_rel_path, lang, rst_prefix, rst_suffix, html_suffix))
            section_keys.append(
                resolve_section_key(section_map, rst_rel_path, line_no)
            )

        identity = message_key(
            (entry.msgid, entry.msgid_plural) if entry.msgid_plural is not None else entry.msgid,
            entry.msgctxt,
        )
        for msgid, msgstr, plural_index in search_forms(
            entry.msgid, entry.msgstr, entry.msgid_plural, entry.msgstr_plural
        ):
            records.append(SearchableRecord(
                msgid=msgid,
                msgstr=msgstr,
                msgid_stripped=_strip_tones(msgid),
                msgstr_stripped=_strip_tones(msgstr),
                locations=list(locations),
                html_pages=list(html_pages),
                section_keys=list(section_keys),
                flags=list(entry.flags),
                msgctxt=entry.msgctxt,
                semantic_key=identity,
                plural_index=plural_index,
                msgid_plural=entry.msgid_plural,
                msgstr_plural=entry.msgstr_plural,
            ))

    return records


def deduplicate_by_msgid(records: list[SearchableRecord]) -> list[SearchableRecord]:
    """Merge records that share the same msgid, combining their location lists.

    Some msgid strings appear in many RST files (e.g. "Add-ons" in 7 files).
    Each produces its own POEntry from the parser.  After building records,
    we merge so each unique msgid becomes exactly one SearchableRecord with
    all locations concatenated.
    """
    seen: dict[tuple, SearchableRecord] = {}
    for rec in records:
        identity = rec.semantic_key or message_key(rec.msgid, rec.msgctxt)
        key = (identity, rec.plural_index, rec.msgid, rec.msgstr, tuple(sorted(rec.flags)))
        if key not in seen:
            seen[key] = SearchableRecord(
                msgid=rec.msgid,
                msgstr=rec.msgstr,
                msgid_stripped=rec.msgid_stripped,
                msgstr_stripped=rec.msgstr_stripped,
                locations=list(rec.locations),
                html_pages=list(rec.html_pages),
                section_keys=list(rec.section_keys),
                flags=list(rec.flags),
                msgctxt=rec.msgctxt,
                semantic_key=identity,
                plural_index=rec.plural_index,
                msgid_plural=rec.msgid_plural,
                msgstr_plural=rec.msgstr_plural,
            )
        else:
            existing = seen[key]
            existing.locations.extend(rec.locations)
            existing.html_pages.extend(rec.html_pages)
            existing.section_keys.extend(rec.section_keys)
    return list(seen.values())


def write_index(records: list[SearchableRecord], out_path: Path, *, before_publish=None,
                publish=None) -> None:
    """Serialize records as a gzip-compressed pickle (atomic write).

    The pickle is written to a temporary file in an owned stage folder
    (:class:`common.scratch.OwnedScratch`, :data:`SEARCH_INDEX_STAGE_PREFIX`)
    beside *out_path* (created with its parent directory if needed), with a
    fixed gzip header time so the same records always give the same bytes,
    then flushed and fsynced. The stage is on the same file system as
    *out_path*, so publishing it is a rename.

    *before_publish*, if given, is called after the temporary file is durable
    and before it is published; raising from it abandons the write and leaves
    *out_path* unchanged. Without *publish*, the temporary file is renamed over
    *out_path* with :func:`os.replace` and the directory is synced. With
    *publish*, ``publish(tmp)`` is responsible for the rename, the directory
    sync and any acknowledgement (``build_compiled_index`` passes its
    ``guarded_publish``).

    The stage folder is removed on exit, including on failure. A stage a
    killed writer left is removed by the next write here, once nobody holds
    its owner lock (:func:`common.scratch.discard_abandoned_scratch`); a live
    writer's, in another process, is kept. A reader of *out_path* sees either
    the old or the new index, never a partial one. No lock is taken here.
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)
    discard_abandoned_scratch(out_path.parent, SEARCH_INDEX_STAGE_PREFIX)
    with OwnedScratch(out_path.parent, SEARCH_INDEX_STAGE_PREFIX) as stage:
        stream = NamedTemporaryFile(dir=stage.path, prefix=f".{out_path.name}.", delete=False)
        tmp = Path(stream.name)
        with stream:
            # mtime=0: the same records give the same bytes (no header timestamp), so a
            # rewritten index can be compared with a clean build byte for byte.
            with gzip.GzipFile(filename="", fileobj=stream, mode="wb", compresslevel=GZIP_COMPRESS_LEVEL,
                               mtime=GZIP_FIXED_MTIME) as fh:
                pickle.dump(records, fh, protocol=pickle.HIGHEST_PROTOCOL)
            stream.flush()
            sync_fd(stream.fileno())
        if before_publish is not None:
            before_publish()
        if publish is None:
            os.replace(tmp, out_path)
            sync_directory(out_path.parent)
        else:
            publish(tmp)  # renames, syncs the directory and acknowledges (``guarded_publish``)


def build_index(
    po_path: Path,
    rst_root: Path,
    out_path: Path,
    lang: str,
    *,
    rst_suffix: str = RST_SUFFIX,
    html_suffix: str = HTML_SUFFIX,
    entries: list[POEntry] | None = None,
    sections: SectionMap | None = None,
    check_source_ownership: bool = False,
    before_publish=None,
    publish=None,
) -> list[SearchableRecord]:
    """Full pipeline: parse PO → scan RST → build records → write pickle.

    *entries* and *sections* replace the PO read (:func:`read_po_file`) and the
    heading scan (:func:`build_section_map`) when the caller already has them.
    RST locations are mapped to URLs with the prefix ``<rst_root.name>/``.
    *check_source_ownership* is passed to :func:`build_records`;
    *before_publish* and *publish* are passed to :func:`write_index`, which
    writes *out_path* atomically.

    Returns the deduplicated records that were written.
    """
    rst_prefix = rst_root.name + PATH_SEPARATOR

    if entries is None:
        _logger.debug("Reading PO: %s", po_path)
        entries = read_po_file(po_path)
    _logger.debug("  %d PO entries read", len(entries))

    _logger.debug("Scanning RST headings: %s", rst_root)
    section_map = build_section_map(rst_root) if sections is None else sections
    _logger.debug("  %d RST files mapped", len(section_map))

    _logger.debug("Building records …")
    records = build_records(entries, section_map, lang, rst_prefix, rst_suffix, html_suffix,
                            check_source_ownership=check_source_ownership)
    records = deduplicate_by_msgid(records)
    _logger.debug("  %d unique msgids", len(records))

    _logger.debug("Writing index: %s", out_path)
    write_index(records, out_path, before_publish=before_publish, publish=publish)
    _logger.debug("Done.")

    return records


def build_compiled_index(config, language, out_path, *, source_events=None):
    """Index the accepted compiler input and acknowledge independently of HTML.

    Builds ``searchindex.pkl.gz`` for *language* from the PO input that the
    compiler receipt records as compiled, then writes a search acknowledgement
    (input fingerprint, section fingerprint, source-ownership version and the
    output file's signature) into that receipt with a durable JSON write.

    *out_path* must be exactly the configured output (absolute, not a symbolic
    link, not resolved elsewhere), otherwise :class:`ValueError` is raised.
    For a managed build root (marker present) or a managed build (``BF_MANAGED_BUILD``), the managed
    root is validated first. For a managed root, RST locations whose sources
    are no longer in the heading map are dropped (checked ownership, see
    :func:`~search.heading_cache.build_live_sections`).

    *source_events* is the list of changed source names from the watcher, or
    ``None`` for a full heading reconciliation. Only RST names and directories
    mark headings dirty. The work is skipped, printing
    ``UNCHANGED_INDEX_MESSAGE``, when the existing acknowledgement still
    matches and either no source event arrived or the section fingerprint is
    unchanged. Entries are reused from the compiler cache (or from recovery
    replay) when they are the current projection, else the PO is parsed again.

    Locking: by default the whole read, build and acknowledgement run under
    the compiler ``render_lock``. With background search enabled, a managed
    root and an empty (not ``None``) event list, the index
    is built without the lock and only the final rename and acknowledgement
    run under it, after checking that the compiler generation is still the one
    that was read; this lets the next PO generation render meanwhile. The
    directory is synced before the receipt acknowledges the new file.

    Raises :class:`RuntimeError` when the receipt is missing, corrupt, not
    compiled or deferred, when the PO changed since it was compiled or during
    preparation, when the generation changed before publication, or when a
    recovery replay fails.
    """
    from common.build_config import ManagedBuildOptions
    from search.heading_cache import build_live_sections
    from resources.prepared_tree import MARKER, managed_root
    from translations import compiler_receipt as receipt
    from translations import compiler_recovery as recovery
    from translations.pending_invalidations import render_lock
    from translations.smart_mo_compile import ShardRunConfig, _read_cache

    cfg = ShardRunConfig.from_build_config(config, language)
    expected = cfg.record.output_dir / SEARCH_INDEX_FILENAME
    out_path = out_path.absolute()
    is_expected_destination = out_path == expected and out_path.resolve() == out_path and not out_path.is_symlink()
    if not is_expected_destination:
        raise ValueError("Search index destination does not match the build configuration")
    marker = config.build_root / MARKER
    managed = marker.exists() or marker.is_symlink()
    options = ManagedBuildOptions.from_environment(os.environ)
    if managed or options.managed:
        managed_root(config.project_root, config.build_root)
    ownership_version = CHECKED_OWNERSHIP_VERSION if managed else UNCHECKED_OWNERSHIP_VERSION
    path = receipt.receipt_path(cfg)
    concurrent = managed and source_events == [] and options.background_search

    def current_state():
        """Return ``(receipt state, PO signature, search fingerprint)``, or raise if not indexable."""
        state, corrupt = receipt.read_previous(path, language)
        is_compiled = not corrupt and bool(state) and state["status"] == "compiled"
        if not is_compiled:
            raise RuntimeError("Search requires a completed compiler receipt")
        if state.get(receipt.CACHE_DEFERRED):
            raise RuntimeError('Search requires the current compiler projection')
        signature = receipt.input_signature(cfg.po_path)
        if signature != state["input_signature"]:
            raise RuntimeError("PO changed before search indexing; recompile before retrying")
        return state, signature, state.get(receipt.SEARCH_FINGERPRINT, state["input_fingerprint"])

    def prepare(state, signature, fingerprint):
        """Collect the index inputs, or return ``None`` when the acknowledged index is current.

        Returns ``(entries, sections, check_source_ownership,
        section_fingerprint, check_input)``. ``check_input`` raises
        :class:`RuntimeError` if the PO no longer has *signature*; it is run
        after the heading scan and after reading the entries.
        """
        acknowledgement = state.get(receipt.SEARCH_ACK)
        accepted = (isinstance(acknowledgement, dict)
                    and acknowledgement.get(SearchAckField.FINGERPRINT) == fingerprint
                    and acknowledgement.get(SearchAckField.SOURCE_OWNERSHIP_VERSION,
                                            UNCHECKED_OWNERSHIP_VERSION) == ownership_version
                    and out_path.is_file()
                    and acknowledgement.get(SearchAckField.OUTPUT_SIGNATURE) == receipt.input_signature(out_path))
        has_no_source_events = source_events == []
        if accepted and has_no_source_events:
            _logger.info(UNCHANGED_INDEX_MESSAGE)
            return None

        def check_input():
            """Raise :class:`RuntimeError` if the PO changed since *signature* was read."""
            if receipt.input_signature(cfg.po_path) != signature:
                raise RuntimeError("PO changed during search preparation; recompile before retrying")

        dirty = (None if source_events is None
                 else [name for name in source_events if name.endswith(HEADING_EVENT_SUFFIXES)])
        sections, check_source_ownership = build_live_sections(config, out_path, dirty=dirty)
        section_fingerprint = semantic_digest(
            (name, [(section.start_line, section.end_line, section.anchor, section.title)
                    for section in ranges])
            for name, ranges in sections.items() if ranges or check_source_ownership
        )
        check_input()
        has_same_sections = accepted and acknowledgement.get(SearchAckField.SECTION_FINGERPRINT) == section_fingerprint
        if has_same_sections:
            _logger.info(UNCHANGED_INDEX_MESSAGE)
            return None

        needs_recovery_replay = receipt.RECOVERY_FORMAT in state or recovery.FIELD in state
        if needs_recovery_replay:
            try:
                cache = recovery.replay(cfg, state)
            except recovery.REPLAY_ERRORS as exc:
                raise RuntimeError('Compiler recovery needs authoritative reconciliation before indexing') from exc
        else:
            cache = _read_cache(cfg.cache_path)
        entries = None if cache is None else cache.get(receipt.SEARCH_ENTRIES)
        is_current_projection = (cache is not None and cache.get(receipt.INPUT) == signature
                                 and cache.get("raw_hash") == state["input_fingerprint"])
        are_parsed_entries = isinstance(entries, list) and all(isinstance(entry, POEntry) for entry in entries)
        if not (is_current_projection and are_parsed_entries):
            entries = read_po_file(cfg.po_path)
            _logger.info("SEARCH inputs parsed from PO (compiler projection unavailable)")
        else:
            _logger.info("SEARCH inputs reused from compiler")
        check_input()
        return entries, sections, check_source_ownership, section_fingerprint, check_input

    def publish_index(state, signature, fingerprint, inputs):
        """Write the index from *inputs* (from ``prepare``) and acknowledge it; no-op for ``None``.

        In concurrent mode the rename and acknowledgement go through
        ``guarded_publish`` under the render lock; otherwise the caller already
        holds the lock and *state* is acknowledged directly.
        """
        if inputs is None:
            return
        entries, sections, check_source_ownership, section_fingerprint, check_input = inputs

        def acknowledge(latest):
            """Re-check the PO, record the search acknowledgement in *latest* and write the receipt durably."""
            check_input()
            latest[receipt.SEARCH_ACK] = {
                SearchAckField.FINGERPRINT: fingerprint,
                SearchAckField.SECTION_FINGERPRINT: section_fingerprint,
                SearchAckField.SOURCE_OWNERSHIP_VERSION: ownership_version,
                SearchAckField.OUTPUT_SIGNATURE: receipt.input_signature(out_path),
            }
            durability.durable_json(path, latest)

        def guarded_publish(temporary):
            """Under the render lock, verify the generation, rename *temporary* into place, sync and acknowledge."""
            with render_lock(cfg):
                latest, observed, current_fingerprint = current_state()
                is_same_generation = (observed == signature and current_fingerprint == fingerprint
                                      and latest['input_fingerprint'] == state['input_fingerprint'])
                if not is_same_generation:
                    raise RuntimeError('Compiler generation changed during search preparation')
                os.replace(temporary, out_path)
                # The rename is durable before the receipt acknowledges it:
                # otherwise a power loss could bring back the previous index
                # under an acknowledgement of the new one.
                sync_directory(out_path.parent)
                acknowledge(latest)

        build_index(cfg.po_path, cfg.srcdir, out_path, language, entries=entries, sections=sections,
                    check_source_ownership=check_source_ownership, before_publish=check_input,
                    publish=guarded_publish if concurrent else None)
        if not concurrent:
            acknowledge(state)

    if concurrent:
        # Read immutable input versions. Only the final rename and acknowledgement
        # hold the compiler lock, so the next PO generation can render meanwhile.
        state, signature, fingerprint = current_state()
        publish_index(state, signature, fingerprint, prepare(state, signature, fingerprint))
    else:
        with render_lock(cfg):
            state, signature, fingerprint = current_state()
            publish_index(state, signature, fingerprint, prepare(state, signature, fingerprint))


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def _main() -> None:
    """Command-line entry point: build one language's search index.

    Without ``--compiled`` it runs :func:`build_index` from the given PO and
    RST tree. With ``--compiled`` it reads the build configuration from the
    ``ENV_BUILD_CONFIG`` environment variable and the changed source names
    from ``ENV_SOURCE_EVENTS`` (ignored with ``--reconcile-headings``, which
    forces a full heading check) and runs :func:`build_compiled_index`.
    Exits with status 1 when the PO file or the RST root is missing; raises
    :class:`ValueError` for a malformed source event list.
    """
    configure_process_logging()
    ap = argparse.ArgumentParser(
        description="Build PO-based search index (searchindex.pkl.gz).",
    )
    ap.add_argument("--po", required=True,
                    help="Path to blender_manual.po")
    ap.add_argument("--rst", required=True,
                    help="Root directory of RST source files (manual/)")
    ap.add_argument("--build", required=True,
                    help="Output directory (e.g. build/vi/)")
    ap.add_argument("--lang", required=True,
                    help="Language code (e.g. vi, en)")
    ap.add_argument("--rst-suffix", default=RST_SUFFIX,
                    help="RST source file extension (default: .rst)")
    ap.add_argument("--html-suffix", default=HTML_SUFFIX,
                    help="HTML output page extension (default: .html)")
    ap.add_argument("--index-filename", default=SEARCH_INDEX_FILENAME,
                    help="Search index output filename (default: searchindex.pkl.gz)")
    ap.add_argument("--compiled", action="store_true", help="Use the accepted compiler input")
    ap.add_argument("--reconcile-headings", action="store_true", help="Check all heading metadata on startup")
    args = ap.parse_args()

    po_path = Path(args.po)
    rst_root = Path(args.rst)
    out_path = Path(args.build) / args.index_filename

    if not po_path.is_file():
        _logger.error("PO file not found: %s", po_path)
        sys.exit(EXIT_FAILURE)
    if not rst_root.is_dir():
        _logger.error("RST root not found: %s", rst_root)
        sys.exit(EXIT_FAILURE)

    if args.compiled:
        import json
        import os
        from common.build_commands import ENV_SOURCE_EVENTS
        from common.build_config import MultiLanguageBuildConfig
        from common.constants import ENV_BUILD_CONFIG
        config = MultiLanguageBuildConfig.from_json(os.environ[ENV_BUILD_CONFIG])
        source_events = (None if args.reconcile_headings
                         else json.loads(os.environ.get(ENV_SOURCE_EVENTS, NO_SOURCE_EVENTS)))
        is_name_list = isinstance(source_events, list) and all(isinstance(name, str) for name in source_events)
        if source_events is not None and not is_name_list:
            raise ValueError("Invalid search source event list")
        build_compiled_index(config, args.lang, out_path, source_events=source_events)
        return

    build_index(
        po_path, rst_root, out_path, args.lang,
        rst_suffix=args.rst_suffix,
        html_suffix=args.html_suffix,
    )


if __name__ == "__main__":
    _main()
