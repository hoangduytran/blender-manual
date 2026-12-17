# Checkpoint 3: MIHR eligibility (in progress)

Status: in progress. Ledger rows P22–P28; resume state in `RESUME.md`.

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
markup through Sphinx's own node update, M4 Selection/Page/All partitioning.
The qualified fragment path stays until M1 is shown at least as fast and equally
correct.
