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

## 4b. Next increments





1. Render the languages of an English save in parallel, as PO saves
   already are (`BF_LIVEHTML_PARALLEL_LANGUAGES`): vi and fr do not need
   the English render, only the source and their own catalogues. Expected
   to bring vi and fr close to the English time. Measure with the same
   harness.
2. A paragraph-text edit (inline change, no structural change) rendered
   by MIHR: parse the changed paragraph with docutils in its document's
   context, replace the node in the cached doctree, publish through the
   common MIHR publication with hex markers; everything else falls back to
   native Sphinx. Then the translations: re-evaluate gettext matching for
   the changed msgids in active languages.
