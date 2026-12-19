# Find index as JSON in MIHR Git: inventory and design

Owner decision 2026-12-19 01:01 UTC (design notes §I): our own Find index
(`searchindex.pkl.gz`) moves to deterministic UTF-8 JSON in MIHR Git, per
language and document. Sphinx's `searchindex.js`, the environment and the
doctrees stay in their native formats. The pickle is retired only after
equivalent or better function, performance and recovery are shown
(requirement 15). This document is step 1: the inventory (requirement 1),
measurements, and the design to be qualified.

## 1. What exists today

**Record** (`search.searchable_record.SearchableRecord`, a dataclass). One
record per gettext message of the language's catalogue (one per msgid
after `deduplicate_by_msgid`), with every occurrence:
- `msgid`, `msgstr`, `msgctxt`, `semantic_key`, `flags`, `plural_index`,
  `msgid_plural`, `msgstr_plural`;
- `msgid_stripped`, `msgstr_stripped`: tone-stripped copies computed at
  build time so a query never strips record fields;
- parallel lists `locations` (RST path, line), `html_pages` and
  `section_keys`, one entry per occurrence.

**Writers of `build/<lang>/searchindex.pkl.gz`:**

| Writer | When | How |
| --- | --- | --- |
| `index_builder.build_compiled_index` (translated languages) | after the compiler accepts a catalogue, independent of HTML; acknowledged in the compiler receipt (`SEARCH_ACK`, `SEARCH_FINGERPRINT`) | `build_index` → `write_index`: the whole record list, gzip pickle, atomic, `guarded_publish` |
| `search_index_builder` (Sphinx extension, English) | `build-finished` of the English HTML build | records from the doctrees → `write_index` |
| `mihr_english` (English edits on the fast path) | each published English edit | the whole list again → `write_index` (staged with the page) |
| `index_builder._main` | command line | `build_index` |

Every writer serializes the whole index, whatever changed.

**Readers:**

| Reader | Use |
| --- | --- |
| `index_loader.load_index` / `load_index_for` / `prewarm` | unpickle into `LoadedIndex` (cached per language) |
| `livehtml.serving._resident_index` | the resident Find of a published generation (`ResidentIndex`) |
| `serve_docs` | the HTTP server's Find (`load_index_for`, `prewarm`) |
| `livehtml.serving.verified_search_seed` | checks the file's signature against the receipt acknowledgement before using it as a baseline |
| `po_watcher`, `watcher` (l.1105) | only the file's modification time |

`ResidentIndex.updated(changes)` already applies a catalogue change to the
resident records in memory, so a search never reloads the file; the file is
the persistence and the recovery baseline.

## 2. Measurements (Reduced Manual, `build/tests-t2`, 2026-12-19)

| Language | Records | Occurrences | Pages | Records on more than one page | gzip pickle | raw pickle | load |
| --- | --- | --- | --- | --- | --- | --- | --- |
| vi | 4,001 | 4,643 | 57 | 180 | 540 KB | 2.42 MB | 20 ms |
| fr | 3,824 | 4,443 | 56 | 175 | 402 KB | 2.13 MB | 8 ms |
| en | 3,938 | 4,789 | 56 | 177 | 192 KB | 1.21 MB | 7 ms |

(One load each, on an otherwise busy machine: indicative, not
qualification figures.)

## 3. Design (to be qualified)

**Layout (requirement 4).** Per language, one file per document, under the
same per-language environment commit as REPEAT (`find/<k[:2]>/<k>.json`,
`k = sha256(document)`), so a commit names one publication generation of
HTML, environment, REPEAT and Find (requirement 8). Each document file holds
the occurrences on that page; a message on several pages (about 4 % of
records) appears in each page's file with only that page's occurrences.
Loading merges them by message identity (`common.semantic_identity`) into
the same `SearchableRecord` values.

**Shared with REPEAT (requirement 12):** the canonical JSON bytes
(`private_git.canonical_json`), the document-key path scheme, blob
reuse by object id for unchanged documents (`_commit(reused=...)`), the
commit, pin, retention and recovery machinery, and message identity. Not
shared: the record models and their semantics (REPEAT records are
occurrences of allowlisted nodes in a rendered page; Find records are
catalogue messages with their effective text).

**Open points to settle before the codec:**
1. **Record order.** Today the list follows the catalogue's order, and
   search results come in that order. Per-document files do not carry a
   global order. Either store each message's catalogue ordinal, or show
   that the resident index's result order does not depend on it. To be
   measured against the current results, query by query.
2. **Binding to the compiler receipt.** Translated Find is acknowledged in
   the compiler receipt, independent of HTML, and may be published before
   the environment commit of the same generation. The commit that carries
   the Find files must be the one the receipt acknowledges, or the
   acknowledgement must name the Find tree's revision.
3. **English text in translated pages (requirement 6).** The index is
   built from the catalogue; a message with no translation keeps its
   English `msgid` and an empty `msgstr`. Whether Find answers English
   words on such pages is to be tested before the format changes, so the
   finding is fixed or explained separately.
4. **Sphinx's incremental index-entry defect (requirement 10)** is a
   separate fix to `searchindex.js`, not part of this format change.

### Step 2 result: English text in translated pages (open point 3)

Checked on the Reduced Manual's current vi index (`build/tests-t2`):
- The vi catalogue has 48,406 messages, 22 untranslated and 3 fuzzy. An
  untranslated message *is* indexed (msgid, empty msgstr) and Find answers
  its English words (`SearchField.BOTH`): tested with "Julian Eisel, …" on
  `addons/vr_scene_inspection`.
- What Find does not answer is English text that is **not in the
  catalogue**: a paragraph added or edited in English since the catalogue
  was last merged (ENGLISH-RST.md, run22: no vi or fr round answered the
  edit's word), and text the catalogue does not extract. The page shows it
  in English; the catalogue-built index cannot contain it.
- The reverse also holds: a fuzzy entry's msgstr is indexed, but the page
  shows the English msgid (fuzzy entries are not compiled), so Find can
  answer a translation the page does not show.

So the catalogue is not the effective published content (requirement 6).
The page's own doctree is: the translated text Sphinx shows, or the English
text where nothing applies.

**Recommendation.** Build translated Find the way English Find is already
built (`search_index_builder`): per-document records extracted from the
translated doctree at `doctree-read`, kept in the environment like REPEAT's,
with `msgid` the source text and `msgstr` the text shown (empty when the
page shows the English). This gives requirement 6 by construction, and
per-document records make the JSON layout and incremental writes natural
(requirements 4 and 7). MIHR publications would re-extract the published
documents' records, as the REPEAT check already does.

Its consequence: translated Find would be published with the HTML of the
same generation (requirement 8), instead of being acknowledged from the
catalogue before the HTML (`build_compiled_index`, background search). A
catalogue save then shows in Find when its page is published, not earlier.
This reverses an earlier qualified design, so it is put to the owner
before the codec is written.

### Step 2 result: record order (open point 1)

Search results follow the record order, and the result limit (200) cuts
the list, so the order changes *which* hits are returned, not only their
order. Checked on the current vi index: the same records sorted by first
location instead of catalogue order give different hit lists for
"object", "chọn", "select" and "the" (different sets, at 177–200 hits),
and the same set in another order for "mesh" (69 hits).

So the per-document files must carry an order the loader restores:
- **catalogue design:** each message's catalogue ordinal, stored with it;
  an inserted message renumbers the ordinals after it, so a catalogue
  save would rewrite every later document's file. A sparse or
  identity-based ordinal is needed instead.
- **page design (recommended above):** document order (the manual's
  toctree order, then source order within a page), which needs no stored
  ordinal and changes only the edited page's file. It is a deliberate
  change of result order, to be shown to the owner with examples before
  it is adopted.

## 4. Steps

1. Inventory, measurements and design (this document).
2. Settle the open points with tests on the current pickle (result order,
   English words in translated pages).
3. Codec: per-document JSON from `SearchableRecord` lists and back, equal
   records and equal search results on the Reduced Manual.
4. Storage in the environment commit, bound to the receipt, with
   incremental writes of changed documents only.
5. Live runs and measurements (requirement 13), then retire the pickle
   (requirement 15).
