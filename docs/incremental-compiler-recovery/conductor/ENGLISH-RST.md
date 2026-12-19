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

### 5b. The wider oracle (review of 19ad7186e..e033dd588)

The oracle now applies eight edits to every indexed paragraph, six text
edits that must equal native Sphinx's read or be refused, and two
structural edits that must be refused (`data/rst-edit-oracle.txt`):

| Edit | Equal to native | Refused | Different | Structural accepted |
| --- | --- | --- | --- | --- |
| word appended to the last line | 2,662 | 40 | 0 | — |
| word put first (after any marker) | 2,662 | 40 | 0 | — |
| `"quoted" *emph* ``code``` inserted mid-line | 2,422 | 253 | 0 | — |
| a continuation line deleted | 464 | 61 | 0 | — |
| last two lines rewrapped into one | 1,147 | 26 | 0 | — |
| two paragraphs in one save | 2,072 | 579 | 0 | — |
| blank line inside (structural) | — | 1,173 | — | **0** |
| indentation change (structural) | — | 1,173 | — | **0** |
| **text edits in all** | **11,429** | **999** | **0** | — |

Refusal reasons are listed per edit in the data file. The mid-line
refusals include 135 where the middle of a one-line list or field
paragraph falls inside its marker; the two-paragraph refusals are mostly
pairs separated by something outside every paragraph (476). The adapter
takes 2.3 ms per edit (median). The comparison is of read-phase doctrees on
a plain Sphinx build; page HTML is compared in §6b and, under the managed
LiveHTML configuration, in the wiring qualification.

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
   index, then the environment last, with the page's read time set to the
   new source capture's modification time (corrected in §6a).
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

### 6a. Revisions after the independent review of 19ad7186e..e033dd588

`audits/review-english-rst-19ad7186e-e033dd588.md`. Each finding, the
correction, its test, and the commit (this one unless named):

| Finding | Correction | Test |
| --- | --- | --- |
| Marker text offset used the first occurrence of the text on the marker line (`:Open: Open` would put part of the marker into the patch) | End-anchored offset, as the index matches it (`mihr_rst_edit._paragraph_text`) | `test_mihr_rst_edit.py`: `:Open: Open` edit equals the native read |
| Read time "now" could hide a save made after the capture (point 4) | The page's read time is the new capture's modification time in Sphinx's own unit (microseconds rounded up, `sphinx.util.osutil._last_modified_time`) | `test_mihr_english.py`: read time equals the capture's; a later save is read again by the next native build |
| Coarse timestamps (Q2) | A new capture whose modification time is a whole second within 2 s of the read (`Capture.racy`) is refused: the page renders natively | `test_mihr_english.py`: whole-second time inside the tick refused |
| Capture before the render, verify after (Q2) | Wiring: the watcher captures the source before it starts a native English render and keeps it as the old input only if the identity is unchanged after the render and the capture is not racy | since CP8 C4d: `LanguageRenders._is_rendered_capture`; `test_language_renders.py`: `test_a_capture_not_proven_read_by_the_render_is_not_kept` (changed during the render, racy, taken after the render started) |
| Oracle: one edit kind, refusals unchecked | Seven edit kinds per paragraph, two of them structural that must be refused (`scripts/rst_edit_oracle.py`, §5b) | the oracle itself |
| Oracle: doctrees, not HTML, plain Sphinx | Page HTML equality is shown against fresh native builds for the publication (§6b); under the managed LiveHTML configuration it is part of the wiring qualification | wiring |
| Find, QA and serving (points 3, 5) | Wiring order: doctree, page, native index, Find inputs, then the environment last; the served view is held (`native_begin` … `native_commit`, as the PO path does) so page and Find appear together. A REPEAT record change is refused, so QA files do not change | wiring |
| Translations (point 6) | vi and fr updates go through their own compile receipts, tickets and, when authoritative, their environment Git pins; each language's environment is replaced last with the same read-time rule; "no entry" is decided against that language's compiled MO of the current generation, and a fuzzy entry counts as no entry | wiring, after English |
| Revision binding in `covering()` is tautological from `paragraph_patches` | Recorded: what binds the cached doctree to the old bytes is the read-time check plus the capture-before/verify-after rule above. Since CP8 C4d the old input lives in the watcher (`LanguageRenders.rendered_sources`), so the binding also needs: after every render of a language, success or failure, each entry whose file no longer has the capture's identity is dropped (`_forgetting_changed_sources`, review of 97957bdf2 B1), because a native render reads every out-of-date page, not only its batch's | `test_language_renders.py`: `test_a_page_saved_during_another_batchs_render_loses_its_previous_version`; `test_mihr_english.py`: `test_a_previous_version_read_over_by_another_render_is_not_detected_here` |

Verification of 73b37ad42 (`audits/review-english-rst-fixes-73b37ad42.md`):

| Finding | Correction | Test |
| --- | --- | --- |
| Oracle totals misreported (13,431; "seven" edits) | 11,429 text edits equal, 999 refused, 0 different; eight edit kinds (§5b) | — |
| §6b still said "now" | Corrected | — |
| Moving the read time forward can hide a dependency (include, image) changed since the last read: Sphinx compares dependencies with the same read time | `publish_edit` refuses when any of the page's recorded dependencies is newer than the old read time (or cannot be checked) | `test_mihr_english.py`: an include changed since the last read is refused |
| Same-second ambiguity of the old capture | The English renderer keeps an old capture only when it is not racy and Sphinx's rule holds for it (`prewarmed_sphinx._english_captures`; since CP8 C4d `mihr_english._cached_doctree_is_capture`, with the clock floor for an observed capture) | live qualification |

Known limitations (render natively): a line appended after a paragraph's
last line (the `insert` must fall between two lines of one paragraph); a
single-line field paragraph wrapped onto a second line (its continuation
indentation is taken from the text start).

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
read time set to the new capture's modification time in Sphinx's unit,
never a later clock; §6a) last. Each destination must still be the revision it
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

## 6c. Wired into LiveHTML (P69), switch `BF_LIVEHTML_MIHR_ENGLISH`, off by default

- `prewarmed_sphinx.EnglishRenderer` / `_work_english`: a warm English Sphinx
  (managed tags, the same configuration and resource checks as the
  translated renderers). Since CP8 C4d it reads no English source. Each
  request carries the page's two captures inside its JSON line: *old*, the
  source this language's cached doctree was read from, with whether this
  language published it (`old_published`), and *new*, the saved source.
  Each request forks; the fork emits `builder-inited` (as each translated
  fork does) and runs `publish_edit`, which checks both captures against
  the worker's own environment. A refusal or failure ends the renderer; the
  watcher renders natively and starts a new one in an idle second. After a
  publication the renderer records the new read time.
- The watcher owns the captures (CP8 C4d, one read per save, shared by
  every language; no new persistence):
  - `SourceInventory.classify` reads each changed source once through
    `catalogue_capture.read` and hashes that capture; without a trusted
    inventory, `Coordinator.process` reads the one modified page.
    `Coordinator.source_captures` holds them beside `source_updates` and
    `build(captures=)` receives them.
  - `LanguageRenders.rendered_sources[code][name] = (capture, published)`
    is each language's previous version (the old input of §6 point 1). A
    source's entry is removed before a render that reads it and replaced
    only after the render succeeded, by a capture taken before the render,
    not racy, and whose file still has its identity afterwards
    (verify-after, §6a). `published` is True only when that language
    published the capture through MIHR. Discarding a renderer leaves the
    entries, so a restarted renderer publishes the next save (§M run 34).
  - Without a previous version the edit is not attempted ("not attempted:
    no previous source"): no hold, no request, the page renders natively.
  - Startup (owner decision Q1): with a trusted inventory and the adapter
    on, the watcher reads every English page once after startup settles
    (`LanguageRenders.observe_english_sources`), as observed entries for
    every language. With environment Git (CP8 C4e, owner decision Q2) no
    page is read: the watcher waits for the startup decisions
    (`LiveSnapshots.exact_startup`, at most `SERVING_READY_TIMEOUT_SECONDS`
    and not for the compaction that follows a record) and binds every page,
    with its inventory version, to each language whose startup snapshot was
    exact (`LanguageRenders.bind_startup_snapshots`); a language not decided
    in time is logged and not bound. A page's first edit reads its previous
    version from that commit once (`LiveSnapshots.startup_source`), as an
    observed capture: the commit proves the bytes, not who set the read
    time. Its read time is taken just before the English sources are staged
    (review of 3a760471a, B1), so a save during the staging, after Git read
    the page, gives a racy capture that is refused, not a capture whose
    version names other bytes. A render drops a binding whose file changed,
    as it drops an entry. A language whose startup snapshot was not exact
    renders its first edits natively. The English tree is staged once per
    batch and copied for each language (C4f).
  - The clock-floor rule moved to `mihr_english._cached_doctree_is_capture`:
    an observed capture must not be racy and its modification time must be
    older than Sphinx's read by more than a tick, with the floor; a capture
    the language published compares without the floor, as Sphinx does.
- `watcher.build`: an English batch of exactly one `.rst` event, with the
  renderer warm, holds the served view (`native_begin`), asks the renderer,
  and on success goes on exactly as after a native English render
  (`render acknowledged`, `native_commit`). Otherwise the native render
  runs as before. A one-source batch no longer discards the English
  renderer (`invalidate_warm(one_source=True)`); the translated renderers
  are discarded as before.
- Fixes found by the live runs: `_configuration_inputs` for a language with
  no catalogue; the REPEAT check applies only where the extension records
  REPEAT (translated HTML builds); a patch records the source position
  native Sphinx records (`source`, `line`, `rawsource`), so the published
  doctree indexes the next save (tests in both test files).

Live runs (`tests/conductor/english_edit.py`, `scripts/run-english.sh`,
4 s between rounds; each round is an edit and its undo, both saves):

| Run | Saves through MIHR | en visible, median / max | vi | fr |
| --- | --- | --- | --- | --- |
| baseline (`english-run2`, native) | 0 | 2,543 / 2,822 ms | 4,964 | 5,139 |
| `english-run10` (11 rounds after warm-up) | 22 of 24 | **483 / 529 ms** | 2,814 | 2,962 |
| `english-run11` (9 rounds after warm-up) | 18 of 20 | **490 / 509 ms** | 2,804 | 2,961 |

The two native saves are the first round, before the renderer is warm.

**Qualification of the 0.5 s figure:** it is the time of a save made
**after a pause**: each round starts 4 s after the previous one went idle.
A save made straight after the previous one went idle shows in about
**0.9 s** (the second page of `english-run16` and `english-run17`, §6e).
The 0.4 s difference is spent waiting for the source-snapshot repository's
locks before the English publication starts.
The publication itself takes 123–139 ms in the fork. vi and fr are still
native (point 6, next); they are faster than the baseline because the
English render no longer holds them up.

Checks under the managed configuration (`english-run11`, `english-run13`),
stated precisely: they cover the **final restored state only**. Each run
ends with the last save restoring the original source, and MIHR publishes
that save. For **one page** (`interface/selecting.html`) **plus
`searchindex.js`**, MIHR's publication of the original text is then
byte-identical to the native warm build of the same text. The sha256 files
are taken before the run (`en-native.sha256`) and checked after it
(`en-final.log`). A native English build afterwards finds "no targets are
out of date" (`after-build.log`). RST and both catalogues are unchanged
(`rst-status.log`, `po-final.log`). The intermediate, edited states are
not compared live; for those the evidence is the fixture tests in
`tests/translations/test_mihr_english.py`, which compare the page, both
search indexes and a following native build with native Sphinx.

The run logs are committed with a `.txt` suffix (`en-final.log.txt` and so
on), because the repository ignores `*.log`; that is why the reviewer
could not find them in deb3e66d2.

## 6d. Third review (deb3e66d2) and Find for English (P70)

Findings, each with correction and test:

| Finding | Correction | Test |
| --- | --- | --- |
| Pages that include the edited page keep the old paragraph (the manual has no `exclude_patterns`; `_common/other.rst` is included 12 times) | `publish_edit` refuses a page that another page includes (`env.included`, or another page's recorded dependency) | `test_a_page_other_pages_include_is_refused` |
| The old capture can predate Sphinx's read on a whole-second volume when the renderer starts more than 2 s after the save | `Capture.ambiguous_at(read_ns)`; `publish_edit` refuses an old capture ambiguous at Sphinx's read time (`racy()` is now `ambiguous_at(read_ns)`) | `test_an_old_capture_in_the_same_second_as_sphinx_read_is_refused` |
| Byte-identity evidence not committed; claim broader than shown | the three files are committed (`data/english-run11`, `data/english-run13`); claim reworded above | — |
| TD-1: ~55 lines in `watcher.py`; `_work_english` ~110 lines; duplicate import; magic timeout | `livehtml/english_edits.py` (`enabled`, `start`, `publish`); `_work_english` split into `_EnglishInputs`, `_start_english`, `_publish_english_in_fork`; `RENDERER_TIMEOUT_SECONDS` | existing suite |

Found by my own live check (`english-run12`, stopped after 5 rounds): Find
never answered English text that MIHR published. The resident Find reads
`searchindex.pkl.gz` (`search_index_builder`), which only a native build
wrote. `publish_edit` now stages that index too: the new public
`search_index_builder.document_records(app, doc, doctree)` replaces the
page's records in the environment's store and returns the aggregate, which
is written next to the native index and replaced before the environment.
Test: `test_the_english_find_index_equals_a_native_build_of_the_edited_source`
(records equal to a native build's).

Live (`english-run13`, 7 rounds after warm-up, 14 of 16 saves through
MIHR): en visible median 504 ms, Find answering the new text at a median
of 622 ms; vi 2,824 ms and fr 2,968 ms (native). The publication now takes
165–170 ms in the fork (was ~125 ms; the Find index costs ~45 ms here).

The page-to-Find gap (121 ms in `english-run13`) is not a torn view.
Until `native_commit`, the server serves English pages from the snapshot
taken by `native_begin` (`ServingState._page` reads `state.fallback`), and
`native_commit` installs the new Find view and ends the snapshot under the
same lock. The new text therefore cannot appear before Find.

The measurements agree:
- `english-run14` and `english-run19` record when the answering Find
  request was sent: 1.2–1.9 ms after the page first showed the new text,
  in every round (`find_ms.asked`).
- Those requests take about 120 ms, sent while vi and fr are rendering.
  A Find request sent once the server is idle takes 4.0–18.2 ms
  (`english-run19`, `find_ms.idle_request_ms`, 11 rounds).
- **It is the first search on a newly installed index, not load.**
  `english-run20` repeats the answering search at once, still while vi and
  fr render: the repeat takes 0.7–0.8 ms in every round
  (`find_ms.again_ms`), against about 122 ms for the first.
- A query never asked before, sent right after the repeat, takes 4.1–4.6 ms
  (`english-run21`, `find_ms.other_ms`, 5 rounds). So no answer cache explains the
  fast repeat.
- So the first search after each commit pays about 120 ms of lazy setup on
  the new resident index. Running one search inside `native_commit`, before
  the view is published, would move that cost before visibility. That is
  a possible follow-up, not done here.

## 6e. Fourth review (0a0085fff) (P71)

| Finding | Correction | Test |
| --- | --- | --- |
| The fork updated the English Find records and read time in its own copy of the environment only. The warm process kept the old ones, so the next publication of a **different** page wrote the first page's old Find records back, and pickled them into the environment. | `mihr_english.record_publication(app, doc, new, tree=None)`: the read time, the dropped doctree caches and the page's Find records. `publish_edit` calls it with the patched tree before pickling the environment; the warm renderer calls it after a successful fork, reading the published doctree from disk. | `test_a_warm_process_publishing_through_forks_keeps_each_page_published` (two pages, two forks; Find records equal to native, also after a following native build). Negative control: without the Find part of `record_publication` the test fails. |
| On a whole-second volume, the next save of a page that MIHR just published always renders natively. The read time is the capture's own whole-second time, so the old capture is always "ambiguous at the read". | **Known limitation, recorded and not fixed.** It costs speed, not correctness: such saves render natively. Both Reduced Manual volumes are APFS with nanosecond times, where it does not occur. | — |

Two-page live runs (`--second interface/undo_redo`). Each round edits
`interface/selecting`, then `interface/undo_redo` while the first edit
stays, then checks that Find still answers the first page's token and the
page still serves it:

| Run | MIHR saves | first page en / Find (median) | second page en | first still found and served |
| --- | --- | --- | --- | --- |
| `english-run16` | 16 of 20 | 499 / 620 ms | 911 ms | 5 of 5 rounds |
| `english-run17` | 16 of 20 | 510 / 630 ms | 902 ms | 5 of 5 rounds |

The 4 native saves in each run are round 0, before the renderer is warm.

Final state in `english-run17`: both pages and `searchindex.js` are
byte-identical to the warm native build. Copies of the native and final
index are kept (`searchindex.native.js.gz`, `searchindex.final.js.gz`).
`after-build` reads nothing.

In `english-run16`, `searchindex.js` did not match the pre-run checksum;
both pages did. **Settled: the pre-run index was stale.**
- Runs 11, 13, 14 and 16 started from index `5b8768f8ddb6`.
- Between run16 and run17, `interface/undo_redo` was rebuilt with no
  source change, and run17 started from `8eb2e4644c49`.
- Rebuilding only `interface/undo_redo` natively, then only
  `interface/selecting`: each rebuild reads exactly one source, and the
  hash taken after each one is `8eb2e4644c49`
  (`data/english-index-settle/searchindex-per-rebuild.txt`, which
  replaces the single hash taken after both).
- The MIHR final index of run16 equalled that native rebuild.

So `5b8768f8ddb6` was not what native Sphinx writes for the current
sources once `undo_redo` is read again. The single-page runs never re-read
`undo_redo`, which is why they matched it. The script now keeps both
copies of the index.

Open:
- The second page takes about 0.9 s to show, against 0.5 s for the first.
  **Diagnosis, from the `english-run17` watcher log:** the delay is not in
  the English adapter, whose publication still takes 153–191 ms. It comes
  from the private source-snapshot repository (`livehtml/source_snapshots.py`,
  the `private_git` locks):
  - every batch that follows a save without the 4 s pause logs
    `MIHR repository lock wait .en.lock 117–141 ms`, then
    `.fr.lock 495–543 ms` and `.vi.lock 533–558 ms`, followed by
    `observed …; not published (inputs changed during render)`;
  - the first page is saved after the pause, when the previous round's
    persistence has finished, and shows none of these waits.

  The batch's snapshot staging and the previous batch's background
  persistence contend for the per-language repository locks before the
  English publication starts. Changing that is mihr.git maintenance,
  which has a single owner, so it is left as a finding for that owner.
  It is not changed here.

## 6f. Interrupted publication under LiveHTML (`english-run19`)

`english_edit.py --interrupt` waits for the watcher's hold of the served
view (`MIHR synchronized native snapshot en`), which comes just before the
renderer is asked. After a delay that varies by round, from 0 to 207 ms
in 23 ms steps, it SIGKILLs the English renderer and its publishing fork.
Only this run's processes are killed: they are matched by this checkout's
`prewarmed_sphinx.py --english`. The publication itself takes 150–200 ms.

| Rounds | Delay | What was killed | Result |
| --- | --- | --- | --- |
| 1–7 | 23–161 ms | the renderer and its fork, mid-publication | `incomplete response`, native fallback in the same batch; the edit is visible (1.26–1.43 s) |
| 8–9 | 184–207 ms | the renderer only; the fork had finished | published by MIHR (183 ms); visible in 0.65–0.67 s |
| 10 | 0 ms | the renderer and its fork | native fallback; visible in 1.24 s |
| undo saves | — | (no renderer yet) | native |

Final state: the page and `searchindex.js` are byte-identical to the
native warm build, and `after-build` reads nothing. RST and catalogues are
unchanged. Every edit showed its text and was found by Find.

**Fixed kill points (review of 5b09b3934).** In the live run above no kill
provably landed after a file was replaced: every fallback read the page
again. `test_a_kill_after_each_replaced_file_leaves_native_sphinx_a_correct_result`
now covers those points directly. The publication runs in a forked child,
as in the renderer, and the child SIGKILLs itself right after `os.replace`
of each destination in turn: the doctree, the page, `searchindex.js`,
`searchindex.pkl.gz` and the environment (5 cases). A native incremental
build follows, then:
- killed before the environment was replaced (4 cases): the page is read
  again;
- killed after it (1 case): nothing is read;
- in every case: the page, `searchindex.js` and the English Find records
  equal those of native incremental Sphinx from the same start, record
  for record and in the same order.

The test found an ordering difference, which is now fixed. Native Sphinx
re-reads a page by purging it first, so the page's Find records move to
the end of the environment's store. `document_records` replaced the
records in place, so the Find index held the same records in a different
order. It now removes the page's records and inserts them again, exactly
as native Sphinx does.

**Kill of the whole LiveHTML, then restart (`english-run20`, last
round).** 80 ms after the served-view hold, the harness SIGKILLs the
LiveHTML process group: the watcher, the server, the renderers and the
publishing fork. The publication had not finished. LiveHTML is then
started again.
- The startup build read `interface/selecting` again in en, vi and fr,
  because the environment had not been replaced.
- It served the saved text 8.08 s after the save (restart 7.7 s), and Find
  answered it at 8.22 s.
- Final state: the page and `searchindex.js` are byte-identical to native,
  and `after-build` reads nothing. RST and catalogues are unchanged.

**Stale stage after a kill (review of 0c9c39706).** The run20 kill left
`.english-edit-3w0p2b16` (holding `page` and `tree`) in the English doctree
directory. When an English renderer starts, it now calls
`prewarmed_sphinx.discard_stale_stages`, which removes such stages. It
removes a directory only if:
- it is a real directory, not a symbolic link;
- its name has the stage prefix;
- it holds nothing but regular files with staged names.

Anything else is left in place. A stage's name carries the process id of
the watcher that made it (`.english-edit-<pid>-…`), and a stage is stale
only when that process no longer exists. So a second LiveHTML on the same
build folder keeps its in-progress stage (review of 35c42e552). A reused
process id keeps a stale stage, which is the safe direction.
- Test: `test_a_stale_english_edit_stage_is_removed_and_nothing_else`. A
  foreign file, a symbolic link and other files are kept.
- Live (`english-run21`): the run started with run20's leftover
  (`stages-before.txt`). The first renderer logged
  `MIHR English renderer removed 1 stale edit stage(s)`. The last round's
  kill and restart left a new stage, and the renderer after the restart
  removed it too. No stage remained at the end (`stages-after.txt`, empty).

This is SIGKILL of the processes, not power loss. Neither `cleanup()` nor
a `finally` block runs in a killed process. Recovery rests on the
publication order (§6): the environment is replaced last, so a kill
before that leaves the page outdated by Sphinx's own rule, and the native
fallback reads it again.

## 6g. Translations after an English edit: the probe (design input)

`scripts/rst_edit_oracle.py --language vi` applies the English adapter's
patch to the **vi** cached doctree and compares it with native Sphinx's vi
read of the edited source. Its setup: the Reduced Manual, the checkout's vi
catalogue copied and compiled in the scratch root without fuzzy entries,
3 paragraphs per page, the same eight edit kinds.

| Edit | Equal | Different | Refused |
| --- | --- | --- | --- |
| append | 149 | 0 | 2 |
| first-word | 149 | 0 | 2 |
| mid-markup | 134 | 0 | 16 |
| delete-line | 30 | 0 | 10 |
| two-paragraphs | 116 | 0 | 32 |
| **rewrap** | 0 | **79** | 2 |
| blank-inside, indent (structural) | — | 0 accepted | 162 |

These counts apply once the patched paragraph carries what Sphinx's Locale
transform records for a message without a catalogue entry
(`translated=False`). Without it, every accepted edit differed in that
attribute only (first pass).

**Rewrap is different by design, and it decides the vi and fr adapter.**
The msgid is the paragraph's text with its line breaks normalized. Joining
two lines therefore keeps the message, and native vi keeps the
translation, while the patch shows English. For a translation, the patch
must depend on the catalogue:
1. **New msgid equal to the old one:** the translated page does not
   change. Keep the translated node; only source positions move.
2. **New msgid with a non-fuzzy catalogue entry:** render natively
   (refuse), unless it is later shown that the translated text can be
   parsed and patched as the PO adapter does.
3. **New msgid with no entry, or only a fuzzy one:** the English patch,
   marked `translated=False`. These are the 578 wording edits that
   matched above. In vi the 79 re-wraps differed (case 1), and 226 edits
   were refused, 162 of them structural; in fr 75 re-wraps differed and
   4 matched.

**Still open before implementation:**
- the translated pipeline's own state: compile receipts, shard `.mo`, the
  REPEAT records (`_check_repeat` applies to translated builds) and the
  MIHR markers;
- the translated renderers are discarded on any RST change today
  (`invalidate_warm`);
- fr, same probe (`data/vi-oracle/fr-pass.txt`): append 149, first-word 149,
  mid-markup 134, delete-line 30 and two-paragraphs 116 matched; rewrap
  75 different and 4 matched (those messages have no fr entry); 0 other
  differences;
- the probe compares doctrees, not pages and Find.

**Conditions from the review of §6g (audits/review-english-kill-and-vi-design-0c9c39706.md),
to meet before or while building:**
1. Decide "translated or not" from the compiled catalogue the build uses
   (the per-document shard `.mo`), not from the `.po`. While a catalogue
   compile is pending, render natively.
2. Publish vi and fr through the normal render tickets and receipts, and
   record the repository pins with the new source snapshot.
3. Confirm that the per-document shards and the direct-common file do not
   depend on which messages a page uses.
4. Check reading hints and translated Find separately. Extend the probe to
   already-translated and fuzzy cases, and compare HTML and Find, not only
   doctrees.

Order: re-wraps (case 1) first, then untranslated text (case 3). Case 2
(already translated) stays on the native path.

This section is design input; nothing of it is implemented yet.

## 6h. Translations after an English edit: how the translated build state constrains it

What reading the code established (review conditions of §6g):

1. **Catalogue authority (condition 1).** A translated page is rendered
   from its own shard (`.i18n_shards/locale/<lang>/LC_MESSAGES/<doc>.mo`).
   `smart_mo_compile` assigns each message to shards by the PO's `#:`
   locations (`_msgid_to_locations`, `_resolve_location`). So a new msgid
   that is translated for another page, but not listed for this one, is
   **not** translated on this page natively either. The decision must look
   up the page's own shard, the way Sphinx's Locale transform does: a
   message is translated when the catalogue returns a non-empty text
   different from the msgid. Fuzzy entries are never compiled. A pending
   compile shows as a non-empty render ticket, or as a receipt whose
   `input_signature` differs from the PO's (the check `_start_render`
   makes for prewarmed renders). Either one means native.
2. **Shards and direct-common (condition 3).** Shards depend on the PO and
   on the layout of RST paths (`_hash_shard_layout`), not on page text.
   `.direct-common.json` lists static resources (`prepared_tree`), not
   messages. A text edit changes neither.
3. **Tickets and receipts (condition 2).** A translated render goes
   through `render_acknowledgement.run_sphinx`. That needs `ticket.json`
   in the proof directory, written by `i18n_shards._start_render` at
   `builder-inited` under `render_lock`, plus a completion marker for each
   ticket document. For an RST-only batch the ticket normally holds no
   document (no PO change is pending), so nothing is acknowledged.
4. **Environment Git, the hard part.** With authoritative environment Git,
   the default in the soak lane, a translated environment is published
   through pins (`mihr_multi_render.reconcile_generation`,
   `_stage_environment`, `environment_authority`). The single-document
   prewarmed path refuses outright under authoritative Git
   (`prewarmed_sphinx._child`: `return 1`). Replacing a translated
   `environment.pickle` directly, as the English adapter does, would
   bypass the pin. Pins belong to the mihr.git maintenance owner.
5. **English environment Git (found while reading).** English keeps a Git
   baseline, but no pins (`bootstrap_environment_git`). After a native
   English render the watcher refreshes that baseline (`code not in
   renderers`). After a MIHR English publication the English renderer is
   kept, so the baseline is **not** refreshed. A restart after a MIHR
   English publication therefore starts from an older baseline. That is
   safe as far as I can see, because it holds an older read time and the
   page is read again, but it costs a re-read. Refreshing it costs about
   250 ms (`fast_import`) on the critical path. **Question for review.**

**Proposed increments:**
- **T1, non-authoritative lane only** (`BF_LIVEHTML_ENVIRONMENT_GIT_AUTHORITATIVE=0`,
  the pickled-environment lane): a warm translated renderer per language
  with the same structure as the English one. It runs through
  `run_sphinx`, so `ticket.json` is written by `builder-inited`. It refuses
  when the ticket is not empty or the PO signature differs. Each paragraph
  is decided by §6g:
  - same msgid: keep the translated node, and move only its line;
  - translated in the page's shard: refuse;
  - otherwise: the English node, marked `translated=False`.

  REPEAT records are re-extracted from the patched tree and must equal a
  native read's (to be probed). Reading hints are refused, as for English.
  Publication: doctree, page, `searchindex.js`, then the environment last.
  Translated Find stays as today: `publish_search` after "render
  acknowledged", from the PO and sources. Under authoritative Git, T1
  refuses, so vi and fr stay native.
- **T2, authoritative lane:** publish the translated environment through
  a pin. This needs the mihr.git owner's design. Not started.

Order inside T1: same-msgid re-wraps first, then untranslated text; the
already-translated case stays native.

### 6h-1. Review of §6h (9b6f4a7e9) and the decisions taken

The review is `audits/review-translated-design-6h-9b6f4a7e9.md`. The
coordinator relayed its recommendations, which are covered by Hoang's
standing approval for autonomous development:

- **A.** Build T1 now, with environment publication as a separate last
  step that T2 can replace. The soak lane (authoritative environment Git)
  keeps vi and fr native until T2. The product default is
  non-authoritative (`build_config.py`: `environment_git_authoritative =
  False`), so T1 covers the lane an ordinary LiveHTML user runs. The T2
  design is drafted below (§6h-4).
- **B.** A stale English baseline is safe. Refresh it off the critical
  path: at idle after a delay, and at shutdown. Add a two-page
  kill-and-restart test.

### 6h-2. T1 as implemented

- **Decision per paragraph:** `mihr_english.translate_patches`, with the
  page's catalogue from `page_catalogue`. That is Sphinx's own domain
  (`docname_to_domain(doc, gettext_compact)`) and precedence, read from
  the `.mo` files as they are now, so no gettext cache is consulted.
  1. Same message, cached paragraph translated: the cached paragraph,
     with the new raw source, source and line.
  2. No translation: `translated=False`. Identical translation:
     `translated=True`.
  3. A translation to apply, a `#noqa` translation, or a paragraph with
     more than one message: refused.
- **The page's catalogue is an input.** `publish_edit` takes the
  signatures of the page's `.mo` files before deciding and compares them
  again after staging, before anything is replaced. A compile in between
  is refused. Test:
  `test_a_catalogue_replaced_during_the_publication_is_refused`. A pending
  compile is refused too, through the render ticket (below).
- **Tickets and receipts.** The watcher calls the translated render
  (`render_acknowledgement.run_sphinx`, `prewarmed=True`,
  `require_complete=True`) with the renderer's `run` as the runner.
  `builder-inited` in the publishing fork writes `ticket.json` under the
  language's render lock, as every translated render does, and checks the
  receipt's PO signature (`PREWARMED_RENDER`). A non-empty ticket is
  refused. With an empty ticket nothing is acknowledged, exactly as for a
  native render of an RST-only batch. A language that needs native
  preparation (`needs_native_preparation`) is not attempted.
- **Environment publication** stays the separate last step of
  `publish_edit`: stage the pickle, then replace it last. T2 replaces only
  this step.
- **Served view, the missing precondition.** The vi and fr Find is built
  from the PO and the RST sources (`index_builder_argv`: `--po`, `--rst`).
  It is not built from the doctrees or the HTML, so it does not depend on
  how the page was rendered. T1 keeps the native translated protocol
  unchanged:
  1. `native_begin` (the hold) before the publication;
  2. the publication (page, doctree, `searchindex.js`, then the
     environment);
  3. "render acknowledged";
  4. `SearchUpdate` → `publish_search`: the PO-built Find, checked by
     `verified_search_seed` and the source inventory;
  5. `native_commit`.

  The served view moves from the previous page and Find to the new page
  and Find in one commit, exactly as after a native vi render. A refused
  or failed publication goes to the native render under the same hold.
  The live harness now measures Find per language, with `vi_page_first`
  and `fr_page_first`.
- **Watcher.** `edit_renderers` holds one warm renderer per translated
  language. It is kept across one-page batches and discarded with the
  language's other renderers on any other batch, refusal or failure.
- **Tests.** `tests/translations/test_mihr_english_translated.py` covers:
  - a re-wrap, an untranslated message, a fuzzy message and an identical
    translation, each against native incremental Sphinx (page and
    `searchindex.js`), plus a following build that reads nothing;
  - the translated-message refusal;
  - the catalogue race;
  - the page's own domain;
  - SIGKILL after each replaced file, for a re-wrap and for an untranslated
    edit. A re-wrap does not replace the index, so that combination is
    skipped.

  `tests/livehtml/test_english_edits.py` covers the watcher side.
- **Reference found by the tests.** After an edit that removes a word's
  only page, native *incremental* Sphinx keeps the term with no pages
  (`"last": []`), but a fresh build drops it. The reference is native
  incremental, as in the English kill test.

### 6h-2a. Review of 57b3eb93c, resolved

| Finding | Correction | Test |
| --- | --- | --- |
| The shutdown refresh ran after a watcher failure, and could promote a half-rendered environment | Refreshed only on a clean exit: the loop ended, or Ctrl-C between batches (`clean_exit`, `in_batch`); and after `coordinator.close()`, once the background save has finished (`english_edits.shutdown_baselines`) | `test_shutdown_refreshes_due_baselines_only_after_a_clean_exit` |
| The idle refresh checked only waiting sources | The guard `prime` uses (no waiting source, PO or Find work), plus no background environment save running (`english_edits.due_baselines(idle=…)`) | `test_a_baseline_is_refreshed_when_due_and_only_at_idle` |
| A page with no `.mo` at decision time skipped the catalogue re-check | `catalogue_candidates`: the existing files plus each locale directory's own path for the page's domain; `catalogue_versions` records an absent file as `None` | `test_a_catalogue_that_appears_during_the_publication_is_refused` |
| No test of the watcher's sequence | The watcher's build is a closure of `run_live`, and its only end-to-end check is the live run. The harness now records, per round and per translation, whether the log follows hold, then publication, then acknowledgement, then the commit of page and Find (`english_edit.sequence`, unit-tested), plus `vi_page_first`/`fr_page_first`. A kill after a translation's publication and before its Find update (`--kill-before-find=vi`) is added to the live runs | `tests/conductor/test_english_edit_sequence.py`; live runs |

### 6h-2b. Reduced Manual results for T1

**Probe** (`rst_edit_oracle.py --language vi|fr --per-page 3`, through
`translate_patches`; `data/vi-oracle/*-pass3-translate-patches.txt`):

| | accepted, equal to native | different | refused |
| --- | --- | --- | --- |
| vi | 657 (79 re-wraps) | 0 | 226 |
| fr | 657 (79 re-wraps) | 0 | 226 |

The probe's catalogue is one compact 11 MB `.mo`, read on every edit, so
the probe's adapter time (median 43 ms) is not the LiveHTML time. A shard
holds only the page's messages.

**A defect found by the first live run (run22).** The renderer never
published. On each one-page batch, `invalidate_warm` discarded the
translation's prewarmed PO renderer through `discard_renderer`, which now
also closed the edit renderer. Corrected: `discard_renderer(code,
edits=False)` for a one-page batch. The watcher now logs why a
translation's English edit was not attempted.

**Live runs** (`NONAUTH=1`, the pickled-environment lane; `ENGLISH=1`;
`interface/selecting`; evidence `data/english-run25`, `-run26-killfind`,
`-run27-two-restart`). Times are medians of rounds 1–9:

| | en | vi | fr |
| --- | --- | --- | --- |
| run22, vi/fr native | 0.50 s | 2.79 s | 2.97 s |
| run25, vi/fr through T1 | 0.50 s | **1.11 s** | **1.29 s** |

- Every round followed the sequence: hold, publication, acknowledgement,
  then the commit of page and Find (`order`: vi and fr true in all 10).
  English Find never came before its page.
- The vi and fr publication takes 120–145 ms. The rest of the translation's
  time is its PO-built Find update and the languages' order (en, then vi,
  then fr).
- Each round's restore save (back to the original text, whose message is
  translated) was refused and rendered natively, as designed: 10 times in
  vi and 10 in fr.
- Finally, the page, `searchindex.js` and `searchindex.pkl.gz` of vi and fr,
  and the English page and index, equal the native warm build. A
  following native build of en, vi and fr reads nothing. RST and PO
  checksums are OK, and no stage is left.
- **run26, kill before Find:** LiveHTML was killed just after vi's
  publication, before its Find update (`find_committed_before_kill:
  false`). The restart read nothing again for vi (its environment had been
  replaced) and read fr's page (not yet published). It served the saved
  text in 7.8 s. Final files equal native; the after-build reads nothing.
- **run27, two pages, kill and restart:** both pages were edited and
  published in all three languages (rounds 0–1). Then LiveHTML was killed
  during the English publication and restarted (7.6 s). Final files equal
  native; the after-build reads nothing.

**A separate finding: translated Find and untranslated English text.**
The vi and fr Find (built from the PO by `index_builder`) does not answer
the English words of an untranslated message on a translated page. This
holds natively too: in run22, where vi/fr rendered natively, no round's vi
or fr Find answered the edit's token. The harness therefore waits only for
English Find. Whether a translation's Find should index untranslated
English text is a product question, separate from T1.

**run26 restart evidence** is in the repository:
`data/english-run26-killfind/watcher-english-restart-2.log.txt`. At
startup vi reads nothing again; fr reads `interface/selecting`.

**A finding that is not T1.** In this lane every startup logs `LiveHTML
environment Git unavailable for vi|fr: Protected environment commits are
not retained`, in run22 (vi/fr native) as well. The receipts in the
fixture's build root keep pins from earlier authoritative runs, while each
harness run uses a new private Git directory. This is a property of the
harness (lane switch on a reused fixture), recorded for the mihr.git
owner. It does not change any output above.

### 6h-2c. The per-language renders as a component (review of ec4d43c94)

The body of `run_live` that renders one language for a batch is now
`watcher.LanguageRenders`: the warm compilers and renderers, `prime`,
`invalidate_warm`, `build` and `publish_search`. `run_live` builds one and
uses its methods. The rule for which warm renderers a batch closes is
`LanguageRenders.batch_discards`.

`tests/livehtml/test_language_renders.py` uses a fake launcher, serving
process and renderer, and covers:
- the whole sequence of a published edit: `native_begin`, the edit through
  the translated render, the acknowledgement, the PO-built Find, then
  `native_commit`;
- a refused edit: the native render under the same hold;
- no warm edit renderer: native;
- the batch rule;
- run22's defect.

Negative control: with the run22 defect put back (a one-page batch closes
the edit renderers), 3 of the 7 tests fail.

### 6h-2d. run28: a fresh build folder, the baseline refresh, and a reference question

run28 (`BUILD=build/tests-t1`, a new build root; `BASEWAIT=9`;
`data/english-run28-clean-baseline`, including `watcher-english.log.txt`):

- No "Protected environment commits are not retained" message: environment
  Git works for vi and fr in a fresh build folder.
- **The baseline refresh at idle is exercised:** in the last round the edit
  stayed saved for 9 s, and en, vi and fr each logged `LiveHTML
  environment Git prepared` after the 5 s delay (`baselines: [en, fr, vi]`).
- Timings and order as in run25: vi 1.09 s, fr 1.28 s, en 0.48–0.53 s;
  order true. The pages and `searchindex.pkl.gz` equal the reference. The
  after-build reads nothing.
- **`searchindex.js` differs from the reference in en, vi and fr.** The
  reference here is the *fresh* warm build. The final index has:
  1. **no `indexentries`.** Native Sphinx 9.1's incremental build loses
     the index entries of every page it does not read again:
     `IndexBuilder.load` restores the terms and titles, but not
     `_index_entries`. Checked on a small project: a fresh build has the
     glossary entry, and a native incremental build after an edit of
     *another* page has `{}`. In run28 the first native render of round 0
     (en before its renderer was warm, and vi/fr restore saves) dropped
     them. The MIHR paths kept what they found (`NativeIndexUpdate` leaves
     `indexentries` untouched).
  2. **empty term lists for the removed edit tokens** (`"enedit0000x":
     []`). That is native incremental behaviour too (§6h-2).

  In the reused `build/tests` folder both had already happened before
  run20, so its reference matched. **A question for the owner:** where a
  page's edit is published by MIHR while other pages have index entries,
  MIHR keeps those entries (equal to a fresh build) and native incremental
  Sphinx drops them. "Equal to native" and "equal to a fresh build" then
  differ. My recommendation: keep the entries, and treat native's loss as
  a Sphinx defect that a managed native build could repair. Not changed
  until decided.

  **Decided and corrected (owner 2026-12-19 01:01 UTC, LEDGER P92).** The
  entries are kept. The cause: Sphinx feeds the search index during the
  write phase, after the environment is pickled, so
  `env._search_index_index_entries` is always pickled empty, and
  `IndexBuilder.load` does not restore it from `searchindex.js`.
  `build_files/extensions/native_index_entries.py` is set up from
  `search_index_builder`, so the configured extensions list and every
  environment stay as they are. It wraps the builder's `load_indexer`,
  keeps the `searchindex.js` data Sphinx has just parsed (no second parse),
  and puts back the entries of the pages Sphinx keeps. Pages Sphinx writes
  again are fed as before, and entries of removed pages are dropped. The
  native `searchindex.js` format is unchanged. Tests build a small project
  fresh and incrementally: after an edit of another page, an edit of the
  page itself, and a page's removal, the incremental index entries equal
  the fresh build's. The negative control, without the extension,
  reproduces the loss.

  **Live check (runs 29-33, fresh build root `build/tests-t2`, LEDGER
  P93).** In every run, the final `searchindex.js` keeps all 220
  `indexentries`, the same as the fresh build. In run29, the reference is
  the fresh build that started before the fix had been carried into the
  first native render, and the only remaining difference is the known
  empty term lists of the removed edit tokens. In runs 30-33, en, vi and
  fr each end with the page, `searchindex.js` and `searchindex.pkl.gz`
  equal to the reference.

  Two harness lessons from the same runs. Neither is a code change:
  - Runs 29 and 30 omitted `NONAUTH=1`, so they ran the authoritative
    Git lane. There, vi and fr English edits render natively by design
    until T2. They are not a regression.
  - With `NONAUTH=1` and `PAUSE=1` (run31), every round after the first
    stayed native. After a native render the watcher discards the warm
    renderers and primes new ones only after one full second with no
    event and no pending Find, PO or source work. A save every second
    never leaves that gap. With `PAUSE=3` (run32) the edits publish
    through MIHR again: en 0.48-0.51 s, vi 1.04-1.15 s, fr 1.22-1.39 s.
    Run28's PAUSE=1 rounds only just fitted. **Finding:** the warm
    renderers' restart waits for a full idle second, so saves less than
    about a second apart stay native. Starting the prime once the batch's
    Find and PO work is done, instead of after a quiet second, is a
    watcher change (TD-1), recorded here for the next increment.
  - A control run (run33) without a proposed exemption from the 20 ms
    startup floor behaved the same as run32. The exemption was therefore
    not needed, and it was not committed.

  **Review of f257bbf32 (LEDGER P95).** The first fix kept every entry but
  was not byte-identical to a clean build:
  - When an edited page shares an index term with a kept page, the term's
    references came out in another order, because restored pages entered
    `_index_entries` first. The unit tests sorted the references before
    comparing, and the live page has no index entries, so neither caught
    it.
  - The extension now also wraps `dump_search_index`. It orders
    `_index_entries` by page, as a clean build feeds them, and drops the
    empty term lists `prune` leaves for words no page holds any more. The
    owner's reference is the clean build, and deleted entries are removed.
  - Kept pages always take their entries from the loaded `searchindex.js`,
    even in a warm process, so correctness no longer depends on the
    watcher discarding renderers after a native render.
  - Missing private names (`load_indexer`, `dump_search_index`,
    `_index_entries`, `_mapping`, `_title_mapping`, `formats`) stop the
    build with the Sphinx version checked (9.1).
  - The tests now compare `searchindex.js` byte for byte with a clean build
    of the same sources, in en, vi and fr, serially and with `-j 4`. The
    catalogues translate an index entry (`gettext_additional_targets =
    ['index']`) and a glossary term. The cases are an edit of a page
    sharing a term, an edit of the entries, a changed translation of both,
    a removal, an addition and a warm process's stale memory.
  - Negative controls: without the ordering, the shared-term cases fail;
    without dropping empty terms, the removal cases fail; native Sphinx
    alone loses the entries.

  **Upstream.** This is Sphinx issue
  [#12599](https://github.com/sphinx-doc/sphinx/issues/12599) ("indexentries
  section missing results from search index following non-fresh project
  rebuild"). Pull request
  [#14877](https://github.com/sphinx-doc/sphinx/pull/14877) ("preserve index
  entries across incremental HTML rebuilds") is open. Both were found by the
  reviewer through GitHub search; their contents have not been read here.
  Two points to check against #14877: whether it restores the entries in a
  clean build's page order, and the separate empty-term-list behaviour of
  `prune`. Once a released Sphinx carries the fix, this extension can be
  removed for that version; the version check shows when.

### 6h-3. B: the English (and T1) environment Git baseline

After a successful English edit (English or T1), the watcher no longer
bootstraps that language's environment Git baseline on the critical path.
It records `baseline_due[code]` and refreshes it:
- when idle, `BASELINE_DELAY_SECONDS` (5 s) after the last edit, and only
  when no source, PO or Find work is waiting and no background environment
  save is running;
- at shutdown, for every language still due, after a clean exit only.

A native render of that language refreshes it at once, as before. A
SIGKILL skips the shutdown refresh. The older baseline is then safe, at
the cost of a re-read of the edited pages after a restart. The two-page
kill-and-restart run checks that.

### 6h-4. T2 draft: an English edit under authoritative environment Git

The owner is this component (Conductor), unless the mihr.git design names
another. It must keep the single-owner rule of mihr.git maintenance.

- An English edit keeps the compiler generation (empty ticket). T2
  therefore publishes a new environment revision **for the same
  generation**:
  1. `environment_git.commit_authoritative(parent_pin, before_env,
     {doc: read_us}, compiler=compiler_identity(ticket), serving=None)`;
  2. `make_pin`;
  3. `drop_native(environment)` before any page or doctree is replaced,
     as in `_publish_files`;
  4. replace the files;
  5. record the pin in the receipt under the render lock.
- What is missing: a receipt write that records a new pin for an
  acknowledged generation **without documents**. Today pins are written
  only by `acknowledge_reconciled` for a ticket's documents. That needs a
  new receipt operation, reviewed with the mihr.git owner's lock rules
  (the run17 lock waits, and "inputs changed during render").
- Kill points: before the commit (native), after the commit but before
  the receipt (the receipt's pin is still the parent, so recovery starts
  from the parent and re-reads the page), and after the receipt.
- Not started until T1's live runs pass.
- **Settled before starting (review of 57b3eb93c):**
  1. **Owner of the new receipt operation.** The receipt and the pending
     invalidations have one owner module, `compiler_receipt.py` and
     `pending_invalidations.py` (LEDGER T5). Its object store has another:
     `MihrRepository` (P47). The new operation, "record a pin for an
     acknowledged generation without documents", goes into
     `pending_invalidations.py` next to `acknowledge_locked`, under the same
     render lock. It is not written from `mihr_english` or the watcher. The
     Git commit stays in `EnvironmentGit.commit_authoritative`. Both modules
     are maintained by this component (the Conductor). No second writer is
     added.
  2. **Binding to the edited source: a separate "edit" pin kind.** A
     partial pin must leave the generation's refused pages pending
     (`acknowledge_locked`, `pending_invalidations.py:236`). An English
     edit leaves none pending, so a partial pin would be refused. That
     rule is **not** weakened (review of 5700bab4c). T2 adds its own kind,
     `PIN_EDIT`:
     - it is written only with an empty pending set, for the acknowledged
       generation (`rendered_generation == compiled_generation`), by the
       new `pending_invalidations` operation, under the render lock;
     - its `sources` maps each edited page to
       `environment_authority.source_versions` of its RST, from the edit's
       capture;
     - its parent is the previous pin (complete or edit), so recovery can
       fall back one step;
     - recovery rule: verify the store and the revision as for a complete
       pin; then, if any `sources` entry no longer matches, the edit pin is
       not used. Recovery starts from its parent, and the changed pages are
       read again because their RST is newer than the parent's read time.
       Nothing is reopened in the ticket, because nothing was pending.
     - Tests before any use: an edit pin is refused while pages are
       pending; it is refused for an older generation; with a matching
       source it is used; after a source change it falls back to the
       parent and native Sphinx re-reads the page; a kill after the commit
       and before the receipt leaves the parent pin; a partial pin's rule
       is unchanged (the existing tests).
  3. **First, "inputs changed during render" (run17).** It must be
     resolved before T2 writes a pin in that window.

     **Resolved as a correctness question (2026-12-19, LEDGER P90).** The
     message comes from `livehtml/source_snapshots.LiveSnapshots._persist`.
     It is the background durable record of the source snapshot a batch
     rendered from, and it is not part of the receipt or the environment
     pin. In `english-run17`, every one of the 15 "not published" records
     (5 rounds × en, vi, fr) belongs to a batch whose sources the next
     save had already changed by the time its background record ran. Each
     is followed by a `MIHR durable acknowledgement` of the next batch for
     the same language, so no visible generation is left without a durable
     snapshot: the superseded one is kept as observed, and the newer one is
     published. This is the intended rule: a snapshot is published only if
     it still matches the files. It does not touch T2's window, because
     the `PIN_EDIT` receipt operation is written under the render lock and
     verifies its own `sources` (from the edit's capture) at recovery. T2
     is therefore not blocked by it.

     **What remains is latency, not correctness.** The order in the log is:
     - `STAGE6 batch started`;
     - lock waits of 137 ms (en), 525 ms (vi) and 535 ms (fr) on the
       per-language snapshot locks, with the background record of the
       previous batch (`unchanged()` then `commit_snapshot()`) and the new
       batch's `stage()` contending;
     - only then `MIHR synchronized native snapshot en` and the
       publication (162 ms).

     That contention is the extra 0.4 s on the second page. Possible
     remedies, such as letting a newer staging supersede a pending
     background record instead of waiting behind it, change the snapshot
     repository's protocol, so they go to its maintenance owner with this
     evidence. They are not made here.

### 6h-5. T2 implemented: edit pins (LEDGER P98)

As settled in §6h-4, with these specifics:

- **Receipt:** `pending_invalidations.edit_pin_base_locked` checks, and
  `record_edit_pin_locked` writes, `PIN_EDIT`. It requires the
  acknowledged generation (compiled = rendered), nothing pending, an empty
  ticket, and a receipt that still names the parent the edit started from.
  The base is the parent complete pin, the parent edit pin's base (sources
  accumulate), or, when the environment was the native pickle, the
  completed pin. The fragment base is dropped, so the next catalogue
  generation renders natively once and records a new one.
- **Validation and recovery** (`environment_authority`): an edit pin is
  valid for the rendered generation with a complete base for the same
  identity. It is written only with nothing pending, but stays valid while
  a later catalogue generation is pending, as a complete pin does. The
  first version required nothing pending at read time too. The review of
  e485d97a found that the first PO change after an English edit then
  rebuilt the whole language; this is corrected and tested by rendering. `prepare_native` uses it while its sources match; otherwise it
  materializes the base, and native Sphinx reads the edited pages again.
  Retention protects the base.
- **Publication** (`mihr_english.EnvironmentEdit`, `publish_edit(edit=...)`):
  1. check the pin can be recorded;
  2. stage the doctree, page and index;
  3. read the source versions, then check the source once more;
  4. commit the new read time to Git (`commit_authoritative`; from the
     native baseline when there is no pin);
  5. drop the native pickle;
  6. replace the doctree, page and index;
  7. record the edit pin last.
- **Lock:** the render lock is the one `i18n_shards._start_render` took for
  the ticket. The fork keeps it, so the pin is recorded under the same lock
  as its ticket. The first live run (run37) deadlocked by taking it again,
  which the renderer's timeout ended. Native renders followed, and the
  files were correct.
- **Renderer:** under authoritative Git the warm renderer recovers the
  receipt pin's environment, as the prewarmed translated renderer does. It
  refuses to start with a partial pin, or with a guarded pickle that has no
  pin. After each edit it continues from the pin the edit recorded.
  `english_edits.needs_preparation` lets a complete or edit pin through.
- **Tests:** `test_mihr_edit_pins.py` has 11 tests, each ending equal to a
  clean native build:
  - an edit is recorded as an edit pin;
  - a native render afterwards reads nothing;
  - a later save falls back to the base;
  - two edits accumulate sources over one base;
  - kills before the commit and before the receipt leave the parent pin;
  - an edit is refused while a generation is pending;
  - an older generation or a changed parent is refused;
  - an edit pin is invalid once pages are pending;
  - an edit of the native environment takes the completed pin as base and
    drops the pickle, and is refused without one.
  - Negative controls: without the source check, the later-save case
    fails; without the drop, the native-environment case fails.
- **Live (run38, Git-authoritative lane, `PAUSE=3`):** vi and fr publish
  every round through edit pins, in 1.25-1.32 s (vi) and 1.45-1.50 s
  (fr). The native renders of the same lane took about 4.8 s and 5.0 s in
  run29/30. All 11 final files equal the reference. Each restore save,
  back to translated text, is refused and recovers from the base.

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
