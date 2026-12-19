# REPEAT records as JSON in MIHR Git: inventory and design

Owner decision 2026-12-19 00:51 UTC (design notes §H): replace the REPEAT
package (`repeatable.pkl.gz`, "PKZ") with deterministic UTF-8 JSON in the
MIHR Git repository, keep the PO export derived through `dump_po`, and
retire PKZ only after the consumers are known and equivalent output is
verified. This document is requirement 1 and 12 (inventory), the
measurements for requirement 13, and the design for the rest. Reduced
Manual only.

## 1. What exists today

**Extraction (retained).** `repeatable_builder` (Sphinx extension, translated
HTML builds) extracts allowlisted translatable nodes at `doctree-read` with
`repeatable_extract.extract_repeatable_records`. It keeps them per document
in `env.repeatable_records`, so they persist in Sphinx's
`environment.pickle`. `env-purge-doc` and `env-merge-info` keep them current
for re-read, removed and parallel-read documents. Extraction is already
incremental: only re-read documents are re-extracted.

**Record** (`repeatable_record.RepeatableRecord`, frozen dataclass). It has
`docname`, `source_path`, `source_line`, `node_tagname`, `msgid`, `msgstr`,
`html_page`, `section_id`, `ordinal` and `is_glossary`. Its identity is
`(docname, source_line, node_tagname, ordinal)`.

**Outputs at `build-finished`** (`on_build_finished`). They are written only
when the sha256 fingerprint of all records changed:
- `repeatable.pkl.gz`: the gzip pickle of `{schema_version: 2, language,
  records_by_doc}`;
- `repeatable.po`: the `build_catalog` PO export through `dump_po`;
- `repeatable_mismatch.txt`: the reading-hint QA report;
- `repeatable.fingerprint`.

When any record changes, all of these are written again in full: every
record is pickled and the whole PO is dumped. This is the complete
serialization after an ordinary save that §H forbids.

## 2. Consumers of the PKZ (requirement 12)

| Consumer | Reads PKZ? | Evidence |
| --- | --- | --- |
| Browser reading hints (`theme/js/reading_hints.js`) | No | Reads HTML provenance attributes written at `doctree-resolved`; `tests/repeatable/test_repeatable_serving.py` serves "without QA artefacts" |
| Navigation hints (`reading_hint_metadata.navigation_hints`) | No | Reads `env.repeatable_records` |
| MIHR (`mihr_authoritative`, `mihr_multi_render`, `mihr_english`) | No | Compare re-extracted records with `env.repeatable_records`; `_qa_artifacts` only names the two files as QA outputs |
| LiveHTML, search, serving (`tools/`) | No | No reader of `repeatable.pkl.gz` in `tools/` or `build_files/` |
| Conductor tools | Lists the file | `tests/conductor/cache_inventory.py` (inventory row only) |
| Tests | Yes | `tests/repeatable/test_repeatable_sphinx_build.py`, `test_repeatable_builder.py` (format tests) |
| find-replace (`/Dev/programming/find-replace`) | No | No reference to `repeatable.pkl.gz`, `repeatable.po` or `records_by_doc` in `src/`, `scripts/`, `config/` or its YAML. Its `repeat_well-formed.pkl.gz` is its own cache, already retired (CFG-2d). `scripts/sphinx_repeat_entries_ext.py` is a separate gettext extension writing its own PO |
| Plan document `tests/20260622_141959_…plan.md` | Shows a manual `pickle.load` one-liner | Documentation, not a consumer |

**Conclusion:** no existing consumer requires PKZ. The legacy export can be
retired once the JSON and the derived PO are verified equivalent. The PO
export (`repeatable.po`) is the translators' exchange format and stays.

## 3. Measurements (Reduced Manual, `build/tests-t2/vi`)

| Quantity | Value |
| --- | --- |
| Documents with records | 56 |
| Records | 1,955 |
| Distinct msgids | 1,330 (21 KB of 26 KB msgid text) |
| PKZ size / write (pickle + gzip) | 54 KB / 7.3 ms |
| PKZ load | 5.2 ms |
| PO export size | 225 KB |
| Per-document JSON (records without `docname`), all documents | 333 KB raw, 2.4 ms; largest document 34 KB |

Message text is a small part of a record (`source_path`, `html_page` and
`section_id` dominate). Interning msgids in shared group records would save
about 5 KB of 333 KB here, at the cost of a second record kind that every
change must keep consistent. Git's own compression and delta packing
already store repeated text cheaply (requirement 15). **Decision:**
per-document records without separate message groups.

## 4. Design

**Canonical form (requirement 3).** One JSON document per Sphinx document:

```json
{"doc":"interface/selecting","fields":["source_path","source_line","node_tagname","msgid","msgstr","html_page","section_id","ordinal","is_glossary"],"records":[[...],...],"schema":1}
```

- UTF-8, `ensure_ascii=False`, sorted keys, compact separators.
- Records in `_record_sort_key` order, the order `group_records_by_doc`
  already uses.
- The same records always give the same bytes, so an unchanged document
  reuses its Git blob (requirement 6).
- `docname` is the key, not repeated in each record.
- The language is in the manifest, not in each file.

**Storage (requirements 4 and 7).** These live in the existing MIHR
repository, in the language's namespace, on their own ref (`…/repeat`). A
REPEAT commit has:
- `manifest.json`, with the schema, the language, the compiler identity of
  the rendered generation and the environment commit it accompanies, if
  any;
- `documents/<sha256 prefix>/<sha256>.json`, the same path scheme as the
  environment's freshness records.

A commit is made at `build-finished` only for documents whose records
changed, through `fast-import` without `deleteall`:
- changed documents are written (`M`);
- removed documents are deleted (`D`);
- unchanged documents are not touched.

A save that changes no record makes no commit. Retention and compaction
use the existing environment rules: one ref, compacted with the store.

**Restart (requirement 7).** The records Sphinx uses stay in its
environment (Sphinx's pickle remains authoritative). At startup the REPEAT
head is verified against the environment's records once. A mismatch, such
as a crash between the build and the REPEAT commit, writes the changed
documents again; it never blocks serving. An interrupted commit leaves the
previous head, because the ref is moved last.

**PO export (requirement 9).** `repeatable.po` is generated from the
canonical records with the existing `build_catalog` and `dump_po`. In
LiveHTML it is generated when requested and at shutdown, not after every
save. Conventional and Git-disabled builds keep writing it at
`build-finished` as today (requirement 11).

**QA report.** `repeatable_mismatch.txt` is unchanged.

**Git disabled (requirement 11).** No JSON in Git. The records persist in
the environment as today, and the PO export and QA report are written as
today. The PKZ is not written once retired.

**Markers (requirement 10).** REPEAT markers are not translations. Records
are never written into a translator's PO.

## 5. Steps and acceptance

1. **Codec.** Canonical JSON encode and decode, with tests:
   - round-trips equal to the records;
   - byte determinism;
   - a PO export from JSON equal to the PO export from the records.
2. **Store.** The REPEAT ref in the MIHR repository, with incremental
   commits for changed and removed documents only. Tests cover:
   - additions;
   - removals;
   - changed translations;
   - changed English messages;
   - shared occurrences;
   - deleted documents;
   - an interrupted commit;
   - restart verification.
3. **Wire.** `on_build_finished` commits the changed documents in Git mode,
   and the PO export follows the rule above. Measure serialization, Git
   storage, update cost, memory and save-to-visible latency against today
   (requirement 13).
4. **Qualify, then retire the PKZ write.** The format tests move to JSON,
   and `cache_inventory` and `_qa_artifacts` are updated.

Each step is committed and tested separately.

## 6. Progress

- **Step 1 (codec):** `build_files/extensions/repeatable_json.py`, with
  `tests/repeatable/test_repeatable_json.py` (11 tests). The tests cover:
  - round-trip;
  - canonical UTF-8 bytes;
  - the package's record order;
  - a PO export equal to the one from the records;
  - refusal of a foreign record, a wrong schema, wrong fields, a wrong
    type and a wrong order;
  - a changed translation changing only its own document.

  Measured on the Reduced Manual's vi and fr packages (56 documents, 1,955
  records each): decoding gives records equal to the package, and the
  catalogue built from them equals the one built from the package. The vi
  documents are 343 KB, encoded in 2.1 ms and decoded in 6.9 ms; the fr
  documents are 285 KB, encoded in 1.9 ms and decoded in 6.7 ms.
