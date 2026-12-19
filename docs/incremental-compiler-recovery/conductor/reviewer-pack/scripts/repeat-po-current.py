"""Check that each language's published repeatable.po describes its environment's records.

Usage: repeat-po-current.py CHECKOUT BUILD_ROOT [LANG ...]

Builds the catalogue from Sphinx's environment (BUILD_ROOT/.doctrees/<lang>/
environment.pickle, the authoritative records) and compares it with
BUILD_ROOT/<lang>/repeatable.po: the same message identities, translations and
locations (line 0 and no line are the same after a PO round trip). Prints one
"<lang> repeatable.po: OK" or "FAILED" line per language, like ``shasum -c``,
and exits 1 on any failure. Reads only.
"""

import pickle
import sys
from pathlib import Path

checkout, build_root = Path(sys.argv[1]), Path(sys.argv[2])
languages = sys.argv[3:] or ['vi', 'fr']
sys.path[:0] = [str(checkout / 'build_files' / 'extensions'), str(checkout / 'tools')]

from repeatable_extract import build_catalog, group_records_by_doc  # noqa: E402
from sphinx_intl.catalog import load_po  # noqa: E402


def messages(catalog):
    return {(message.context, message.id): (message.string,
                                            sorted((path, line or 0) for path, line in message.locations))
            for message in catalog if message.id}


failed = False
for language in languages:
    with open(build_root / '.doctrees' / language / 'environment.pickle', 'rb') as stream:
        env = pickle.load(stream)
    records = [record for records in env.repeatable_records.values() for record in records]
    expected, _ = build_catalog(group_records_by_doc(records), language, 'Blender Manual', 'reduced')
    path = build_root / language / 'repeatable.po'
    current = path.is_file() and messages(load_po(str(path))) == messages(expected)
    failed |= not current
    print(f'{language} repeatable.po: {"OK" if current else "FAILED"} ({len(messages(expected))} messages)')
sys.exit(1 if failed else 0)
