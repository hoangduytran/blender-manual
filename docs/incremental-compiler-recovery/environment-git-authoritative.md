# Receipt-pinned Git environment qualification

The experimental authoritative path starts from `737a68b8c`. Enable it on a disposable managed LiveHTML build with `BF_LIVEHTML_ENVIRONMENT_GIT_AUTHORITATIVE=1` and managed MIHR (`BF_LIVEHTML_MIHR=1`; since CP8 C3e it alone enables the MIHR lane, and the watcher refuses authoritative environment Git without it). The existing SSE and synchronized Find controls still select their respective paths. The repository parent uses the existing `path_for_private_git_livehtml` setting. `BF_LIVEHTML_ENVIRONMENT_GIT=1` continues to select the native-plus-Git mirror if the authoritative flag is off.

## Publication and acknowledgement

For a qualified translation change, MIHR stages its changed HTML and doctrees and updates the native Sphinx search index. If configured, the live server makes HTML, resident Find and the SSE update visible together. The renderer commits only changed document freshness records and the storage manifest. Each Git commit has the exact compiler epoch, generation, input fingerprint and serving token. The previous compiler receipt pins the parent revision even if an abandoned Git transaction moved the repository’s current ref.

The initial Git baseline contains the full native object graph. The eligible path proves that the semantic environment change consists of document freshness updates. Structure, dependency and extension changes go through native Sphinx before establishing a new baseline.

The renderer flushes and retains the exact Git commit under a private pin ref. It sets the native-cache guard before removing the old environment pickle and before replacing native artifacts. The acknowledgement handler rechecks the compiler input, the durable MO shards, HTML and doctrees, the native search index and QA artifacts, and the Git commit and changed records. The existing atomic compiler receipt update advances the rendered generation and saves the SHA in the same transaction. Normal eligible saves carry proven freshness updates into the resident renderer and perform zero full environment serializations or materializations.

Before acknowledgement, an interrupted commit can leave the repository’s current ref advanced. Recovery selects the previous receipt SHA when one exists. After acknowledgement it selects the new SHA. A partially published native file set or a superseding compiler ticket prevents acknowledgement and requires normal reconciliation.

## Recovery and conventional builds

On restart, a prewarmed renderer can load the exact receipt-pinned environment. When a conventional build or native fallback needs Sphinx on disk, the wrapper validates that pin, materializes it with a synchronized atomic replacement, and authorizes the native loader to use only that materialized file identity. Unverified native pickles stay guarded. If the receipt, pin, or Git objects cannot be verified, the wrapper discards the guarded pickle and forces a fresh native build from the current sources, translations and compiled catalogs. Once a complete native render is acknowledged, native storage resumes and the live watcher can re-anchor Git from the verified new environment. Repairs preserve damaged private Git directories for inspection.

Retention refs keep every authoritative candidate reachable, including a candidate abandoned before acknowledgement. Existing receipt-pinned history is kept. Startup maintenance deletes no pin ref (CP8 C5 L1). It packs loose refs into Git's `packed-refs`, removes temporary pack files and refreshes the multi-pack lookup table. Once the pack count reaches its threshold it rewrites every pack into one, and that repack drops only objects no ref reaches. Storage is not bounded. Since P44 each checkout has one private repository (`mihr.git`, MIHR-REPOSITORY.md) outside the Manual source tree, with refs per build root and language.

The fault tests exercise both sides of Git ref publication and of the atomic receipt update, native materialization replacement, pack lookup maintenance, an unavailable retained commit, and substitutions of native files between proof and acknowledgement. The implementation uses file and directory synchronization. Power-loss validation remains a separate production-acceptance test.

The complete macOS regression run at `dad4b76bd` passed 511 tests and 30 subtests in 153.38 seconds. The optional cold-build test matrix was skipped. This run includes native Sphinx paragraph, doctree and JavaScript search-index parity and the authoritative recovery faults.

## Opt-in and rollback on a disposable build root

For an English, Vietnamese and French LiveHTML fixture with synchronized Find and SSE, run from the disposable Manual checkout.

```sh
BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 \
BF_LIVEHTML_MIHR=1 BF_LIVEHTML_MIHR_SYNC_FIND=1 BF_LIVEHTML_MIHR_DOM=1 \
BF_LIVEHTML_INCREMENTAL_RECOVERY=1 BF_LIVEHTML_ENVIRONMENT_GIT_AUTHORITATIVE=1 \
  make liveall BUILDDIR=build-managed BF_LANGS=en,vi,fr
```

To return an experimental root to native persistence, stop its watcher and run the regular managed build at the same source revision with both environment Git flags unset. Keep the same build root, receipts and private repositories available for that run. The wrapper materializes the acknowledged SHA, or rebuilds from current inputs if the SHA fails verification. After a successful build, confirm that the affected languages have a native `environment.pickle`, no native-cache guard and no pending receipt entries or Git pin. At that point the root can resume native LiveHTML or return to the previous source revision. Keep a verified copy of the build root and its matched private histories for any separate recovery rehearsal.

## Full Manual comparison

The control was `96329eef4`, with the same optimized native persistence path as `ad81a2ff4`. The authoritative runtime was measured at `42c5777cc` and `dad4b76bd`. The later checkpoint rejects missing multi-document proof before the eligible path starts.

Each row pairs two observations per mode on the same actual Full Manual messages, one atomic PO edit and its restoration. Concentrated workloads packed the selected messages into as few qualified owners as possible. Distributed workloads allocated them across separate owners. Each save compared HTTP HTML and resident regex Find against the same serving token, checked the affected pages after the batch and measured the primary page in two Chrome tabs. Eligible saves also verified native-compatible paragraph bytes at every affected route and a matching browser token without navigation. Original PO checksums, RST checksums and the original fixture root identity were verified after each lane.

Durations are medians in milliseconds. The DOM result uses the later of the two tabs. CPU is renderer process CPU plus the Git subprocess CPU reported by the candidate. Output I/O counts logical bytes in created or modified files and the new Git pack and index. It excludes APFS physical writes, filesystem journal traffic and ref metadata. The sample size supports a paired checkpoint comparison. Percentile claims require a larger sample.

The first French 50-message cohort included a PO source location that failed native paragraph ownership proof. Both layouts exercised native fallback, served matching HTML and Find generations and acknowledged the restored catalogues. Those runs demonstrate the fallback. The matched 50-message comparison uses a second cohort with 51 proved candidates and the same 12 document owners in both modes and layouts.

On each Full Manual restart after the final 50-message update, the watcher recovered the receipt-pinned revision and served identical primary page bytes. Sphinx reported no out-of-date targets. The observed restart took 20.85 seconds for Vietnamese and 19.95 seconds for French, including managed startup checks. Eligible saves avoid that startup and materialization work.

The native distributed ten-message restoration reached 3,612.8 ms in Vietnamese and 2,256.5 ms in French. Native environment persistence took 245.4 ms and 228.0 ms in those saves. The French concentrated 50-message restoration reached 5,483.8 ms with native persistence and 4,141.1 ms with authoritative Git. The corresponding environment phases took 221.7 ms and 143.7 ms. The authoritative watcher trace places most of that delay between Find preparation and HTML staging. These end-to-end tails prevent attributing the entire difference between cohorts to the environment backend.

All 64 paired saves used the eligible prewarmed path, including 32 authoritative saves. Every observed HTML, Find stream and browser update agreed on the serving generation. The probes recorded zero full navigations. Renderer telemetry reported zero native document renders and zero Sphinx document reads, plus zero full environment serializations on the authoritative path. The largest independently observed HTTP readiness separation was 24.3 ms across the matrix. The probes recorded response completion at different times within the same serving generation.

The arrows in the tables run from native to authoritative Git. Environment phase and render CPU are also in milliseconds.

### Timing

| Language | Layout | Messages | Owners | HTTP HTML | HTTP Find | Chrome DOM | Durable ack | Complete batch |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Vietnamese | concentrated | 1 | 1 | 149.2 → 133.1 | 149.9 → 134.6 | 148.0 → 132.2 | 489.6 → 405.7 | 489.6 → 405.7 |
| Vietnamese | concentrated | 5 | 1 | 135.0 → 124.8 | 136.8 → 125.4 | 130.2 → 120.5 | 474.5 → 388.8 | 474.5 → 388.8 |
| Vietnamese | concentrated | 10 | 1 | 129.1 → 123.3 | 128.5 → 125.5 | 127.3 → 123.8 | 493.6 → 387.6 | 493.6 → 387.6 |
| Vietnamese | concentrated | 50 | 7 | 385.5 → 361.7 | 391.8 → 369.0 | 378.5 → 357.4 | 690.8 → 609.1 | 693.9 → 609.1 |
| Vietnamese | distributed | 1 | 1 | 127.3 → 114.0 | 127.0 → 114.4 | 121.1 → 109.3 | 452.6 → 372.5 | 452.6 → 372.5 |
| Vietnamese | distributed | 5 | 5 | 1193.9 → 254.4 | 1198.0 → 259.8 | 1186.5 → 248.1 | 1520.6 → 494.2 | 1520.6 → 494.3 |
| Vietnamese | distributed | 10 | 10 | 1870.8 → 586.8 | 1883.8 → 588.0 | 1866.5 → 586.8 | 2196.0 → 831.2 | 2196.0 → 831.2 |
| Vietnamese | distributed | 50 | 10 | 561.6 → 558.3 | 571.3 → 572.1 | 551.4 → 551.3 | 887.2 → 801.1 | 890.3 → 801.2 |
| French | concentrated | 1 | 1 | 113.6 → 114.3 | 115.2 → 115.5 | 115.6 → 114.8 | 426.6 → 391.9 | 426.7 → 391.9 |
| French | concentrated | 5 | 1 | 118.0 → 123.7 | 118.6 → 125.0 | 114.8 → 120.6 | 443.6 → 373.2 | 443.6 → 373.2 |
| French | concentrated | 10 | 2 | 210.4 → 181.7 | 211.3 → 180.8 | 206.0 → 179.3 | 548.0 → 419.7 | 551.1 → 419.7 |
| French | concentrated | 50 | 12 | 2847.2 → 2194.2 | 2861.1 → 2209.3 | 2849.6 → 2192.2 | 3115.2 → 2467.2 | 3115.3 → 2467.2 |
| French | distributed | 1 | 1 | 121.4 → 127.7 | 123.1 → 129.2 | 118.6 → 124.7 | 428.3 → 373.9 | 428.3 → 373.9 |
| French | distributed | 5 | 5 | 861.5 → 241.3 | 863.6 → 245.1 | 857.4 → 237.6 | 1155.6 → 466.4 | 1155.6 → 469.4 |
| French | distributed | 10 | 10 | 1157.3 → 433.6 | 1168.4 → 442.2 | 1155.9 → 427.1 | 1453.1 → 692.4 | 1453.1 → 698.5 |
| French | distributed | 50 | 12 | 456.6 → 427.1 | 468.6 → 437.6 | 451.3 → 426.0 | 732.0 → 678.3 | 732.0 → 678.3 |

### Persistence and I/O

| Language | Layout | Messages | Owners | Environment phase | Render CPU | Output MB | Git pack + index KB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Vietnamese | concentrated | 1 | 1 | 224.2 → 160.3 | 288.9 → 143.6 | 21.61 → 3.70 | 8.8 |
| Vietnamese | concentrated | 5 | 1 | 238.4 → 148.8 | 308.4 → 133.3 | 21.61 → 3.70 | 8.8 |
| Vietnamese | concentrated | 10 | 1 | 248.7 → 144.8 | 334.3 → 139.0 | 21.61 → 3.70 | 8.8 |
| Vietnamese | concentrated | 50 | 7 | 237.4 → 155.2 | 462.6 → 267.9 | 27.48 → 9.58 | 13.5 |
| Vietnamese | distributed | 1 | 1 | 226.2 → 149.2 | 290.7 → 128.3 | 21.61 → 3.70 | 8.8 |
| Vietnamese | distributed | 5 | 5 | 250.4 → 159.8 | 384.9 → 200.0 | 25.56 → 7.66 | 12.1 |
| Vietnamese | distributed | 10 | 10 | 252.7 → 156.8 | 464.1 → 266.1 | 30.40 → 12.50 | 15.8 |
| Vietnamese | distributed | 50 | 10 | 251.9 → 152.2 | 517.8 → 309.4 | 30.40 → 12.50 | 15.8 |
| French | concentrated | 1 | 1 | 216.1 → 166.9 | 261.2 → 127.4 | 19.26 → 2.66 | 8.8 |
| French | concentrated | 5 | 1 | 219.3 → 149.5 | 280.6 → 123.1 | 19.26 → 2.66 | 8.8 |
| French | concentrated | 10 | 2 | 271.1 → 151.2 | 340.6 → 147.5 | 19.80 → 3.20 | 9.9 |
| French | concentrated | 50 | 12 | 210.6 → 167.0 | 485.6 → 357.5 | 25.48 → 8.89 | 18.1 |
| French | distributed | 1 | 1 | 211.1 → 145.7 | 265.2 → 117.5 | 19.26 → 2.66 | 8.8 |
| French | distributed | 5 | 5 | 232.2 → 157.6 | 357.4 → 193.6 | 21.52 → 4.92 | 12.5 |
| French | distributed | 10 | 10 | 227.3 → 163.3 | 431.7 → 271.6 | 24.35 → 7.76 | 16.9 |
| French | distributed | 50 | 12 | 212.6 → 165.5 | 496.3 → 332.1 | 25.48 → 8.89 | 18.1 |
