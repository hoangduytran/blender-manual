#!/usr/bin/env python3
"""Export the find-replace dictionary database to PO files, one per table.

Every table that has msgid and msgstr columns is written to <TABLE>.po in the
output folder; other tables are skipped and listed. Context, fuzzy flag,
comment and references are kept; rows keep their database order.

Usage:
    python3 tests/po_db/export_po_db.py [DB] [OUT_DIR]

DB defaults to $NFIND_REPLACE/data/database/po_dicts.db and OUT_DIR to the
folder this script is in. The database is opened read-only.
"""
import datetime
import os
from pathlib import Path
import sqlite3
import sys

from babel.messages.catalog import Catalog
from sphinx_intl.catalog import dump_po

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from common.constants import PO_WIDTH_UNWRAPPED  # noqa: E402

PO_COLUMNS = ("msgid", "msgstr", "msgctxt", "fuzzy", "comment", "reference")


def _location(reference):
    """``path:line`` (or a bare path) as a Babel location."""
    path, _, line = reference.rpartition(":")
    return (path, int(line)) if path and line.isdigit() else (reference, None)


def export(db, out):
    """Write each msgid/msgstr-shaped table to <TABLE>.po through sphinx_intl's ``dump_po``."""
    os.makedirs(out, exist_ok=True)
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    tables = [r[0] for r in con.execute(
        "select name from sqlite_master where type='table' order by name")]
    for t in tables:
        cols = [r[1] for r in con.execute(f'pragma table_info("{t}")')]
        if not {"msgid", "msgstr"} <= set(cols):
            print(f"SKIP {t} (not msgid/msgstr shaped)")
            continue
        sel = [c if c in cols else "''" for c in PO_COLUMNS]
        rows = con.execute(f'select {",".join(sel)} from "{t}" order by id').fetchall()
        catalog = Catalog(locale="vi", project=t, charset="utf-8",
                          revision_date=datetime.datetime.now().astimezone())
        seen, dup = set(), 0
        for msgid, msgstr, ctxt, fuzzy, comment, ref in rows:
            if msgid == "":
                continue
            key = (msgid, ctxt or "")
            if key in seen:
                dup += 1
                continue
            seen.add(key)
            flags = ("fuzzy",) if str(fuzzy).strip() in ("fuzzy", "1") else ()
            catalog.add(msgid, msgstr or "", locations=[_location(r) for r in (ref or "").split()],
                        flags=flags, user_comments=[comment] if comment else [], context=ctxt or None)
        # The installed dump_po writes in place: write a sibling, then replace.
        target = os.path.join(out, f"{t}.po")
        dump_po(target + ".tmp", catalog, width=PO_WIDTH_UNWRAPPED)
        os.replace(target + ".tmp", target)
        print(f"{t}: {len(catalog)} entries"
              + (f", {dup} duplicate msgid/msgctxt dropped" if dup else ""))


def main(argv):
    db = argv[1] if len(argv) > 1 else os.path.join(
        os.environ.get("NFIND_REPLACE", ""), "data", "database", "po_dicts.db")
    out = argv[2] if len(argv) > 2 else os.path.dirname(os.path.abspath(__file__))
    if not os.path.isfile(db):
        sys.exit(f"database not found: {db}")
    export(db, out)


if __name__ == "__main__":
    main(sys.argv)
