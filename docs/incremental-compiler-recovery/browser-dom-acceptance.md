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
