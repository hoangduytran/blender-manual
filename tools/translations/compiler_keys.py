"""Shared vocabularies of the translation compiler: its cache, receipt and change records.

One place for the field names and coded values that :mod:`smart_mo_compile`
(which writes the tier cache), :mod:`compiler_receipt` (which writes the
per-language receipt), :mod:`compiler_recovery`, :mod:`incremental_compiler`,
:mod:`pending_invalidations` and :mod:`environment_authority` (the receipt's
environment pins) all read and write. It imports nothing from those modules,
so each of them can import it without a cycle.

Serialization: the values are the exact spellings on disk. JSON writes a
member as its plain value. Anything that is pickled (the tier cache) stores
``member.value``, so a pickle never references a class of this module.
"""

from enum import StrEnum
from typing import NamedTuple


# A document slug standing for no owning page (receipts, pending invalidations).
ORPHAN = '__orphan__'

RECEIPT_PIN = 'environment_git'
"""Receipt field of the environment pin: the MIHR Git environment commit the language renders from.

Written by :mod:`pending_invalidations` (complete and partial pins) and
:mod:`environment_authority` (edit pins); carried to the next receipt by
:mod:`compiler_receipt`.
"""
RECEIPT_COMPLETED = 'environment_git_completed'
"""Receipt field of the last completed environment.

Native Sphinx's pickle as committed to Git after a complete generation. Kept
beside a partial :data:`RECEIPT_PIN` so that a restart during the partial
window, or after a second save made the partial pin stale, recovers from Git
instead of rebuilding the language.
"""
PIN_COMPLETE, PIN_PARTIAL = 'complete', 'partial'
"""Pin kinds (``kind``) of a pin written by a render acknowledgement: every pending page rendered, or some."""
PIN_EDIT = 'edit'
"""Pin kind of an English edit published to a translation under authoritative environment Git.

ENGLISH-RST §6h-4, T2: the acknowledged generation with the edited pages
read again. Written only while nothing is pending; valid, like a complete
pin, for the rendered generation, and used while its ``sources`` still match;
otherwise recovery starts from its ``base`` (the complete or completed pin it
was committed from), and native Sphinx reads the edited pages again because
their sources are newer than the base's read times.
"""

# Schema version of the per-language tier-cache pickle (see CacheKey).
CACHE_VERSION = 4


class CacheKey(StrEnum):
    """Field names of the per-language tier-cache pickle (`<cache_dir>/<lang>.pkl`).

    A StrEnum, like every vocabulary of this module, so members double as the dict keys themselves: `cache[CacheKey.VERSION]`
    and `cache.get(CacheKey.VERSION)` need no `.value`, and because
    `CacheKey.VERSION == "version"` (with an identical hash), a pickle written
    with plain-string keys by an older build still validates and reads back
    here unchanged. Grouping the keys also keeps the read, validate, refresh,
    and write paths spelling every field the same way. Writers store
    `.value` so the pickle holds plain strings.
    """

    VERSION = "version"            # schema version int; gated by _CACHE_COMPAT_VERSIONS
    PO_MTIME_NS = "po_mtime_ns"    # tier 1: PO st_mtime_ns
    PO_SIZE = "po_size"            # tier 1: PO st_size
    RAW_HASH = "raw_hash"          # tier 2: sha256 of raw PO bytes
    SEMANTIC_HASH = "semantic_hash"  # tier 3: blake2b of effective msgid/msgstr pairs
    LAYOUT_HASH = "layout_hash"    # tier 3: blake2b of msgid -> document routing (v3+)
    OLD_MAP = "old_map"            # effective translation baseline for the next diff
    MSGID_TO_DOCS = "msgid_to_docs"  # index: msgid -> document slugs
    DOC_TO_MSGIDS = "doc_to_msgids"  # index: document slug -> msgids
    DOC_HASHES = "doc_hashes"      # per-document emitted shard hashes
    RUNTIME_META = "runtime_metadata"  # gettext charset, locale and plural rule


class GenerationToken(NamedTuple):
    """The accepted compiler generation a cached projection belongs to.

    Compared with ``==`` against later reads of the receipt (equal to the plain
    tuple it replaces). Kept in memory only, never pickled.
    """

    epoch: str
    generation: int
    fingerprint: str              # SHA-256 of the catalogue bytes
    input_signature: tuple        # file identity of the catalogue (catalogue_capture.IdentityField)


class ReceiptStatus(StrEnum):
    """``status`` of a compiler receipt: write intent recorded, or generation compiled."""

    PREPARED = 'prepared'
    COMPILED = 'compiled'


class ReceiptField(StrEnum):
    """Fields of the per-language compiler receipt (JSON) read by more than one module."""

    SCHEMA = 'schema'
    LANGUAGE = 'language'
    STATUS = 'status'
    INPUT_SIGNATURE = 'input_signature'
    INPUT_FINGERPRINT = 'input_fingerprint'
    SEMANTIC_FINGERPRINT = 'semantic_fingerprint'
    LAYOUT_FINGERPRINT = 'layout_fingerprint'
    PLANNED_SHARDS = 'planned_shards'
    RECOVERY_DOCUMENTS = 'recovery_documents'
    UNCONSUMED_INTENT_DOCUMENTS = 'unconsumed_intent_documents'
    UNRESOLVED_SOURCE_REFERENCES = 'unresolved_source_references'
    COMPILATION_MODE = 'compilation_mode'
    CHANGED_EFFECTIVE_TRANSLATIONS = 'changed_effective_translations'
    MO_SHARDS = 'mo_shards'
    # The pending render state (compiler_receipt's pending-state model) and the MIHR fragment base kept
    # while nothing is pending (CP8 C5d: formerly pending_invalidations.FIELD and FRAGMENT_BASE).
    INVALIDATION_STATE = 'invalidation_state'
    MIHR_FRAGMENT_BASE = 'mihr_fragment_base'


class CompilationMode(StrEnum):
    """``compilation_mode`` of a receipt: how the generation's shards were written."""

    FULL = 'full'
    PARTIAL = 'partial'
    INCREMENTAL = 'incremental'
    CACHE_HIT = 'cache_hit'


class MutationKind(StrEnum):
    """Kinds of MO shard mutation a receipt reports (``mo_shards``)."""

    CREATED = 'created'
    MODIFIED = 'modified'
    REMOVED = 'removed'


class RecoveryKey(StrEnum):
    """Fields of a compiler recovery record (receipt ``incremental_recovery``), its frames and baseline."""

    # The record.
    VERSION = 'version'
    ROOT = 'root'
    LANGUAGE = 'language'
    EPOCH = 'epoch'
    BASELINE = 'baseline'
    DELTAS = 'deltas'
    CHECKSUM = 'checksum'
    # One frame of ``deltas``.
    GENERATION = 'generation'
    BEFORE = 'before'
    RAW = 'raw'
    CHANGES = 'changes'
    SHARDS = 'shards'
    # The ``baseline`` anchor (also GENERATION and RAW).
    DIGEST = 'digest'
    FILE = 'file'


class PendingStateKey(StrEnum):
    """Fields of the receipt's pending-invalidation state.

    The state is written by :mod:`translations.pending_invalidations`, which
    uses these names; the compiler reads them.
    """

    SCHEMA = 'schema'
    EPOCH = 'epoch'
    SEQUENCE = 'sequence'
    PENDING = 'pending'
    PREPARED_GENERATION = 'prepared_generation'
    COMPILED_GENERATION = 'compiled_generation'
    COMPILED_FINGERPRINT = 'compiled_fingerprint'
    RENDERED_GENERATION = 'rendered_generation'
    RENDERED_FINGERPRINT = 'rendered_fingerprint'
    OBSERVED_FINGERPRINT = 'observed_fingerprint'


class ChangeKey(StrEnum):
    """Fields of one changed effective translation (receipt and recovery change rows)."""

    IDENTITY = 'identity'
    BEFORE = 'before'
    AFTER = 'after'
    DOCUMENTS = 'documents'
    LOCATIONS = 'locations'
