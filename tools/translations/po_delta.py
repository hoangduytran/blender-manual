"""Recognize a single translation change using an authoritative Babel baseline."""
from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
import re

from babel.messages.catalog import Catalog, Message
from babel.messages.pofile import PoFileParser, read_po

_MAX_RECORD_BYTES = 256 * 1024
_SEPARATOR = b'\n\n'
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
        self.headers += msgid == ''
        key = self._key_for(msgid, message.context)
        if key in self._messages:
            self.duplicates.add(key)
        super().__setitem__(msgid, message)


def _signature(message: Message):
    return (message.id, message.context, message.string, message.locations,
            message.flags, message.auto_comments, message.user_comments)


def _matched_prefix(old: bytes, new: bytes) -> int:
    known, limit = 0, min(len(old), len(new))
    view = memoryview(old)
    while known < limit:
        stop = (known + limit + 1) // 2
        if new.startswith(view[known:stop], known):
            known = stop
        else:
            limit = stop - 1
    return known


def _matched_suffix(old: bytes, new: bytes, prefix: int) -> int:
    old_end, new_end = len(old), len(new)
    known, limit = 0, min(old_end, new_end) - prefix
    view = memoryview(old)
    while known < limit:
        length = (known + limit + 1) // 2
        if new.endswith(view[old_end-length:old_end-known], new_end-length, new_end-known):
            known = length
        else:
            limit = length - 1
    return known


def _forms(translation: bytes):
    forms = []
    for line in translation.splitlines():
        value = _VALUE.fullmatch(line)
        if value:
            forms.append(None if value[1] is None else int(value[1]))
        elif not forms or not _CONTINUATION.fullmatch(line):
            raise Unsupported('noncanonical or malformed translation block')
    if forms != [None] and forms != list(range(len(forms))):
        raise Unsupported('noncanonical plural slot sequence')
    if not forms:
        raise Unsupported('missing translation block')
    return forms


@dataclass(frozen=True)
class Delta:
    baseline: bytes
    source: bytes
    key: str | tuple[str, str]
    before: Message
    after: Message


@dataclass
class CatalogueState:
    source: bytes
    header: bytes
    catalog: CatalogueWithDuplicates

    @classmethod
    def load(cls, source: bytes):
        """Pay the complete strict parsing cost at initialization only."""
        end = source.find(_SEPARATOR)
        if end < 0 or end > _MAX_RECORD_BYTES or b'\r' in source[:end]:
            raise Unsupported('needs an explicit UTF-8 header and LF records')
        catalog = CatalogueWithDuplicates(charset='utf-8')
        PoFileParser(catalog, abort_invalid=True).parse(BytesIO(source))
        if (catalog.charset.lower().replace('_', '-') not in ('utf8', 'utf-8')
                or catalog.headers != 1 or not re.search(rb'(?m)^msgid ""$', source[:end])):
            raise Unsupported('unsupported gettext header')
        return cls(source, source[:end], catalog)

    def inspect(self, current: bytes) -> Delta | None:
        """Prove that only one existing record's translation is different."""
        old = self.source
        if old == current:
            return None
        prefix = _matched_prefix(old, current)
        if prefix <= len(self.header):
            raise Unsupported('header or first record boundary changed')
        suffix = _matched_suffix(old, current, prefix)
        boundary = old.rfind(_SEPARATOR, 0, prefix)
        if boundary < 0:
            raise Unsupported('header boundary changed')
        begin = boundary + len(_SEPARATOR)
        end = old.find(_SEPARATOR, max(begin, prefix-1))
        if end < 0:
            end = len(old)
        new_end = end + len(current) - len(old)
        if not (begin < end <= begin + _MAX_RECORD_BYTES
                and begin < new_end <= begin + _MAX_RECORD_BYTES
                and len(old) - suffix <= end + 1
                and len(current) - suffix <= new_end + 1):
            raise Unsupported('change spans records or exceeds local parse bound')
        if old[end:end+2] != current[new_end:new_end+2]:
            raise Unsupported('record separator changed')
        before, after = old[begin:end], current[begin:new_end]
        if any(_SEPARATOR in value or b'\r' in value for value in (before, after)):
            raise Unsupported('uncertain record boundaries')
        if before.count(b'\n') != after.count(b'\n'):
            raise Unsupported('record rewrapping needs full line-number reconciliation')
        start = _TRANSLATION.search(before)
        if start is None or before[:start.start()] != after[:start.start()]:
            raise Unsupported('identity, references, comments or flags changed')
        offset = start.start()
        if _forms(before[offset:]) != _forms(after[offset:]):
            raise Unsupported('plural slot layout changed')
        previous = self._parse_record(before)
        candidate = self._parse_record(after)
        key = self.catalog._key_for(previous.id, previous.context)
        accepted = self.catalog._messages.get(key)
        if (key in self.catalog.duplicates or accepted is None
                or _signature(previous) != _signature(accepted)
                or (previous.id, previous.context) != (candidate.id, candidate.context)):
            raise Unsupported('record does not uniquely match the authoritative catalogue')
        candidate.lineno = accepted.lineno
        return Delta(old, current, key, accepted, candidate)

    def _parse_record(self, record: bytes) -> Message:
        try:
            catalog = read_po(BytesIO(self.header + _SEPARATOR + record), charset=self.catalog.charset,
                              abort_invalid=True)
        except (ValueError, UnicodeError, IndexError) as exc:
            raise Unsupported('Babel rejected the local record') from exc
        messages = [message for message in catalog if message.id]
        if len(messages) != 1 or catalog.obsolete:
            raise Unsupported('not exactly one active gettext record')
        return messages[0]

    def accept(self, delta: Delta):
        """Advance the trusted generation after the caller commits its work."""
        if self.source is not delta.baseline or self.catalog._messages.get(delta.key) is not delta.before:
            raise Unsupported('stale candidate after a newer accepted generation')
        self.catalog._messages[delta.key] = delta.after
        self.source = delta.source
