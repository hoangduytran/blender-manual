# Independent review: a986a089f (CP8 C4p-2, browser-side reading-hint pills)

```
Scope:    1e35ff2fa..a986a089f (one commit). Code: build_files/theme/js/manual_config.js (new, 146),
          build_files/theme/js/reading_hints.js (504), tools/serve_docs.py (livereload header + snippet),
          tools/live_dom.js (comment), tools/livehtml/http_names.py, tools/common/build_config.py (docstring),
          manual/conf.py, theme_overrides.css. Tests: test_reading_hints_browser.py (new), 
          test_reading_hints_js_contract.py (new), test_client_config.py, test_repeatable_serving.py.
Method:   Read the owner's §Q addenda 14:38-16:19, plan v2 §3/§5 and addendum R1-R8, and all changed code.
          Ran my own scripts (not the author's) from a detached worktree at a986a089f:
            work/  = /private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p2-review/work/
          - browser + contract + client-config + serving suites, 3 runs;
          - 8 new JS mutations (work/mut.py, work/mut.txt);
          - the 12 "record node" losses, recomputed from the author's raw browse2.json/records.json
            and the build's reading_hints.json and doctrees;
          - the ambiguous group on ui_translations (work/amb.py);
          - wire-level HTTP revalidation in Chromium (work/b304.py, f2.py, f5.py);
          - text-fragment (Find) highlight before/after pills, by screenshot (work/frag*.py, frag3b/*.png);
          - a hint at the start of a host, plus remove() identity (work/edge.py).
```

## Verdict: accept after fixes. B1 and B2 are blocking.

---

## Blocking

### B1 · blocking · reading_hints.js: `pill` / `wrapText`. Pills destroy the Find highlight.

- **Problem.** LiveHTML Find opens each hit with a Text Fragment (`#:~:text=…`; `serve_docs._handle_api_search`, `TEXT_FRAGMENT_DIRECTIVE`). The browser highlights the match when the page loads. The pills are applied later, after the `get_config` and `reading_hints.json` fetches. Their `Range.surroundContents` (extract, then split) removes Chromium's text-fragment marker from the host's text. Owners 14:38 and 15:42 require that Find highlighting is preserved.
- **Evidence** (work/frag3.py, with the hints response held until after the highlight):
  - `frag3b/before.png`: "Quan Trọng [Important]" is highlighted.
  - `frag3b/after.png`: after the pills, no highlight at all, not even on the untouched prefix.
  - `frag3b/removed.png`: the highlight returns after `remove()`.
  - Control (`frag/*_False.png`): with pills off, the highlight stays.
  - Further controls (`frag2/`): a DOM mutation elsewhere keeps the highlight, while a `splitText` on the same node loses the split-off part. So any wrapping of a highlighted node loses the highlight.
- **Why the tests miss it.** `test_find_and_anchors_still_work_across_pills` uses `window.find()`. `test_remove_rejoins_only_the_text_it_split` simulates Find with `CSS.highlights`. Neither is the mechanism Find actually uses.
- **Fix.**
  1. When the page was opened from a Find hit (the `find-query` parameter that `serve_docs` already adds, `QueryParam.FIND_QUERY`), defer the DOM wrapping until the highlight is dismissed: the first pointer or key interaction.
  2. Alternatively, skip hosts that intersect the fragment target.
  3. Add a Playwright test using a real `#:~:text=` URL and a pixel or screenshot check, with pills on and off as the negative control.

### B2 · blocking · tools/serve_docs.py (`DocsHandler`, HTTP/1.0) + `reload_response.serve_revalidated_asset`. The browser never makes a conditional request: no 304 for `reading_hints.json` or `get_config`.

- **Problem.** `DocsHandler` speaks HTTP/1.0 (`BaseHTTPRequestHandler` default; no `protocol_version` is set anywhere) and sends a weak ETag but no `Last-Modified`. Chromium's HTTP cache does not use an ETag to conditionalize HTTP/1.0 responses. As a result, every `fetch(…, {cache: "no-cache"})` is an unconditional GET that returns 200 with the full body. Owner 14:59 ("unchanged file: same ETag and a 304"), R2/R7 ("giving a 304") and 16:19 item 1 ("navigation with 304") are therefore not met in the browser. The Python tests prove only that the server *would* answer 304.
- **Evidence.**
  - **Server log of request headers** (work/b304.py, f2.py; incognito and persistent profiles): `reading_hints.json` is always requested with `If-None-Match` absent, while the page's `<script>` gets one through Blink's memory cache.
  - **Same code with `protocol_version = "HTTP/1.1"`** (f2.py, argument `11`): `If-None-Match` is sent.
  - **With an added `Last-Modified`** (f5.py): Chromium sends `If-Modified-Since`, which `serve_revalidated_asset` ignores today.
  - **The author's own measurements show the same:** `fullcost_full.json` `navigation_pilling_True.hints_status_counts = {"200": 24}`, and `fullcost_nav.json` `transfer_bytes_later = [2163420]`. So every page navigation transfers 2.16 MB of Full vi data.
  - **The bfcache test cannot tell 200 from 304.** `test_a_page_restored_from_the_back_forward_cache_revalidates_once` accepts any response with the same ETag.
- **Fix.**
  1. In the one owner, `serve_revalidated_asset`, also send `Last-Modified` (the mtime from `file_stamp`) and answer `If-Modified-Since` with a 304. The JS already falls back to `Last-Modified` as its validator.
  2. The alternative is HTTP/1.1, which is riskier: keep-alive and the SSE streams.
  3. Add a browser test that records the conditional header on the server and asserts a 304 on the second navigation. Negative control: the current HTTP/1.0 response without `Last-Modified` fails.
  4. Re-measure "navigation with 304".

---

## Should-fix

### S1 · should-fix · evidence (author's `work/tables2.py`, `cat()`). The "12 LOST record nodes" are correct losses, misclassified by the measurement.

All 12 are non-record `<p>` hosts whose text equals a record's msgstr elsewhere on the same page. `cat()` labels a pill "record node (translated)" by text membership in `tr[doc]`, which is the "identical text is not provenance" error. In every case, the recorded occurrence with that text, on the recorded host type, is still pilled in the new run.

| Page | Lost host (non-record) | Kept recorded host |
|---|---|---|
| scene_gltf2 | `#usage>ul>li:1/4/5>p` [Meshes] [Textures] [Cameras] | `#meshes h2` (title); `#id2 dt:3` and `#include dt:8` (term) |
| scene_gltf2 | `#materials>ul>li:1/4/6>p` [Base Color] [Baked Ambient Occlusion] [Emissive] | `h4` titles of their sections |
| library_overrides | 4 × refbox `dd>p` "Mục Lục [Outliner]" (the `:Editor: Outliner` field body) | 4 × refbox `dt:3` (the `:Outliner:` field_name; doctree confirms) plus `#outliner h4` |
| hardware | `#input-devices>ul>li:3/4>p` [Graphic Tablet] [Touchpad] | `#graphic-tablet h3`, `#touchpad h3` |

- **Correct figures:** record node (translated) 1690 today / 1690 kept / 0 lost; non-record short paragraph 176 lost (164 + 12).
- **No matching defect.** The C4p-0 "1702/1702" expectation used the same text-based categorisation, so it overstated the expected count.
- **Fix:** classify by host tag and section provenance, and correct the report and LEDGER figures.

### S2 · should-fix · tests: four guards are not tested by any negative control.

My own mutations (work/mut.txt) against the browser suite:

| Mutation | Result | Consequence |
|---|---|---|
| A. `manual_config.observe`: drop `fingerprint === observed` | SURVIVED | After a failed refresh (config becomes DEFAULTS, fingerprint null), every 1 s poll would re-request `get_config`: a request storm. The failed-refresh path is untested. |
| D. `hostsByText`: drop the innermost rule | SURVIVED | No fixture has nested hosts of the same tag with the same text. |
| C. `isEligible`: drop the protected-tags filter | SURVIVED | Rescued by `isRepeat`'s protected check, but candidate counts change: protected look-alikes would make a group ambiguous. |
| H. `sectionScope`: accept a non-section element | SURVIVED | Near-equivalent: the ownership filter then matches nothing. |
| B, F | SURVIVED | Notes only: validation of the unused `available_languages`; listeners called on the same fingerprint, which is a no-op. |
| E (global titles), G (ignore validator) | KILLED | |

- **Fix:**
  - A test for an observe refresh that gets an invalid response: defaults apply, and exactly one request per announced fingerprint.
  - A nested-host fixture for D.
  - A protected look-alike in the same section for C.

### S3 · should-fix · reading_hints.js `applyBody`: groups with zero candidates are counted as "ambiguous".

`stats.ambiguous` mixes two outcomes:
- *no host rendered*: for example vi `addons/ui_translations` `manage-ui-translations`, title "Todo [Nội Dung Cần Viết Thêm]", 1 entry and 0 candidates. The todo directive is not rendered, so the C4p-1 export lists a record with no HTML host.
- *count mismatch*.

The owner asked for matching reliability and the lost-pill count. Report "missing" separately from "ambiguous", and consider leaving unrendered generated titles out of the export (C4p-1 / C4p-2b).

---

## Notes (answers to the points examined)

1. **Locator, not classifier (point 2): confirmed.**
   - The JS contains no bracket or hint classification. `HOSTS` is a locating map.
   - Body matching is limited to the recorded page, the recorded section (`closest(section[id]) === scope`) and the recorded node type, with count-equal pairing.
   - Navigation is bound to targets (option (a)): the target page's recorded titles plus the owning page's toctree entries.
   - There is no global text table; mutation E (global titles) is killed.
   - Two looseness points, both safe:
     - A link without a fragment accepts *any* recorded title of the target page, including admonition titles.
     - A fragment that is a secondary label id on another page (not `section.id`) leaves the link unpilled.
   - Occurrence ids are validated for format and uniqueness but never used for matching, because pairing is count-only and every entry with the same text shares one hint row.

2. **DOM safety (point 3).**
   - No `innerHTML`, `outerHTML` or `textContent` writes. Links, anchors (`:target`, headerlink `href`) and element identity are preserved; handlers stay on their elements.
   - `apply()` is idempotent: no nesting after repeated and partial applies, as tested.
   - `remove()` restores one text node and the original node identity. I verified this also for a hint at offset 0, `[Display] Hiển Thị` (work/edge.py; that case is not in the suite, although 15:42 names start, middle and end positions: add it).
   - Caveat: `remove()` would merge a pre-existing adjacent text-node pair that it never split. This is an edge case.
   - The Find highlight is **not** preserved: see B1.

3. **Validation completeness (point 4, 16:19 item 3).**
   - Validated: rows (shape, safe-integer range within the text, `end - start ≥ 2`, side, normalised text), indexes, node types (`HOSTS` keys; `toctree` rejected in the body), occurrence ids (format, uniqueness per page), language and schema, all before any DOM change. Expected text is checked at the DOM.
   - Not validated, all harmless: page keys, section keys, `revision`.
   - The language check compares `body.language` with `<html lang>`. Sphinx writes `lang` through `convert_locale_to_language_tag` (`_` becomes `-`). That is correct for this repository's hyphenated codes (`zh-hans`) but would silently disable pills for an underscore locale.

4. **R5-2 option (b) (point 5): the claim holds.**
   - The served configuration is computed once per process, in `serve_docs.main` at L1613 (`DocsHandler.client_config` and `client_fingerprint`). Nothing mutates it later.
   - Managed (DOM) serving runs `_serve_until_stopped(..., resident=True)`: SIGHUP only restarts the loop, keeping both the configuration and `ServingState.prefix`, so nothing changes.
   - Non-resident `--reload` re-executes (`os.execv`) and re-resolves the configuration. Those pages poll, so they receive the header.
   - A DOM page without EventSource also polls and receives the header.
   - A new process always gets a new `uuid4` prefix, so live_dom gets a 409 and reloads (tested, with the kept-prefix control).
   - I found no DOM-mode path where the configuration changes without a reload.

5. **`manual_config.js` concurrency (point 6).**
   - One in-flight promise. `ready()` never rejects.
   - `observe` is ignored while a request is pending, and the pending poll re-announces the fingerprint later.
   - Invalid or failed responses give frozen DEFAULTS.
   - Behaviour to document: a *failed refresh* replaces a valid configuration with DEFAULTS, so pills are removed, and that fingerprint is not retried (see S2-A).
   - `languages` and `available_languages` are validated but no JS consumes them, so an invalid value in an unused field turns pills off.
   - `current()` and `source` are used only by tests.

6. **X-Manual-Config (point 7): no new timer, stream or request.** The header rides on the existing `/__livereload` poll. `get_config` is fetched again only when the announced fingerprint differs, at most once per fingerprint. Mutation M16 kills the header.

7. **Test quality (point 8).**
   - **Browser suites: 3 of 3 runs pass,** 96 tests in about 40 s each, with no flakes (`review-c4p2-run{1,2,3}.txt`).
   - **The author's negative controls are real.** The fixture's negatives include look-alikes for each node type, another section, field-list versus glossary, over-count, link target, `<code>`, legacy marker and subsection. The mutations kill them.
   - **The M3 equivalence claim is true.** Both callers of `isRepeat` (`applyBody` through `hostsByText`'s text key, and `pillUnique`'s filter) already guarantee `shownText(host).text === hint.text` within the same synchronous apply, and wrapping does not change the text. The `normalized(range.toString())` check is redundant for the same reason.
   - **Coverage gaps:** B1, B2 (the bfcache test passes on a 200), S2, and the start-offset case.
   - **Coverage moved from the retired serving test:** the `fr` variant was dropped; `abbr` inside a group now has an analogue in `<code>`. Acceptable.
   - **MIHR DOM updates are emulated** (`replaceWith` plus a manual `apply`) rather than driven through `live_dom.mutate`. `live_dom.js:126` does call `apply(node)`.

8. **JS size (point 9, for C4p-3).** Executable lines are about 416 of 504 and 99 of 146. Candidates:
   - Drop the redundant checks: the `isRepeat` text equality (M3), the `range.toString` comparison, and possibly the `isEligible` protected filter (C), keeping one protected check (−4 to −6 lines).
   - Drop occurrence ids from the browser file, with the owner's agreement (plan §5 allows it). The JS only validates them (`OCCURRENCE_ID`, `isNew`, the `ids` set). Full vi shrinks 26.2 % (2,163,120 to 1,596,816 bytes; 29,787 entries).
   - Share `isPlainObject` and the content-root URL between the two files, through `ManualConfig` (−8 lines).
   - Drop the test-only API: `current()`, `Source`/`source`, the `stats` getter, and the performance marks once qualification is done (about −20 lines).
   - Wrap the two delimiters and the middle in one pass over `parts` instead of three `wrapText` calls, each of which recomputes `textParts`.
   - Keep `revalidate` (R7) and the innermost rule (add its test).

9. **Performance numbers (point 10).**
   - **What the measures cover.** The marks are placed correctly. "parse ≈6 ms" is `JSON.parse` only: it excludes `response.text()` decoding and the fetch. "lookup ≈20 ms" is `buildLookup`, which validates all 2,250 pages on every navigation, because each page load is a new JS realm. Validating only the current page and the link targets would cut this, with the owner's agreement under 16:19 item 3.
   - **Missing from the cost.** The navigation figures do not include a 304 at all (B2). Per navigation the cost is the full transfer plus parse plus lookup plus apply. Pills appear at p50 110 ms against DOMContentLoaded at 53 ms.
   - **The DOM-update benchmark is synthetic.** Paragraphs are replaced by `textContent` copies, which removes their inline hosts.
   - **The sample is small:** one session per configuration on a non-quiet machine, n = 24–30, with no same-hour repeat. This is acceptable for an order of magnitude, not for qualification.
   - **Memory:** about 5.6 MB of extra heap per tab (6.44 against 0.81 MB).

## Earlier findings

| ID | Status |
|---|---|
| review-c4p1 S3 (X-Manual-Config header and `observe()`, deferred to C4p-2) | Resolved in a986a089f (header plus test; mutation M16 kills it). The failure path of `observe` is still untested (S2-A). |
| review-c4p1 S4 (`manual_config.json` for managed one-shot static builds) | Open; deferred to C4p-2b. |
| review-c4p1 S6 (duplicated UTF-16 code) | Open; deferred to C4p-3. |

---

# Fix verification: 7f06f88f1 (C4p-2c), on top of a986a089f

```
Method:   detached worktrees at 7f06f88f1 (wt2) and at a986a089f with the new tests copied in (wt3);
          my own scripts in /private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p2-review/work/
          (v_b304.py, raw.py, v_frag.py, same.py, mut2.py, v_edge.py). Owner rulings §Q 17:17 / 18:04.
Suites:   at 7f06f88f1, the browser, revalidated_http11, js_contract, client_config and repeatable_serving
          suites plus tests/livehtml: 272 passed, 2 of 2 runs (fixrun1.txt, fixrun2.txt).
          New tests on a986a089f code: 33 failed, 61 passed (at_a986_mine.txt).
```

## Verdict: B1 and B2 are fixed and verified. Accept. Two should-fix test gaps and some notes remain; none is blocking.

| Finding | Status | My evidence |
|---|---|---|
| **B1** Find highlight | **Resolved** (owner option 2) | Below |
| **B2** no 304 | **Resolved** | Below |
| S1 table | Resolved | 1677/1677 checked; pill set unchanged |
| S2 guards | Resolved | A, D, C and H killed |
| S3 missing vs ambiguous | Resolved | `missing` counted separately; the fixer's S3 mutation is killed |
| Language tag | Resolved | `languageTag` applies `_`→`-`; the pt_BR and zh_HANS tests fail on a986 |
| Offset 0 | Resolved | `test_a_hint_at_the_start_of_its_element` fails on a986 and passes now |

### B1: verified

- **A Find page view keeps its highlight.** I opened `doc.html#:~:text=…` with pills enabled:
  - the highlight stays (`work/vfrag/after.png`);
  - there are 0 pills and **no `reading_hints.json` request**;
  - `ManualConfig.current().pilling_repeatable` is still `true`, so nothing persisted changed.
- **The suppression lasts one page view.** An ordinary navigation back to `doc.html` gives 66 pills. `?find-query=x` gives 0.
- **The detection is a presence check, not a parser.** `isFindPageView()` is:
  - `performance.getEntriesByType("navigation")[0].name.includes(":~:")`, or
  - `URLSearchParams.has("find-query")`.

  It never parses the directive. It reads the navigation entry because the browser strips the directive from `location`; my mutation k (read `location` only) is killed.
- **The new tests fail on a986.** That covers the Find page view, find-first and pills-first coexistence, clearing, disabling, DOM replacement and repeated application.
- **Same pills as before.** I applied the a986 and 7f06 JavaScript in Chromium to all 108 vi and fr pages of the stripped build: 5,296 pills each, identical signatures (`work/same.py`). The `splitText` and move rewrite changes no pill.
- **Visual change to flag to the owner.** The pills are now `display: inline` (they were `inline-block`), and the delimiters are `font-size: 0`, so they stay in the text flow. The fix needs this, because an atomic box ends the Find match (the fixer's mutations B1-4 and B1-5 are killed). A pill can now wrap across lines.

### B2: verified on the wire in Chromium

I ran `work/v_b304.py` against the real `DocsHandler` at 7f06, in both incognito and persistent profiles:
- First navigation: server status 200, `HTTP/1.1`.
- Second and third navigations: Chromium sent `If-None-Match`, the server answered 304 (`HTTP/1.1`), and Resource Timing `transferSize` was 300 bytes against 2,132 decoded.
- At a986 the same script showed no `If-None-Match`, always 200, and the full transfer.
- The fixer's browser test (200; 304; second tab 304; DOM update makes no request; rewritten file 200 with new content; restart 304) fails on a986.

### HTTP/1.1 safety in `BaseHTTPRequestHandler`: safe

**Code reasoning.** `parse_request` runs while the class `protocol_version` is still HTTP/1.0. In that state it sets `close_connection = True` for every request, and the `keep-alive` branch requires protocol ≥ 1.1. `send_revalidatable_status` then switches only this instance to HTTP/1.1 and sends `Connection: close`, which sets `close_connection` true again. `handle()` ends the connection after the one response.

Two facts settle the question:
- No code path sets `close_connection` false: grep finds no `keep-alive` or `close_connection` in `tools/`.
- `protocol_version` is set only in `send_revalidatable_status`.

So SSE, poll, HTML and error responses, each on their own connection and handler instance, stay HTTP/1.0.

**Raw sockets against the production `serve_docs.ThreadedHTTPServer`** (`work/raw.py`):

| Request | Response | Connection closed |
|---|---|---|
| JSON, two pipelined keep-alive requests | one `HTTP/1.1 200`, `Connection: close` | yes |
| 304 then a pipelined second request | one `HTTP/1.1 304`, 223 bytes, no body | yes |
| `get_config` ×2 | one `HTTP/1.1 200` | yes |
| HTML ×2 | one `HTTP/1.0 200` | yes |
| `/__livereload` | `HTTP/1.0` | yes |
| HEAD | `HTTP/1.0 501` | yes |
| Missing `.json` | `HTTP/1.0 404` (the `FileNotFoundError` branch runs before the upgrade) | yes |
| HTTP/1.0 client | `HTTP/1.1 200` with `close` (valid) | yes |
| HTTP/0.9 request | body only | yes |

After 100 more connections: file descriptors 6 → 6, threads 3 → 3.

**Error during the send.** The connection already closes; a client that disconnects mid-body is ignored, as before.

### S1: the corrected table

`tables2.py` now classifies by provenance: the host's HTML type must be able to render the record's tag, and the text must match. The results:
- record node (translated): 1677 / 1677 kept, 0 lost;
- non-record short paragraphs: 176;
- body navigation references: 93 / 81 / 12;
- non-record spans: 3.

The 25 reclassified pills are the 12 I identified earlier, 10 links and 3 spans (`reclass.txt`). Totals are unchanged.
- Limitation (note): `records.json` has no section ids, so the classification does not compare sections, and `dt` matches both term and field_name. It is still approximate, but no longer text-only.
- The table reclassifies the a986 browse run; my `same.py` shows the 7f06 pills are identical, so the table still holds.

### Re-measurement method (`fullcost_before_b2.json` / `fullcost_after_b2.json`): sound

- **Design.** A before/after control in one harness (the before case monkeypatches back the HTTP/1.0 response). It records server statuses, CDP `encodedDataLength` (wire bytes) separately from `decodedBodySize`, and parse, lookup, scan and styling.
- **Results.** Navigation: 1 × 200 + 29 × 304 at 223 B on the wire. `ready_ms` p50 fell from 79 to 69 ms. DOM updates made 0 hint requests.
- **Caveats (notes):**
  - "scan" is a second `apply()` on the already-pilled page. `pill()` returns early for already-pilled hosts, so scan excludes `isRepeat` verification, and "styling" (apply − scan) includes it, despite the docstring.
  - The script imports the test module and JavaScript from the main checkout, not from the exact commit.
  - Cold runs always see 200, which is expected.
  - Parse (about 5 ms) and lookup (about 15 ms) are still paid on every navigation, because they are per page realm.
  - One session on a non-quiet machine; the quiet-machine qualification is still due.

### My mutations on 7f06 (`work/mut2.txt`)

| Mutation | Result |
|---|---|
| b. End of range not split | KILLED |
| c. Any `#` suppresses pills | KILLED |
| d. 200 without Content-Length | KILLED (framing) |
| f. Suppression persisted in `sessionStorage` | KILLED (one page view only) |
| A. observe dedupe removed | KILLED (S2) |
| D. Innermost rule removed | KILLED (S2) |
| k. Find detection reads `location` only | KILLED |
| j. A group crossing elements moved into one span | **SURVIVED** |
| a. Case-sensitive language tag | SURVIVED (equivalent in practice) |
| g. `remove()` keeps stale stats | SURVIVED (diagnostic only) |

### Remaining items (none blocking)

- **V1 · should-fix · test gap · `wrapText` fallback.** The fallback branch (a middle range that only partly contains an inline element, such as `[Foo <em>bar] baz</em>`) is never exercised. Mutation j, which would move text out of `<em>`, survives.
  - `(<strong>Adjust</strong>)` and the `[Dis <em>pl</em> ay]` case I checked (`work/v_edge.py`) both fully contain their element, so they take the `surroundContents` path.
  - The same gap existed at a986.
  - Fix: add a fixture that partly contains an element and assert that the `<em>` keeps its text.
- **V2 · should-fix · tests.** Many `test_revalidated_http11` tests fail on a986 only because they assert the HTTP/1.1 status line. They are contract tests, not regression proofs. The B2 regression proof is the browser test, which is correct; record them as qualification tests.
- **V3 · note.** `remove()` now only unwraps, so text nodes stay split after removal (6 nodes in my check). This is the intended trade-off for keeping Find marks; `apply()` handles it.
- **V4 · note.** A reload (F5) of a Find URL keeps its `find-query` and directive, so it stays without pills until an ordinary navigation. This is consistent with "that page view only".
- **Notes.** Mutations g and a: see the table.
