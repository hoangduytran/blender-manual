"""Recognize a bounded group of translation changes against a Babel baseline."""
from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
import re

from babel.messages.catalog import Catalog, Message
from babel.messages.pofile import PoFileParser, read_po

BYTES_PER_KIB = 1024
_MAX_RECORD_BYTES = 256 * BYTES_PER_KIB
# CP-3 M4: the per-document MIHR bound (mihr_paragraph_group.MAX_PARAGRAPHS), so a
# "Page" operation is limited by what one page can bind, not by a smaller batch cap.
MAX_CHANGES = 256
_SEPARATOR = b'\n\n'
_LF = b'\n'
_CR = b'\r'
# The only catalogue encoding this recognizer accepts, and its spellings
# after lowering and replacing underscores with hyphens.
UTF8_CHARSET = 'utf-8'
_UTF8_CHARSET_NAMES = frozenset({'utf8', UTF8_CHARSET})
_EMPTY_MSGID = re.compile(rb'(?m)^msgid ""$')
_TRANSLATION = re.compile(rb'(?m)^msgstr(?:\[[0-9]+\])? ')
_QUOTED = rb'"(?:[^"\\\r\n]|\\[^\r\n])*"[ \t]*'
_VALUE = re.compile(rb'msgstr(?:\[([0-9]{1,3})\])? +' + _QUOTED)
_CONTINUATION = re.compile(_QUOTED)


class Unsupported(ValueError):
    """Use the complete parser and conservative compiler reconciliation."""


class CatalogueWithDuplicates(Catalog):
    """Observe Babel's own keys so merged duplicate records remain ineligible."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.duplicates = set()
        self.headers = 0

    def __setitem__(self, msgid, message):
        """Store *message*, counting header records and remembering keys Babel merges."""
        self.headers += msgid == ''
        key = self._key_for(msgid, message.context)
        if key in self._messages:
            self.duplicates.add(key)
        super().__setitem__(msgid, message)


def _signature(message: Message):
    return (message.id, message.context, message.string, message.locations,
            message.flags, message.auto_comments, message.user_comments)


def _matched_prefix(old: bytes, new: bytes, old_start: int, new_start: int) -> int:
    """Return the length of the common prefix of ``old[old_start:]`` and ``new[new_start:]``.

    Binary search over ``bytes.startswith`` on a memory view, so long equal runs
    are compared without copying.
    """
    known, limit = 0, min(len(old) - old_start, len(new) - new_start)
    view = memoryview(old)
    while known < limit:
        stop = (known + limit + 1) // 2
        if new.startswith(view[old_start+known:old_start+stop], new_start+known):
            known = stop
        else:
            limit = stop - 1
    return known


def _is_within_bound(begin: int, diff: int, end: int) -> bool:
    """Whether a record spans *diff* and stays within the parse bound from *begin*."""
    return begin <= diff <= end <= begin + _MAX_RECORD_BYTES


def _forms(translation: bytes):
    """Return the plural slot sequence of a canonical translation block.

    Every line must be a ``msgstr`` or ``msgstr[n]`` line or a quoted continuation
    of one. The result is ``[None]`` for a singular or ``[0, 1, ...]`` for plural
    forms. Raises :class:`Unsupported` for any other layout or an empty block.
    """
    forms = []
    for line in translation.splitlines():
        value = _VALUE.fullmatch(line)
        if value:
            forms.append(None if value[1] is None else int(value[1]))
            continue
        is_continuation = bool(forms) and _CONTINUATION.fullmatch(line) is not None
        if not is_continuation:
            raise Unsupported('noncanonical or malformed translation block')
    is_single_form = forms == [None]
    is_plural_sequence = forms == list(range(len(forms)))
    if not (is_single_form or is_plural_sequence):
        raise Unsupported('noncanonical plural slot sequence')
    if not forms:
        raise Unsupported('missing translation block')
    return forms


@dataclass(frozen=True)
class Change:
    """One accepted record change: its Babel key and the message before and after."""
    key: str | tuple[str, str]
    before: Message
    after: Message


@dataclass(frozen=True)
class Delta:
    """The changes from *baseline* bytes to *source* bytes, as proved by :meth:`CatalogueState.inspect`."""
    baseline: bytes
    source: bytes
    changes: tuple[Change, ...]


@dataclass
class CatalogueState:
    """The trusted catalogue generation: its bytes, header block and strictly parsed Babel catalogue.

    Not thread-safe; one owner inspects and accepts generations in order.
    """
    source: bytes
    header: bytes
    catalog: CatalogueWithDuplicates

    @classmethod
    def load(cls, source: bytes):
        """Parse *source* completely and strictly once, returning the initial state.

        Pays the complete strict parsing cost at initialization only; later
        generations are recognized record by record (:meth:`inspect`). The header
        block (up to the first blank line, at most 256 KiB) must use LF line ends,
        declare UTF-8, be the only header and have an empty ``msgid``. Raises
        :class:`Unsupported` otherwise, and Babel's own errors on an invalid file.
        """
        end = source.find(_SEPARATOR)
        has_bounded_header = 0 <= end <= _MAX_RECORD_BYTES
        has_lf_header = has_bounded_header and _CR not in source[:end]
        if not has_lf_header:
            raise Unsupported('needs an explicit UTF-8 header and LF records')
        catalog = CatalogueWithDuplicates(charset=UTF8_CHARSET)
        PoFileParser(catalog, abort_invalid=True).parse(BytesIO(source))
        is_utf8 = catalog.charset.lower().replace('_', '-') in _UTF8_CHARSET_NAMES
        has_one_header = catalog.headers == 1
        has_empty_msgid_header = _EMPTY_MSGID.search(source[:end]) is not None
        if not (is_utf8 and has_one_header and has_empty_msgid_header):
            raise Unsupported('unsupported gettext header')
        return cls(source, source[:end], catalog)

    def inspect(self, current: bytes) -> Delta | None:
        """Prove that only existing records' translation values differ in *current*; return the changes.

        Returns ``None`` when *current* equals the trusted bytes. Otherwise walks both
        byte strings, skipping equal runs, and inspects each differing record in
        isolation (:meth:`_inspect_record`): a record is the bytes between blank-line
        separators, at most 256 KiB, at the same offset in both versions. The header
        and the first separator must be unchanged, no record may be added or removed,
        at most :data:`MAX_CHANGES` records may change and each identity at most once.

        Raises :class:`Unsupported` whenever the change is not of that shape; the
        caller then falls back to the complete parser. The state is not changed: the
        caller calls :meth:`accept` after committing its work.
        """
        old = self.source
        if old == current:
            return None
        old_start = new_start = len(self.header) + len(_SEPARATOR)
        if not current.startswith(old[:old_start]):
            raise Unsupported('header or first record boundary changed')
        changes = []
        keys = set()
        while old_start < len(old) or new_start < len(current):
            prefix = _matched_prefix(old, current, old_start, new_start)
            old_diff, new_diff = old_start + prefix, new_start + prefix
            at_old_end, at_new_end = old_diff == len(old), new_diff == len(current)
            if at_old_end or at_new_end:
                if at_old_end != at_new_end:
                    raise Unsupported('record added or removed at EOF')
                break
            if len(changes) == MAX_CHANGES:
                raise Unsupported('too many changed PO records')

            previous_separator = old.rfind(_SEPARATOR, old_start, old_diff)
            old_begin = previous_separator + len(_SEPARATOR) if previous_separator >= 0 else old_start
            new_begin = new_start + (old_begin - old_start)
            old_end = old.find(_SEPARATOR, old_begin, old_begin + _MAX_RECORD_BYTES + len(_SEPARATOR))
            new_end = current.find(_SEPARATOR, new_begin, new_begin + _MAX_RECORD_BYTES + len(_SEPARATOR))
            old_has_separator, new_has_separator = old_end >= 0, new_end >= 0
            if old_has_separator != new_has_separator:
                raise Unsupported('record separator changed')
            separator = len(_SEPARATOR) if old_has_separator else 0
            if not old_has_separator:
                old_end, new_end = len(old), len(current)
            is_within_bound = (_is_within_bound(old_begin, old_diff, old_end)
                               and _is_within_bound(new_begin, new_diff, new_end))
            if not is_within_bound:
                raise Unsupported('changed PO record exceeds the parse bound')

            change = self._inspect_record(old[old_begin:old_end], current[new_begin:new_end])
            if change.key in keys:
                raise Unsupported('same gettext identity changed more than once')
            changes.append(change)
            keys.add(change.key)
            old_start, new_start = old_end + separator, new_end + separator
        return Delta(old, current, tuple(changes))

    def _inspect_record(self, before, after) -> Change:
        """Return the :class:`Change` of one record whose translation lines alone changed.

        Both versions must have the same line count, identical bytes up to the first
        ``msgstr`` line (identity, references, comments, flags), and the same plural
        slot layout. The old version must parse to exactly the unique message the
        trusted catalogue holds for that key, and the new one must keep its msgid and
        context. The new message takes the trusted message's line number. Raises
        :class:`Unsupported` otherwise.
        """
        has_uncertain_boundary = any(_SEPARATOR in value or _CR in value for value in (before, after))
        if has_uncertain_boundary:
            raise Unsupported('uncertain record boundaries')
        if before.count(_LF) != after.count(_LF):
            raise Unsupported('record rewrapping needs full line-number reconciliation')
        start = _TRANSLATION.search(before)
        offset = -1 if start is None else start.start()
        kept_record_head = start is not None and before[:offset] == after[:offset]
        if not kept_record_head:
            raise Unsupported('identity, references, comments or flags changed')
        if _forms(before[offset:]) != _forms(after[offset:]):
            raise Unsupported('plural slot layout changed')
        previous = self._parse_record(before)
        candidate = self._parse_record(after)
        # Babel's own key (no public equivalent), for ``duplicates`` and ``Change.key``; same §15 exception.
        key = self.catalog._key_for(previous.id, previous.context)
        accepted = self.catalog.get(previous.id, previous.context)
        is_unique_record = key not in self.catalog.duplicates and accepted is not None
        matches_accepted = is_unique_record and _signature(previous) == _signature(accepted)
        keeps_identity = (previous.id, previous.context) == (candidate.id, candidate.context)
        if not (matches_accepted and keeps_identity):
            raise Unsupported('record does not uniquely match the authoritative catalogue')
        candidate.lineno = accepted.lineno
        return Change(key, accepted, candidate)

    def _parse_record(self, record: bytes) -> Message:
        """Parse one record with Babel, prefixed by the trusted header so the charset applies.

        Returns its single active message. Raises :class:`Unsupported` when Babel
        rejects the record or it is not exactly one active, non-obsolete record.
        """
        try:
            catalog = read_po(BytesIO(self.header + _SEPARATOR + record), charset=self.catalog.charset,
                              abort_invalid=True)
        except (ValueError, UnicodeError, IndexError) as exc:
            raise Unsupported('Babel rejected the local record') from exc
        messages = [message for message in catalog if message.id]
        is_single_active_record = len(messages) == 1 and not catalog.obsolete
        if not is_single_active_record:
            raise Unsupported('not exactly one active gettext record')
        return messages[0]

    def accept(self, delta: Delta):
        """Advance the trusted generation after the caller commits its work.

        *delta* must have been inspected against this exact generation (same source
        object and the same message objects); otherwise :class:`Unsupported` is
        raised and nothing changes. The changed messages replace the trusted ones in
        the catalogue and the trusted bytes become ``delta.source``.
        """
        is_stale = self.source is not delta.baseline or any(
            self.catalog.get(change.before.id, change.before.context) is not change.before
            for change in delta.changes
        )
        if is_stale:
            raise Unsupported('stale candidate after a newer accepted generation')
        for change in delta.changes:
            # Replaced through Babel's message table: ``Catalog.__setitem__`` would merge locations, flags and
            # comments into the old message and keep its old msgstr; ``delete`` then ``__setitem__`` would move
            # the entry to the end and change the catalogue order. Recorded §15 exception (strict
            # duplicate-preserving parsing and its catalogue, Hoang 2026-12-18).
            self.catalog._messages[change.key] = change.after
        self.source = delta.source
