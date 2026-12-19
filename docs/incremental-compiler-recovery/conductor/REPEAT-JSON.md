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

The first design (6933a071) stored every record in each language's file.
The independent review of 2026-12-19 found that it missed two requirements:

- English was duplicated per language: each language repeated every
  English message and location, 343 KB for vi and 285 KB for fr.
- Identities were unstable: a record was identified by its line and its
  traversal position, so inserting one paragraph renumbered every later
  record.

§4 is the corrected design.

## 4. Design (revised after the review)

**Two files per document (requirements 3 and 5).**

- **English occurrence file**, independent of the language:
  ```json
  {"doc":"interface/selecting","fields":["id","source_path","source_line","node_tagname","msgid","page","section_id","ordinal","is_glossary"],"records":[[...],...],"schema":1}
  ```
  `page` is `html_page` without its `/<lang>/` prefix.
- **Translation file**, per language:
  ```json
  {"doc":"interface/selecting","language":"vi","msgstr":{"<id>":"<translation>",...},"schema":1}
  ```

**Stable occurrence ids (requirement 2).** An id is the first 16 hex digits
of the SHA-1 of `[document, message identity, n]`:
- the message identity is `common.semantic_identity.message_key`;
- `n` counts the earlier occurrences of the same message in the document.

This is the occurrence scheme of `mihr_markers.Occurrence` without the
language. Inserting or moving a paragraph changes no other occurrence's id.
Line numbers and traversal ordinals are data (the English file changes when
they shift), but the translation files keep their bytes. A duplicate id in a
document is refused.

**English stored once (requirement 15).** Each language has its own ref and
tree. The English file of a document has the same bytes in every language
whose build extracted the same occurrences, so all the trees name **one Git
blob**: Git's content addressing stores the English text once, with no
second format and no shared ref that languages would have to take turns on.

The Reduced Manual has 56 documents and 58 distinct English blobs over vi
and fr. Two pages differ because Sphinx generates a title in the target
language: `.. todo::` gives the message "Todo" in vi and "À faire" in fr.
Those pages keep a blob per language, so nothing is lost and no language
overwrites another.

**Canonical bytes.**
- UTF-8, `ensure_ascii=False`, sorted keys, compact separators.
- Records in `repeatable_extract.record_sort_key` order. This is now public
  and shared, not duplicated.
- Decoding refuses anything that does not re-encode to the same bytes:
  - a wrong schema or wrong fields;
  - a wrong type or a wrong order;
  - a missing or extra translation;
  - a translation file of another language.

**Storage (requirements 4 and 7).** `tools/translations/repeat_git.py`,
in the existing MIHR repository, on ref `refs/repeat/<build>/<lang>`. The
tree holds:
- `manifest.json`, with the schema, build and language;
- `english/<k[:2]>/<k>.json`;
- `translations/<k[:2]>/<k>.json`;

where `k` is the sha256 of the document name, the environment's
freshness-record path scheme.

An update compares Git blob names computed in Python. It writes only the
changed files (`fast-import`, `M`) and deletes the files of removed
documents (`D`). An update that changes nothing makes no commit. The ref
moves last, by compare-and-swap, after the pack directory is synced. The
staging refs of a killed writer are removed by the next update.

What a change touches:
- an English edit touches the English file only, plus a translation file
  where a message was added or removed;
- a PO save touches only that language's translation files.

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

- **Step 1 (codec), revised:** `build_files/extensions/repeatable_json.py`,
  with `tests/repeatable/test_repeatable_json.py` (18 tests). The tests
  cover:
  - round-trip to the same records;
  - canonical UTF-8 bytes, and an English file with no language in it;
  - a PO export equal to the one from the records;
  - languages sharing the English file;
  - an inserted paragraph keeping every other translation entry;
  - one id per occurrence of a repeated message;
  - refusals: a record of another document, a page of another language,
    and seven kinds of damage;
  - the package's order.
- **Equivalence on the Reduced Manual**, committed and repeatable:
  `reviewer-pack/scripts/repeat-json-roundtrip.py`, with output in
  `reviewer-pack/data/repeat-json-roundtrip/tests-t2.json`.
  - vi and fr: 56 documents and 1,955 records each.
  - The records decoded from JSON equal the package's records, and the PO
    export built from them is byte-equal to the PO export from the package.
  - English: 58 blobs, 321 KB, shared by both languages.
  - Translation files: vi 121 KB and fr 63 KB.
  - Before the revision, each language's files were 343 KB and 285 KB.
  - Encoding takes 6 ms and decoding 11 ms per language.
- **Step 2 (store):** `tools/translations/repeat_git.py`, with
  `tests/translations/test_repeat_git.py` (13 tests). The tests cover:
  - the first update and its manifest;
  - no commit when nothing changed;
  - one blob for the same English file in two languages;
  - a language-specific English file overwriting no other language;
  - a changed translation writing its translation file only;
  - a changed English message writing its English file only;
  - added and deleted documents;
  - a document without its translation file, refused;
  - a new process reading the same files;
  - Git object names;
  - a process killed before the ref moves (the head is kept, and the
    staging ref is cleaned by the next update);
  - another manifest, refused;
  - invalid names, refused.
- **Owner instruction (2026-12-19 03:21 UTC), via the coordinator:** once
  JSON persistence is qualified, remove all code that manages the PKZ:
  - its writer, reader and fingerprinting path;
  - its cache-inventory and QA-artifact references;
  - the format-specific tests.

  Then list everything removed for the independent review.
