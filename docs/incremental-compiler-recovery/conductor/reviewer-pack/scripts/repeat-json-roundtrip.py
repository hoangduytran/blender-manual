"""Compare the REPEAT JSON files with the PKZ package of a Reduced Manual build (REPEAT-JSON.md §6).

Usage: repeat-json-roundtrip.py CHECKOUT BUILD_ROOT OUT.json [LANG ...]

For each language: encode every document of BUILD_ROOT/<lang>/repeatable.pkl.gz,
decode it again, and check that the records and the PO export (build_catalog
then dump_po) equal those of the package. Records sizes, times and the
number of distinct English occurrence files (Git blobs) over all languages. Reads
only; writes OUT.json and temporary PO files it removes.
"""

import gzip
import hashlib
import json
import pickle
import sys
import tempfile
import time
from pathlib import Path

checkout, build_root, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
languages = sys.argv[4:] or ['vi', 'fr']
sys.path[:0] = [str(checkout / 'build_files' / 'extensions'), str(checkout / 'tools')]

from repeatable_extract import build_catalog  # noqa: E402
from repeatable_json import decode_document, encode_document  # noqa: E402
from sphinx_intl.catalog import dump_po  # noqa: E402


def blob_name(data):
    """The Git object name of *data* as a blob."""
    return hashlib.sha1(b'blob %d\0' % len(data) + data).hexdigest()


def exported(records_by_doc, language, folder, name):
    catalog, conflicts = build_catalog(records_by_doc, language, 'Blender Manual', 'reduced')
    catalog.creation_date = catalog.revision_date = None
    path = Path(folder) / name
    dump_po(str(path), catalog, width=0, sort_output=True)
    return path.read_bytes(), [str(conflict) for conflict in conflicts]


result = dict(build_root=str(build_root), languages={})
english_blobs = {}  # Git blob names of the English occurrence files, all languages
english_by_doc = {}  # document: {blob name of its English file in some language}
with tempfile.TemporaryDirectory() as folder:
    for language in languages:
        package = build_root / language / 'repeatable.pkl.gz'
        with gzip.open(package, 'rb') as stream:
            by_doc = pickle.load(stream)['records_by_doc']
        started = time.perf_counter()
        encoded = {doc: encode_document(doc, language, records) for doc, records in by_doc.items()}
        encode_ms = (time.perf_counter() - started) * 1000
        started = time.perf_counter()
        decoded = dict(decode_document(english, translation, language) for english, translation in encoded.values())
        decode_ms = (time.perf_counter() - started) * 1000
        po_json = exported(decoded, language, folder, f'{language}-json.po')
        po_package = exported(by_doc, language, folder, f'{language}-package.po')
        for doc, (english, _) in encoded.items():
            english_blobs[blob_name(english)] = len(english)
            english_by_doc.setdefault(doc, set()).add(blob_name(english))
        result['languages'][language] = dict(
            package_bytes=package.stat().st_size,
            documents=len(by_doc), records=sum(map(len, by_doc.values())),
            records_equal=decoded == by_doc, po_equal=po_json == po_package,
            po_bytes=len(po_package[0]), conflicts=len(po_package[1]),
            english_bytes=sum(len(english) for english, _ in encoded.values()),
            translation_bytes=sum(len(translation) for _, translation in encoded.values()),
            largest_translation_bytes=max(len(translation) for _, translation in encoded.values()),
            encode_ms=round(encode_ms, 1), decode_ms=round(decode_ms, 1))
# What Git stores for the English files of every language (one blob per distinct file).
result['english_blobs'] = len(english_blobs)
result['english_blob_bytes'] = sum(english_blobs.values())
# Pages whose English occurrence file differs between languages (each a new divergence to explain).
result['english_differs_by_language'] = sorted(doc for doc, blobs in english_by_doc.items() if len(blobs) > 1)
out.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
print(json.dumps(result, indent=2, sort_keys=True))
ok = all(entry['records_equal'] and entry['po_equal'] for entry in result['languages'].values())
sys.exit(0 if ok else 1)
