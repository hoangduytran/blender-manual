# Revision 2.0 · Generation-aware LiveHTML updates

Revision 1.9 was qualified at `379ebdf87` before this separate checkpoint. The qualification covered native Sphinx parity, durable recovery, coordinated HTML and Find, document lifecycle, cache reuse and a native rollback rehearsal. [Draft PR #1](https://github.com/hoangduytran/blender-manual/pull/1)

## Preview setup

Use a disposable managed build root. Start the existing synchronized MIHR watcher with these preview options. Use the intended private checkout for `$PWD`. Since CP8 C3e, `BF_LIVEHTML_MIHR=1` alone enables the MIHR lane; the earlier `BF_LIVEHTML_MIHR_FRAGMENT`, `_AUTHORITATIVE`, `_GROUPED` and `_MULTIDOC` switches are no longer read. Since CP8 C5c it also includes synchronized Find, live DOM updates, incremental compiler recovery and the warm renderers; `BF_LIVEHTML_MIHR_SYNC_FIND`, `BF_LIVEHTML_MIHR_DOM`, `BF_LIVEHTML_INCREMENTAL_RECOVERY`, `BF_LIVEHTML_FAST` and `BF_LIVEHTML_BACKGROUND_SEARCH` are no longer read.

```bash
BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 \
BF_LIVEHTML_MIHR=1 \
python3 tools/launcher.py liveall --langs en,vi,fr --local \
  --build-root browser-preview --no-open
```

## Generation contract

MIHR renders eligible plain translated paragraphs through the native Sphinx visitor and proves the old byte ranges. It derives the corresponding paragraph ordinals in the page's Furo article. The HTTP owner checks that each new fragment matches bytes in the staged page. HTML, resident Find and the in-memory fragment journal become visible under one lock. The existing compiler ticket still tracks durable doctree, environment and native search completion independently.

A SharedWorker uses one EventSource per browser context and origin for any number of tabs or served languages. The page fetches fragments for its route and exact base and target generations. A bounded journal keeps eight transitions per language. Rapid saves can compose a replacement from the first validated old value to the latest native HTML. Browser requests are pinned to the same generation used by Find. A separate bounded SSE pool prevents open streams from occupying HTML and Find workers. Browsers without SharedWorker can subscribe directly. Browsers without EventSource use the conventional reload poll.

The browser verifies the generation, route, paragraph count, unique ordinal, previous text and plain native paragraph markup before replacing any node. It leaves the surrounding article, navigation and Find controls in place. It restores affected selection endpoints when possible and calls the existing reading-hint script on the replacement nodes. An open regex Find panel retains its query and options and refreshes its results using the applied generation. An existing Find URL pin is updated in place so it stays usable after refresh.

A missing or damaged proof, native structural publication, resource-only change or expired journal triggers the native reload path. Language-specific updates preserve other serving languages. Idle updates use a condition wait and socket heartbeats. The fragment journal stays in memory. A restart establishes a new serving epoch and naturally retires earlier browser generations.

## Rollback

Since CP8 C5c live DOM updates are part of MIHR: clear `BF_LIVEHTML_MIHR` and restart the disposable managed watcher; pages are then rendered natively and served with the conventional browser refresh. Retain the authoritative PO, build root and compiler receipt. For a source rollback on a dedicated branch, reverse the revision 2.0 implementation patch or revert its commit. Revision 1.9 and its qualified recovery behavior are the fallback.

## Native browser result

The five-paragraph Full Manual cohort reached 127.48 ms median from atomic PO save to the updated DOM and 141.48 ms to the measured presentation window. The conventional reload control reached 803.91 ms to corrected browser content. All eight partial-update tab observations used matching HTML and Find generations and there were zero complete reloads. Correct HTML and Find were available over HTTP in 128.61 ms and 128.23 ms median. A new query for the already-open Find panel finished in 201.98 ms median. [Native browser timings and verification](browser-dom-acceptance.md)

## Qualification follow-up

Before resource preparation can publish bytes, the coordinator records the previous reload generation for the affected language scope. It retains the obligation if copying, verification or a later step fails. A native HTML and Find publication can satisfy the resource reload. An intervening compatible paragraph patch leaves the resource reload pending. A second resource publication records its own baseline, so a retry can distinguish the two saves.

The resident regex worker keeps recently used record slices in a bounded cache across query options and serving generations. A compiler change invalidates affected slices for every cached query. Repeated searches, including an open panel whose query is interleaved with other Find requests, reuse unchanged slices. This uses the same matcher, ordering, limits and generation pin as a fresh regex request. The browser continues to start the panel refresh after it applies the matching DOM generation.

A page restored from the browser back-forward cache retains its own sidebar position. The Furo sidebar script restores the shared saved position on fresh loads. It leaves that position out of the retained-page lifecycle, where a sibling tab may have saved a different value.

Find results belong to the applied browser generation and the exact query and options that produced them. A hidden panel invalidates its previous results when the page advances. Reopening an incomplete or outdated query starts a new generation-pinned request. Input edits invalidate the previous result links immediately. A request that loses its generation at HTTP admission leaves the panel waiting, and the next applied browser generation replays the query with its own pin.
