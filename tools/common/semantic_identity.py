"""Canonical gettext identity shared by the compiler and PO search index.

The v4 compiler cache retains string keys. Ordinary context-free singular
keys remain readable; other identities use a reserved NUL prefix followed by
JSON. The prefix cannot collide with an unescaped ordinary key. No parsing
of the PO file or independent semantic cache is performed here.
"""
from __future__ import annotations

import copy
import hashlib
from itertools import chain
import json

from common.constants import COMPACT_JSON_SEPARATORS

_PREFIX = "\x00"
_ENCODER = json.JSONEncoder(ensure_ascii=True, separators=COMPACT_JSON_SEPARATORS)
FUZZY_FLAG = "fuzzy"           # gettext flag of an entry that is not yet a translation
_DIGEST_BYTES = 32             # semantic_digest: BLAKE2b digest size
_FRAME_LENGTH_BYTES = 8        # semantic_digest: big-endian length prefix of each row
_FRAME_BYTE_ORDER = "big"
_FRAME_ENCODING = "ascii"      # the encoder escapes everything else


def _encode(value) -> str:
    """Compact JSON of *value*, every non-ASCII character escaped."""
    return _ENCODER.encode(value)


def message_key(msgid, context: str | None = None) -> str:
    """Distinguish context (including empty), singular IDs and every plural ID."""
    if isinstance(msgid, str) and context is None and not msgid.startswith(_PREFIX):
        return msgid
    ids = msgid if isinstance(msgid, str) else list(msgid)
    return _PREFIX + _encode([context, ids])


def message_value(value) -> str:
    """Retain all translated plural slots, including intentionally empty slots."""
    if value is None:
        value = ""
    if isinstance(value, str) and not value.startswith(_PREFIX):
        return value
    return _PREFIX + _encode(value if isinstance(value, str) else list(value))


def effective_translation(message) -> bool:
    """Whether *message* is an effective translation: it has a msgid, is not fuzzy, and has text.

    A plural message counts when at least one of its forms is non-empty.
    """
    is_fuzzy = FUZZY_FLAG in (message.flags or ())
    if not message.id or is_fuzzy:
        return False
    value = message.string
    if isinstance(value, (tuple, list)):
        return any(bool(form) for form in value)
    return bool(value)


def runtime_metadata(catalog) -> str:
    """Runtime gettext metadata; exclude volatile translator/date headers."""
    return _encode([str(catalog.charset).lower(), str(catalog.locale or ""),
                    str(catalog.plural_forms)])


def semantic_digest(rows, *, metadata=None) -> str:
    """Deterministic framed hash; embedded delimiters cannot alias another row."""
    h = hashlib.blake2b(digest_size=_DIGEST_BYTES)
    for row in [metadata, *sorted(rows)]:
        payload = _encode(row).encode(_FRAME_ENCODING)
        h.update(len(payload).to_bytes(_FRAME_LENGTH_BYTES, _FRAME_BYTE_ORDER))
        h.update(payload)
    return h.hexdigest()


class _ExplicitEmptyContext(str):
    """Babel's MO writer tests context truthiness, not `is not None`.

    A valid explicit empty msgctxt needs the GNU gettext EOT prefix too.
    Keep it a str, with normal comparison and encoding, but truthy during
    Babel serialization. This does not change the parsed catalog or PO text.
    """
    def __bool__(self):
        return True


def mo_context(context: str | None) -> str | None:
    """The context to give Babel's MO writer: an explicit empty context as a truthy empty string.

    ``""`` becomes :class:`_ExplicitEmptyContext` so the writer emits the
    gettext context separator; ``None`` (no context) and any other context
    are returned unchanged.
    """
    return _ExplicitEmptyContext("") if context == "" else context


def snapshot_contexts(catalog):
    """Preserve explicit empty contexts in Babel's normalized PO writer too.

    Avoid copying the catalogue unless this uncommon case actually occurs.
    A copy isolates the truthy empty-context adapter from the caller.
    """
    if not any(m.context == "" for m in chain(catalog, catalog.obsolete.values())):
        return catalog
    result = copy.deepcopy(catalog)
    for message in chain(result, result.obsolete.values()):
        if message.context == "":
            message.context = mo_context(message.context)
    return result


def search_forms(msgid: str, msgstr: str, msgid_plural: str | None,
                 msgstr_plural: tuple[str, ...]):
    """Yield searchable scalar views while retaining the full entry identity.

    Each translated plural slot is represented. With a one-form locale, the
    plural source spelling is also searchable, using that same actual slot.
    The final integer identifies the source/translation view, not a runtime
    plural expression. No translated text is synthesized.
    """
    if msgid_plural is None:
        return [(msgid, msgstr, None)]
    forms = tuple(msgstr_plural) or (msgstr,)
    views = [(msgid if i == 0 else msgid_plural, value, i)
             for i, value in enumerate(forms)]
    if len(forms) == 1:
        views.append((msgid_plural, forms[0], 0))
    return views
