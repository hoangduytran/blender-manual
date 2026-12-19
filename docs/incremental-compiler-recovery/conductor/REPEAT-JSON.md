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

## 4. Design (revised after two reviews)

The first design (6933a071) was revised twice, after independent reviews:

- **13f5c36f**: English stored once, stable ids, and a separate per-language
  REPEAT ref.
- **This revision**:
  - the separate ref is gone, and the files live inside each environment
    commit;
  - generated titles keep their English message;
  - ids and English rows are in source order, the same in every language.

**Two files per document (requirements 3 and 5).**

- **English occurrence file**, independent of the language:
  ```json
  {"doc":"interface/selecting","fields":["id","source_path","source_line","node_tagname","msgid","page","section_id","is_glossary"],"records":[[...],...],"schema":1}
  ```
  `page` is `html_page` without its `/<lang>/` prefix. Rows are in source
  order: file, line, tag, message.
- **Translation file**, per language:
  ```json
  {"doc":"interface/selecting","language":"vi","msgstr":{"<id>":"<translation>",...},"ordinal":{"<id>":3,...},"schema":1}
  ```
  The traversal `ordinal` is per language. A `:sorted:` glossary orders its
  terms by their translation, so the traversal differs between languages.
  The Reduced Manual's glossary showed this.

**Stable occurrence ids (requirement 2).** An id is the first 16 hex digits
of the SHA-1 of `[document, message identity, n]`:
- the message identity is `common.semantic_identity.message_key`;
- `n` counts the earlier occurrences of the same message in **source order**
  (file, then line, then the ordinal as a tie-break).

This is the occurrence scheme of `mihr_markers.Occurrence` without the
language, counted in an order that every language shares:
- The traversal order cannot be used: it differs in sorted glossaries.
- The line alone cannot be used either: the lines of an included file
  interleave by number with the including page's lines, so an edit of the
  included file could swap two occurrences. The file comes first in the
  order.

Inserting or moving a paragraph changes no other occurrence's id. A
duplicate id or ordinal in a document is refused.

**Generated titles keep their English message.** `.. todo::` gets its title
from Sphinx in the target language. Its text in fr is "À faire", which is
not a source message.
- Extraction now records the English label "Todo" as the msgid
  (`repeatable_extract._english_msgid`, for `sphinx.ext.todo.todo_node`).
- fr then has msgid "Todo" with an empty msgstr (Sphinx's own label, not a
  catalogue translation). vi keeps its catalogue translation.
- `env_version` 4 re-extracts cached records.

**English stored once (requirement 15).** The English file of a document has
the same bytes in every language, so the languages' environment commits name
**one Git blob** for it: Git's content addressing stores the English text
once, with no second format. On the Reduced Manual (fresh build
`build/repeat-check`): 56 documents give 56 English blobs (286 KB), shared by
vi and fr. The comparison script lists any page whose English differs by
language; there are none.

**Canonical bytes.**
- UTF-8, `ensure_ascii=False`, sorted keys, compact separators.
- Decoding returns records in `repeatable_extract.record_sort_key` order,
  the package's order. `record_sort_key` is public and shared, not
  duplicated.
- Decoding refuses anything that does not re-encode to the same bytes:
  - a wrong schema or wrong fields;
  - a wrong type or a wrong order;
  - a missing or extra translation or ordinal;
  - a translation file of another language.

**Storage: inside each environment commit (requirements 4 and 7).**
`EnvironmentGit.bootstrap`, which records every complete native render,
writes the files into the same commit as the environment (`baseline.pickle`)
and the freshness records:
- `repeat/manifest.json`, the codec schema;
- `repeat/english/<k[:2]>/<k>.json`;
- `repeat/translations/<k[:2]>/<k>.json`.

Here `k` is the sha256 of the document name, the same path scheme as the
freshness records.

Why inside the commit, and not a separate ref (review of 13f5c36f, point 1):

- **Generation binding.** The files describe exactly the environment beside
  them. The receipt and completed pins that name the commit name its REPEAT
  state too. Recovering an older pin gives that generation's REPEAT files,
  and an edit-pin base fallback gives the base's.
  - A separate ref could drift from the environment after a crash, a failed
    update, a recovery or a fresh rebuild, and look current.
  - A test reads an earlier commit after a later one and gets the earlier
    records: the negative control for a stale generation.
- **Reuse of everything else:**
  - retention (pins and `_retire_pins`), compaction, history set-aside and
    repair, locks and staging refs are the environment's;
  - REPEAT has no ref, staging-ref namespace or retention of its own.
- **MIHR commits** (`update`, `commit_authoritative`) build on their parent
  without `deleteall`, so they carry the REPEAT files unchanged. That is
  right because MIHR refuses any render that would change the REPEAT records
  (`mihr_authoritative`, `mihr_multi_render`, `mihr_english._check_repeat`).

**Incremental (requirement 6).** A bootstrap encodes only the documents
re-read since its parent commit: those whose freshness record (read time)
differs, whose REPEAT files the parent lacks, or all of them when the codec
schema changed. Every other document keeps its parent's blobs, which
fast-import names by object id, so nothing is encoded or read. A document
that no longer exists, or has no records, has no files. English, which has
no records, writes none.

On the Reduced Manual, the first bootstrap encodes 56 documents in 13 ms
(vi) and 7 ms (fr). Reading the commit back gives records equal to the
package.

**Restart (requirement 7).** The records Sphinx uses stay in its environment;
Sphinx's pickle stays authoritative. `EnvironmentGit.repeat_records(revision)`
reads and verifies a commit's REPEAT files. It refuses a document missing
either file, a file under another document's key, and non-canonical bytes.

**PO export (requirement 9).** `repeatable.po` is generated from the records
with the existing `build_catalog` and `dump_po`. It is never a second
authoritative catalogue.

**QA report.** `repeatable_mismatch.txt` is unchanged.

**Git disabled (requirement 11).** No JSON is written. The records persist in
the environment as today, and the PO export and QA report are written as
today.

**Markers (requirement 10).** REPEAT markers are not translations. Records
are never written into a translator's PO.

## 5. Steps and acceptance

1. **Codec.** Encode and decode canonically, round-trip, keep bytes
   deterministic, and give a PO export equal to the package's. (Done.)
2. **Storage in the environment commit.** Tests cover:
   - a generation's records;
   - incremental encoding;
   - an earlier commit keeping its records;
   - MIHR updates carrying the files;
   - deleted documents;
   - English shared across languages;
   - English writing no files;
   - a schema change;
   - refusals.

   (Done.)
3. **Live.** Run the Reduced Manual LiveHTML harness in the Git lanes and
   measure serialization, Git storage, update cost and save-to-visible
   latency against today (requirement 13).
4. **Retire the PKZ.** Owner instruction 2026-12-19 03:21 UTC: remove every
   PKZ writer, reader and fingerprinting path, the cache-inventory and
   QA-artifact references, and the format tests. Leave no dead code, and
   list everything removed for the independent review.

## 6. Progress

- **Step 1 (codec):** `build_files/extensions/repeatable_json.py`, with
  `tests/repeatable/test_repeatable_json.py` (20 tests). The tests cover:
  - round-trip;
  - canonical bytes, and an English file with no language in it;
  - a PO export equal to the package's;
  - languages sharing the English file;
  - an inserted paragraph keeping every other translation entry;
  - one id per occurrence of a repeated message;
  - an edit of an included file keeping every id;
  - a sorted glossary keeping the English file the same in every language;
  - refusals: a duplicate ordinal, a record of another document, a page of
    another language, and seven kinds of damage;
  - the package's order.
- **Generated titles:** `tests/repeatable/test_repeatable_generated_titles.py`.
  The test builds vi and fr with a `.. todo::`, and fails without the
  extraction fix.
- **Equivalence**, committed and repeatable:
  `reviewer-pack/scripts/repeat-json-roundtrip.py`.
  - `data/repeat-json-roundtrip/repeat-check.json` is a fresh Reduced Manual
    build with the current extraction:
    - vi and fr have 56 documents and 1,955 records each;
    - the records are equal and the PO export is byte-equal;
    - 56 English blobs (286 KB) are shared by both languages;
    - the translation files are vi 164 KB and fr 106 KB.
  - `tests-t2.json` is the older build, before the generated-title fix. It
    shows `addons/ui_translations` differing by language.
- **Step 2 (storage in the environment commit):** `EnvironmentGit._repeat_files`
  and `EnvironmentGit.repeat_records`, with
  `tests/translations/test_environment_git_repeat.py` (8 tests).
  - On the Reduced Manual, a bootstrap of the fresh build's environment
    reads back records equal to the package.
  - The separate store of 13f5c36f (`repeat_git.py` and its tests) is
    removed.
