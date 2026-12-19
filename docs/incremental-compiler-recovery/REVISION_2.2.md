# Revision 2.2 · Performance qualification

The local `codex/mihr-performance` branch starts at `9a25386fe`. The accepted revision 2.1 at `b4c5e16e6` is the benchmark control and rollback target. Use a marked disposable Full Manual checkout with its own managed root for measurements, source edits, and interruptions.

## Qualified baseline

The prior Chrome cohort at runtime commit `dc4e6f5b5` used four Vietnamese five-paragraph saves and two tabs per save. The documentation-only follow-up at `b4c5e16e6` has the same runtime. Every eligible update used matching HTML, Find and DOM generations and no reload.

| Milestone | Qualified median |
| --- | ---: |
| HTTP HTML available | 133.42 ms |
| HTTP Find available | 137.07 ms |
| DOM updated | 135.94 ms |
| Presentation estimate | 147.44 ms |
| First matching Find hit | 141.94 ms |
| Complete Find overlay | 144.64 ms |
| Durable acknowledgement | 537.33 ms |
| Batch completed | 537.34 ms |

Five of eight tab presentation estimates were below 150 ms. The maximum was 174.24 ms. Durable acknowledgement reached 1,071.10 ms in one save. Environment serialization took 257.0–292.1 ms in the four render samples. The slow save also had the longest overall reconciliation, so the serialization measurement alone does not explain that outlier.

## Checkpoint 1 · Durable acknowledgement

The first code change is `ad81a2ff4`. Each short-lived forked renderer that reconciles authoritative MIHR freezes the objects it inherited before it renders and serializes the Sphinx environment. Cyclic collection remains available for allocations made during the render. The parent process keeps its collection policy. See the [CPython collector documentation](https://docs.python.org/3.14/library/gc.html#gc.freeze).

A separate profiled Vietnamese control reproduced a 1,004.03 ms durable acknowledgement on the spread edit. The environment's `pickle.dump` took 746.48 ms, including 507.41 ms in one full garbage collection, with a further 22.09 ms spent in the environment file sync. Across the eight profiled control saves the median pickle write was 222.47 ms. The previous 1,071.10 ms event predates the collector probe and can only be attributed to reconciliation at that resolution.

The renderer still writes and syncs the same environment, doctree and Sphinx search index, and runs the same proof and receipt acknowledgement after artifact publication. MIHR and SSE keep their existing opt-in flags. Revert `ad81a2ff4` on the performance branch, or switch a disposable checkout to `b4c5e16e6`, to roll back this change. Existing caches can be reused.

In the candidate's 16 profiled saves across Vietnamese and French, the renderer recorded zero full collections, RST opens, Sphinx document reads or full native page renders. The median number of bytes presented for file synchronization was 21.64 MB in Vietnamese and 19.37 MB in French for both checkpoints. For ordinary Sphinx reuse and source rollback, both languages in a separate English/Vietnamese rehearsal reported zero out-of-date documents. All 4,902 cached document HTML files, 4,902 doctrees, 2,452 MOs, 3,300 symlinks and both environments kept their identities. Sphinx ran its usual auxiliary output writes.

| Profiled wall time per save | Vietnamese control median | Vietnamese candidate median | French control median | French candidate median |
| --- | ---: | ---: | ---: | ---: |
| Environment pickle | 222.47 ms | 210.82 ms | 216.85 ms | 195.10 ms |
| Environment file sync | 21.88 ms | 75.50 ms | 98.90 ms | 78.96 ms |
| Native index load | 34.79 ms | 32.00 ms | 29.07 ms | 27.76 ms |
| Native index term calculation | 7.12 ms | 7.00 ms | 10.34 ms | 9.70 ms |
| Native index update and write, including sync | 31.82 ms | 31.62 ms | 52.04 ms | 25.53 ms |
| Compact compiler recovery persistence | 0.31 ms | 0.38 ms | 0.38 ms | 0.37 ms |
| Receipt acknowledgement | 1.50 ms | 16.68 ms | 5.87 ms | 1.78 ms |

Each profile cell summarizes eight warm saves. The separate warm-cache rehearsal overlapped part of the French control profile, so its wall times reflect additional load. Use the uninstrumented cohorts to compare end-to-end latency. Serialization, file synchronization and native index work still account for most durable processing. The candidate spent about 300–340 ms between early HTML publication and durable acknowledgement in the uninstrumented cohorts. A 300 ms end-to-end median needs a further measured reduction in that path.

### Matched Full Manual measurements

The control and candidate each completed 16 measured saves per language in Chrome, with two tabs per save. Each series alternated a five-paragraph contiguous or spread edit and its atomic restoration. Native seed edits, startup and profiling runs are outside this table. Each cell gives median / P95 in milliseconds. The nearest-rank P95 equals maximum for the 16-sample per-save measurements.

| Milestone | Vietnamese control | Vietnamese candidate | French control | French candidate |
| --- | ---: | ---: | ---: | ---: |
| HTTP HTML | 124.37 / 435.66 | 121.78 / 322.24 | 118.61 / 257.27 | 113.43 / 270.26 |
| HTTP regex Find | 124.31 / 437.21 | 123.21 / 324.04 | 119.89 / 259.07 | 114.06 / 272.12 |
| Browser DOM | 125.55 / 437.22 | 120.67 / 323.54 | 119.33 / 258.15 | 114.19 / 270.86 |
| Presentation estimate | 139.79 / 438.62 | 126.60 / 340.84 | 126.20 / 274.95 | 128.43 / 284.66 |
| First matching Find hit | 131.05 / 441.92 | 126.72 / 328.14 | 123.08 / 261.65 | 117.11 / 274.36 |
| Complete Find panel | 133.80 / 444.62 | 129.27 / 330.74 | 124.03 / 262.55 | 118.06 / 275.36 |
| Durable acknowledgement | 499.16 / 1,007.00 | 462.51 / 649.89 | 472.39 / 1,079.77 | 427.29 / 569.61 |
| Complete batch | 499.17 / 1,007.01 | 462.52 / 649.89 | 472.40 / 1,079.78 | 427.30 / 569.62 |

The candidate met the 450 ms durable median target in French. Vietnamese was 12.51 ms above target. The Vietnamese spread edit that reproduced the control outlier fell from 1,007.00 ms to 454.48 ms. In each language the candidate's slowest save had already spent more than 220 ms before Find preparation, which itself took about 0.13 ms. The 150 ms presentation P95 objective remains open. Presentation was at or below 150 ms in 28 of 32 Vietnamese tab observations and 30 of 32 French observations on the candidate.

There were zero HTML/Find/DOM generation mismatches and zero eligible reloads across the 64 saves. The maximum observed candidate HTML/Find gap was 4.27 ms in Vietnamese and 2.96 ms in French. Every matched saved state had identical HTML, doctree semantics, environment projections, anchors, native search postings, MO shards and native REPEAT artifacts. Per save the candidate generated one MO shard, one patched page, one doctree, one Sphinx environment and one native search index update. Resident Find had zero full discovery operations or serialized index rewrites.

Median render CPU fell from 313.40 to 303.60 ms in Vietnamese and from 295.90 to 280.20 ms in French. Peak renderer RSS maxima fell from 360.09 to 314.95 MiB and from 371.33 to 302.69 MiB respectively. Summed resident process RSS was higher in the candidate cohorts, with mid-run residency drops in multiple unrelated processes on the control. Those sums count shared pages and do not establish a change in total physical memory use. The candidate wrote the same final application artifact bytes per save as the control.

### Recovery and reuse

The native regression suite passed 491 tests and 30 subtests in 150.06 seconds with the repository's tools and Sphinx extensions on the subprocess import path. The optional fresh-build matrix was skipped by the standard suite. Interruptions after page, index, doctree and environment replacement kept receipts pending until native recovery succeeded. A separate Full Manual run exercised rapid saves across two documents in Firefox 150 and WebKit 26.4, stopped the HTTP server and restarted the watcher, reconnected the browser and applied later edits. Client-side REPEAT handling and the native REPEAT artifacts remained covered.

All eight corresponding Full Manual states matched an independent ordinary Sphinx run for page HTML, doctrees, MO shards, Sphinx environment projections, native search postings and REPEAT artifacts. The forward and reverse patch checks passed against the revision 2.1 and candidate worktrees. The integrated checkout remains at `b4c5e16e6`.

## Checkpoint 2 · Private Git environment prototype

The storage experiment uses logical Sphinx environment records and an immutable native bootstrap snapshot. It drops whole-pickle binary diffs from the design. Managed LiveHTML can initialize a private bare repository per language under the checkout-relative `path_for_private_git_livehtml` setting. Git records the compiler ticket, shared serving token and document freshness records. Native Sphinx persistence and the existing compiler receipt continue to control acknowledgement while the mirror is evaluated.

See [private environment storage and feasibility](environment-git.md) for configuration, recovery, maintenance and the benchmark.

## Checkpoint 3 · Receipt-pinned Git environment

The [authoritative Git qualification](environment-git-authoritative.md) uses a separate opt-in flag for eligible multi-document MIHR generations. It covers the compiler receipt contract, native materialization boundaries, recovery, retention and Full Manual comparison.

## Checkpoint 4 · Worker latency and crash recovery

The [worker latency and recovery qualification](environment-git-final-qualification.md) traces the cold multi-document outlier in both persistence modes, qualifies the synchronized worker change and exercises receipt-pinned recovery against interruption and modeled storage loss.

## Remaining measurements

1. Re-run the same four saves for continuity, then collect repeated matched baseline and candidate runs with identical Sphinx, browser, language, and cache state. Record first-use work separately from warm runs. Report sample counts, median, p95, maximum, and the share under 150 ms. Include automatic save, restoration, and user-visible result checks in both runs.
2. Split the post-publication path into environment serialization, doctree and native index work, file and directory synchronization, compiler recovery writes, and receipt acknowledgement. Record time, CPU and bytes by phase before changing the dominant phase. Preserve the native artifact checks and verify restart after interruption at every changed durability boundary.
3. Measure save notification, first matching HTTP responses, browser notification, fragment fetch, DOM replacement, and the presentation window separately. Keep the two-frame estimate comparable with revision 2.1 and use a browser trace in a separate run to investigate slow frames. Measure the first matching Find hit and full overlay completion with open and closed panels, new and repeated queries, multiple tabs, and reconnects. Pin each observation to the applied generation.
4. Extend Full Manual coverage to Vietnamese and French, one and several documents, contiguous and spread edits, rapid saves, cold startup and recovery. Keep the current five-paragraph workload as the comparison control. Check native fallback, browser state preservation, no eligible reloads, and no new idle or whole-corpus work.
5. Trace the external REPEAT ZIP producer, invocation and consumer before considering changes to the workflow. Verify repository scripts, editor tooling and packaging steps against an actual generated artifact. Keep the native `repeatable.po` and `repeatable.pkl.gz` outputs and client-side REPEAT rendering in the qualification. *(Superseded 2026-12-19: `repeatable.pkl.gz` was retired by owner decision; REPEAT records are JSON in the MIHR environment commits and `repeatable.po` is the only derived export. See `conductor/REPEAT-JSON.md`.)*

## Acceptance sequence

Start with durable acknowledgement. Change one measured phase at a time and re-run startup, interruption, and rollback checks. Then evaluate browser presentation and synchronized Find with the same fixture. Run broader production qualification after the incremental and native parity checks pass. Keep MIHR and SSE behind their documented flags during qualification.

[Browser setup and metrics](browser-dom.md#preview-setup) · [Earlier browser acceptance](browser-dom-acceptance.md) · [Existing native measurement protocol](measurements.md) · [Warm benchmark commands](../../tests/README-warm-benchmark.md)
