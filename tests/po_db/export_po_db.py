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
import sqlite3
import sys

import polib

PO_COLUMNS = ("msgid", "msgstr", "msgctxt", "fuzzy", "comment", "reference")


def export(db, out):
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
        po = polib.POFile(wrapwidth=0)
        po.metadata = {
            "Project-Id-Version": t,
            "MIME-Version": "1.0",
            "Content-Type": "text/plain; charset=UTF-8",
            "Content-Transfer-Encoding": "8bit",
            "Language": "vi",
            "PO-Revision-Date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M%z"),
        }
        seen, dup = set(), 0
        for msgid, msgstr, ctxt, fuzzy, comment, ref in rows:
            if msgid == "":
                continue
            key = (msgid, ctxt or "")
            if key in seen:
                dup += 1
                continue
            seen.add(key)
            e = polib.POEntry(msgid=msgid, msgstr=msgstr or "",
                              msgctxt=ctxt or None, tcomment=comment or "")
            if ref:
                e.occurrences = [(r, "") for r in ref.split()]
            if str(fuzzy).strip() in ("fuzzy", "1"):
                e.flags.append("fuzzy")
            po.append(e)
        po.save(os.path.join(out, f"{t}.po"))
        print(f"{t}: {len(po)} entries"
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
