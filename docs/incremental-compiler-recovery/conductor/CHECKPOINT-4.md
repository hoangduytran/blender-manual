# Checkpoint 4: adaptive rendering boundary selection

Status: in progress (2026-12-18). Reduced Manual only. Ledger rows from P36.

## Scope

The program names this checkpoint and nothing more; its content follows the
boundary ladder of Checkpoint 3 (phase 3B): exact fragment, containing node,
containing subtree, section or document, conventional Sphinx. For every
changed record MIHR should use the smallest boundary it can prove, and fall
back only as far as needed.

Where the boundary is today (after CP-3):

| Situation | Boundary today | Why |
|---|---|---|
| Changed message, eligible node, page in the retained pool | node (marker path) | CP-3 |
| Page outside the pool of the last native render | whole save native | the page has no bound baseline |
| More than 12 pages in one save | whole save native | per-generation bound |
| One refused message in any page | whole save native | one generation publishes all pages, the environment, the search index and the serving commit together |
| REPEAT labels: terms, section titles, field names (about 37 % of translated messages) | native | navigation hints and REPEAT verification are global (CP-8) |

Increments:

1. **On-demand binding** (this note, P36): a page outside the pool is bound
   in the MIHR process itself. Its occurrences come from the current read
   form (a translated node keeps its English `rawsource`, its gettext
   identity); Sphinx renders the current state with a marker on each
   occurrence; the render without markers must be the published page's body,
   exactly once; every bound element is checked byte for byte in the page.
   A page that is not Sphinx's render of the current state is never bound.
   The pool keeps this generation's pages and the most recently bound others,
   up to 12.
2. Per-document native fallback inside one save: waiting for Hoang's decision
   (it changes how a generation is published and when Find and HTML become
   visible).
3. Section titles: boundary is the page, its local table of contents and its
   search titles; other pages show them through `:ref:` labels, toctrees with
   depth and navigation hints. Titles are REPEAT labels, so this follows CP-8.

## Increment 1 evidence (Reduced Manual, marker switch on)

Workload: 24 pages, two messages per page, three pages per save moving
through the list (`soak.py --rotate 3`), so pages keep leaving and
re-entering the 12-page pool. 30 rounds, vi and fr, then two oracle runs.

| Run | Native saves | On-demand bindings | Ack median / P95 vi | Ack median / P95 fr | Page current fr (median / P95) | Oracle |
|---|---|---|---|---|---|---|
| 1 (`/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/cp4/bind/run1-overlap/`) | 9 of 56 (two pages) | — | 431 / 1,703 ms | 741 / 3,316 ms | 745 / 4,419 ms | identical |
| 2, after the fixes | 0 of 56 | 72 | 428 / 548 ms | 744 / 906 ms | 748 / 911 ms | identical |

Restart identical, rollback verified, idle without batches, PO checksums
unchanged in both runs. Batch median 218 ms (62 batches).

Run 1's native saves had two causes, both fixed and covered by tests:

* Sphinx writes a figure's legend inside the caption's `<figcaption>`, so the
  caption's bound element contained the legend's: the page could not be
  spliced. The inner element (legend) stays bound; an enclosing element is not
  bound and that caption goes native.
* A translation that grows a full table past its character bound refused the
  save. Unchanged rows are now released from the end of the page; changed
  messages alone past the bound are still refused. A page whose table no
  longer holds a changed message is bound again on demand.

The refusal reason of the node boundary is now printed
(`MIHR marker boundary refused in <doc>: <reason>`).

## Increment 2: up to 32 pages in one save

`MAX_MIHR_DOCUMENTS` (pages one generation may update) 12 → 32; the retained
pool of bound tables is a separate bound, `MAX_MIHR_POOL` = 12 (a generation's
own pages are always retained). Native seeding of 13–32 pages now reads
serially (`jobs=1`, as for every MIHR-tracked save): slower than a parallel
native build if such a save falls back.

Reduced Manual, marker path, one save edits 24 pages (48 records):

| | Native saves | Ack median vi / fr | Page current median vi / fr | Batch median |
|---|---|---|---|---|
| Limit 12 (before; test copy only, `/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/cp4/pages12-native/`) | all | 4,299 / 8,296 ms | 8,924 / 9,261 ms | native |
| Limit 32 (`/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/cp4/pages32/`) | 0 of 36 | 1,024 / 1,965 ms | 1,982 / 1,996 ms | 723 ms |

Single-language saves at limit 32: vi 1,001 ms, fr 1,103 ms. Concurrent
French waits for the Vietnamese generation. Oracle identical for all 24
pages (two runs), restart and rollback pass, PO checksums unchanged. The
1-second target is not met for 24-page saves; per-page cost is about 30 ms
of the batch.

## Tried and reverted: search terms from the marker render's tree

A 24-page save spent about a third of its batch computing search terms,
which resolves each page a second time. Reusing the tree the marker render
had resolved was refused at run time by the existing check ("Multi-document
MIHR would change native search title terms") on every save: Sphinx's writer
changes the tree while it renders (the reading-hint navigation translator
rewrites title nodes), so a rendered tree is not the tree native search
indexes. The change was reverted the same hour; evidence
`/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/cp4/index-reverted-title-terms/`
(all saves native, oracle identical). The unit test added with it, which
compares the live search index with native's, is kept.

## Increment 3: languages rendered at the same time (opt-in)

A batch's languages were rendered one after the other, so when Vietnamese
and French were saved together French waited for the whole Vietnamese
generation. Switch `BF_LIVEHTML_PARALLEL_LANGUAGES=1` (off by default):
a catalogue-only batch (no source, resource or configuration change)
renders its languages at the same time, each in its own renderer process;
results are applied in language order, and a failure is raised after the
languages that succeeded are recorded (only the failed one stays pending).
Tests: both languages are inside the build at once; a Vietnamese failure
leaves only Vietnamese pending.

Reduced Manual, marker path, concurrent vi+fr saves (median / P95 ms):

| Workload | Switch | Ack vi | Ack fr | Page current fr |
|---|---|---|---|---|
| 3 pages, 6 records (CP-3 M3) | off | 408 / 469 | 705 / 783 | — |
| same (`/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/cp4/parallel-small/`) | on | 445 / 524 | 447 / 525 | 461 / 529 |
| 24 pages, 48 records (P37) | off | 1,024 / 1,102 | 1,965 / 2,099 | 1,996 / 2,130 |
| same (`/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/cp4/parallel/`) | on | 1,151 / 1,232 | 1,181 / 1,266 | 1,212 / 1,298 |

Vietnamese is 40–130 ms slower (both renderers share the CPU); French no
longer waits. 0 native saves, oracle identical, restart, rollback and PO
checks pass in both runs. Small saves now meet the 1-second target in both
languages (P95 525 ms); 24-page saves do not (about 1.2 s).

## Checkpoint 5 start: "All" and the page limit by path

"All" on the Reduced Manual: one save edits one message on each of the 47
pages that have a marker-eligible message in both languages (markers and
parallel languages on), 10 rounds:

| Page limit | Native saves | Ack median vi / fr | Page current median vi / fr | Batch |
|---|---|---|---|---|
| 32 (`/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/cp5/all/limit32/`) | all | 6,483 / 6,146 ms | 7,172 / 7,501 ms | native (parallel read) |
| 64 (`/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/cp5/all/limit64/`, test copy of the constant) | 0 | 1,639 / 1,706 ms | 1,749 / 1,775 ms | 1,145 ms |
| 64, markers off so every save falls back (`/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/cp5/all/limit64-native-serial/`) | all | 10,826 / 8,345 ms | 11,527 / 11,870 ms | native (serial read) |

Oracle identical; restart, rollback and PO checks pass. A save within the
limit that falls back reads its pages serially, about 60 % slower than the
parallel native read above the limit. So the limit now depends on the path:
64 on the marker path (which binds pages on demand and rarely falls back),
12 otherwise (`mihr_document_limit()`). This also returns the default
(markers off) to the 12 pages it had before increment 2.

## CP-5: search-term stems shared across the pages of a save

Sphinx memoises word stems for one `feed` call (one page). The stemmers are
pure functions of the word, so the MIHR term collector now shares one memo per
search language across the pages of a generation. 47-page "All" saves,
median of 26 generations: search-term time 418 → 251 ms, page preparation
924 → 769 ms; page current vi 1,749 → 1,581 ms, fr 1,775 → 1,607 ms. 0 native,
oracle identical, restart, rollback, PO checks pass (`/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/cp5/stems/run/`).
