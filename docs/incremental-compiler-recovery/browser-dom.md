# Revision 2.0 · Generation-aware LiveHTML updates

Revision 1.9 was qualified at `379ebdf87` before this separate checkpoint. The qualification covered native Sphinx parity, durable recovery, coordinated HTML and Find, document lifecycle, cache reuse and a native rollback rehearsal. [Draft PR #1](https://github.com/hoangduytran/blender-manual/pull/1)

## Preview setup

Use a disposable managed build root. Start the existing synchronized MIHR watcher with these preview options. Use the intended private checkout for `$PWD`.

```bash
BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 \
BF_LIVEHTML_MIHR=1 BF_LIVEHTML_MIHR_FRAGMENT=1 \
BF_LIVEHTML_MIHR_AUTHORITATIVE=1 BF_LIVEHTML_MIHR_GROUPED=1 \
BF_LIVEHTML_MIHR_MULTIDOC=1 BF_LIVEHTML_MIHR_SYNC_FIND=1 \
BF_LIVEHTML_INCREMENTAL_RECOVERY=1 BF_LIVEHTML_MIHR_DOM=1 \
python3 tools/launcher.py liveall --langs en,vi,fr --local \
  --build-root browser-preview --no-open
```

## Generation contract

MIHR renders eligible plain translated paragraphs through the native Sphinx visitor and proves the old byte ranges. It derives the corresponding paragraph ordinals in the page's Furo article. The HTTP owner checks that each new fragment matches bytes in the staged page. HTML, resident Find and the in-memory fragment journal become visible under one lock. The existing compiler ticket still tracks durable doctree, environment and native search completion independently.

A SharedWorker uses one EventSource per browser context and origin for any number of tabs or served languages. The page fetches fragments for its route and exact base and target generations. A bounded journal keeps eight transitions per language. Rapid saves can compose a replacement from the first validated old value to the latest native HTML. Browser requests are pinned to the same generation used by Find. A separate bounded SSE pool prevents open streams from occupying HTML and Find workers. Browsers without SharedWorker can subscribe directly. Browsers without EventSource use the conventional reload poll.

The browser verifies the generation, route, paragraph count, unique ordinal, previous text and plain native paragraph markup before replacing any node. It leaves the surrounding article, navigation and Find controls in place. It restores affected selection endpoints when possible and calls the existing reading-hint script on the replacement nodes. An open regex Find panel retains its query and options and refreshes its results using the applied generation. An existing Find URL pin is updated in place so it stays usable after refresh.

A missing or damaged proof, native structural publication, resource-only change or expired journal triggers the native reload path. Language-specific updates preserve other serving languages. Idle updates use a condition wait and socket heartbeats. The fragment journal stays in memory. A restart establishes a new serving epoch and naturally retires earlier browser generations.

## Rollback

Clear `BF_LIVEHTML_MIHR_DOM` and restart the disposable managed watcher. Existing server-rendered MIHR and synchronized Find remain available with the conventional browser refresh. Retain the authoritative PO, build root and compiler receipt. For a source rollback on a dedicated branch, reverse the revision 2.0 implementation patch or revert its commit. Revision 1.9 and its qualified recovery behavior are the fallback.

## Native browser result

The five-paragraph Full Manual cohort reached 127.48 ms median from atomic PO save to the updated DOM and 141.48 ms to the measured presentation window. The conventional reload control reached 803.91 ms to corrected browser content. All eight partial-update tab observations used matching HTML and Find generations and there were zero complete reloads. Correct HTML and Find were available over HTTP in 128.61 ms and 128.23 ms median. A new query for the already-open Find panel finished in 201.98 ms median. [Native browser timings and verification](browser-dom-acceptance.md)
