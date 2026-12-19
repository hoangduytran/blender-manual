"""Shared string constants for the blender-manual build and search tools.

Import from here instead of repeating literals so a single change propagates
everywhere.  All values must match the corresponding settings in
``manual/conf.py`` (which ConfigRecord reads at runtime).
"""

from dataclasses import dataclass
from enum import Enum, StrEnum

# ---------------------------------------------------------------------------
# String processing
# ---------------------------------------------------------------------------

EMPTY_STRING: str = ""
# Separators of compact JSON (no spaces) and the end of a JSON record file.
COMPACT_JSON_SEPARATORS = (",", ":")
JSON_LINE_END = "\n"
MS_PER_SECOND = 1000

# ---------------------------------------------------------------------------
# File extensions
# ---------------------------------------------------------------------------

RST_SUFFIX: str = ".rst"
HTML_SUFFIX: str = ".html"
PO_SUFFIX: str = ".po"
MO_SUFFIX: str = ".mo"
DOCTREE_SUFFIX: str = ".doctree"
JSON_SUFFIX: str = ".json"
LOCK_SUFFIX: str = ".lock"
BUILDINFO_FILENAME: str = ".buildinfo"           # Sphinx's HTML build information
ENVIRONMENT_PICKLE: str = "environment.pickle"   # Sphinx's pickled environment in the doctree directory
LOCK_FILE_MODE = 0o600                           # a new lock file is private

# ---------------------------------------------------------------------------
# Search / build defaults (mirror manual/conf.py values)
# ---------------------------------------------------------------------------

SEARCH_INDEX_FILENAME: str = "searchindex.pkl.gz"
HTML_BUILDER_NAME: str = "html"


class ManualExtension(StrEnum):
    """The Manual's own Sphinx extensions (``build_files/extensions``; ``app.extensions`` keys).

    ``manual/conf.py`` lists them by ``.value``: Sphinx pickles its config.
    """

    NOT_FOUND = "404"
    ICONS = "icons"
    I18N_SHARDS = "i18n_shards"
    PEERTUBE = "peertube"
    REFERENCE = "reference"
    SEARCH_INDEX_BUILDER = "search_index_builder"
    NATIVE_INDEX_ENTRIES = "native_index_entries"   # set up by search_index_builder
    REPEATABLE_BUILDER = "repeatable_builder"
    SHARED_ASSETS = "shared_assets"
    KBD_FIX = "kbd_fix"


class SphinxEvent(StrEnum):
    """Sphinx core events the extensions and tools connect to (``app.connect``)."""

    BUILDER_INITED = "builder-inited"
    ENV_GET_OUTDATED = "env-get-outdated"
    ENV_BEFORE_READ_DOCS = "env-before-read-docs"
    ENV_PURGE_DOC = "env-purge-doc"
    SOURCE_READ = "source-read"
    DOCTREE_READ = "doctree-read"
    ENV_MERGE_INFO = "env-merge-info"
    ENV_UPDATED = "env-updated"
    ENV_CHECK_CONSISTENCY = "env-check-consistency"
    DOCTREE_RESOLVED = "doctree-resolved"
    HTML_PAGE_CONTEXT = "html-page-context"
    BUILD_FINISHED = "build-finished"


class ToctreeKey(StrEnum):
    """Attributes Sphinx keeps on an ``addnodes.toctree`` node."""

    PARENT = "parent"
    RAW_CAPTION = "rawcaption"
    CAPTION = "caption"
    RAW_ENTRIES = "rawentries"
    ENTRIES = "entries"


class RenderAppAttr(StrEnum):
    """Attributes a managed translated render sets on the Sphinx application.

    Shared by ``build_files/extensions/i18n_shards.py`` and the tools that
    drive renders (``prewarmed_sphinx``, ``tracked_documents``). Used with
    ``getattr``/``setattr``: pass ``.value``.
    """

    DOCUMENTS = "_translation_render_documents"      # documents this render publishes
    LOCK = "_translation_render_lock"                # held render lock stack
    MIHR_MULTI = "_mihr_multi"                       # the durable render's MIHR proof
    ENVIRONMENT_SERIALIZATION = "_environment_serialization"  # (start, pickle stamp)


# Value of an on/off environment variable that is on (``BF_...=1``).
ENV_FLAG_ON: str = "1"
DEFAULT_LANGUAGE: str = "en"

# ---------------------------------------------------------------------------
# Project directory / path segment names
# ---------------------------------------------------------------------------

LOCALE_DIR: str = "locale"
LC_MESSAGES: str = "LC_MESSAGES"
RST_SOURCE_DIR: str = "manual"

# Reduced Manual test mode (tools/common/build_config.py: project_layout).
# Defaults; a project's root config.py may set any of them, and BF_TEST_MODE
# (0/1) overrides TEST_MODE for one invocation. Test mode changes which RST
# and catalogues are built, never the implementation.
TEST_MODE: bool = False
TEST_DATA_DIR: str = "tests/manual"
TEST_SOURCE_DIRS: tuple[str, ...] = ("addons",)
TEST_BUILD_DIR: str = "tests/build"
TEST_LOCALE_DIR: str = "tests/locale"
# Every source file of the full Manual the reduced tree was cut from (written by
# tools/reduced_manual/fixture.py). Lets diagnostics tell "excluded by the
# reduced scope" from "missing everywhere".
TEST_SOURCE_INVENTORY: str = "tests/full_source_inventory.json"
PROJECT_SETTINGS_FILENAME: str = "config.py"
ENV_TEST_MODE: str = "BF_TEST_MODE"
PO_CATALOG_NAME: str = "blender_manual"   # gettext_compact value in conf.py
PO_FILENAME: str = "blender_manual.po"

# ---------------------------------------------------------------------------
# Canonical build configuration (tools/common/build_config.py)
#
# The multi-language build resolves Make/CLI/environment inputs ONCE into an
# immutable MultiLanguageBuildConfig. These are the only environment-variable
# names the resolver understands, the on-disk layout it derives under the
# build root, and the defaults it applies. Nothing else in the pipeline reads
# these variables; child Sphinx processes receive ENV_BUILD_CONFIG (path of the
# written snapshot) plus ENV_LANGUAGE (which language this child builds).
# ---------------------------------------------------------------------------

BUILD_CONFIG_SNAPSHOT_FILENAME: str = ".build_config.json"   # <build_root>/…
BUILD_CONFIG_SCHEMA_VERSION: int = 1
# The client configuration document (``MultiLanguageBuildConfig.client_document``):
# the body of ``GET /api/get_config`` and, for static builds, the derived
# ``<lang output>/manual_config.json``: the same document value (the file
# ends with a newline, the endpoint body does not) (CP8 C4p).
CLIENT_CONFIG_SCHEMA_VERSION: int = 1
CLIENT_CONFIG_FILENAME: str = "manual_config.json"

ENV_BUILD_CONFIG: str = "BF_BUILD_CONFIG"          # child boundary: snapshot path
ENV_LANGUAGE: str = "BF_LANG"                      # child boundary: this child's language
ENV_LANGUAGES: str = "BF_LANGS"                    # invocation input: requested languages
ENV_BUILD_ROOT: str = "BUILDDIR"
ENV_NO_INTERSPHINX: str = "NO_INTERSPHINX"
ENV_CHECK_REPEATABLE: str = "BF_CHECK_REPEATABLE"
# Reading-hint pills, a browser presentation setting (default off). Resolved by
# build_config into the client projection only: it reaches no Sphinx value.
ENV_PILLING_REPEATABLE: str = "IS_PILLING_REPEATABLE"
ENV_SHARED_ASSETS: str = "BF_SHARED_ASSETS"
ENV_SHARED_SUBDIRS: str = "BF_SHARED_SUBDIRS"
ENV_SHARED_LINK_MODE: str = "BF_SHARED_LINK_MODE"
ENV_SHARED_COPY_NEW: str = "BF_SHARED_COPY_NEW"
ENV_SHARED_ROOT: str = "BF_SHARED_ROOT"
ENV_SHARED_OVERRIDE_ROOT: str = "BF_SHARED_OVERRIDE_ROOT"
ENV_LIVE: str = "BF_LIVE"
# Managed LiveHTML incremental rendering (MIHR): one lane for one to
# ``mihr_document_limit()`` documents (CP8 C3e folded the four lane switches
# FRAGMENT, AUTHORITATIVE, GROUPED and MULTIDOC into this one).
ENV_LIVEHTML_MIHR: str = "BF_LIVEHTML_MIHR"
ENV_MIHR_PROFILE: str = "BF_LIVEHTML_MIHR_PROFILE"
ENV_MIHR_DOM: str = "BF_LIVEHTML_MIHR_DOM"
ENV_MIHR_SYNC_FIND: str = "BF_LIVEHTML_MIHR_SYNC_FIND"
ENV_MIHR_MARKERS: str = "BF_LIVEHTML_MIHR_MARKERS"
# Per-document fallback (decision 3): MIHR publishes the eligible pages of a
# generation and native Sphinx renders the refused ones, shown together.
ENV_MIHR_PARTITION: str = "BF_LIVEHTML_MIHR_PARTITION"
ENV_PARALLEL_LANGUAGES: str = "BF_LIVEHTML_PARALLEL_LANGUAGES"
# English RST input adapter (owner 16:33 UTC): a writer's paragraph-text
# edit published from a warm English Sphinx (ENGLISH-RST.md). Off until qualified.
ENV_MIHR_ENGLISH: str = "BF_LIVEHTML_MIHR_ENGLISH"
ENV_INCREMENTAL_RECOVERY: str = "BF_LIVEHTML_INCREMENTAL_RECOVERY"
ENV_SERVING_SOCKET: str = "BLENDER_MANUAL_SERVING_SOCKET"
# Pages one MIHR generation may update, and pages whose bound tables stay
# retained between generations (the pool). A save of 2..limit pages reads
# serially if it falls back to native, so the larger limit applies only on
# the marker path, which binds pages on demand (CP-4/CP-5, measured on the
# Reduced Manual: 47 pages live in about 1.75 s; a serial native fallback of
# 47 pages about 11.5 s against about 7.3 s parallel).
MAX_MIHR_DOCUMENTS: int = 12
MAX_MIHR_DOCUMENTS_MARKERS: int = 64
MAX_MIHR_POOL: int = 12


def mihr_document_limit() -> int:
    """Pages one MIHR generation may update (``MAX_MIHR_DOCUMENTS[_MARKERS]``, by the marker switch).

    Reads ``BF_LIVEHTML_MIHR_MARKERS`` from the process environment at each call.
    """
    import os

    return MAX_MIHR_DOCUMENTS_MARKERS if os.environ.get(ENV_MIHR_MARKERS) == ENV_FLAG_ON else MAX_MIHR_DOCUMENTS
ENV_JOBS: str = "BF_JOBS"
ENV_VERBOSE: str = "BF_VERBOSE"
ENV_SERVE_PORT: str = "BF_PORT"
ENV_SERVE_HOST: str = "BF_HOST"
ENV_AUTOBUILD_BASE_PORT: str = "BF_AUTOBUILD_PORT"
ENV_AUTOBUILD_DELAY: str = "BF_DELAY"
ENV_OPEN_BROWSER: str = "BF_OPEN_BROWSER"
ENV_FORCE_REBUILD: str = "BF_FORCE_REBUILD"
ENV_NO_TOUCH_RST: str = "BF_NO_TOUCH_RST"

DEFAULT_BUILD_ROOT: str = "build"
DOCTREES_DIRNAME: str = ".doctrees"                # <build_root>/.doctrees/<lang>
TRANSLATION_CACHE_DIRNAME: str = ".translation_cache"
I18N_SHARDS_DIRNAME: str = ".i18n_shards"          # <build_root>/.i18n_shards/locale/<lang>/LC_MESSAGES
SHARED_ASSETS_DIRNAME: str = "shared"              # <build_root>/shared
DEFAULT_SPHINX_BUILDER: str = "html"
DEFAULT_SPHINX_JOBS: str = "auto"
DEFAULT_SERVE_HOST: str = "127.0.0.1"
DEFAULT_SERVE_PORT: int = 8000
DEFAULT_AUTOBUILD_BASE_PORT: int = 8081            # one port per language, in language order
DEFAULT_AUTOBUILD_DELAY: int = 0
OVERRIDE_SUBDIRS: tuple[str, ...] = ("_images", "_static")   # locale/<lang>/<subdir> overrides
LIVE_WATCH_DIRS: tuple[str, ...] = ("build_files",)          # extra autobuild --watch dirs
AUTOBUILD_IGNORE_PATTERNS: tuple[str, ...] = (               # relative to project root
    "*/LC_MESSAGES/*.mo",
    "*/LC_MESSAGES/*.hash",
    "*/LC_MESSAGES/*.lock",
)
# Intersphinx is always enabled. "local"/no_intersphinx only changes the cache
# expiry: a negative limit means the on-disk objects.inv cache never expires,
# so no network request is made (Sphinx warns and continues if the cache is
# empty). The value is a Sphinx config option with rebuild scope "" -- it is
# never part of doctree or HTML identity.
INTERSPHINX_CACHE_LIMIT_ONLINE: int = 5            # Sphinx default (days)
INTERSPHINX_CACHE_LIMIT_OFFLINE: int = -1
OPENSEARCH_URL_TEMPLATE: str = "https://docs.blender.org/manual/{lang}/latest"

# ---------------------------------------------------------------------------
# Search field identifiers
# ---------------------------------------------------------------------------

class SearchField(str, Enum):
    """Which PO field(s) to match against during a search query.

    Being a str-enum means ``SearchField.MSGID == "msgid"`` is True, so
    existing code that checks ``field in ("msgid", "both")`` works whether
    *field* is a plain string or a SearchField member.
    """
    MSGID = "msgid"
    MSGSTR = "msgstr"
    BOTH = "both"

# Module-level aliases kept for callers that do ``from common.constants import FIELD_BOTH``.
FIELD_MSGID: str = SearchField.MSGID
FIELD_MSGSTR: str = SearchField.MSGSTR
FIELD_BOTH: str = SearchField.BOTH

# ---------------------------------------------------------------------------
# URL query-string parameter names (SearchRequest.from_qs)
# ---------------------------------------------------------------------------

QS_QUERY: str = "q"
QS_LANG: str = "lang"
QS_FIELD: str = "field"
QS_LIMIT: str = "limit"
QS_REGEX: str = "regex"
QS_CASE_SENSITIVE: str = "cs"
QS_WHOLE_WORD: str = "ww"

# ---------------------------------------------------------------------------
# SearchRequest default values
# ---------------------------------------------------------------------------

SEARCH_DEFAULT_FIELD: SearchField = SearchField.BOTH
SEARCH_DEFAULT_LIMIT: int = 200
SEARCH_DEFAULT_LANG: str = "vi"

# ---------------------------------------------------------------------------
# SearchHit scoring weights
#
# Final score = base_or_exact + msgstr_bonus.
# Possible range: 1.0 (partial msgid) · 1.5 (partial msgstr)
#               · 2.0 (exact msgid)  · 2.5 (exact msgstr)
# Higher score → sorted earlier in SSE results.
# ---------------------------------------------------------------------------

HIT_SCORE_BASE: float = 1.0
HIT_SCORE_EXACT: float = 2.0     # span matches query exactly (case-insensitive strip)
HIT_SCORE_MSGSTR_BONUS: float = 0.5  # translation field preferred over source field

# ---------------------------------------------------------------------------
# SearchHit URL / snippet sizing
#
# FRAGMENT_URL_MAX_HIGHLIGHT_CHARS — Text Fragments API payload limit.
#   Browsers have no formal cap but long URLs are silently truncated; 120 chars
#   keeps the :~:text= fragment within safe limits for all major browsers.
#
# SNIPPET_CONTEXT_CHARS — characters of context on EACH side of the match in
#   make_snippet().  Total snippet width ≤ 2×SNIPPET_CONTEXT_CHARS + match_len.
#   At the default of 60, a one-word match yields ~120-char snippets.
# ---------------------------------------------------------------------------

FRAGMENT_URL_MAX_HIGHLIGHT_CHARS: int = 120
SNIPPET_CONTEXT_CHARS: int = 60

# ---------------------------------------------------------------------------
# RST heading scanner (section_map.py)
# ---------------------------------------------------------------------------

RST_UNDERLINE_CHARS: frozenset[str] = frozenset("=-~^\"'#+*<>_")

# ---------------------------------------------------------------------------
# Unicode normalization forms
# ---------------------------------------------------------------------------

class UnicodeNormForm(str, Enum):
    """Normalization form identifiers accepted by ``unicodedata.normalize()``.

    Being a str-enum means members can be passed directly as the *form*
    argument without an explicit ``.value`` call.
    """
    NFC  = "NFC"   # Canonical Decomposition → Canonical Composition
    NFD  = "NFD"   # Canonical Decomposition (Vietnamese tone-stripping)
    NFKC = "NFKC"  # Compatibility Decomposition → Canonical Composition
    NFKD = "NFKD"  # Compatibility Decomposition (anchor slug normalisation)

# ---------------------------------------------------------------------------
# Path and file I/O
# ---------------------------------------------------------------------------

PATH_SEP_POSIX: str = "/"
PATH_SEP_WINDOWS: str = "\\"
FILE_ENCODING: str = "utf-8"
ENCODING_ERROR_MODE: str = "replace"

# ---------------------------------------------------------------------------
# Repeatable-record extension (build_files/extensions/repeatable_builder.py)
#
# The extension extracts allowlisted translated nodes as RepeatableRecord
# values (kept in Sphinx's environment, and as JSON in each environment Git
# commit) and writes a derived PO catalogue.  Output filenames are
# *configured in manual/conf.py* (``repeatable_po_filename``); the values
# below are the registration defaults mirrored here so tools and tests share
# one source of truth.
# ---------------------------------------------------------------------------

class RepeatableFile(StrEnum):
    """Files a translated build writes for REPEAT (registration defaults; conf.py may rename them).

    The catalogue and the QA report are written, kept and removed together,
    so code that handles one iterates over this enum.
    """

    PO = "repeatable.po"                    # derived catalogue (translator-facing export)
    MISMATCH = "repeatable_mismatch.txt"    # misaligned reading-hints report (HINT_NEAR_MISS_RATIO)


# The browser's reading-hint resource (``repeatable_json.encode_reading_hints``),
# written beside the pages of a translated HTML build whenever its bytes change.
# Not a RepeatableFile: it is not gated by ``is_check_repeatable``.
READING_HINTS_FILENAME: str = "reading_hints.json"
# The first schema of that file (CP8 C4p-1b); no earlier reading_hints.json was published.
READING_HINTS_SCHEMA_VERSION: int = 1


class RepeatableConf(StrEnum):
    """Names of the conf.py values the extension registers.

    ``IS_CHECK``: whether a translated build writes the files above. It gates
    only that write: records are always extracted on translated HTML builds,
    so the environment and the MIHR commits never have gaps
    (``BF_CHECK_REPEATABLE=0`` turns it off for timing runs).
    """

    PO_FILENAME = "repeatable_po_filename"
    MISMATCH_FILENAME = "repeatable_mismatch_filename"
    IS_CHECK = "is_check_repeatable"


# The conf.py value that names each file.
REPEATABLE_FILE_CONF: dict[RepeatableFile, RepeatableConf] = {
    RepeatableFile.PO: RepeatableConf.PO_FILENAME,
    RepeatableFile.MISMATCH: RepeatableConf.MISMATCH_FILENAME,
}


class RepeatableEnv(StrEnum):
    """Attributes the extension keeps on Sphinx's environment (pickled with it)."""

    RECORDS = "repeatable_records"     # {docname: tuple[RepeatableRecord, ...]}
    # The REPEAT revision (owner design 2026-12-19): a token replaced whenever a
    # build changes the records, and named in the header of the catalogue made
    # from them. A catalogue that does not name it is regenerated.
    REVISION = "repeatable_revision"
    # When the revision was made (seconds since the epoch, a plain float): the
    # catalogue's POT-Creation-Date, so a catalogue regenerated from the same
    # records is byte-identical to the one first written for them.
    REVISION_TIME = "repeatable_revision_time"
    # What READING_HINTS_FILENAME must hold for the records the revision names
    # (CP8 C4p-2b): a plain tuple ``(READING_HINTS_SCHEMA_VERSION, sha256 hex)``
    # of the derived bytes, ``""`` as the digest when the records are refused
    # (no file). Set only at env-updated with the revision, before Sphinx
    # pickles the environment, so it rolls back with every pin; the file itself
    # carries no revision. Compatibility: an environment pickled without it
    # (or with another schema) reads as "absent" and gets it once, with its
    # revision kept, so the extension's env_version (5) is unchanged and no
    # cached records are discarded; older code ignores the extra attribute.
    READING_HINTS = "repeatable_reading_hints"


# The Sphinx extension module (manual/conf.py ``extensions``; ``app.extensions`` key).
REPEATABLE_EXTENSION: str = "repeatable_builder"   # == ManualExtension.REPEATABLE_BUILDER


@dataclass(frozen=True)
class RepeatablePoFormat:
    """How the REPEAT catalogue is written."""

    domain: str = "repeatable"                          # Babel Catalog domain
    node_comment_prefix: str = "repeatable-node: "      # PO auto comment naming the node kind
    location_up_prefix: str = "../../"                  # locale/<lang>/LC_MESSAGES → repo root
    revision_comment: str = "# REPEAT revision: "       # header line naming RepeatableEnv.REVISION


REPEATABLE_PO_FORMAT = RepeatablePoFormat()

# Every complete-catalogue write (common.po_catalog): unwrapped, as
# ``msgmerge --no-wrap``.
PO_WIDTH_UNWRAPPED: int = 4096

# A terminal bracket whose text is not an exact match for the source msgid is
# still pilled "as written" when its similarity to the msgid is at least this
# ratio (difflib.SequenceMatcher on whitespace-normalised, case-folded text).
# Such near-misses are almost always a typo'd reading-hint (e.g. a dropped
# article: "Install from Package Manager" vs "Install from a Package Manager",
# ratio ~0.96); they are pilled but reported so the translator can fix the
# source.  Genuinely different bracketed text (e.g. "Bar" vs "Baz", ratio ~0.67)
# stays below the bar and is left untouched.
HINT_NEAR_MISS_RATIO: float = 0.8

# CSS classes for the reading-hint pill.  The bracketed text is always the
# muted "secondary reading"; which language sits in the bracket decides the
# class (content-driven, see HintSide).  Both names are language-neutral: "en"
# is always English (the source), and the other is the target translation
# whatever it is (vi, ru, ...), so the class is "native", never "vi":
#   * body content keeps the translation first and the English in brackets
#     -> the bracket is English -> PILL_EN_CSS_CLASS.
#   * glossary terms keep the English first and the translation in brackets
#     -> the bracket is the native translation -> PILL_NATIVE_CSS_CLASS.
PILL_EN_CSS_CLASS: str = "i18n-en-hint"
PILL_NATIVE_CSS_CLASS: str = "i18n-native-hint"

# Backwards-compatible alias (the original single-class name).
PILL_CSS_CLASS: str = PILL_EN_CSS_CLASS

# English reading-hint syntax: a terminal ``<lead> <open><reading><close>``
# suffix.  Different language teams use different delimiters -- vi uses square
# brackets ("Màn Chắn Lọc [Mask]"), ru uses parentheses ("Аддоны (add-ons)") --
# so both are recognised.  False positives are prevented not by the delimiter
# but by requiring the bracketed text to equal the source msgid.
HINT_OPEN_BRACKET: str = "["
HINT_CLOSE_BRACKET: str = "]"
HINT_OPEN_PAREN: str = "("
HINT_CLOSE_PAREN: str = ")"

# Ordered (open, close) delimiter pairs tried when locating a terminal hint.
HINT_BRACKET_PAIRS: tuple[tuple[str, str], ...] = (
    (HINT_OPEN_BRACKET, HINT_CLOSE_BRACKET),
    (HINT_OPEN_PAREN, HINT_CLOSE_PAREN),
)

# Sentence-likeness test: a msgid ending in a period is prose and skipped, but
# an ellipsis (an operator/menu label such as "Move...") is retained.
SENTENCE_TERMINATOR: str = "."
ELLIPSIS_TERMINATOR: str = "..."

# Sentinel line number for a node that carries no source line.
SOURCE_LINE_UNKNOWN: int = -1


class RepeatableTag(str, Enum):
    """docutils ``node.tagname`` values eligible for repeatable extraction.

    A closed set of inline/title-like nodes whose text is a short, reusable
    label (a UI string, term, or heading) rather than running prose.  Being a
    str-enum, members compare equal to their raw tagname so ``node.tagname in
    REPEATABLE_NODE_TAGNAMES`` works directly.
    """
    INLINE = "inline"
    EMPHASIS = "emphasis"
    TITLE = "title"
    TERM = "term"
    RUBRIC = "rubric"
    FIELD_NAME = "field_name"
    REFERENCE = "reference"
    STRONG = "strong"
    CAPTION = "caption"
    TOCTREE = "toctree"


# Frozen membership set derived from the enum — the single allowlist used by
# is_repeatable_tag().
REPEATABLE_NODE_TAGNAMES: frozenset[str] = frozenset(tag.value for tag in RepeatableTag)


class HintSide(str, Enum):
    """Which side of a ``<lead> [<bracket>]`` reading-hint is the source msgid.

    The bracket is always the pilled, muted secondary reading; this records
    which language it holds so the renderer can pick the right pill class.

    Members:
        ENGLISH_BRACKET: the bracket equals the msgid (English-in-brackets,
            i.e. body content) -> the bracket is English.
        ENGLISH_LEAD: the lead equals the msgid (English-first, i.e. glossary
            terms) -> the bracket is the translation.
    """
    ENGLISH_BRACKET = "english_bracket"
    ENGLISH_LEAD = "english_lead"
