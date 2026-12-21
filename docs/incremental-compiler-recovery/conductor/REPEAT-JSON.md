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

**Outputs at `build-finished`** before step 4 (`on_build_finished`). They
were written only when the sha256 fingerprint of all records changed:
- `repeatable.pkl.gz`: the gzip pickle of `{schema_version: 2, language,
  records_by_doc}`;
- `repeatable.po`: the `build_catalog` PO export through `dump_po`;
- `repeatable_mismatch.txt`: the reading-hint QA report;
- `repeatable.fingerprint`.

When any record changes, all of these were written again in full: every
record pickled and the whole PO dumped. This is the complete
serialization after an ordinary save that §H forbids. Step 4 removed the
pickle and the fingerprint (§6).

## 2. Consumers of the PKZ (requirement 12)

| Consumer | Reads PKZ? | Evidence |
| --- | --- | --- |
| Browser reading hints (`theme/js/reading_hints.js`) | No | Since CP8 C4p-2 it reads the derived `reading_hints.json` (C4p-1b, `repeatable_json.encode_reading_hints` from `env.repeatable_records`), and only when the client configuration enables pills (`get_config` / `manual_config.json`). Until C4p-3 it read HTML provenance attributes written at doctree read and `doctree-resolved`; that server-side marking is retired (see below) |
| Navigation hints (retired in CP8 C4p-3) | — | `reading_hint_metadata.navigation_hints` read `env.repeatable_records`; the module, its navigation cache and its translator subclass were retired in 4f1512040. Navigation labels are now `toc` entries of `reading_hints.json`, pilled in the browser |
| MIHR (`mihr_authoritative`, `mihr_multi_render`, `mihr_english`) | No | Compare re-extracted records with `env.repeatable_records`; `qa_artifacts` (then `_qa_artifacts`) only named the two files as QA outputs |
| LiveHTML, search, serving (`tools/`) | No | No reader of `repeatable.pkl.gz` in `tools/` or `build_files/` |
| Conductor tools | Lists the file | `tests/conductor/cache_inventory.py` (inventory row only) |
| Tests | Yes | `tests/repeatable/test_repeatable_sphinx_build.py`, `test_repeatable_builder.py` (format tests) |
| find-replace (`/Dev/programming/find-replace`) | No | No reference to `repeatable.pkl.gz` or `records_by_doc`. Its `repeat_well-formed.pkl.gz` is its own cache, already retired (CFG-2d). `scripts/sphinx_repeat_entries_ext.py` is a separate gettext extension writing its own PO |
| find-replace REPEAT workflow (`scripts/repeat_untranslated_tool.py`) | Reads the **PO export** | Re-checked 2026-12-19 (owner CP7 §1): it reads `output_files/repeat_0000.po`, a copy of this project's `repeatable.po` (same `#. repeatable-node: <tag>` comments, `../../manual/...` locations, Babel header; 12,338 messages, 2026-09-03). It loads it with Babel and keys each entry on `(msgid, msgctxt)`. The PO export is therefore a demonstrated external consumer and keeps its format; the PKZ is not |
| Plan document `tests/20260622_141959_…plan.md` | Shows a manual `pickle.load` one-liner | Documentation, not a consumer |

**Conclusion:** no existing consumer requires PKZ. The PO export has one
demonstrated external consumer (find-replace's REPEAT workflow), so its
format is a compatibility contract: one entry per message, the
`repeatable-node:` auto comment, `../../`-relative locations, unwrapped,
written through `dump_po`. The `# REPEAT revision:` translator comment added
in step 5 sits in the header comment, which Babel keeps as the catalogue's
header comment and the find-replace reader ignores. The legacy export can be
retired once the JSON and the derived PO are verified equivalent. The PO
export (`repeatable.po`) is the translators' exchange format and stays.

### Untranslated list from gettext (`GEN_REPEAT`, owner 2026-12-21)

`GEN_REPEAT=1 make gettext` also writes the PO export with every msgstr
empty, as `<build root>/gettext/repeatable.po`, for a separate batch
translation. Nothing is translated during the build.

- Owner: `repeatable_builder.write_repeatable_template`, through the same
  extraction and `_write_artifacts` as the translated export. The records come
  from the doctrees Sphinx saved, so the environment gains nothing, and the
  file names no REPEAT revision.
- Configuration: the Makefile's `gettext` target alone reads `GEN_REPEAT` and
  passes the Sphinx tag `gen_repeat`; `conf.py` turns it into
  `is_repeatable_template`. Default off (`0` is off); permanent. HTML builds
  ignore it.
- Tests: `tests/repeatable/test_repeatable_sphinx_build.py`, last section.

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

The tie-break cannot split the English file (review of 980247ac, point 4).
Two occurrences of one message on one line, with the same tag, have equal
English rows except their ids, and the ids are 0 and 1 whichever comes
first. A language that orders them the other way writes the same English
file; only the ordinals in its translation file differ. A test shows it.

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
- Extraction records the English label "Todo" as the msgid
  (`repeatable_extract._generated_label`, for `sphinx.ext.todo.todo_node`).
- Its msgstr is the text the page shows (review of 980247ac, point 2): fr
  "À faire", Sphinx's own localization; vi "Todo [Việc cần làm]", the
  project catalogue's translation where Sphinx has none. The fr export so
  lists the label as translated, as the page shows it. An empty msgstr
  would invite a translation the page could never show, since Sphinx
  translates the label from its own catalogue.
- The field labels the Python domain writes in an object description
  (`:arg:` gives "Parameters", "Tham số" in vi) follow the same rule. They
  are recognised by the domain's own `PyFunction.doc_field_types` labels.
  Only `render/cycles/osl/index.rst` has them, so `env_version` is
  unchanged: a cached environment shows the English msgid once that page
  is read again.
- **Upgrade note:** `env_version` 4 (and 5, for the shown text) makes Sphinx re-read every document
  once per language after the upgrade (a full native build), and a Git pin
  recorded before it is refused by `BuildEnvironment.setup`, so the first
  save renders natively. Expect one full rebuild per language; nothing has
  to be removed by hand.
- **Upgrade note, env_version 6 (CP8 C4p-3, 4f1512040):** environments of
  version 5 and older can hold the retired reading-hint marker inlines, so
  `repeatable_builder` reports env_version 6. Measured in C4p-4 on the
  Reduced Manual (evidence `cp8-analysis/c4/c4p4/`): every language re-reads
  56 of 56 documents once (one-shot build ≈ 12 s for en, vi and fr; a
  LiveHTML start of 16.2–16.8 s, which is 12.4–13.0 s longer than the
  3.81 s warm restart and 9.3–9.9 s longer than the other measured
  restart, 6.92 s; n = 1 per case), in both directions (upgrade and
  rollback). Older receipt pins stay in environment Git; the
  prewarmed and English renderers refuse them at start
  (`BuildEnvironmentError`), and native recovery materializes them and lets
  Sphinx discard them. LiveHTML startup deletes no pin (owner 2026-12-19
  23:25; the former 64-pin window and its count-based deletion were removed
  in CP8 C5 L1): it packs loose refs with Git's `pack-refs` and removes
  temporary pack files; it repacks only once the pack count reaches its
  threshold (`RETENTION_PACKS`) or temporary pack files are left. Storage is
  not bounded: every pinned commit and its history stay stored.
  **Recovery seed not used (C4p-4b, corrected in C4p-4c after review-c4p4
  S1–S3):** a generation still pending when LiveHTML first starts on the new
  version, over an older receipt pin, used to fail its durable render (a
  fresh environment cannot prove MIHR document state) and stop the start.
  Now, whenever Sphinx does not use the environment native recovery
  materialized, for any reason (an older environment version, a moved source
  directory, an unpickling error, the recovery guard refusing a pickle that
  is no longer the verified one, a missing file), the render stops before
  reading anything (`render_acknowledgement.stop_if_seed_discarded`) and
  `run_sphinx` runs the fresh native build that `prepare_native` selects for
  an unusable pin: `-E -a`, every page, without filenames, the durable proof,
  tracked documents or source events; the generation is then acknowledged
  natively. Its log line names the reason
  (`MIHR Git environment of <lang> not used (<reason>); rendering a fresh
  native build`), recorded by `environment_authority.guard_sphinx`: either
  "Sphinx discarded it: <error>" or "the native recovery guard refused it".
  A valid seed keeps its durable MIHR recovery. The integrity checks of the
  seed (`verify_authoritative`, `materialize`, the guard) are unchanged.
  Tests: `tests/translations/test_mihr_older_env_version_pins.py` (every page
  compared byte for byte with an independent `-E -a` build, including a
  targeted render's untargeted pages, for the discarded and the valid seed).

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
  - pins and startup maintenance (`EnvironmentGit.retain`: no pin deleted,
    refs packed, packs rewritten), compaction, history set-aside and
    repair, locks and staging refs are the environment's;
  - REPEAT has no ref, staging-ref namespace or retention of its own.
- **MIHR commits** (`update`, `commit_authoritative`) build on their parent
  without `deleteall`. Each writes the REPEAT files of the pages it
  publishes, from the records MIHR checked against the doctree it
  published, and carries the others' files unchanged.

**Why a bootstrap may reuse files by freshness (review of 980247ac,
point 1).** A bootstrap reuses a page's REPEAT files when its freshness
record equals the parent's. Those files were written by the last commit
that wrote that freshness record: a native bootstrap (encoded from the
environment it read) or a MIHR commit. Every MIHR path asks one shared
check, `mihr_authoritative.repeat_unchanged`, which re-extracts the page's
records from the doctree it publishes and refuses the render (native
Sphinx renders it) if they differ from the environment's. The commit then
takes its records from `verified_repeat`, which refuses a page published
without that check. So the files beside a freshness record always come
from a native read or a checked publication.

The reviewer proposed encoding every page at each bootstrap and comparing
blobs (about 0.3–0.6 s on the Full Manual). That is not done: it costs
work proportional to the Manual on every save, against the owner's rule
that work is proportional to the change, and it would catch only what the
guard above already refuses at commit time, at a cost of the changed pages
alone. Tests:
- `test_mihr_authoritative_native` (single page), `test_mihr_multidoc_native`
  (multi-page) and `test_mihr_english_translated` (English) each make native
  Sphinx extract different records and assert MIHR refuses and native
  renders. Each fails with the comparison removed (negative control).
- The whole single-page suite runs a second time with the extension loaded.
- `test_environment_git_repeat`: a MIHR commit writes its pages' records and
  a later bootstrap reuses them; the negative control, a commit without
  them, leaves stale files a bootstrap would reuse.
- `test_mihr_verified_repeat`: a page published without the check cannot be
  committed.

Found by the English test: an English edit that adds a line moves every
later node down in native Sphinx, but MIHR left them at their old lines in
the published doctree. The REPEAT check, run on that doctree, then found
the records unchanged and published, with lines that differed from
native's. `mihr_english._shift_following_lines` now numbers the later
nodes as Sphinx does, and a test compares every node's line with a native
build.

**Trade-off (review of 36cc17ef, point 2).** With the lines right, an
English edit that adds or removes lines changes the `source_line` of every
REPEAT record below it on that page, so MIHR refuses it and native Sphinx
renders the page. Only a re-wrap that keeps the paragraph's line count, or
an edit with no REPEAT record below it, stays on the fast path. A record
with a wrong line would point the PO export and the JSON at the wrong
source line, so correctness is kept at the cost of those edits going
native.

**Each check is used once (review of 36cc17ef, point 1).** `verified_repeat`
removes the records it hands to a commit, so a second commit in the same
process cannot reuse a check made for an earlier publication.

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
authoritative catalogue. It is rewritten only when the build changed the
record store (a document re-read, purged, merged from a worker, or a
removed document pruned) or when it is missing. A build that changed the
records and failed, or runs with `is_check_repeatable` off, removes it, so
a catalogue never describes records the environment no longer holds.

**QA report.** `repeatable_mismatch.txt` is unchanged.

**Git disabled (requirement 11).** No JSON is written. The records persist in
the environment, and the PO export and QA report are written as above.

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
   latency against today (requirement 13). (Run 43, LEDGER P104.)
4. **Retire the PKZ.** Owner instruction 2026-12-19 03:21 UTC: remove every
   PKZ writer, reader and fingerprinting path, the cache-inventory and
   QA-artifact references, and the format tests. Leave no dead code, and
   list everything removed for the independent review. (Done; the list is
   in §6.)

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
- **Step 4 (PKZ retired).** Removed:
  - `repeatable_builder`: the pickle write in `_write_artifacts`;
    `_records_fingerprint`, `_fingerprint_path`, `_artifacts_match`,
    `_write_fingerprint` and the `hashlib` import; the
    `repeatable_pickle_filename` config value; the imports of
    `write_gzip_pickle`, `build_envelope`, `CONF_REPEATABLE_PICKLE_FILENAME`,
    `REPEATABLE_FINGERPRINT_FILENAME`, `REPEATABLE_PICKLE_FILENAME`.
    Replaced by the change tracking described under "PO export" (§4).
  - `repeatable_extract.build_envelope` and its imports
    (`PickleEnvelopeKey`, `REPEATABLE_SCHEMA_VERSION`).
  - `_doctree_extract.write_gzip_pickle` (no other user) and its `gzip`,
    `pickle` and `TEMP_SUFFIX` imports.
  - `common.constants`: `REPEATABLE_PICKLE_FILENAME`,
    `REPEATABLE_SCHEMA_VERSION`, `REPEATABLE_FINGERPRINT_FILENAME`,
    `CONF_REPEATABLE_PICKLE_FILENAME`, `PickleEnvelopeKey`, and the
    comments naming `repeatable.{po,pkl.gz}`.
  - `manual/conf.py`: `repeatable_pickle_filename` and its comments.
  - `common.build_config`: the `repeatable_pickle_filename` entry in
    `post_build_projection` and in the Sphinx overrides, and its import.
  - `mihr_authoritative._qa_artifacts` names only `repeatable.po` and is
    public (`qa_artifacts`), as `mihr_multi_proof` uses it.
  - `tests/conductor/cache_inventory.py`: the "REPEAT pickle" row.
  - `tests/translations/test_durability.py`: the `write_gzip_pickle`
    entry; the catalogue entries describe the new write.
  - Tests: `test_build_envelope_schema_and_language` and
    `test_gzip_pickle_round_trip` (`test_repeatable_builder.py`);
    `test_vi_build_writes_both_artifacts`,
    `test_unchanged_repeatable_exports_keep_their_file_identity`,
    `test_vi_pickle_round_trips_records` and
    `test_vi_pickle_flags_glossary_records`
    (`test_repeatable_sphinx_build.py`). The JSON and generated-title tests
    read `env.repeatable_records` instead of the pickle.
  - `reviewer-pack/scripts/repeat-json-roundtrip.py` reads the records from
    `environment.pickle`; on `build/tests-t2` vi and fr are equal, PO
    byte-equal, 56 shared English blobs.

  Added tests (`test_repeatable_sphinx_build.py`): only the catalogue is
  written; a build that reads nothing keeps it (same inode and time); a
  build that changes records rewrites it; a missing one is written again; a
  failed build, or one with `is_check_repeatable` off, that changed the
  records removes it, and the next build writes it.

  Not changed: the benchmark scripts hash `repeatable*` by glob, which now
  matches the catalogue and QA report only. The plan document
  `tests/20260622_…plan.md` is historical.

  **Upgrade note:** build roots made before this change keep their old
  `repeatable.pkl.gz` and `repeatable.fingerprint` files. Nothing reads or
  writes them; they may be deleted by hand. No code removes them, so no
  transitional code remains.

### Step 5: `repeatable.po` bound to its REPEAT revision (owner design, 2026-12-19 04:20)

Three operations, each only when needed: records are extracted when a
document is read; stored as JSON in MIHR Git when they change; and
`repeatable.po` is generated when it is missing, damaged or does not
correspond to the current records.

- Sphinx's environment (the authoritative record store, pickled by Sphinx and
  carried by each MIHR environment commit) holds a REPEAT revision token,
  `repeatable_revision`. `env-updated`, before Sphinx pickles the
  environment, settles the build's record changes and gives them a new token
  only when a document's records differ from the ones it had, a document with
  records was removed, or one was pruned. Pruning moved from `build-finished`
  to `env-updated`, so it is saved too.
- `repeatable.po` names the token in its header (`# REPEAT revision: …`).
  `build-finished` regenerates it from the stored records, without reading any
  source, whenever the header does not name the environment's token, and only
  then. The reasons are logged as a `PoRewrite` flag (records changed,
  missing, stale).
- This needs no local flag, timestamp or test of the file's existence, and no
  whole-inventory fingerprint. Git-disabled builds work the same way, since
  the token lives in the environment both lanes keep.
- An environment from before tokens gets one. If nothing was read, the
  root document is asked for, so Sphinx saves the environment once.
- With each token the environment keeps its time, `repeatable_revision_time`
  (seconds since the epoch, a plain float; CP8 C2d, 2026-12-19). The
  catalogue's `POT-Creation-Date` is that time in UTC, not the time of writing,
  so a catalogue regenerated from the same records has the same bytes as the
  one first written for them. Before this, Babel stamped the current minute and
  a regeneration in a later minute differed (an intermittent test failure).
  An environment with a token but no time (written before C2d) gets a new
  revision once, so its catalogue is rewritten once with a fixed date and kept
  after that. Babel and the find-replace reader read the header date as before.
- The catalogue is written last and atomically through `common.po_catalog`.
  It is not flushed: a lost write leaves a catalogue without the current
  token, and the next build regenerates it (owner 00:54 §B).
- Tests (`tests/repeatable/test_repeatable_revision.py`) run each build in its
  own process and kill it with `os._exit`:
  - Crash points: before the environment is pickled, after it, before the
    atomic replace, and after the replace. A normal build then leaves a
    catalogue equal to the records, and the build after that keeps it.
  - A deleted catalogue, a header with no token, a header with another token,
    and bytes that are not text are each regenerated, with the environment
    untouched (nothing re-read).
  - A rolled-back environment regenerates the catalogue.
  - A re-read with the same records, and a restart, keep the catalogue and
    the token.
  - Negative control: trusting the existing file leaves a stale catalogue.
    Six of these tests fail on the previous code.
  - These are process-kill tests, not power-loss proof.

