# Checkpoint 3: MIHR eligibility

Status: **acceptance report below (2026-12-18), open items for Hoang's review.**
Ledger rows P22–P35; resume state in `RESUME.md`.

## Permanent architectural principle (Hoang, 2026-12-17)

MIHR is an incremental **rendering** optimization, not a language-processing
system. This applies to every language.

- Text is opaque Unicode. MIHR applies no lexical, linguistic or typographic
  conventions: those belong to writers and translators.
- Parsing, markup interpretation and typographic transforms are delegated to
  the authoritative Sphinx/Docutils mechanisms. MIHR has no language-specific
  character tables, punctuation rules or copies of SmartQuotes.
- Structural validation by the authoritative parser replaces character
  whitelists.
- RST and PO text are never modified. Sphinx's typographic configuration is
  never changed as a workaround.
- MIHR's job: identify affected nodes, choose the smallest safe rendering
  boundary, render through authoritative mechanisms, update HTML, doctrees and
  Find records, keep everything synchronized, and avoid unnecessary work.
- When an authoritative transformation cannot be reused safely inside a
  fragment boundary, MIHR uses the next suitable boundary or native Sphinx.
  Correctness is never traded for projected eligibility.

## How a translated plain paragraph is rendered

`tools/translations/mihr_parse.py`:

1. `translated_paragraph()` runs Sphinx's `_publish_msgstr` — the same parse
   the `Locale` transform performs — inside the environment state of the
   document (`translating()`). The msgstr qualifies only when the result is one
   paragraph whose single Text child reproduces the msgstr exactly. Markup,
   references, substitutions, escapes, lists and anything else return `None`.
2. It then applies Sphinx's own `SphinxSmartQuotes` transform class to that
   paragraph with the project's configuration and language. Its availability
   rules and conversions are Sphinx's (for example French curls apostrophes,
   Vietnamese has no smart quotes in Docutils).
3. Nodes drop their reference to the scratch parse document (`_detached`,
   `occurrence_copy`), so pickled doctrees stay self-contained.

The prepare paths parse each changed message once and reuse the paragraph for
every occurrence. HTML fragments are rendered only from doctree text (the
stored node's, or the parsed paragraph's), never from a raw msgstr.
`is_message()` only bounds a string's type and size.

## Increments

| Step | What | Commit | State |
|---|---|---|---|
| 1 | Paragraphs in definition-list bodies (`<dd>`) | `1503e09a4` | structural, kept |
| 2 | Multi-line source paragraphs compared as gettext joins them | `a807e4a4b` | structural, kept |
| 3 | Sentence punctuation class | `0077acf9e` | superseded by the correction |
| 4a | Quotes where SmartQuotes leaves them (guard) | `c763a80b5` | superseded |
| 4b | SmartQuotes reproduced in MIHR | `ab7da83dc` | superseded; carried the doctree defect below |
| 5 | Dashes and ellipsis | `0f191b279` | superseded |
| Correction | Opaque text, Sphinx parse + Sphinx SmartQuotes | `3ce6751af` | verified on the Reduced Manual |
| 6 | Paragraphs in admonition bodies (structural) | `4b5eed461` | verified on the Reduced Manual |

Projected Full Manual eligibility after the correction: vi 20.59 %, fr 17.78 %; after step 6: vi 21.52 %, fr 18.65 %
(baseline before CP-3: 1.74 % and 0.75 %). These are inventory projections,
not measured coverage.

## Defect found by the correction

From step 4b, a Text node created after the scratch paragraph was attached kept
a reference to the scratch document, whose settings hold the Sphinx
environment. Every doctree MIHR wrote with such a node pickled the whole
environment (about 5.8 MB instead of about 119 KB). HTML and doctree content
were identical to native output, so the oracle's `pformat` comparison could not
detect it. The oracle now also requires `doctree_self_contained` and records
MIHR and native doctree sizes.

## Verification method per increment

`tests/conductor/oracle_check.py` (byte-identical article HTML, identical
doctree content, self-contained doctrees, against a conventional build) and a
30-round vi+fr soak on the Reduced Manual (`REDUCED-MANUAL.md`), PO checksums
unchanged. The harness identifies an edit by an opaque ASCII token in the
served page instead of predicting typography.

## Next

Structural rendering boundaries: captions, list items, definition terms,
admonitions, tables, headings and inline markup, each through the
authoritative renderer, with fallback to the next boundary or native Sphinx.


## Direction change, 2026-12-17: marker-based rendering

At Hoang's request the structure-by-structure sequence stops after step 6
(admonitions, `4b5eed461`). The generic marker mechanism is verified at Full
Manual scale (see `MARKER-INVESTIGATION.md`, LEDGER P30). The remaining CP-3
work follows the marker plan there: M1 live marker path for the current scope,
M2 any node with its own marked element (with the dependency gate), M3 inline
markup through Sphinx's own node update, M4 partitioning of a save by document (the earlier "Selection/Page/All" wording is withdrawn by the owner on 2026-12-18 at 18:59 UTC: these are the external editor's concepts, and the Manual only works from the changes it finds).
The qualified fragment path stays until M1 is shown at least as fast and equally
correct.


## Acceptance report, 2026-12-18

All development, tests and measurements in this checkpoint ran on the
Reduced Manual (`/Volumes/NVME_9904TB/MYPART/hoangduytran/Dev/programming/blender-manual-test`);
no Full Manual run was made after the Reduced-only rule. Reduced Manual
latency does not establish Full Manual latency.

### What was delivered

| Step | Commit | Ledger |
|---|---|---|
| Definition bodies, multi-line paragraphs, admonition bodies (fragment path) | `4b5eed461` and earlier | P22–P29 |
| Architectural correction: text opaque, Sphinx decides parse and typography | (see P28) | P28 |
| Generic marker investigation (Full Manual scale, before the Reduced-only rule) | `a65cd73cc` | P30 |
| M1 live marker path (switch `BF_LIVEHTML_MIHR_MARKERS`, off by default) | `a8f85a8fe` | P31 |
| M2 paragraphs under any parent (list items, table cells, field bodies) | `2f6071713` | P32 |
| M2b unlabelled captions, terms; reading-hint gate on every path | `542d6a0a5` | P33 |
| M3 inline markup and cross-references | `6820bdbec` | P34 |
| M4 part 1: value-identical records skipped; batch limit 256 | `06710d938` | P35 |

### Coverage (translated messages, every occurrence in the page eligible)

| | vi | fr |
|---|---|---|
| Fragment path at the start of CP-3 step 6 | 19.3 % | 25.5 % |
| Marker path, M2b (shape, excluding REPEAT labels) | 25.4 % | 33.6 % |
| Marker path, M3 (shape, excluding REPEAT labels) | 61.8 % | 61.5 % |

Shape coverage is an upper bound: an edit that changes a message's set of
cross-references, or that the reading-hint annotation would mark, goes
native at save time. Remaining groups: section titles (other pages'
navigation), REPEAT labels including most terms (CP-8), names, targets,
index entries, footnotes, substitutions.

### Correctness

Every soak compared the live result with an independent native Sphinx
build of the same inputs (oracle, bound and marker variants): body and
doctree identical and self-contained in all qualifying runs; restart
identical except process ids; rollback verified; idle with no batches; PO
checksums unchanged. Native-equivalence unit tests cover list item, field
body, table cell, caption, term, inline markup and `:doc:`; negative tests
cover labelled captions, glossary terms, named links, index entries and
changed reference sets. Suite: 694 passed, 1 skipped (switch off); 327
translation and LiveHTML tests pass with the switch on.

Runs that went native were all correct fallbacks and are kept as evidence:
a message with markup in its English source before M3
(`/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/cp3/m2/run1-msgid-markup-workload/`), French terms through the REPEAT check
(`/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/cp3/m2c/`), and the 60-record page under the old 50-record limit
(`/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/cp3/m4/page60-limit50/`).

### Latency (Reduced Manual, concurrent vi+fr saves, median / P95 ms)

| Workload | Ack vi | Ack fr | Page current fr | Batch median |
|---|---|---|---|---|
| M1, 3 pages, 6 paragraphs (fragment path control) | 367 / 408 | 648 / 700 | — | 198 |
| M1, same, marker path | 370 / 417 | 659 / 718 | — | 213 |
| M2, list items, field bodies, table cell | 399 / 454 | 696 / 766 | 701 / 770 | 219 |
| M2b, captions | 389 / 444 | 685 / 738 | — | 214 |
| M3, inline markup and references | 408 / 469 | 705 / 783 | — | 213 |
| M4, "Page" of 20 records | 426 / 555 | 783 / 978 | — | 252 |
| M4, "Page" of 60 records | 525 / 612 | 930 / 1,046 | 933 / 1,049 | 291 |
| Same 60 records, native (old limit) | 3,354 / 3,862 | 6,534 / 7,034 | 7,429 / 7,903 | — |

Against the targets: save-to-correct-HTTP below 1 s median and P95 per
language is met for every workload except the French P95 of the 60-record
page (1,046 ms ack, 1,049 ms page current). The stretch targets (150 ms
median, 250 ms P95) are not met; French acknowledgement includes the
concurrent Vietnamese save (single-save French medians are about 380–530 ms).
The marker path costs about 15 ms per three-page batch over the fragment
path in the same-conditions comparison.

### Open items for review

1. Marker switch default: on is now justified by coverage (vi 19 → 62 %,
   fr 26 → 62 %) at a measured cost of about 15 ms a batch; left off until
   Hoang decides.
2. M4 part 2, per-document fallback: one refused page still sends the whole
   generation native (protocol change to the generation publication).
3. Section titles across pages (sidebar, contents, search titles).
4. REPEAT labels and terms (CP-8).
5. Carried over: P16 (one 367 ms vi Git commit), P18 (stale French
   catalogue locations), P21 (vi 404 during override removal), B8, B10, and
   the decisions P4, P9, Q3, P14.
6. Full Manual qualification of CP-3 needs Hoang's approval (reason:
   coverage and latency at full scale; expected duration about 1 hour).
