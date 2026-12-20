# CP-3 investigation: generic marker-based rendering and replacement

Date: 2026-12-17. Requested by Hoang ("mark what has changed, rather than teach
MIHR how every possible document structure works"), extended with server-side
HTML parsing (html.parser, lxml.html, hybrid byte ranges), a permanent
marker-identity requirement, and change detection for saves of any size. (The original wording, "Selection/Page/All", was withdrawn by the owner on 2026-12-18 at 18:59 UTC.)

Status: **mechanism verified, prototype qualified at unit, fixture, Reduced
Manual and Full Manual scale; not yet integrated into the live MIHR path.**
The qualified fragment implementation (CP-3 steps 1–6, `4b5eed461`) is kept
unchanged until the marker path has been demonstrated and compared live.

## 1. First question: can Sphinx carry a marker without being modified?

Yes. Sphinx renders a page by creating the builder's translator
(`builder.create_translator`) and walking the doctree (`write_doc`). Every
element-opening tag goes through the translator's `starttag(node, tagname,
**attributes)`, which writes any extra keyword attribute.

`tools/translations/mihr_markers.py: marking(builder, marks)` wraps
`create_translator` for one render only; the wrapped `starttag` adds
`data-mihr-id="<token>"` to the **first** tag written for a marked node.

- Sphinx and docutils are not modified; nothing is stored on the doctree node
  (a node attribute could change rendering decisions); existing `id`, `class`,
  anchors and cross-references are untouched (separate attribute).
- The marker exists only in the string produced by that render. Published HTML
  never contains it (`assert_unmarked` guards publication).
- `extract()` removes the markers exactly (the attribute text is MIHR's own)
  and returns, per token, the complete element Sphinx wrote, in the unmarked
  coordinates.
- A node whose visitor writes no tag of its own gets no marker; it is reported
  missing and the caller widens to the nearest marked ancestor.

Finding on the way: **the HTML translator mutates the doctree it renders**
(e.g. `visit_admonition` inserts the admonition title node). Rendering the same
tree twice is not idempotent; every render needs its own copy, which is what
native `write_doc` gets. The prototype therefore always renders a fresh copy.

## 2. Evidence

All evidence under `/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/cp3/markers/`.

### 2.1 Fixture, every structure (`tests/conductor/marker_probe.py`, `fixture/marker-probe.json`)

Two documents: plain paragraph, simple list item, nested list item, figure
caption, admonition paragraph, table cell, heading, paragraph with inline markup
and a reference, a message repeated twice, a second document, a definition
term. For each: (a) native render repeatable, (b) marked render with markers
stripped == native bytes, (c) every marker delimits one element, (d) after
changing every target (including replacing inline markup), splicing the changed
marked elements into the **old native page** == the native render of the
changed tree, byte for byte, (e) no marker in any native output. All true, 20
rounds. Elements found: `<p>`, `<li>`, `<figcaption>`, `<td>`, `<h2>`, `<dt>`.

### 2.2 Whole builds through the project's own pipeline (`tests/conductor/marker_scan.py`)

Conventional build in-process (project conf, tags, managed resources, per-document
`.mo` shards), into owned scratch roots. For every document, just before Sphinx
writes it, the doctree is copied and rendered unmarked and with a marker on every
node that can carry a message (paragraph, title, caption, term, list item, entry,
rubric, field name/body, line, definition, literal/doctest block, image, raw,
admonition, table, figure, section).

| Corpus | Pages | Marked nodes | With own tag | Bad pages | Translated nodes | Own boundary |
|---|---|---|---|---|---|---|
| Reduced vi | 56 | 7,853 | 7,782 | 0 | 4,788 | 4,786 (99.96 %) |
| Reduced fr | 56 | 7,853 | 7,782 | 0 | 4,536 | 4,535 (99.98 %) |
| **Full vi** | **2,451** | 144,938 | 137,478 | **0** | 73,147 | 73,021 (**99.83 %**) |
| **Full fr** | **2,451** | 144,945 | 137,485 | **0** | 66,474 | 66,398 (**99.89 %**) |

"Bad page" = marked-and-stripped body ≠ unmarked body, or unmarked body ≠ the
body Sphinx actually published, or an extraction error. Zero in all four.

Nodes without a tag of their own: 7,300 `compact_paragraph` (toctree
navigation entries, not message boundaries), hidden `todo` boxes, paragraphs
of compact list items (boundary: the `<li>`), math blocks inside containers
(boundary: the container). Translated nodes without their own boundary are only
these; none is lost — each has a marked ancestor.

Token identity (§4) on the Reduced Manual: 15,706 tokens, **0 hash
collisions**, 0 duplicates.

### 2.3 Server-side parsers, measured against Sphinx's marked elements

Same scan, on every native page body (Full Manual, sums over 2,451 pages, one
thread, measured while no other lane ran):

| Method | Result | Time vi / fr (whole manual) |
|---|---|---|
| Sphinx render, unmarked | baseline | 2.02 s / 2.03 s |
| Sphinx render, marked | byte-identical after stripping on 2,451/2,451 pages | 2.25 s / 1.76 s |
| Marker extraction (`extract`) | exact element per token | 0.97 s / 0.68 s |
| `html.parser` with `getpos()` / `get_starttag_text()` | element range == Sphinx's marked element for **137,478/137,478** (vi) and **137,485/137,485** (fr); 0 unmatched tags | 1.60 s / 1.14 s |
| `lxml.html` parse + serialize | **changes bytes on 1,752/2,451 vi and 1,632/2,451 fr bodies**: `<br />`→`<br>`, `<img … />`→`<img …>`, `&quot;`→`"`, `&nbsp;`→U+00A0 | 0.63 s / 0.42 s |
| `lxml` text locator (`tag` + text content) | of 73,021 vi translated targets: unique 48,771 (66.8 %), ambiguous 5,414 (7.4 %), not found 18,836 (25.8 %) — headings carry the `¶` link, inline markup, repeated messages; fr: 43,637 / 5,240 / 17,521 of 66,398 | — |

Conclusions:

- **Identification must come from Sphinx's marker, not from text.** Text
  matching finds a unique element for only two thirds of targets.
- **Byte ranges: the hybrid is exact.** `html.parser` positions agree with
  Sphinx's marked elements on every element of the Full Manual. It is useful to
  verify a binding against a page or to rebuild ranges for a page rendered
  unmarked; the marker alone already yields the same ranges.
- **Never serialize a whole DOM.** lxml rewrites unrelated bytes on about
  70 % of pages. It is acceptable only as a validator, never to produce pages.
- Rendering a resolved doctree is cheap (≈0.8–0.9 ms per page on average);
  markers add no measurable cost. The real cost of an update is producing the
  updated, resolved doctree; markers do not change that cost.

## 3. Comparison

| | Current fragment path (CP-3 steps 1–6) | Marker path (prototype) |
|---|---|---|
| Rendering | `render_partial` of one rebuilt paragraph | Sphinx renders the whole document once; extract marked elements |
| Locating the old element | rendered old bytes must occur exactly once in the page | token → byte range from the marked render, verified by digest |
| Structures | plain paragraphs in sections, definitions, admonitions; each new parent is a new rule | any node with its own tag (99.8 % of translated nodes); else nearest marked ancestor |
| Repeated messages | byte occurrence counting | one token per occurrence |
| Inline markup | not eligible | renders correctly (fixture); needs the authoritative doctree update (§5) |
| Per-structure code | grows with each structure | none |

Persistent message-to-node bindings: the `Binding` (token → page byte range
and element digest, per language, document and generation) is that persistent
binding. It is derived from a marked render, kept per generation, serialisable
for restart, and refused when the page, element or generation differs. It is not
a second identification mechanism.

## 4. Marker identity (permanent requirement)

Policy: `CONDUCTOR-AUTONOMOUS-EXECUTION-POLICY.md`, "Permanent architectural
requirement: MIHR marker identity".

- **Generator reused, not re-invented.** The existing hex-mnemonic generator is
  `mint_unique_token` in the find-replace project
  (`src/repl/refs/handler_base.py:126`, identical copy in
  `src/server/domain/ref_handlers/handler_base.py`): `ZXRST_` + first 8
  upper-case hex digits of SHA-1 + `_QXZ`; uniqueness enforced by checking the
  set already allocated and appending `_1`, `_2`…. Importing it would make the
  manual build depend on find-replace (the module imports `regex` and
  find-replace's GUI/pattern packages), so `mihr_markers` reproduces the
  function with the prefix `ZXMIHR_`, and
  `test_generator_follows_the_find_replace_hex_mnemonic_contract` executes
  find-replace's own source to pin the two together.
- **HTML safety.** Tokens are `[A-Z0-9_]`, start with a letter: valid in an
  attribute without escaping, in `querySelector('[data-mihr-id="…"]')`, and as
  an unquoted CSS identifier.
- **What is hashed.** The occurrence, not the text: `[language, document,
  message identity, ordinal]`. Same occurrence → same token across renders and
  restarts; repeated translations → distinct tokens; two languages never share
  one. The generation travels beside the token, in the binding.
- **Enforcement.** `Transaction.mark` rejects the same occurrence or node twice
  and counts hash collisions (resolved by suffix); `extract` rejects duplicate
  and malformed markers; `Transaction.verify` rejects markers it did not
  allocate and returns the ones not found (widen the boundary);
  `Binding.apply` rejects another generation, a changed page, a changed bound
  element, an unknown token, overlapping replacements and marker leakage.
- **Tests** (`tests/translations/test_mihr_markers.py`, 12): contract
  conformance, HTML safety, repeated occurrences, duplicate rejection, forced
  hash collisions, concurrent languages, exact replacement, stale generation and
  page, unknown and leaking replacement, restart (JSON round trip) and recovery
  (damaged binding refused; re-render re-derives the same tokens), and the Sphinx
  fixture end to end.

## 5. What markers do not solve

- **Producing the updated doctree.** Today MIHR rebuilds a plain paragraph with
  Sphinx's own msgstr parse. Inline markup needs Sphinx's own node update
  (`sphinx.transforms.i18n` updater) followed by reference resolution; this is
  the next prototype step, still authoritative-only.
- **Dependants outside the element.** A heading also feeds the page title, the
  local and global tables of contents and `:ref:` link text in other documents;
  a caption feeds `:numref:` text; a term feeds glossary links; any change
  feeds Find. Markers say *where* to put the new element, not *what else*
  depends on it. Those cases stay native (as now) until dependency-aware
  marking: marking the referencing nodes in the other documents (CP-4).
- **Acknowledgement latency** is not measured yet: the marker path is not
  integrated into the live path. No latency claim is made.

## 6. Change detection for saves of any size (Hoang, 2026-12-17)

This section was first titled "Selection / Page / All". That wording was withdrawn by the owner on 2026-12-18 at 18:59 UTC. Selection, Page and All are concepts of the separate find-replace editor; the Manual knows only the differences it discovers in a saved file. The requirement below was already stated in those terms and stands.

Existing: `po_delta.inspect` compares the saved catalogue with the published one
byte-wise, skips untouched records, and the compiler maps each changed message to
its documents; only their shards are recompiled. Current limits that send a whole
batch native: more than 50 changed records (`MAX_CHANGES`), more than 12
documents (`MAX_MIHR_DOCUMENTS`), any single ineligible message, or a record
whose bytes changed but whose translation did not.

Required: classify every saved record as unchanged, byte-changed only, or
semantically changed; work only on semantically changed messages; group by
document; per document, mark exactly the changed occurrences and render once;
send a document native on its own when it must, without dropping the rest; publish
HTML, doctrees and Find as one generation.

## 7. Revised Checkpoint 3 / 4 plan

CP-3 (MIHR eligibility) continues on the marker path instead of structure by
structure:

1. **M1 – live marker path for the current scope** (plain paragraphs) behind a
   switch, with the doctree update unchanged: render the affected document once
   with the changed occurrences marked, splice through a `Binding`. Qualify with
   the soak and oracle against the current fragment path, including
   acknowledgement latency. Keep the fragment path until M1 is at least as fast
   and equally correct.
2. **M2 – structures for free:** admit any translated node whose element is
   marked (list items, captions, table cells, terms, field names), keeping the
   dependency gate (§5) for headings, captions with numbering, terms and
   targets. Measure realized coverage on the Reduced Manual (Full Manual runs
   need Hoang's approval first).
3. **M3 – inline markup:** authoritative node update plus reference resolution,
   then the same marker splice.
4. **M4 – partitioning of a save by document** (§6) with per-document fallback. (Formerly "Selection/Page/All"; withdrawn by the owner on 2026-12-18 at 18:59 UTC.)

CP-4 (adaptive selector) then chooses per document between marker splice,
dependency-aware multi-document marking, and native, using measured costs.

## 8. Files

- `tools/translations/mihr_markers.py` — marking, identity, extraction, binding.
- `tests/translations/test_mihr_markers.py` — identity and replacement tests.
- `tests/conductor/marker_probe.py` — fixture of every structure.
- `tests/conductor/marker_scan.py` — whole-build scan through Sphinx's pipeline.
- `tests/conductor/parser_ranges.py` — html.parser ranges, lxml round trip, text locator.


## 9. M1 result (2026-12-18): live marker path for the current scope

*Superseded (CP8 C3f, 7e5fcab7f, LEDGER P136; noted by M10):* the switch below is
retired. Markers are MIHR's only locator, the paragraph table is gone, and
`BF_LIVEHTML_MIHR` is the only MIHR control.

Switch `BF_LIVEHTML_MIHR_MARKERS=1` (off by default; the fragment path is unchanged
when it is off). In the multi-document path (`mihr_multi_occurrences.prepare_document`)
the new element of every changed occurrence now comes from Sphinx's whole-document
render (`mihr_marker_render.marked_elements`: `get_and_resolve_doctree`, image
post-processing, the builder's own translator, markers on the changed occurrences).
The old element is the bound byte range. Authority check: after splicing, the page
must contain exactly once the body Sphinx writes for the new doctree, a stronger
check than before (every unchanged byte of the body is also proved).

Performance finding: each request runs in a freshly forked worker, whose first
render compiled Pygments lexer regexes and loaded the mimetypes tables
(35–65 ms cold against ≈11 ms warm). `warm()` does this once in the prewarmed
parent. Resolving a document in the parent is not possible (a `doctree-resolved`
hook needs per-request state); that attempt made every save fall back to native
safely and is kept as evidence.

Same cohort as step 6 (3 documents, 6 fragments, 30 rounds vi+fr), same machine
conditions, back to back:

| | Fragment path (control) | Marker path (M1) |
|---|---|---|
| Native saves | 0 | 0 |
| Ack vi median / P95 / max (ms) | 367 / 408 / 485 | 370 / 417 / 489 |
| Ack fr median / P95 / max (ms) | 648 / 700 / 838 | 659 / 718 / 889 |
| Batch median (ms) | 198 | 213 |
| Marker render per document (median) | — | 4.4–7.7 ms |
| Oracle bound and marker (body, doctree, self-contained) | identical | identical |

So M1 costs about 15 ms per three-document batch (+7 %) and 1–2 % of
acknowledgement, in exchange for structure-independent rendering. Restart
identical, rollback verified, idle [0,0], PO checksums unchanged; 318
translation and LiveHTML tests pass with the switch on, full suite with it off.
Evidence `/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/cp3/m1/` (run 4) and `/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/cp3/m1-control/`; runs 1–3 kept under `/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/cp3/m1/`.


## 10. M2 result (2026-12-18): paragraphs under any parent

With the marker switch on, a plain-text paragraph is eligible whatever its
parent (list item, enumerated item, table cell, field body, definition,
admonition, section); `is_marked_paragraph` keeps only the shape test
(one Text child, own source, no attributes). The structural parent list is
used only by the fragment path. Binding no longer searches the page for a
`<p>…</p>` byte pattern: after the native writer publishes a page,
`marker_occurrences` renders a fresh resolved copy with a marker on each
candidate occurrence, requires the render without markers to equal the body
just written (and that body to occur once in the page), and stores each
occurrence's exact element range. An identity is bound only if every
occurrence has its own element; a node Sphinx writes without a tag of its
own simply stays native.

A message whose English source has inline markup is still captured as
ineligible (M3): soak run 1 picked one for French by mistake (the workload
picker checked only the msgstr) and every French save fell back to native,
correctly. The picker now checks both sides; run 1 is kept.

Reduced Manual, 3 pages (list items, field bodies, a table cell), 6 fragments,
30 rounds vi+fr, run 2:

| | M2 |
|---|---|
| Native saves | 0 |
| Ack vi median / P95 / max (ms) | 399 / 454 / 472 |
| Ack fr median / P95 / max (ms) | 696 / 766 / 869 |
| Batch median (ms) | 218.5 |
| Marker render per document (median) | 7.0–7.6 ms |
| Oracle bound and marker | identical, self-contained |

Different pages from M1, so not an A/B; same order of cost per batch.
Restart identical, rollback verified, idle [0,0], PO checksums unchanged.
(Correction: the M2 commit's remote-state record says 01:45 UTC; the push was at about 01:02 UTC.)
New end-to-end test against native Sphinx (list item, field body, table
cell, paragraph on one page). Suite 686 passed (switch off), translation and
LiveHTML 319 passed (switch on). Evidence `/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/cp3/m2/`, run 1 in
`/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/cp3/m2/run1-msgid-markup-workload/`.

Remaining for M2b: headings, captions and terms (they feed the table of
contents, numbering and the glossary, so they need the dependency gate),
then realized coverage on the Reduced Manual.


## 11. M2b result (2026-12-18): captions, terms, and the reading-hint gate

Dependency analysis (what else can show the text):

| Node | Shown elsewhere? | Decision |
|---|---|---|
| Figure caption, figure without a name/label | no (its automatic id and "Fig. N" do not depend on the text) | eligible |
| Figure caption, labelled/named figure | yes: `:ref:`/`:numref:` link text on other pages | native |
| Definition-list term without ids | no | eligible (shape) |
| Glossary term / term with ids | yes: anchor and `:term:` links | native |
| Field name | docutils records no source line, so it cannot be matched to its catalogue reference | native |
| Section title | yes: sidebar and contents on other pages, search titles | native until M4 (multi-page) |

Safety gap found and closed (all paths, not only markers): the manual's
`reading_hint_metadata.mark_document` annotates short translated labels at
doctree read. A live update did not run it, so a new translation it would
annotate could have been published without the annotation. Every updated
node is now checked with the project's own function on a copy
(`gains_reading_hint`); if it would be annotated the save goes native. On the
93 translated nodes of a sample page the copy check reproduced the native
decision exactly.
*Superseded (CP8 C4p-3, 4f1512040):* `mark_document` and the gate
`gains_reading_hint` are retired. Pills are drawn in the browser from
`reading_hints.json`, so native HTML has no annotation for MIHR to match;
REPEAT equality is still enforced by `repeat_unchanged`. C4p-4 measured the
gain on the Reduced Manual: 174 vi and 13 fr messages became eligible on the
marker path. The publications were measured on the oracle harness's subset
of them, vi 119 of the 174 (27 pages) and fr 7 of the 13 (2 pages), with two
counted saves per language, each editing all of the language's subset: before
C4p-3 both saves of each language rendered natively, after it both published
through MIHR, with identical oracle output. The other eligible messages were
not driven (`cp8-analysis/c4/c4p4/`).

Terms in practice: almost every term is a REPEAT message (short label). Its
REPEAT records change with the translation, so the existing REPEAT check
sends the save native (soak `/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/cp3/m2c/`: fr terms, 30 rounds, every fr save
native for that reason, vi 0 native, oracle identical). Terms therefore add
no realized coverage until CP-8 (REPEAT).

Captions soak (`/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/cp3/m2b/`, 3 pages, 30 rounds vi+fr): 0 native, oracle
identical and self-contained; ack median vi 389 ms, fr 685 ms; batch 214 ms.

Coverage on the Reduced Manual (`tests/conductor/marker_coverage.py`,
translated messages whose every occurrence in a page is eligible):

| | vi | fr |
|---|---|---|
| Fragment path | 816 / 4,226 (19.3 %) | 1,017 / 3,982 (25.5 %) |
| Marker path, shape | 1,085 (25.7 %) | 1,814 (45.6 %) |
| Marker path, excluding REPEAT messages | 1,074 (25.4 %) | 1,336 (33.6 %) |

The largest remaining groups: paragraphs with inline markup (M3), section
titles (M4), terms and other REPEAT labels (CP-8).


## 12. M3 result (2026-12-18): inline markup and references

Marker path only. Sphinx parses the msgstr (`_publish_msgstr`, then
`SphinxSmartQuotes`), as before; the paragraph may now hold inline markup
whose effect stays inside the element (`local_inline`): emphasis, strong,
literals, roles that produce inline/literal nodes (`:kbd:`, `:menuselection:`,
`:guilabel:`...), abbreviations, external links, and cross-references
(`pending_xref`: `:doc:`, `:ref:`, `:term:`...). Refused, so native: any node
with ids, names, `refname` or `refid`; targets (a named link `text <url>`_
creates a document-wide name); index entries; footnotes; citations;
substitution references; downloads; images; raw.

Two native rules are kept exactly:

* Locale copies each original cross-reference's attributes onto the
  translated one with the same (domain, type, target). MIHR's old node is the
  previous translation, which carries the original's attributes; the copy is
  identical only when the set of references is unchanged, so that is required
  and then Sphinx's own `_NodeUpdater.update_pending_xrefs` is applied.
* References are resolved by Sphinx: the page is patched in its read form and
  then `get_and_resolve_doctree(..., doctree=tree)` runs the post-transforms,
  as native does. Binding reads occurrences and their text from the read form
  too (a resolved `:doc:` shows the target's title, not the read text).

Tests against an independent native build: emphasis, code, `:kbd:`, `:doc:`
and an anonymous link give byte-identical HTML and doctree; a named link, an
index entry and a removed reference go native. One older test used emphasis
as its "refused" example; under markers it is accepted, so it now uses a
named link, which every path refuses.

Reduced Manual soak (`/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/cp3/m3/`): 3 pages with literals, `:kbd:` and `:doc:`,
30 rounds vi+fr: 0 native, oracle identical and self-contained; ack median
vi 408 ms, fr 705 ms; batch 213 ms. Restart, rollback, idle, PO unchanged.

Shape coverage on the Reduced Manual (`/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/cp3/m3/coverage-shape.json`):

| | vi | fr |
|---|---|---|
| Fragment path | 19.3 % | 25.5 % |
| Marker path, M2b | 25.4 % | 33.6 % |
| Marker path, M3 (excluding REPEAT labels) | 61.8 % | 61.5 % |

Shape coverage is an upper bound: an edit that changes the set of
references, or gains a reading hint, goes native at save time.


## 13. M4 (part 1, 2026-12-18): large saves work only on what actually changed

How a save is classified today (`po_delta.CatalogueState.inspect`, then
`IncrementalCompiler._compile_locked`), and what sent it to a full build:

| Case | Before | Now |
|---|---|---|
| Record unchanged (bytes equal) | never looked at (binary-searched common prefix) | same |
| Record bytes changed, value identical (e.g. trailing blanks after a quoted string) | whole save to conventional compile + native | **skipped**; only the real changes compile and render. A save with only such records still takes the conventional no-op check |
| Record rewrapped (line count changes) | conventional | same: Find locations of every later record depend on PO line numbers |
| Identity, references, comments or flags changed | conventional | same |
| More than 50 changed records | conventional + native | limit raised to 256, the per-page MIHR bound (`MAX_PARAGRAPHS`) |
| More than 12 pages | native | same (latency bound; per-document fallback below) |
| One message ineligible | whole batch native | same (part 2) |

Measured on the Reduced Manual, marker path, glossary page (`/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/cp3/m4/`):

| "Page" operation | Native saves | Ack vi median | Ack fr median | Page current (vi / fr) | Batch |
|---|---|---|---|---|---|
| 20 records, 20 rounds | 0 | 426 ms | 783 ms | — | 252 ms |
| 60 records, limit 50 (before) | all | 3,354 ms | 6,534 ms | 7,114 / 7,429 ms | native |
| 60 records, limit 256 (now) | 0 | 525 ms | 930 ms | 931 / 933 ms | 291 ms |

Oracle identical (body, doctree, self-contained) for every run; restart,
rollback, idle and PO checksums pass.

Part 2 (not done): per-document fallback. Today one document that needs
native sends the whole generation native, because the generation publishes
one environment, one search index and one serving commit for all its pages.
Rendering the refused pages natively inside the same generation needs Sphinx
to re-read them in the prewarmed process and merge their environment state;
that is a design change to the generation protocol and is left for review.
