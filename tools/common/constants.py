"""Shared string constants for the blender-manual build and search tools.

Import from here instead of repeating literals so a single change propagates
everywhere.  All values must match the corresponding settings in
``manual/conf.py`` (which ConfigRecord reads at runtime).
"""

import re
from enum import Enum

# ---------------------------------------------------------------------------
# String processing
# ---------------------------------------------------------------------------

EMPTY_STRING: str = ""
DOT_SLASH: str = "./"          # prefix stripped from PO location paths via lstrip

# ---------------------------------------------------------------------------
# File extensions
# ---------------------------------------------------------------------------

RST_SUFFIX: str = ".rst"
HTML_SUFFIX: str = ".html"
PO_SUFFIX: str = ".po"
MO_SUFFIX: str = ".mo"
TEMP_SUFFIX: str = ".tmp"      # suffix for atomic-write temporary files

# ---------------------------------------------------------------------------
# Search / build defaults (mirror manual/conf.py values)
# ---------------------------------------------------------------------------

SEARCH_INDEX_FILENAME: str = "searchindex.pkl.gz"
HTML_BUILDER_NAME: str = "html"
DEFAULT_LANGUAGE: str = "en"

# ---------------------------------------------------------------------------
# Project directory / path segment names
# ---------------------------------------------------------------------------

LOCALE_DIR: str = "locale"
LC_MESSAGES: str = "LC_MESSAGES"
RST_SOURCE_DIR: str = "manual"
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

ENV_BUILD_CONFIG: str = "BF_BUILD_CONFIG"          # child boundary: snapshot path
ENV_LANGUAGE: str = "BF_LANG"                      # child boundary: this child's language
ENV_LANGUAGES: str = "BF_LANGS"                    # invocation input: requested languages
ENV_BUILD_ROOT: str = "BUILDDIR"
ENV_NO_INTERSPHINX: str = "NO_INTERSPHINX"
ENV_CHECK_REPEATABLE: str = "BF_CHECK_REPEATABLE"
ENV_PILLING_REPEATABLE: str = "IS_PILLING_REPEATABLE"
ENV_SHARED_ASSETS: str = "BF_SHARED_ASSETS"
ENV_SHARED_SUBDIRS: str = "BF_SHARED_SUBDIRS"
ENV_SHARED_LINK_MODE: str = "BF_SHARED_LINK_MODE"
ENV_SHARED_COPY_NEW: str = "BF_SHARED_COPY_NEW"
ENV_SHARED_ROOT: str = "BF_SHARED_ROOT"
ENV_SHARED_OVERRIDE_ROOT: str = "BF_SHARED_OVERRIDE_ROOT"
ENV_LIVE: str = "BF_LIVE"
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
# Sphinx writes these into <lang>/_static with language-specific content (LANGUAGE,
# translations, stemmer); shared_assets keeps them real per language, never shared.
SHARED_ASSETS_LANGUAGE_STATIC_FILES: frozenset[str] = frozenset({
    "documentation_options.js", "language_data.js", "translations.js"})
# Single writer of build/shared: only this language's build creates, updates or removes
# shared files; every other language only reads them (owner decision 2026-12-06).
SHARED_ASSETS_OWNER_LANGUAGE: str = DEFAULT_LANGUAGE
# Written into build/shared by the owner's build once its update is complete; consumers start only
# when it exists and every file it lists is present (common/shared_resources.py).
SHARED_ASSETS_READY_STAMP: str = ".shared_ready.json"
# Longest wait for the owner's live rebuilder to publish before consumers start (liveall).
SHARED_ASSETS_READY_TIMEOUT_S: float = 1800.0
LIVE_WATCH_DIRS: tuple[str, ...] = ("build_files",)          # extra autobuild --watch dirs
AUTOBUILD_IGNORE_PATTERNS: tuple[str, ...] = (               # relative to project root
    "*/LC_MESSAGES/*.mo",
    "*/LC_MESSAGES/*.hash",
    "*/LC_MESSAGES/*.lock",
    "*/LC_MESSAGES/.*.po.*.tmp",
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
# Find overlay served by tools/serve_docs.py (tools/search/)
# ---------------------------------------------------------------------------

SEARCH_API_PATH: str = "/api/search"            # SSE search endpoint
SEARCH_OVERLAY_PARAM: str = "ls-q"              # ?ls-q=<query> opens the overlay on load
SEARCH_OVERLAY_FILENAME: str = "overlay.html"   # overlay template, next to tools/search/ui.py
SPHINX_SEARCH_PAGE: str = "search.html"         # Sphinx's own search page, redirected to the overlay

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
RST_ANCHOR_NONWORD_RE: str = r"[^\w]+"   # runs of non-word chars → replaced by HYPHEN
HYPHEN: str = "-"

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
# values, writes a gzip-pickle inventory plus a PO catalogue, and renders the
# terminal English reading-hint as an ``.i18n-en-hint`` pill.  Output filenames
# are *configured in manual/conf.py* (``repeatable_pickle_filename`` /
# ``repeatable_po_filename``); the values below are the registration defaults
# mirrored here so tools and tests share one source of truth.
# ---------------------------------------------------------------------------

REPEATABLE_PICKLE_FILENAME: str = "repeatable.pkl.gz"
REPEATABLE_PO_FILENAME: str = "repeatable.po"
REPEATABLE_PO_DOMAIN: str = "repeatable"          # Babel Catalog domain
REPEATABLE_SCHEMA_VERSION: int = 2                # pickle envelope schema (2: +is_glossary)
REPEATABLE_NODE_COMMENT_PREFIX: str = "repeatable-node: "  # PO auto comment
REPEATABLE_RECORD_MODULE: str = "repeatable_record"  # module name the pickle refers to
REPEATABLE_RECORD_PATH: str = "build_files/extensions/repeatable_record.py"  # relative to the project root
SPHINX_OBJECTS_INV_FILENAME: str = "objects.inv"  # per-language Sphinx inventory (:ref: label -> URI)
PO_WIDTH_UNWRAPPED: int = 4096                     # dump_po width: no wrapping
PO_LOCATION_UP_PREFIX: str = "../../"             # locale/<lang>/LC_MESSAGES → repo root

# Plain-text report of misaligned reading-hints (see HINT_NEAR_MISS_RATIO).
REPEATABLE_MISMATCH_FILENAME: str = "repeatable_mismatch.txt"

# Digest of the record set the artifacts above were last written from. Lets a
# build that produced an identical inventory skip re-serialising them (the
# catalogue is ~3 MB and its write is not incremental). Kept in a sidecar file
# rather than compared against the written PO because the PO embeds a
# POT-Creation-Date that changes on every build, so byte comparison would
# never match.
REPEATABLE_FINGERPRINT_FILENAME: str = "repeatable.fingerprint"

# Names of the conf.py config values that override the filename defaults above.
CONF_REPEATABLE_PICKLE_FILENAME: str = "repeatable_pickle_filename"
CONF_REPEATABLE_PO_FILENAME: str = "repeatable_po_filename"
CONF_REPEATABLE_MISMATCH_FILENAME: str = "repeatable_mismatch_filename"

# conf.py switch: when False, the whole repeatable-record/reading-hints
# extension is skipped (no extraction, no pill rewriting, no
# repeatable.{po,pkl.gz} write) on every build, translated or not. Defaults to
# True (existing behaviour); set to False in conf.py -- or export
# BF_CHECK_REPEATABLE=0 -- for build/timing tests where this QA feature's
# per-build catalogue write (see build_catalog()) is not wanted.
CONF_IS_CHECK_REPEATABLE: str = "is_check_repeatable"

# conf.py switch for the reading-hint "pill" rendering only -- the nodes
# wrapped into the doctree at doctree-resolved and the navigation/TOC title
# rewriting at html-page-context. Independent of the extraction above: with
# this False the inventory is still built and repeatable.{po,pkl.gz} still
# written, only the visible pills are left out. Currently defaults to False
# because the pill component is being reimplemented; the QA data it depends on
# is unaffected.
CONF_IS_PILLING_REPEATABLE: str = "is_pilling_repeatable"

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


class PickleEnvelopeKey(str, Enum):
    """Top-level keys of the repeatable gzip-pickle envelope."""
    SCHEMA_VERSION = "schema_version"
    LANGUAGE = "language"
    RECORDS_BY_DOC = "records_by_doc"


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


# ---------------------------------------------------------------------------
# Repeatable navigation HTML rewriting (build_files/extensions/repeatable_html.py)
#
# Furo builds its navigation tree (sidebar toctrees, homepage cards) as already
# rendered HTML, after the doctree pill mutation has run.  To pill the terminal
# English reading-hint inside that generated markup the extension does a
# text-token rewrite over the raw HTML string, which needs three regexes.  They
# are centralised here — together with the structural CSS class names they
# target and their flags — so the patterns have a single source of truth and
# can be reused by tools and tests.
#
# NOTE: these are shallow, non-nesting matchers tuned for the flat fragments
# Furo emits; they are deliberately *not* a general-purpose HTML parser.
# ---------------------------------------------------------------------------

# Furo/Sphinx structural CSS class names whose ``<div>`` containers hold the
# navigation text eligible for rewriting.  Each is matched with word boundaries
# (``\b…\b``) so an alphanumeric/underscore-adjacent class such as "cards" or
# "scorecard" is not matched.  A hyphen counts as a boundary, so "card-header"
# *would* match — acceptable for these Furo containers.
NAV_TOCTREE_WRAPPER_CSS_CLASS: str = "toctree-wrapper"
NAV_TOC_CARD_CSS_CLASS: str = "card"

# Group names shared between the patterns below and their consumers
# (build_files/extensions/repeatable_html.py), so call sites reference groups by
# name instead of brittle positional indices.
HTML_TAG_GROUP: str = "tag"           # HTML_TAG_RE: one whole HTML tag
NAV_OPEN_GROUP: str = "open"          # NAV_*_RE: the opening <div …> tag
NAV_BODY_GROUP: str = "body"          # NAV_*_RE: the rewritable inner HTML
NAV_CLOSE_GROUP: str = "close"        # NAV_*_RE: the matching </div> tag

# Splits an HTML fragment into alternating text/tag tokens.  The single
# (named) capturing group keeps the tags in ``re.split()`` output — odd indices
# are tags, even indices are text.  The tag body tolerates a quoted ``>`` inside
# attribute values (``"…"`` or ``'…'``) so an attribute value never terminates a
# tag early.  Written verbose so each alternative is self-documenting.
HTML_TAG_RE: re.Pattern[str] = re.compile(
    rf"""
    (?P<{HTML_TAG_GROUP}>        # one whole HTML tag (kept by re.split)
        <                        #   opening angle bracket
        (?:                      #   tag body — any run of:
            [^>"']               #     a char that is not >, " or '
            | "[^"]*"            #     or a "double-quoted" attribute value
            | '[^']*'            #     or a 'single-quoted' attribute value
        )*
        >                        #   closing angle bracket
    )
    """,
    re.VERBOSE,
)


# Template for a ``<div class="… CLASS …">BODY</div>`` container matcher.  The
# three named groups (open / body / close) let the body be rewritten in place
# while the surrounding ``<div>`` is preserved verbatim.  ``re.DOTALL`` lets the
# body span newlines; the lazy ``.*?`` stops at the first ``</div>``.  Kept
# private; use the compiled NAV_*_RE patterns below.
def _nav_container_re(css_class: str) -> re.Pattern[str]:
    """Compile a navigation-container matcher for one structural CSS class."""
    return re.compile(
        rf"""
        (?P<{NAV_OPEN_GROUP}>                    # opening <div …> with the class
            <div\s+class="
            [^"]*\b{re.escape(css_class)}\b[^"]*
            ">
        )
        (?P<{NAV_BODY_GROUP}>.*?)                 # inner HTML (lazy, may span lines)
        (?P<{NAV_CLOSE_GROUP}></div>)            # matching closing tag
        """,
        re.DOTALL | re.VERBOSE,
    )


# In-page rendered toctrees emitted as ``<div class="toctree-wrapper …">``.
NAV_TOCTREE_WRAPPER_RE: re.Pattern[str] = _nav_container_re(NAV_TOCTREE_WRAPPER_CSS_CLASS)
# Homepage navigation cards emitted as ``<div class="card …">``.
NAV_TOC_CARD_RE: re.Pattern[str] = _nav_container_re(NAV_TOC_CARD_CSS_CLASS)
