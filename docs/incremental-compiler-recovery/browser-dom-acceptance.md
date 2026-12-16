# Revision 2.0 Chrome and Full Manual acceptance

The benchmark used an isolated Full Manual build with matched contiguous and spread five-paragraph saves and their restorations. Browser DOM latency records the generation event after exact paragraph updates. The two-animation-frame window is a presentation estimate.

| Lane | Saves | Tabs | Median HTTP HTML (ms) | Median HTTP Find (ms) | Median Chrome DOM (ms) | Median Chrome paint window (ms) | Median Chrome Find panel (ms) | Median durable ack (ms) | Median batch (ms) | Reloads |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| chrome | 4 | 2 | 128.61 | 128.23 | 127.48 | 141.48 | 201.98 | 488.57 | 488.57 | 0 |
| chrome-control | 4 | 1 | 115.85 | 114.68 | 803.91 | 824.56 | – | 465.64 | 465.65 | 4 |

## Per-save browser observations

| Lane | Save | Tab | Chrome DOM (ms) | Paint window (ms) | Current Find links | Fragment requests |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| chrome | 1-contiguous-edit | find | 127.48 | 143.68 | 17 | 1 |
| chrome | 1-contiguous-edit | selection | 127.58 | 156.18 | 0 | 1 |
| chrome | 1-contiguous-restore | find | 119.33 | 138.63 | 17 | 1 |
| chrome | 1-contiguous-restore | selection | 119.33 | 133.63 | 0 | 1 |
| chrome | 1-spread-edit | find | 127.48 | 129.28 | 17 | 1 |
| chrome | 1-spread-edit | selection | 127.48 | 140.98 | 0 | 1 |
| chrome | 1-spread-restore | find | 134.08 | 146.28 | 17 | 1 |
| chrome | 1-spread-restore | selection | 134.28 | 141.98 | 0 | 1 |
| chrome-control | 1-contiguous-edit | legacy | 1088.08 | 1108.78 | – | – |
| chrome-control | 1-contiguous-restore | legacy | 1134.69 | 1165.49 | – | – |
| chrome-control | 1-spread-edit | legacy | 519.75 | 540.35 | – | – |
| chrome-control | 1-spread-restore | legacy | 228.57 | 262.47 | – | – |

Chrome 159.0.8154.59 used SharedWorker target count 1 per two-tab profile. The largest measured clock bound was 0.57 ms wide.
The affected paragraphs were exact at the generation event. The unaffected article, navigation, REPEAT pills, focus, input or article selection, and page/sidebar scroll retained their saved state.

All 6 paired saves matched durable HTML, doctree, environment, native index, MO and REPEAT evidence.

## Concurrent readers and fallback

- The isolated Full Manual fixture passed simultaneous Vietnamese and French saves. Chrome preserved a text range whose paragraph was replaced.
- A suspended tab caught up across two committed generations. A transient fragment request failure recovered without navigation.
- A deliberately altered paragraph caused exactly one fallback reload in its tab. The French tab retained its existing document. The fixture restored both original PO files.
- A separate eight-tab Chrome test used the real HTTP endpoint with compact Vietnamese and French fixtures. All eligible updates shared one SSE stream and preserved unaffected nodes without a reload. When the Vietnamese fixture published a structural native generation, its four tabs reloaded and all four French tabs kept their documents.
- The idle test covered a 13-second subscriber window and one heartbeat. It observed zero file opens, metadata checks, directory enumerations or file mutations from the SSE threads. The matched Full Manual cohort left the standalone Find index alone and performed zero Find heading scans and zero full heading discoveries.

The 150 ms target is a median for this warm five-paragraph workload. Individual presentation estimates ranged from 129.28 ms to 156.18 ms. The Find availability measurements are external HTTP timings. The already-open Find panel finishes a separate regex request after a browser patch and showed matching links at 201.98 ms median.

The accumulated suite passed 487 tests and 30 subtests in 137.75 seconds, with one skipped test. The separately run environment guard reproduced the same eight findings at the baseline and revision 2.0. The Full Manual qualification restored both POs, all 2,452 RST and fragment hashes, its original disposable build-root identity and the overlaid source files.

## Follow-up qualification

### Open Find panel

A second Full Manual Chrome run used the same four warm five-paragraph saves and two tabs. The resident regex worker kept recently used query slices warm while other Find requests interleaved. Both runs had matching HTML, Find and DOM generation tokens and zero eligible reloads.

| Median (ms) | Published revision 2.0 | Recent-query cache |
| --- | ---: | ---: |
| PO save to correct HTTP HTML | 128.61 | 136.83 |
| PO save to matching HTTP Find | 128.23 | 140.61 |
| PO save to browser DOM update | 127.48 | 138.99 |
| DOM update to matching open Find panel | 74.50 | 8.55 |
| PO save to matching open Find panel | 201.98 | 147.42 |
| PO save to durable acknowledgement | 488.57 | 761.43 |
| PO save to complete batch | 488.57 | 761.43 |

The open panel's median refresh overhead fell by 65.95 ms. The follow-up's first save took about 403 ms to update the DOM. The other three open panel observations were 144.70–147.49 ms. The follow-up also observed slower durable acknowledgements. The later durable timings remain a separate acceptance consideration. No resource copies, link replacements, Find heading scans, standalone Find index writes, or full compiler projection writes occurred during these eligible saves.

### Mixed resources, cache reuse and Safari

A real managed English/Vietnamese Full Manual run staged a shared CSS save and an exact Vietnamese PO save about 0.42 ms apart. The watcher handled them in one batch, copied one stylesheet, read one affected RST and committed corrected Vietnamese HTML and Find together through native Sphinx. Chrome reloaded its affected tab once. The serving endpoint returned the edited stylesheet and the pinned query returned the same generation as the corrected page. The disposable source bytes were restored. Fault-injection cases exercised failure after asset copy, resource notification failure, a second resource save during recovery, and distinct native and compatible PO publications.

The first follow-up build over a disposable revision 1.9 cache reused 4,902 document pages, 4,902 doctrees, 2,452 MO files, both Sphinx environments and 3,300 resource links. It refreshed six generated pages, the two native search indexes and the English standalone Find index. Sphinx reread zero authored RST, with the expected one-time heading reconciliation in Find. The following one-shot and watcher startup both skipped build stages.

Safari 26.6.2 ran a small two-document fixture in a real private browser window. It applied the live paragraph update in place, returned both Find routes under the matching generation and retained an existing REPEAT pill. The final sidebar patch also preserved the fixture's retained sidebar position when a sibling storage value differed.

### Reviewer follow-up on Find

A tracked Chrome regression exercises the real serving endpoints with a closed panel, a reopened query, an incomplete stream, changed input and options, and a genuine HTTP 409 for an expired page generation. It verifies that the first applied generation has no actionable older links and that the panel replays the request with the next applied token. The normal partial updates stay independent of query completion.

The final runtime `10a5d6857` repeated the established four-save, two-tab Chrome cohort. All eight tab observations had matching HTML, Find and DOM generations and no eligible reloads.

| Median from PO save | Final Chrome run |
| --- | ---: |
| Correct HTTP HTML | 140.74 ms |
| Matching HTTP Find | 140.40 ms |
| Corrected browser DOM | 141.85 ms |
| First current-generation Find hit | 147.10 ms |
| Completed current-generation Find panel | 150.15 ms |
| Estimated presentation window | 157.85 ms |
| Durable acknowledgement | 607.60 ms |
| Complete batch | 607.60 ms |

The open Find panel completed a median of 8.30 ms after the matching DOM update, down from 74.50 ms in the published revision 2.0 cohort. The final browser DOM median met the 150 ms objective. The separate presentation estimate exceeded 150 ms, and durability took longer than in the initial published cohort. Eligible PO saves retained the standalone Find index and reusable resource links and ran zero Find heading scans or full heading discoveries.

### Resource cases and the retained-sidebar fix

The real watcher also passed PO-first shared JavaScript, a same-dimension shared SVG replacement, and Vietnamese-only CSS and JavaScript override creation and removal. Shared mixed edits produced the necessary reload in each language. Vietnamese-only mixed edits produced one Vietnamese reload and zero English reloads. The resource-only override removal ran without a native render. A separate ordinary PO save immediately afterward used MIHR and produced zero navigations. The asset assertions checked the actual HTTP bytes for the changed or restored resource.

Firefox exposed an existing sidebar handler that restored an origin-wide saved offset on persisted `pageshow`. The sidebar moved from 124 px to 130 px before MIHR began replacing paragraphs. The separate fix preserves each retained tab’s sidebar position, including when another tab writes the shared value. Fresh loads still restore the saved offset. Track and heading pages retained scroll, selection, navigation and REPEAT state through missed generations in the follow-up Firefox and WebKit run.

Applying the sidebar fix over the previous disposable cache copied one shared JavaScript asset. The build retained 4,902 document HTML files, 4,902 doctrees, 2,452 MOs, both environments and 3,300 resource links. The immediate warm repeat skipped the build stages in 0.51 seconds.

### Final regression and continuity checks

The final runtime passed 489 tests and 30 subtests in 176.86 seconds, with one skipped test. The separately executed environment guard reproduced the same eight baseline findings. The source patch applied forward and in reverse over both revision 1.9 and the original published revision 2.0, producing the exact expected trees.

On the final runtime, Firefox 150.0.2 and Playwright WebKit 26.4 passed the four-translation edit and restoration across two actual Manual pages, including pinned Find and preservation of existing page state. The earlier theme-fix run also verified both engines across two missed generations, HTTP process interruption, watcher restart, a first native fallback and then warmed direct MIHR reuse. Safari 26.6.2 passed the final runtime smoke in its native interface on the separate small fixture.

The resource matrix used both PO-first and asset-first saves in one watcher batch. In separately observed batches, a resource-only CSS save after a standalone PO save performed no native render. A warmed standalone PO after a locale-only resource change used MIHR without a reload. The resource resets and translated publications were each checked against the current HTTP assets and Find generation.

The independent conventional Sphinx control matched all four saved states, including complete target and dependent HTML, doctrees, MO shards, the language environment, native search postings and REPEAT artifacts. Both POs, the 2,452 RST and fragment hashes, the original disposable cache-root identity and all 34 overlaid runtime files were verified after restoration.

This revision is suitable for opt-in local integration. The presentation estimate and durable completion timing remain open for production rollout.
