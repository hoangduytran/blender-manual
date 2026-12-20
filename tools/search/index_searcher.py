"""Parallel PO search with SSE streaming.

Each query is dispatched to a persistent multiprocessing Pool (§18.2).
The caller iterates batches of SearchHit as each worker finishes —
use with Pool.imap_unordered for minimum first-hit latency.

Search options (all combinable):
  regex=True      — query treated as regex pattern (default); falls back to
                    substring on re.error
  case_sensitive  — case-sensitive match (default False → IGNORECASE)
  whole_word      — post-filter: reject match if the char immediately before
                    match_start or at match_end is alphanumeric or underscore
"""

from __future__ import annotations

import multiprocessing
import os
import re
import threading
import time
import unicodedata
from typing import Iterator, Optional
from urllib.parse import quote

from .searchable_record import SearchHit, SearchableRecord, SearchRequest
from common.process_logging import configure_process_logging  # type: ignore[import-not-found]
from common.constants import (  # type: ignore[import-not-found]
    EMPTY_STRING,
    FIELD_BOTH,
    FIELD_MSGID,
    FIELD_MSGSTR,
    FRAGMENT_URL_MAX_HIGHLIGHT_CHARS,
    HIT_SCORE_BASE,
    HIT_SCORE_EXACT,
    HIT_SCORE_MSGSTR_BONUS,
    SNIPPET_CONTEXT_CHARS,
    UnicodeNormForm,
)

ANCHOR_MARK = "#"
# Upper bound, in seconds, on one Find search: in the shared pool here and in the resident index's
# worker (``search.resident_index``). A search that takes longer, such as a catastrophically
# backtracking regular expression, stops the workers running it.
REGEX_TIMEOUT_SECONDS = 3
TEXT_FRAGMENT_DIRECTIVE = ":~:text="
ELLIPSIS = "…"
MARK_OPEN = "<mark>"
MARK_CLOSE = "</mark>"
# Besides letters and digits, the character that continues a word.
WORD_CONNECTOR = "_"
# Pool workers: the CPU count less two (left for the server and watcher).
FALLBACK_CPU_COUNT = 2
RESERVED_CPUS = 2


# ---------------------------------------------------------------------------
# Fragment URL and snippet helpers
# ---------------------------------------------------------------------------

def make_fragment_url(html_page: str, section_key: str, highlight_text: str) -> str:
    """Build a Text Fragment URL for browser-native text highlighting."""
    encoded = quote(highlight_text[:FRAGMENT_URL_MAX_HIGHLIGHT_CHARS], safe=EMPTY_STRING)
    return f"{html_page}{_anchored(section_key)}{TEXT_FRAGMENT_DIRECTIVE}{encoded}"


def _anchored(section_key: str) -> str:
    """*section_key* as a URL fragment: '#' added unless empty or present."""
    needs_mark = bool(section_key) and not section_key.startswith(ANCHOR_MARK)
    return ANCHOR_MARK + section_key if needs_mark else section_key


def make_snippet(
    text: str,
    match_start: int,
    match_end: int,
    context: int = SNIPPET_CONTEXT_CHARS,
) -> str:
    """Return a ~240-char context snippet with the match in ``<mark>`` tags.

    Takes up to *context* characters on each side of ``text[match_start:
    match_end]``, adds ``…`` on a side that was cut, and HTML-escapes ``&``,
    ``<`` and ``>`` in the text (quotes are not escaped, so the result is
    safe as element content, not inside an attribute).
    """
    lo = max(0, match_start - context)
    hi = min(len(text), match_end + context)
    prefix = ELLIPSIS if lo > 0 else ""
    suffix = ELLIPSIS if hi < len(text) else ""
    before = _html_escape(text[lo:match_start])
    marked = f"{MARK_OPEN}{_html_escape(text[match_start:match_end])}{MARK_CLOSE}"
    after = _html_escape(text[match_end:hi])
    return prefix + before + marked + after + suffix


def _html_escape(s: str) -> str:
    """Escape ``&``, ``<`` and ``>`` for HTML element content."""
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ---------------------------------------------------------------------------
# Matcher builder
# ---------------------------------------------------------------------------

def _compile_matcher(pattern: str, flags: int):
    """Return a callable(text) → match-object-or-None.

    Falls back to plain substring search when the pattern is not valid regex:
    the escaped pattern with the same *flags*, so a case-insensitive match is
    found on the text itself and its offsets are the text's own (lower-casing
    the text first shifted them when a character's lower case is longer, as
    for ``İ``).
    """
    try:
        return re.compile(pattern, flags).search
    except re.error:
        return re.compile(re.escape(pattern), flags).search


# ---------------------------------------------------------------------------
# Whole-word boundary check
# ---------------------------------------------------------------------------

def _at_word_boundary(text: str, start: int, end: int) -> bool:
    """Return True when the span [start:end] is NOT in the middle of a word.

    Checks the character immediately before ``start`` and the character at
    ``end``.  If either is alphanumeric or an underscore the span is
    considered mid-word and the function returns False.

    Python's str.isalnum() is Unicode-aware, so Vietnamese letters count as
    word characters — "khiển" is a word, and matching "iển" inside it would
    be rejected.
    """
    if start > 0 and _is_word_character(text[start - 1]):
        return False
    if end < len(text) and _is_word_character(text[end]):
        return False
    return True


def _is_word_character(char: str) -> bool:
    """A Unicode letter or digit, or ``_``."""
    return char.isalnum() or char == WORD_CONNECTOR


# ---------------------------------------------------------------------------
# Per-batch worker (top-level so multiprocessing can pickle it by name)
# ---------------------------------------------------------------------------

def search_batch(args: tuple) -> list[SearchHit]:
    """Search one batch of SearchableRecord objects.

    ``args`` is a tuple:
      ``(batch, query, regex, case_sensitive, whole_word, field, limit)``

    Two matchers run per record:
    1. Exact   — operates on the original NFC text (tone-aware).
    2. Stripped — operates on NFD-stripped text so queries typed without an
       IME (e.g. ``trinh bo``) still match accented records (``trình bổ``).

    Whole-word filter (when whole_word=True):
      After a regex/substring match is found, the characters immediately
      before match_start and at match_end are inspected.  The hit is
      discarded if either is alphanumeric or an underscore.
    """
    batch, query, regex, case_sensitive, whole_word, field, limit = args
    # Catalogue text is NFC. A query typed or pasted in decomposed form
    # (for example from macOS file names) must still match it.
    query = unicodedata.normalize(UnicodeNormForm.NFC, query)

    flags = 0 if case_sensitive else re.IGNORECASE
    pattern = query if regex else re.escape(query)
    matcher = _compile_matcher(pattern, flags)

    hits: list[SearchHit] = []
    for rec in batch:
        if len(hits) >= limit:
            break
        result = _record_matches(rec, field, matcher)
        if result is None:
            continue
        match_obj, match_field, matched_text = result

        # Whole-word post-filter: reject if prev/next char is alphanumeric.
        is_inside_word = whole_word and not _at_word_boundary(matched_text, match_obj.start(), match_obj.end())
        if is_inside_word:
            continue

        # Use only the matched span for the Text Fragment so the browser can
        # find and highlight it in the rendered HTML (which has no RST markup).
        match_span = matched_text[match_obj.start():match_obj.end()]
        # Score: exact phrase match (span == query) ranks highest; translation
        # field (msgstr) ranks above source field (msgid) for the target language.
        exact = match_span.strip().lower() == query.strip().lower()
        is_translation_match = match_field == FIELD_MSGSTR
        score = (HIT_SCORE_EXACT if exact else HIT_SCORE_BASE) + (HIT_SCORE_MSGSTR_BONUS if is_translation_match else 0.0)

        for page, key in zip(rec.html_pages, rec.section_keys):
            fragment = make_fragment_url(page, key, match_span)
            snip = make_snippet(matched_text, match_obj.start(), match_obj.end())
            hits.append(SearchHit(
                msgid=rec.msgid,
                msgstr=rec.msgstr,
                html_page=page,
                section_key=_anchored(key),
                fragment_url=fragment,
                snippet=snip,
                match_field=match_field,
                score=score,
            ))
            if len(hits) >= limit:
                break
    return hits


class _Span:
    """Match span on the original text for a hit found in folded text."""
    __slots__ = ("_start", "_end")

    def __init__(self, start: int, end: int) -> None:
        self._start = start
        self._end = end

    def start(self) -> int:
        """Start offset in the original text."""
        return self._start

    def end(self) -> int:
        """End offset (exclusive) in the original text."""
        return self._end


def _folded_offsets(text: str) -> list[int]:
    """Map each character of ``_strip_tones(text)`` to its index in ``text``.

    ``_strip_tones`` keeps only the ASCII characters of the NFD form of
    ``text`` after replacing đ/Đ. Every kept character therefore comes from
    exactly one original character, in order.
    """
    from .index_builder import _PRECOMPOSED, ASCII_LIMIT
    offsets: list[int] = []
    for index, char in enumerate(text.translate(_PRECOMPOSED)):
        for part in unicodedata.normalize(UnicodeNormForm.NFD, char):
            if ord(part) < ASCII_LIMIT:
                offsets.append(index)
    return offsets


def _original_span(original: str, folded: str, match):
    """Translate a match on folded text to the original text, or None."""
    offsets = _folded_offsets(original)
    is_mappable = len(offsets) == len(folded) and match.end() > match.start()
    if not is_mappable:
        return None
    return _Span(offsets[match.start()], offsets[match.end() - 1] + 1)


def _record_matches(
    rec: SearchableRecord,
    field: str,
    matcher,
):
    """Return (match_object, match_field, matched_text) or None.

    Two passes per record:
    1. Exact NFC match on original text (tone-aware).
    2. Stripped fallback on pre-computed NFD-stripped text so queries typed
       without an IME (e.g. "dang hoat dong") match accented records
       ("Đang Hoạt Động"). The returned span is mapped back onto the
       original accented text, so snippets, whole-word checks and the
       Text Fragment highlight use the words that appear on the page.
    """
    candidates = []
    if field in (FIELD_MSGID, FIELD_BOTH):
        candidates.append((FIELD_MSGID, rec.msgid, rec.msgid_stripped))
    if field in (FIELD_MSGSTR, FIELD_BOTH):
        candidates.append((FIELD_MSGSTR, rec.msgstr, rec.msgstr_stripped))
    for match_field, text, folded in candidates:
        m = matcher(text)
        if m:
            return m, match_field, text
        if folded:
            ms = matcher(folded)
            if ms:
                span = _original_span(text, folded, ms)
                if span is not None:
                    return span, match_field, text

    return None


# ---------------------------------------------------------------------------
# Persistent Pool (§18.2)
# ---------------------------------------------------------------------------

_pool: Optional[multiprocessing.Pool] = None
_pool_lock = threading.Lock()


def get_pool() -> multiprocessing.Pool:
    """Return the long-lived shared worker pool, creating it on first call.

    The pool has the CPU count less two worker processes (at least one).
    Each worker process configures its logging when it starts.
    The pool is read and created under the pool lock, so concurrent first
    callers create a single pool, and a caller never sees the ``None`` that
    :func:`_stop_stalled_pool` or :func:`shutdown_pool` leaves behind.
    """
    global _pool
    with _pool_lock:
        if _pool is None:
            n = max(1, (os.cpu_count() or FALLBACK_CPU_COUNT) - RESERVED_CPUS)
            _pool = multiprocessing.Pool(n, initializer=configure_process_logging)
        return _pool


def _stop_stalled_pool(pool: multiprocessing.pool.Pool) -> None:
    """Terminate *pool* if it is still the shared pool, so the next :func:`get_pool` starts fresh workers.

    Called when a search exceeded :data:`REGEX_TIMEOUT_SECONDS`: its workers
    may never finish. Every other search running on the pool at that moment
    loses its workers too and fails at its own deadline. Holds the pool lock,
    as :func:`shutdown_pool` does; a pool that was already replaced or shut
    down is left alone.
    """
    global _pool
    with _pool_lock:
        if _pool is pool:
            pool.terminate()
            pool.join()
            _pool = None


def _next_result(results, pool: multiprocessing.pool.Pool, deadline: float):
    """The next batch result from *results*, waiting until *deadline* at most.

    Raises :class:`TimeoutError` after stopping *pool* when *deadline* passes first.
    """
    try:
        return results.next(timeout=max(0.0, deadline - time.monotonic()))
    except multiprocessing.TimeoutError:
        _stop_stalled_pool(pool)
        raise TimeoutError("Find search exceeded the search time limit") from None


def _settle_outstanding(results, pool: multiprocessing.pool.Pool, deadline: float, outstanding: int) -> None:
    """Wait for the *outstanding* batches of a search that ended early, until *deadline* at most.

    A search ends early when it reached its limit, failed or was closed by its
    consumer. Its batches still run in the shared pool; a batch still running
    at *deadline* stops the pool, so no batch outlives the search's bound.
    Their results are not needed: a batch's own error is dropped, because the
    search already has its outcome.
    """
    for _ in range(outstanding):
        try:
            _next_result(results, pool, deadline)
        except TimeoutError:
            return
        except Exception:   # noqa: BLE001 - the error of a batch nobody waits for; the search has its outcome
            continue


def shutdown_pool() -> None:
    """Graceful pool shutdown — call from server teardown.

    Terminates the workers (searches in progress are abandoned), waits for
    them, and forgets the pool so a later :func:`get_pool` creates a new one.
    Holds the pool lock, so concurrent shutdowns terminate the pool once and
    a pool being created is not missed. A search that already obtained the
    pool still loses it: call it once no search runs.
    """
    global _pool
    with _pool_lock:
        if _pool is not None:
            _pool.terminate()
            _pool.join()
            _pool = None


# ---------------------------------------------------------------------------
# SSE orchestration
# ---------------------------------------------------------------------------

from .index_loader import LoadedIndex


def run_parallel_search(
    idx: LoadedIndex,
    req: SearchRequest,
) -> Iterator[list[SearchHit]]:
    """Yield batches of SearchHit as each worker process finishes.

    Uses Pool.imap_unordered so the caller receives results from the fastest
    worker first — ideal for SSE streaming where the first hits should arrive
    in ~50–150 ms.

    Each of ``idx.batches`` is searched by :func:`search_batch` with a limit
    of ``req.limit // len(idx.batches)`` (at least 1); the batches yielded are
    truncated so the total never exceeds ``req.limit``. Nothing is yielded,
    and no batch is started, for an empty query or a limit below 1.

    The whole search is bounded by :data:`REGEX_TIMEOUT_SECONDS` from its
    start: when a batch has not answered by then, the shared pool is stopped
    (:func:`_stop_stalled_pool`; the next search starts a new one) and
    :class:`TimeoutError` is raised, which the server reports as the
    request's error. The deadline is one for the whole search, not one per
    batch. A search that ends before every batch answered (its limit was
    reached, it failed, or its consumer closed it) still waits for the
    outstanding batches until that deadline, and stops the pool if one is
    still running then (:func:`_settle_outstanding`).

    Yields
    ------
    list[SearchHit]  — one yield per worker batch that returned ≥ 1 hit

    Raises
    ------
    TimeoutError — the search exceeded :data:`REGEX_TIMEOUT_SECONDS`.
    """
    if not req.query or req.limit < 1:
        return

    limit_per_batch = max(1, req.limit // max(1, len(idx.batches)))
    args = [
        (batch, req.query, req.regex, req.case_sensitive, req.whole_word, req.field, limit_per_batch)
        for batch in idx.batches
    ]

    pool = get_pool()
    deadline = time.monotonic() + REGEX_TIMEOUT_SECONDS
    results = pool.imap_unordered(search_batch, args)
    received = 0
    total = 0
    try:
        for _batch in args:
            hits = _next_result(results, pool, deadline)
            received += 1
            if hits:
                batch = hits[:req.limit - total]
                total += len(batch)
                yield batch
                if total >= req.limit:
                    break
    finally:
        _settle_outstanding(results, pool, deadline, len(args) - received)
