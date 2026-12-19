"""PO file reader backed by sphinx_intl.catalog.load_po (through ``common.po_catalog``, the one PO reader and writer).

sphinx_intl's load_po pre-reads the file to detect the charset from the
Catalog's ``Content-Type`` header entry, then re-reads with that charset —
identical to how sphinx-intl itself handles PO files during doc builds.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re

from common.constants import EMPTY_STRING  # type: ignore[import-not-found]
from common.po_catalog import load_po  # type: ignore[import-not-found]


@dataclass
class POEntry:
    """One non-header entry from a .po file."""
    msgid: str
    msgstr: str
    locations: list[tuple[str, int]] = field(default_factory=list)  # (rst_rel_path, line_no)
    flags: list[str] = field(default_factory=list)
    msgctxt: str | None = None
    msgid_plural: str | None = None
    msgstr_plural: tuple[str, ...] = ()


# The leading ``../``, ``./`` and ``/`` segments of a PO location path (``../../manual/x.rst``).
# Whole segments only: the dot of a hidden name such as ``.hidden/x.rst`` stays.
_LOCATION_PREFIX = re.compile(r"^(?:\.\.?/|/)+")

# Babel's plural message ids are (singular, plural).
PLURAL_ID_INDEX = 1


def _has_plural_id(message_id) -> bool:
    """True for a Babel plural message id (a list or tuple with a plural form)."""
    return isinstance(message_id, (list, tuple)) and len(message_id) > PLURAL_ID_INDEX


def read_po_file(po_path: Path) -> list[POEntry]:
    """Parse a .po file and return all non-header entries.

    Uses sphinx_intl.catalog.load_po which reads the charset from the
    Catalog's ``Content-Type: text/plain; charset=<enc>`` header so
    non-UTF-8 locales are decoded correctly.

    Location paths have their leading ``../../`` prefix stripped (present in
    locale PO files where the path is relative to the repo root).
    """
    return entries_from_catalog(load_po(str(po_path)))


def entries_from_catalog(catalog) -> list[POEntry]:
    """Project an already-parsed catalogue into search records.

    *catalog* is any iterable of Babel messages (as returned by ``load_po``).
    Messages with an empty id (the header) are skipped. For a plural message
    ``msgid``/``msgstr`` hold the singular forms, ``msgid_plural`` the plural
    id and ``msgstr_plural`` every translated form (``None`` becomes ``''``).
    Location paths lose their leading ``../``, ``./`` and ``/`` segments
    (:data:`_LOCATION_PREFIX`, the ``../../`` prefix of locale PO files); a
    missing line number becomes 0.
    Flags are sorted. Returns the entries in catalogue order.
    """
    entries: list[POEntry] = []
    for msg in catalog:
        if not msg.id:
            continue  # skip PO header (empty msgid)

        # babel uses str for simple messages, tuple/list for plurals
        mid = msg.id
        msgid: str = mid if isinstance(mid, str) else (str(mid[0]) if mid else EMPTY_STRING)
        ms = msg.string
        if isinstance(ms, (list, tuple)):
            msgstr: str = str(ms[0]) if ms else EMPTY_STRING
        else:
            msgstr = str(ms) if ms else EMPTY_STRING

        locations: list[tuple[str, int]] = []
        for filepath, lineno in msg.locations:
            clean = _LOCATION_PREFIX.sub(EMPTY_STRING, filepath)   # strip ../../ prefix
            locations.append((clean, lineno or 0))  # babel yields None when no :N in location

        entries.append(POEntry(
            msgid=msgid,
            msgstr=msgstr,
            locations=locations,
            flags=sorted(msg.flags),
            msgctxt=msg.context,
            msgid_plural=str(mid[PLURAL_ID_INDEX]) if _has_plural_id(mid) else None,
            msgstr_plural=tuple(str(v or '') for v in ms) if isinstance(ms, (list, tuple)) else (),
        ))

    return entries
