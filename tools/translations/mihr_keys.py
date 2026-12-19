"""Field names and records of the MIHR proof, baseline and receipt JSON.

Shared by the MIHR modules (``mihr_reconciliation``, ``mihr_multi_proof``,
``mihr_authoritative``, ``mihr_multi_render``, ``mihr_fragment``) and the
receipt-pinned environment (``environment_authority``). Every value is the
spelling on disk: a ``StrEnum`` member serializes as its plain string, so a
file written with these names is byte-for-byte the file written before.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import NamedTuple

from common.constants import MS_PER_SECOND


# Sphinx's own search index file in the output directory.
NATIVE_INDEX = 'searchindex.js'
# ``env.all_docs`` read times are microseconds; file stamps are nanoseconds.
NS_PER_US = 1_000
# The version of the native baseline record (:class:`NativeBaseline`).
NATIVE_BASELINE_VERSION = 1
# A staged file takes the permission bits of the file it replaces.
PERMISSION_BITS = 0o777
# Docutils node attribute Sphinx's Locale transform sets on a translated node.
TRANSLATED_ATTRIBUTE = 'translated'
# Decimal places of the millisecond figures in timing reports.
TIMING_DECIMALS = 1


def elapsed_ms(seconds: float) -> float:
    """A duration in seconds as the rounded milliseconds of a timing report."""
    return round(seconds * MS_PER_SECOND, TIMING_DECIMALS)


class TimingMetric(StrEnum):
    """Names in the ``MIHR ... timings`` JSON lines (parsed by tests and bench evidence)."""

    DOCUMENT_COUNT = 'document_count'
    FRAGMENT_COUNT = 'fragment_count'
    NODE_UPDATE_COUNT = 'node_update_count'
    HTML_PUBLICATION_COUNT = 'html_publication_count'
    DOCTREE_WRITE_COUNT = 'doctree_write_count'
    ENVIRONMENT_SERIALIZATION_COUNT = 'environment_serialization_count'
    ENVIRONMENT_GIT_COUNT = 'environment_git_count'
    ENVIRONMENT_GIT_BYTES = 'environment_git_bytes'
    ENVIRONMENT_GIT_CPU_MS = 'environment_git_cpu_ms'
    NATIVE_INDEX_LOAD_COUNT = 'native_index_load_count'
    NATIVE_INDEX_UPDATE_COUNT = 'native_index_update_count'
    PREPARE_AND_PUBLISH_MS = 'prepare_and_publish_ms'
    DOCTREE_PREPARATION_AND_NATIVE_SEARCH_MS = 'doctree_preparation_and_native_search_ms'
    DOCTREE_WRITE_MS = 'doctree_write_ms'
    ENVIRONMENT_MS = 'environment_ms'
    VERIFY_MS = 'verify_ms'
    ELAPSED_MS = 'elapsed_ms'
    CPU_MS = 'cpu_ms'
    PEAK_RSS_OS_UNITS = 'peak_rss_os_units'


class FileVersion(NamedTuple):
    """Named view of a file version stamp (``common.durability.file_stamp``).

    The stamp itself stays a list, because it is stored in JSON and compared
    with stored lists; this view only names its positions.
    """

    device: int
    inode: int
    size: int
    mtime_ns: int
    ctime_ns: int


class SearchIndexKey(StrEnum):
    """Fields of Sphinx's native search index (``searchindex.js``) that MIHR updates."""

    ENV_VERSION = 'envversion'
    DOCNAMES = 'docnames'
    TITLE_TERMS = 'titleterms'
    TERMS = 'terms'


# Prefix of a warm translated render's environment staging directory (``prewarmed_sphinx``).
ENVIRONMENT_STAGE_PREFIX = '.prewarmed-environment-'


class EnglishStage(StrEnum):
    """Files an English edit stages before it replaces them (``mihr_english.publish_edit``)."""

    TREE = 'tree'
    PAGE = 'page'
    INDEX = 'index'
    FIND = 'find'
    ENVIRONMENT = 'environment'
    PIN = 'pin'


# The cached master doctree Sphinx keeps in ``env.__dict__``; dropped when a page's doctree changes.
MASTER_DOCTREE_CACHE = 'master_doctree'


class OutputKey(StrEnum):
    """The durable files of one rendered document."""

    HTML = 'html'
    DOCTREE = 'doctree'
    ENVIRONMENT = 'environment'


class InputKey(StrEnum):
    """The compiler inputs a render proof binds (PO, MO shard, compiler delta)."""

    PO = 'po'
    MO = 'mo'
    CHANGES = 'changes'


class ProofKey(StrEnum):
    """Fields of the document state proof (``document-state.json``)."""

    FORMAT = 'format'
    TICKET = 'ticket'
    INPUTS = 'inputs'
    SOURCES = 'sources'
    NATIVE_ONLY = 'native_only'
    OUTPUTS = 'outputs'
    ENVIRONMENT = 'environment'
    DEPENDENT_HTML = 'dependent_html'
    FRAGMENT_BASE = 'fragment_base'
    ENVIRONMENT_PIN = 'environment_pin'
    ENVIRONMENT_FRESHNESS = 'environment_freshness'
    NATIVE_INDEX = 'native_index'
    NATIVE_INDEX_FILE = 'native_index_file'
    QA = 'qa'


class ProofFormat(StrEnum):
    """Values of :attr:`ProofKey.FORMAT` (absent for a single-document proof)."""

    MULTI = 'multi'


class BaseKey(StrEnum):
    """Fields of the fragment base a proof seeds into the compiler receipt."""

    VERSION = 'version'
    ENVIRONMENT = 'environment'
    ENVIRONMENT_PIN = 'environment_pin'
    DIRECT = 'direct'
    DOCUMENTS = 'documents'
    PARAGRAPHS = 'paragraphs'
    SOURCES = 'sources'
    OUTPUTS = 'outputs'
    IDENTITY = 'identity'
    VALUE = 'value'


class BaselineKey(StrEnum):
    """Fields of the native baseline record (:class:`NativeBaseline`)."""

    VERSION = 'version'
    FOOTER = 'footer'
    DEPENDENT_HTML = 'dependent_html'
    INDEX = 'index'
    QA = 'qa'


@dataclass(frozen=True)
class NativeArtifacts:
    """The shared output files a native render verified: search index and QA files."""

    index: list | None
    qa: dict
    index_file: str | None = NATIVE_INDEX


@dataclass(frozen=True)
class NativeBaseline:
    """The files a native render verified, to which direct reconciliation is bound.

    Stored as JSON in the compiler receipt (under :attr:`BaseKey.DIRECT`):
    :meth:`to_dict` writes it and :meth:`from_dict` reads it back, so a
    misspelled field fails at once instead of reading as a stale baseline.
    """

    footer: str | None
    dependent_html: dict
    index: list | None
    qa: dict
    version: int = NATIVE_BASELINE_VERSION

    def to_dict(self) -> dict:
        """The JSON form, in the field order of earlier receipts."""
        return {BaselineKey.VERSION.value: self.version, BaselineKey.FOOTER.value: self.footer,
                BaselineKey.DEPENDENT_HTML.value: self.dependent_html, BaselineKey.INDEX.value: self.index,
                BaselineKey.QA.value: self.qa}

    @classmethod
    def from_dict(cls, data: object) -> 'NativeBaseline':
        """Read the JSON form; raises ``TypeError``, ``ValueError`` or ``KeyError`` when it is not one."""
        if not isinstance(data, dict):
            raise TypeError('A native baseline is a JSON object')
        if data.get(BaselineKey.VERSION) != NATIVE_BASELINE_VERSION:
            raise ValueError('Unknown native baseline version')
        return cls(footer=data[BaselineKey.FOOTER], dependent_html=data[BaselineKey.DEPENDENT_HTML],
                   index=data[BaselineKey.INDEX], qa=data[BaselineKey.QA])

    def artifacts(self) -> NativeArtifacts:
        """The shared files of this baseline, in Sphinx's own search index file."""
        return NativeArtifacts(index=self.index, qa=self.qa)


class PinKey(StrEnum):
    """Fields of a receipt-pinned environment (``environment_authority``)."""

    KIND = 'kind'
    PARENT = 'parent'
    REVISION = 'revision'
    COMPILER = 'compiler'
    PENDING = 'pending'
    SOURCES = 'sources'
    BASE = 'base'
    NATIVE_SIGNATURE = 'native_signature'


class CompilerKey(StrEnum):
    """Fields of a compiler generation identity."""

    EPOCH = 'epoch'
    GENERATION = 'generation'
    FINGERPRINT = 'fingerprint'
