"""Generation-local Find records backed by copy-on-write chunks."""

from __future__ import annotations

from collections import Counter, OrderedDict, defaultdict
from collections.abc import Iterable, Iterator, Mapping
from copy import copy
from dataclasses import replace
from itertools import islice
import json
import multiprocessing
from threading import Lock
from urllib.parse import unquote

from common.constants import HTML_SUFFIX
from common.process_logging import configure_process_logging
from common.semantic_identity import message_key, search_forms
from .index_builder import _strip_tones
from .index_loader import _n_workers
from .index_searcher import ANCHOR_MARK, REGEX_TIMEOUT_SECONDS, search_batch
from .search_keys import DeltaField
from .searchable_record import SearchHit, SearchRequest, SearchableRecord


_CHUNK_SIZE = 256
_MAX_CACHED_SLICES = 1024
_MAX_CACHED_HITS = 4096
# Compiler values and identities of plural messages start with NUL, then JSON.
_PLURAL_MARK = "\0"
_FUZZY_FLAG = "fuzzy"
# A plural identity is [context, [singular, plural]]; a location is [path, line].
_PAIR = 2
_LOCATION_PATH = 0
_LOCATION_LINE = 1
# Seconds to wait for the regex worker at each shutdown step.
_JOIN_SECONDS = 0.1
_TERMINATE_SECONDS = 0.2
_SPAWN = "spawn"


def _identity(record):
    """Return the record's compiler message identity (its ``semantic_key``, or one derived from msgid/msgctxt)."""
    source = ((record.msgid, record.msgid_plural)
              if record.msgid_plural is not None else record.msgid)
    return record.semantic_key or message_key(source, record.msgctxt)


def _plural_slots(value):
    """Decode a compiler plural value (NUL then a JSON list of strings) into a tuple of forms.

    Raises :class:`ValueError` if *value* is not in that form.
    """
    if not value.startswith(_PLURAL_MARK):
        raise ValueError("Resident Find requires a compiler plural value")
    slots = json.loads(value.removeprefix(_PLURAL_MARK))
    if not isinstance(slots, list) or not all(isinstance(slot, str) for slot in slots):
        raise ValueError("Invalid compiler plural value")
    return tuple(slots)


def _replace_values(identity, records, before, after):
    """Return copies of *records* with the translation changed from *before* to *after*.

    *records* are the resident views of one compiler message *identity*, in
    their index order; the result has the same length and order.

    For a singular message there must be exactly one record, holding *before*
    under *identity*, and *after* must not be a plural value. For a plural
    message *identity*, *before* and *after* are compiler plural values; the
    records must be exactly the search views of *before*
    (:func:`~common.semantic_identity.search_forms`), and each copy gets the
    new form at its ``plural_index`` and the whole new ``msgstr_plural``. The
    number of plural forms may not change. ``msgstr_stripped`` is recomputed.

    Raises :class:`ValueError` for a fuzzy record, a value or identity in the
    wrong form, a changed plural shape, or records that do not match the
    compiler baseline. *records* themselves are not modified.
    """
    if any(_FUZZY_FLAG in record.flags for record in records):
        raise ValueError("Resident Find cannot update a fuzzy baseline record")
    if all(record.msgid_plural is None for record in records):
        if not _is_singular_baseline(records, identity, before, after):
            raise ValueError("Resident Find translation differs from the compiler baseline")
        return [replace(records[0], msgstr=after, msgstr_stripped=_strip_tones(after))]

    old_forms, new_forms = _plural_slots(before), _plural_slots(after)
    is_plural_delta = identity.startswith(_PLURAL_MARK) and any(old_forms) and any(new_forms)
    if not is_plural_delta:
        raise ValueError("Invalid plural compiler delta")
    parts = json.loads(identity.removeprefix(_PLURAL_MARK))
    if not _is_pair(parts):
        raise ValueError("Invalid plural compiler identity")
    context, source = parts
    is_same_shape = (_is_pair(source) and all(isinstance(value, str) for value in source)
                     and len(old_forms) == len(new_forms))
    if not is_same_shape:
        raise ValueError("Resident Find cannot change the plural shape")
    singular, plural = source
    expected = Counter(search_forms(singular, old_forms[0], plural, old_forms))
    actual = Counter((record.msgid, record.msgstr, record.plural_index) for record in records)
    are_baseline_views = actual == expected and all(
        _is_plural_view(record, context, plural, old_forms) for record in records)
    if not are_baseline_views:
        raise ValueError("Resident Find plural views differ from the compiler baseline")
    replaced = []
    for record in records:
        value = new_forms[record.plural_index]
        replaced.append(replace(record, msgstr=value, msgstr_stripped=_strip_tones(value),
                                msgstr_plural=new_forms))
    return replaced


def _is_pair(value):
    """A two-item list (decoded JSON pair)."""
    return isinstance(value, list) and len(value) == _PAIR


def _is_singular_baseline(records, identity, before, after):
    """One non-plural record holding *before* under *identity*, replaced by a non-plural value."""
    if len(records) != 1 or after.startswith(_PLURAL_MARK):
        return False
    record = records[0]
    return record.msgstr == before and message_key(record.msgid, record.msgctxt) == identity


def _is_plural_view(record, context, plural, forms):
    """A plural search view of the message (*context*, *plural*) holding exactly *forms*."""
    return (type(record.plural_index) is int and record.msgctxt == context
            and record.msgid_plural == plural and record.msgstr_plural == forms)


def _is_location(location):
    """A (non-empty path, non-negative line) pair."""
    if not isinstance(location, (list, tuple)) or len(location) != _PAIR:
        return False
    path, line = location[_LOCATION_PATH], location[_LOCATION_LINE]
    return isinstance(path, str) and bool(path) and type(line) is int and line >= 0


def _location_counts(locations):
    """Return a multiset of (path, line) locations; raise :class:`ValueError` if any is malformed."""
    are_locations = isinstance(locations, (list, tuple)) and all(_is_location(item) for item in locations)
    if not are_locations:
        raise ValueError("Invalid resident Find occurrence locations")
    return Counter(tuple(location) for location in locations)


def _is_name(value):
    """A non-empty string."""
    return isinstance(value, str) and bool(value)


def _has_routes(record, routes):
    """Locations, pages and anchors align, and the pages are exactly *routes*."""
    is_aligned = len(record.locations) == len(record.html_pages) == len(record.section_keys)
    return is_aligned and set(record.html_pages) == routes


def _wants_results(ranges, request):
    """True when there is something to search: partitions, a query and a positive limit."""
    return bool(ranges) and bool(request.query) and request.limit > 0


def _records(chunks, chunk_size, start, stop):
    """Yield the records at flat positions [*start*, *stop*) across fixed-size *chunks*."""
    first, offset = divmod(start, chunk_size)
    for number in range(first, (stop - 1) // chunk_size + 1):
        chunk = chunks[number]
        end = min(len(chunk), stop - number * chunk_size)
        yield from islice(chunk, offset, end)
        offset = 0


def _search(chunks, chunk_size, ranges, request, cached=None):
    """Yield hit batches for *request*, one per non-empty partition in *ranges*.

    Each partition ``(start, stop)`` is searched with
    :func:`~search.index_searcher.search_batch` and a per-partition limit of
    ``request.limit // len(ranges)`` (at least 1). Batches are truncated so
    the total never exceeds ``request.limit``; iteration stops once it is
    reached. With *cached* (a :class:`_RegexResults`), each partition is
    searched through that cache instead.
    """
    if not _wants_results(ranges, request):
        return
    limit = max(1, request.limit // len(ranges))
    matcher = (request.query, request.regex, request.case_sensitive,
               request.whole_word, request.field, limit)
    remaining = request.limit
    for start, stop in ranges:
        if cached is None:
            hits = search_batch((_records(chunks, chunk_size, start, stop), *matcher))
        else:
            hits = cached.batch(chunks, chunk_size, start, stop, matcher)
        if hits:
            batch = hits[:remaining]
            remaining -= len(batch)
            yield batch
            if not remaining:
                return


class _RegexResults:
    """Reuse recent regex results across queries and compatible Find views."""

    def __init__(self):
        self._query = None
        self._entries = OrderedDict()
        self._hits = 0

    def prepare(self, request, ranges, changed):
        """Select *request* over *ranges* as the current query and drop results of *changed* chunks.

        *changed* is the list of ``(chunk number, chunk)`` replacements just
        received; cached slices of those chunks are invalidated for every
        query.
        """
        self._query = (request, ranges)
        if changed:
            changed_chunks = {number for number, _ in changed}
            for key in tuple(self._entries):
                if key[1] in changed_chunks:
                    self._hits -= len(self._entries.pop(key))

    def batch(self, chunks, chunk_size, start, stop, matcher):
        """Return up to ``matcher[-1]`` hits from positions [*start*, *stop*), reusing cached slices.

        Each chunk slice is searched once per query and kept in an LRU of at
        most ``_MAX_CACHED_SLICES`` slices and ``_MAX_CACHED_HITS`` hits in
        total; a slice with more hits than that is not cached. Not
        thread-safe: it is used only inside the single regex worker process.
        """
        limit = matcher[-1]
        hits = []
        first, offset = divmod(start, chunk_size)
        for number in range(first, (stop - 1) // chunk_size + 1):
            chunk = chunks[number]
            end = min(len(chunk), stop - number * chunk_size)
            key = self._query, number, offset, end
            saved = self._entries.get(key)
            if saved is None:
                # Keep the fixed batch cap. If earlier slices lose matches,
                # a later slice can contribute more hits on the next query.
                saved = search_batch((islice(chunk, offset, end), *matcher))
                if len(saved) <= _MAX_CACHED_HITS:
                    while (len(self._entries) >= _MAX_CACHED_SLICES
                           or self._hits + len(saved) > _MAX_CACHED_HITS):
                        _, removed = self._entries.popitem(last=False)
                        self._hits -= len(removed)
                    self._entries[key] = saved
                    self._hits += len(saved)
            else:
                self._entries.move_to_end(key)
            hits.extend(saved[:limit - len(hits)])
            if len(hits) == limit:
                break
            offset = 0
        return hits


def _regex_worker(connection, chunk_size):
    """Keep private resident chunks and run Python regex outside the HTTP process.

    Entry point of the spawned worker process: it configures the process's
    logging first. It serves requests from
    *connection* one at a time until the parent closes the pipe (EOF). Each
    request is ``(chunk count, changes, ranges, request)``: *changes* replaces
    the listed chunks (a different count starts a new set of chunks), then the
    search runs through :class:`_RegexResults`. The reply is
    ``(True, batches)`` or ``(False, message)`` for a ``ValueError`` or
    ``RuntimeError`` raised by the search.
    """
    configure_process_logging()
    chunks = []
    cached = _RegexResults()
    with connection:
        while True:
            try:
                count, changes, ranges, request = connection.recv()
            except EOFError:
                return
            if len(chunks) != count:
                chunks = [None] * count
            for number, chunk in changes:
                chunks[number] = chunk
            try:
                cached.prepare(request, ranges, changes)
                batches = list(_search(chunks, chunk_size, ranges, request, cached))
            except (ValueError, RuntimeError) as exc:
                connection.send((False, str(exc)))
            else:
                connection.send((True, batches))


class _RegexWorker:
    """One lazy worker for a lineage of views, with incremental chunk transfer."""

    def __init__(self, chunk_size):
        self._chunk_size = chunk_size
        self._lock = Lock()
        self._chunks = ()
        self._process = None
        self._connection = None

    def _start(self):
        """Spawn the worker process and keep the parent end of its pipe; caller holds the lock."""
        context = multiprocessing.get_context(_SPAWN)
        parent, child = context.Pipe()
        process = context.Process(target=_regex_worker, args=(child, self._chunk_size),
                                  name="manual-find-regex", daemon=True)
        try:
            process.start()
        except BaseException:
            parent.close()
            raise
        finally:
            child.close()
        self._process, self._connection = process, parent

    def _stop(self):
        """Close the pipe and end the worker: join, then terminate, then kill; caller holds the lock.

        The chunk record is cleared, so the next search sends every chunk again.
        """
        if self._connection is not None:
            self._connection.close()
            self._connection = None
            self._process.join(_JOIN_SECONDS)
            if self._process.is_alive():
                self._process.terminate()
                self._process.join(_TERMINATE_SECONDS)
            if self._process.is_alive():
                self._process.kill()
                self._process.join()
            self._process.close()
            self._process = None
            self._chunks = ()

    def close(self):
        """Stop the worker process, if any, under the worker lock."""
        with self._lock:
            self._stop()

    def __del__(self):
        self.close()

    def search(self, chunks, ranges, request):
        """Run *request* in the worker and return its list of hit batches.

        Starts the worker on first use. Only chunks that are not the same
        objects the worker already holds are sent (all of them when the chunk
        count changed). Thread-safe: one search at a time, under a lock.

        Raises :class:`TimeoutError` if the lock is not obtained within
        ``REGEX_TIMEOUT_SECONDS`` seconds or the worker does not answer in that time;
        :class:`ValueError` with the worker's message for a failed search; and
        re-raises ``EOFError``/``OSError`` after stopping a broken worker.
        """
        if not self._lock.acquire(timeout=REGEX_TIMEOUT_SECONDS):
            raise TimeoutError("The Find regex worker is busy")
        try:
            if self._connection is None:
                self._start()
            known = self._chunks
            is_new_lineage = len(known) != len(chunks)
            changes = [(number, chunk) for number, chunk in enumerate(chunks)
                       if is_new_lineage or chunk is not known[number]]
            try:
                self._connection.send((len(chunks), changes, ranges, request))
                if not self._connection.poll(REGEX_TIMEOUT_SECONDS):
                    raise TimeoutError("Find regular expression exceeded the search time limit")
                ok, result = self._connection.recv()
            except (EOFError, OSError):
                self._stop()
                raise
            self._chunks = chunks
            if not ok:
                raise ValueError(result)
            return result
        finally:
            self._lock.release()


class ResidentIndex:
    """A pinned Find view. Searches have no dependency on later generations.

    Records and their mutable legacy fields are copied once when warming from
    the existing index. Later views share all untouched records, the identity
    map and saved search partition boundaries.
    """

    __slots__ = ("_language", "_chunks", "_positions", "_ranges", "_regex", "_chunk_size")

    def __init__(self, records: Iterable[SearchableRecord], language: str):
        """Copy *records* into fixed-size tuple chunks and index them by compiler identity.

        Each record is copied with fresh location, page, section-key and flag
        lists, so later views never share mutable lists with the source index.
        The records are also split into one search partition per worker
        (:func:`~search.index_loader._n_workers`). *language* is the URL
        prefix used to verify routes and anchors. The regex worker is created
        but not started.
        """
        self._language = language
        self._chunk_size = _CHUNK_SIZE
        self._regex = _RegexWorker(self._chunk_size)
        chunks = []
        positions = defaultdict(list)
        current = []
        size = 0
        for record in records:
            positions[_identity(record)].append((len(chunks), len(current)))
            current.append(replace(record, locations=list(record.locations),
                                   html_pages=list(record.html_pages),
                                   section_keys=list(record.section_keys),
                                   flags=list(record.flags)))
            size += 1
            if len(current) == self._chunk_size:
                chunks.append(tuple(current))
                current = []
        if current:
            chunks.append(tuple(current))
        self._chunks = tuple(chunks)
        self._positions = {identity: tuple(matches) for identity, matches in positions.items()}

        workers = _n_workers()
        span = max(1, size // workers)
        self._ranges = tuple(
            (start, size if number == workers - 1 else min(size, start + span))
            for number in range(workers)
            if (start := number * span) < size
        )

    def updated(self, changes: Iterable[Mapping]) -> ResidentIndex:
        """Prepare changed values and verify every indexed document route.

        Each row of *changes* is a compiler delta (``DeltaField`` keys):
        identity, before and after values, owning documents and, optionally,
        the expected occurrence locations. For every row the records of that
        identity must exist, link exactly to the pages of the owning documents,
        match the expected locations when given, and hold *before*
        (:func:`_replace_values`).

        Returns a new view that shares every unchanged chunk with this one and
        replaces only the chunks with changed records, or ``self`` when there
        is nothing to change. This view is never modified. The new view shares
        the identity map, partitions and regex worker.

        Raises :class:`ValueError` for a malformed or duplicated row, an
        unknown identity, or records that disagree with the delta; nothing is
        changed in that case.
        """
        replacements = {}
        seen = set()
        for row in changes:
            if not isinstance(row, Mapping):
                raise ValueError("Invalid resident Find delta row")
            identity = row.get(DeltaField.IDENTITY)
            before, after = row.get(DeltaField.BEFORE), row.get(DeltaField.AFTER)
            owners = row.get(DeltaField.DOCUMENTS)
            # Each test runs only when the previous one holds: ``identity in seen``
            # needs a hashable identity, so a malformed row is refused as invalid.
            are_texts = all(_is_name(value) for value in (identity, before, after))
            is_new_change = are_texts and identity not in seen and before != after
            has_owners = isinstance(owners, (list, tuple)) and bool(owners) and all(_is_name(doc) for doc in owners)
            if not (is_new_change and has_owners):
                raise ValueError("Invalid resident Find delta")
            seen.add(identity)
            positions = self._positions.get(identity)
            if positions is None:
                raise ValueError("Resident Find lacks the compiler identity")
            routes = {f"/{self._language}/{doc}{HTML_SUFFIX}" for doc in owners}
            records = [self._chunks[chunk][offset] for chunk, offset in positions]
            if not all(_has_routes(record, routes) for record in records):
                raise ValueError("Resident Find routes differ from the verified compiler owners")
            if DeltaField.LOCATIONS in row:
                expected = _location_counts(row[DeltaField.LOCATIONS])
                if any(_location_counts(record.locations) != expected for record in records):
                    raise ValueError("Resident Find occurrences differ from the accepted compiler delta")
            for (chunk, offset), replacement in zip(
                    positions, _replace_values(identity, records, before, after), strict=True):
                if chunk not in replacements:
                    replacements[chunk] = list(self._chunks[chunk])
                replacements[chunk][offset] = replacement

        if not replacements:
            return self
        chunks = list(self._chunks)
        for number, records in replacements.items():
            chunks[number] = tuple(records)
        view = copy(self)
        view._chunks = tuple(chunks)
        return view

    def _anchors_for(self, records):
        """Map each document of *records* to the set of its decoded, non-empty section anchors.

        Raises :class:`ValueError` for a page that is not ``/<language>/...html``.
        """
        anchors = defaultdict(set)
        prefix = f"/{self._language}/"
        for record in records:
            for page, anchor in zip(record.html_pages, record.section_keys, strict=True):
                is_language_page = page.startswith(prefix) and page.endswith(HTML_SUFFIX)
                if not is_language_page:
                    raise ValueError("Resident Find anchor has an invalid page route")
                document = page.removeprefix(prefix).removesuffix(HTML_SUFFIX)
                values = anchors[document]
                anchor = unquote(anchor.removeprefix(ANCHOR_MARK))
                if anchor:
                    values.add(anchor)
        return {document: frozenset(values) for document, values in anchors.items()}

    def changed_anchors(self, changes: Iterable[Mapping]) -> dict[str, frozenset[str]]:
        """Return changed records' anchors for validation against staged pages.

        Maps each document of the records named by the delta rows' identities
        to its set of section anchors (see :meth:`_anchors_for`). Rows are not
        validated here (that is :meth:`updated`); a row without an identity
        raises :class:`KeyError`, an unknown identity :class:`ValueError`.
        """
        records = []
        for row in changes:
            positions = self._positions.get(row[DeltaField.IDENTITY])
            if positions is None:
                raise ValueError("Resident Find lacks the compiler identity")
            records.extend(self._chunks[chunk][offset] for chunk, offset in positions)
        return self._anchors_for(records)

    def route_anchors(self) -> dict[str, frozenset[str]]:
        """Project all routes for native reconciliation, including legacy pseudo paths.

        An empty anchor set still represents a route that must exist. Legacy
        included-source pseudo paths remain explicit so callers can distinguish
        pre-existing invalid links from newly advertised unavailable pages.
        """
        return self._anchors_for(record for chunk in self._chunks for record in chunk)

    def close(self):
        """Stop the lineage's worker on serving shutdown."""
        self._regex.close()

    def search(self, request: SearchRequest) -> Iterator[list[SearchHit]]:
        """Use the existing matcher, isolating arbitrary regex queries.

        Yields hit batches per partition, at most ``request.limit`` hits in
        total. Plain searches run in this thread; regular expressions run in
        the worker process (:class:`_RegexWorker`) so a pathological pattern
        cannot block the HTTP process, and raise :class:`TimeoutError` past
        the time limit.
        """
        if not _wants_results(self._ranges, request):
            return
        if request.regex:
            yield from self._regex.search(self._chunks, self._ranges, request)
        else:
            yield from _search(self._chunks, self._chunk_size, self._ranges, request)
