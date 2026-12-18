# English RST as the second MIHR input (owner 16:33 UTC)

Goal, in Hoang's words: "one MIHR rendering engine with two input
adapters: RST for writers and PO for translators." English must not need
a synthetic catalogue or MO compilation; Sphinx's cached doctrees are the
structured representation; no competing RST parser. The full notes are in
`tests/project_files/CONDUCTOR-RESUME-PROGRAM.md`, Owner design notes B.

## 1. Can the cached doctrees locate a paragraph's RST lines? (P63)

`reviewer-pack/scripts/rst_paragraph_lines.py` checks every paragraph of
every English doctree of the Reduced Manual against its page's `.rst`
(`data/rst-paragraph-lines.txt`):

| Paragraphs | Located at `node.line` exactly | Located within the 6 lines before / 2 after | Not located | No line, or from another source |
| --- | --- | --- | --- | --- |
| 2,711 | 1,931 | 779 | 0 | 1 |

The exact matches are section, definition-list, admonition and most field
paragraphs. The near matches are list items (336), field bodies (325) and
table cells (103), where the list marker, field name or cell border shares
the paragraph's first line. So a source-range → paragraph index can be
built from the doctrees alone, but it must be validated per node against
the source lines; `node.line` alone is not enough (as the owner's note
says). Not yet measured: inline markup spanning lines, substitutions,
`only` and `include` content, and paragraphs inside tables of more than
one line per cell.

## 2. Baseline: a writer's paragraph edit today (P63)

`tests/conductor/english_edit.py` (run with `reviewer-pack/scripts/run-english.sh`)
appends a token to the first section paragraph of `interface/selecting`,
saves the `.rst` atomically as an editor does, measures when each language
serves it, and undoes the edit in the next save. The changed msgid makes
both translations fall back to the English text, so every language shows
the token. Partition lane flags (markers, parallel languages, partition),
10 rounds, `data/english-run2` (first round is a warm-up):

| Save to visible, median / max of 9 | en | vi | fr |
| --- | --- | --- | --- |
| ms | 2,543 / 2,822 | 4,964 / 5,439 | 5,139 / 5,613 |

Every round is native: three Sphinx runs, one per language, **one after
another** (en acknowledged, then vi starts, then fr), each reading only
the edited page. MIHR renders nothing for English edits today. The RST
file and both catalogues were restored byte for byte.

## 3. The validated source-line index (P64)

`tools/translations/mihr_rst_index.py` builds, from Sphinx's cached
English doctree and the page's exact `.rst` bytes, the 0-based line range
of each of the page's own paragraphs, with its path in the doctree. Every
entry is validated against the source lines it claims (the stripped
`rawsource` lines; the first line may also carry a list marker or field
name); a paragraph that cannot be validated, or whose lines another
paragraph claims, is not indexed. Included or generated paragraphs (another
`source`) are left out. `covering(source, changed)` returns the paragraphs
that contain every changed line range, or `None` when any changed line is
outside them (a heading, a blank line between paragraphs, a table, a
directive): that edit renders natively. The index is bound to the source
bytes' SHA-256 and refuses another revision. No RST is parsed.

Coverage on the Reduced Manual (`scripts/rst_index_coverage.py`,
`data/rst-index-coverage.txt`): 56 pages, 2,702 of 2,711 paragraphs indexed
(1,931 at their line, 771 with a marker line), 9 left out; building one
page's index takes 0.23 ms median, 1.54 ms at most. Tests:
`tests/translations/test_mihr_rst_index.py` (section, list, field,
definition paragraphs; table cell left out; edits within, across a
boundary, on a heading; another revision refused; included content).

## 4. Does Sphinx's own paragraph parse reproduce each English paragraph? (P65)

`scripts/rst_paragraph_reparse.py` opens a Sphinx application on a copy of
the English doctrees (an unmanaged scratch output, `build/rst-reparse` of
the Reduced Manual checkout) and, for every indexed paragraph, parses the
paragraph's own RST text with the parse MIHR already uses for translations
(`mihr_parse.parsed_once`: Sphinx's `_publish_msgstr`, then
`SphinxSmartQuotes`, inline markup allowed, cross-references kept). The
result is compared with the cached node, both printed by docutils'
`pformat` (`data/rst-paragraph-reparse.txt`, 2.9 s for the whole Reduced
Manual):

| Indexed paragraphs | Identical | Refused by the parse | Different |
| --- | --- | --- | --- |
| 2,702 | 2,662 (98.5 %) | 38 | 2 |

The 2 different paragraphs carry `ids`/`names` that a preceding
`.. _label:` target moved onto them; the parse alone cannot know that, so
an English text edit of such a paragraph keeps the old node's `ids` and
`names` or renders natively (to be decided with a test against a native
read). The 38 refused (definitions, sections, table cells, notes) render
natively. So, for an English paragraph-text edit inside an identical
paragraph, the parse that MIHR already trusts for translations produces
the same node as native Sphinx does for the unedited text: the RST adapter
needs no parser of its own.

## 5. The adapter core: a save as paragraph patches (P66)

`tools/translations/mihr_rst_edit.py`, `paragraph_patches(app, doc,
doctree, old_source, new_source)`: the changed lines (a line diff of the
two revisions) must each lie inside one validated paragraph of the index;
the lines just before and after each changed paragraph are unchanged
anchors that map its new line range. The changed paragraph's text is
parsed by `mihr_parse.parsed_once` (inline markup allowed, cross-references
the same as before, the rule MIHR applies to translations). Refused, so
rendered natively: any change outside a paragraph (headings, directives,
literal blocks, tables), a blank line inside a paragraph, a change of
indentation or of a list or field marker, a paragraph that ends or would
end with `::`, a paragraph carrying a target's `ids`/`names`, a new or
removed cross-reference. The cached doctree is not modified.

Oracle (`scripts/rst_edit_oracle.py`, `data/rst-edit-oracle.txt`): on a
plain Sphinx build of a copy of the Reduced Manual's English sources
(`build/rst-oracle`, never the checkout), every indexed paragraph is
edited in turn (a token appended to its last line); the adapter's patches
applied to the cached doctree are compared with the doctree native Sphinx
reads from the edited copy (`builder.read_doc`), both printed by
`pformat`:

| Edits | Equal to native | Refused | Different |
| --- | --- | --- | --- |
| 2,702 | 2,662 | 40 (37 new or changed cross-reference set, 2 targets, 1 literal block) | **0** |

The adapter takes 2.1 ms per edit (median; 46.5 ms at most). Unit tests
(`tests/translations/test_mihr_rst_edit.py`, 21): eight kinds of paragraph
edit, two paragraphs in one save, a wrapped line added, each equal to a
native read of a fresh Sphinx project; nine refusals; the cached doctree
untouched.

The 37 cross-reference refusals: the token appended after a trailing
reference changes nothing in the set, so these are paragraphs whose
references the standalone parse resolves differently from the page's own
context (to be examined before the adapter claims them).

## 6. Wiring design (for review before it is built)

What exists for translations and what English lacks today:

| Piece | Translations (PO adapter) | English today |
| --- | --- | --- |
| Change detection | `po_delta` resident byte comparison | the source event names the page only |
| Old input | resident catalogue capture | none (Sphinx re-reads the page) |
| Durable intent | compile receipt + pending-invalidation ticket | Sphinx's own rule: source mtime newer than the environment's read time ⇒ read again |
| Renderer | prewarmed Sphinx fork per language | a new `sphinx-build` process per save |
| Publication | `mihr_multi_render` stage → publish (doctree, page, index, environment last) | native write |

Proposed English path, behind a new switch `BF_LIVEHTML_MIHR_ENGLISH`
(off until qualified, like the other MIHR switches were):

1. **Old input, resident, no new persistence.** After every English render
   the watcher keeps the bytes of each rendered page's source that Sphinx
   read (captured with `catalogue_capture.read`, which is not PO-specific:
   stable identity over the whole read). The cached doctree must belong
   to exactly those bytes: the environment's read time of the page is
   later than the captured modification time, and `ParagraphIndex`
   validates every paragraph against those bytes. A cold start, or any
   doubt, has no old input, so the page renders natively and its bytes
   are captured then.
2. **New input.** On a batch of exactly one English `.rst` event (no
   resources, configuration, catalogue or include file), the new bytes are
   captured the same way; `paragraph_patches` either returns the patches or
   refuses (native, as today).
3. **Renderer.** A prewarmed English Sphinx fork, the same mechanism the
   translated languages use (`prewarmed_sphinx`), primed in an idle second.
4. **Publication, crash-safe by Sphinx's own rule.** In the fork: replace the
   patched nodes in the cached doctree; re-check the project's read-time
   annotations (reading hints, REPEAT records) as `_prepare_one` does;
   write the page with Sphinx's own writer from the patched doctree; stage
   doctree, page and native index terms; publish doctree, then page, then
   index, then the environment with the page's read time set to now, last.
   A crash before the environment is replaced leaves the environment's read
   time older than the source's modification time, so the next native
   build reads the page again (self-repairing, no new recovery state). The
   environment is the only file whose early replacement would hide the
   edit, and it is replaced last, after an fsync of the other files'
   directories.
5. **Find.** The existing `SearchUpdate` for the source event, as for a
   native English render.
6. **Translations.** The changed paragraph's msgid changes. In a language
   whose catalogue has no entry for the new msgid (the usual case: a writer
   just changed the English), native Sphinx shows the new English text:
   the same patch, published through the same path for that language. A
   language whose catalogue has the new msgid renders natively.

Not changed: the native path, recovery, Git persistence (English has no
environment Git history), and the PO adapter.

Open questions for the review: whether English should get a durable
ticket like the translated languages (the design above relies on Sphinx's
mtime rule instead); whether the cached doctree check in point 1 is
strong enough on a coarse-timestamp volume (the racy-timestamp guard of
`catalogue_capture` applies).

## 6b. Publication from a warm application (P67)

`tools/translations/mihr_english.py`, `publish_edit(app, doc, old, new,
stage, environment)` implements points 1, 4 and 5 of §6 for one page,
outside LiveHTML: it refuses unless the environment's read time of the
page is later than the old capture's modification time and the source is
still the new capture; applies the adapter's patches to the cached
doctree; refuses a paragraph that would gain a reading hint or a changed
REPEAT record; stages the doctree, the page (Sphinx's own HTML writer, from
the patched doctree) and the native search index (`NativeIndexUpdate`, as
the translated publication); then replaces the doctree, the page and the
index, fsyncs their directories, and replaces the environment (the page's
read time set to now) last. Each destination must still be the revision it
was when staging began.

Tests (`tests/translations/test_mihr_english.py`, 8, each against native
Sphinx on a fresh project): for four kinds of paragraph edit the published
page and `searchindex.js` are byte-identical to a fresh native build of the
edited source; a following native incremental build reads nothing again
and leaves the page as published; a failure just before the environment is
replaced leaves the edit to the next native build, which reads the page
again and writes the native page; a heading edit writes nothing; a doctree
older than the captured source is refused.

`mihr_authoritative._pickle_doctree` is now public (`pickle_doctree`):
the English publication and `mihr_multi_render` both use it (no private
cross-module name). `repeatable_builder._build_context` is still a private
name used across modules (here and in `mihr_multi_render`), recorded for
the consolidation audit.

## 7. Next increments







1. Render the languages of an English save in parallel, as PO saves
   already are (`BF_LIVEHTML_PARALLEL_LANGUAGES`): vi and fr do not need
   the English render, only the source and their own catalogues. Expected
   to bring vi and fr close to the English time. Measure with the same
   harness.
2. Wire `publish_edit` into LiveHTML: the resident capture of each
   English page's last rendered source, a prewarmed English renderer, and
   Find; everything the adapter refuses renders natively as today. Then the
   translations: a changed msgid with no entry in a language's catalogue
   renders the new English text there too (the same patch); one with an
   entry renders natively.
