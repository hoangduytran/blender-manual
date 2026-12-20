# Native acceptance for incremental compiler recovery

16 December 2026 · native macOS · isolated `codex/mihr-durable` · [`dfe0f26dc`](https://github.com/hoangduytran/blender-manual/commit/dfe0f26dc16e74f7a5fe27290faeb197b5c11df4)

Revision 1.9 stores compact compiler recovery data in the existing receipt. It builds on the accepted synchronized HTML and Find checkpoint `cd46bfb0e`. The master PO remains the source of truth. The production checkout stayed at `1b946c2cf`.

[Design revision 1.9](REVISION_1.9.md).

## Native matched measurement

The control and compact lanes used synchronized Find, equivalent disposable warm roots, and the same five-paragraph Vietnamese Geometry Nodes Performance saves. All six paired states agreed on persisted HTML, doctrees, native search, the Sphinx environment, MO shards and REPEAT QA. The table shows four warm saves per lane after the native seed.

| Median from PO save | Full persistence control | Initial compact run | Compact rerun |
| --- | ---: | ---: | ---: |
| Correct HTML | 122.4 ms | 125.8 ms | 118.8 ms |
| Correct Find | 122.7 ms | 125.6 ms | 120.0 ms |
| Durable render acknowledgement | 531.0 ms | 465.3 ms | 440.3 ms |
| Complete batch | 988.4 ms | 465.3 ms | 440.3 ms |
| Full snapshot or projection replacements | 8 | 0 | 0 |

Each compact response carried the same HTML and Find generation. Observed skew was 0.12–0.40 ms. The independent full-response upper bounds were 8.52–8.94 ms, so all four met the proposed 10 ms tolerance in this cohort. Batch completion ranged from 443.47 to 958.15 ms. The median met 500 ms, and durable acknowledgement remained 6.3 ms above the proposed 459 ms median. The compact rerun had 412.93–918.87 ms complete-batch times and met both proposed median objectives. Its observed skew was 0.93–1.24 ms. Conservative completed-response bounds were 9.84–10.45 ms, resolving the 10 ms tolerance for three of four saves. The corresponding verified-header bounds were 8.38–8.70 ms. All six persisted states still agreed with the original full control.

Fresh-process replay verified 48,406 projected records from six frames in 89.1 ms wall and 89.0 ms CPU. Full priming, including parsing the authoritative PO and comparing its translations, took 754.4 ms wall and 753.6 ms CPU. Observed watcher RSS in the initial compact cohort was approximately 401 MiB, HTTP 419–421 MiB and the active Find worker 120–137 MiB. Replay in that rerun took 91.2 ms wall and CPU. Its watcher retained 377 MiB, HTTP 428 MiB and active worker 149 MiB in the same workload.

The elapsed times for the full-persistence harness, initial compact harness and compact rerun were 53.41, 50.08 and 50.03 s, respectively. The corresponding totals of user and system CPU were 65.84, 62.10 and 62.32 s. These totals include startup, seed work, independent probes and final verification. The audited operation table attributes the compiler recovery CPU for the individual warm saves.

[Initial timing, RSS and response bounds](measurements.md#initial-matched-run) · [Warm rerun timing, replay and overlay verification](measurements.md#uninstrumented-warm-rerun).

## Persistence cost and replacement ordering

The accepted full persistence path replaces the compiler receipt four times, after durable intent, MO completion, native render acknowledgement, and installation of the full projection. Its other two replacements are the 19.62 MB raw PO snapshot and the approximately 19.78 MB catalogue projection. The projection pickle is uncompressed.

Profiling the legacy persistence call in isolation measured 472.1–479.7 ms wall and 254.4–268.6 ms own CPU without instrumentation. The separately profiled wall ranges were 345.4–367.2 ms for the whole semantic hash, 274.9–284.0 ms for the whole Find projection hash, and 57.0–74.2 ms for pickle serialization. Each full data file write, file sync, receipt serialization and replacement is itemized in the profile. Instrumentation affects those phase times.

The compact path retains the first three receipt replacements. After the render acknowledgement it checks the committed recovery reference. The initial archive is a synced hard link to the verified full projection and the legacy snapshot stays byte-identical. The retained archive and original projection had identical inode numbers in the native run.

The separate live audit measured 39,437,134 and 39,436,362 recovery bytes from six replacements and 11 sync calls on control saves. The compact edit and restore wrote 39,357 and 50,040 bytes over three receipt replacements and six sync calls each. Neither full recovery file was replaced. Both lanes opened the PO once, with zero full catalogue parses, zero RST reads and zero standalone Find replacements. The subsequent native restart refinement preserves compact recovery when identical PO bytes acquire a new filesystem identity. It changes the cold compiler path. The reported warm rerun used checkpoint `8514dfddd`. The initial native profiler recorded no whole Search fingerprint computation or pickle serialization on the compact saves.

[Legacy hash, serialization, write, sync and rename profile](measurements.md#legacy-persistence-profile) · [Live filesystem and CPU audit](measurements.md#filesystem-and-cpu-audit).

## Format and recovery rules

- `compiler_recovery.py` binds the archived baseline to the root path and identity, language and compiler epoch. Each frame carries its position in the generation chain, previous and current raw PO hashes, exact gettext identities, effective values, locations, owners, and changed MO files' SHA-256 digests. The receipt checksum covers the frame sequence and archive descriptor. The existing pending and rendered watermarks remain authoritative for render obligations.
- `IncrementalCompiler._compile_locked` sends the same accepted changes to the render and Find paths. It syncs the changed shards before publishing the compiled receipt. Compact recovery keeps the full in-memory projection and applies only affected records, with no full snapshot or catalogue pickle serialized on a qualified warm edit.
- The journal caps its encoded size at 128 KiB and its history at 16 frames. Size or count consolidation writes and syncs a checked immutable projection, retaining all earlier shard proofs. It selects the replacement with the existing receipt, then cleans up superseded recovery archives. Cleanups occur during active recovery work.
- `compiler_recovery.replay` verifies the immutable archive and ordered changes, then compares the retained shard bytes to the newest proofs. Native compilation and index building use the recovered projection only after that check. Priming additionally reads and verifies the master PO and compares all effective translations and search records. An interrupted or inconsistent receipt triggers conservative native recovery. Conventional projection replacement is synced before the old recovery baseline is retired.
- Unchanged-semantic formatting rewrites preserve the existing Find fingerprint when the verified old and new projections match. Relocated, fuzzy, obsolete and mixed changes use the conventional compiler. Standalone Find serialization stays outside the qualified warm direct path. The existing client-side REPEAT pills and independent QA remain in use.

## Automated verification

The tests exercise failure around intent, MO writes, receipt replacement, and consolidation. They also run the native Sphinx renderer through exits immediately before and after shared publication. Tests cover independent simultaneous Vietnamese and French compilation, consecutive formatting-only saves, contextual and plural translations, mixed fuzzy, obsolete and location changes, stale writers, and missing or corrupt recovery records and shards. Tests keep the pending render obligations when rendering has yet to finish.

The accumulated suite passed 483 tests and 30 subtests on the final checkpoint in 133.79 s, with one skip. The separately run environment guard returned the same eight findings as the accepted baseline.

[Regression and environment guard summary](measurements.md#verification-summary).

## Checkpoint and rollback

`dfe0f26dc` is committed on `codex/mihr-durable`. Its format patch reproduced the exact committed tree, and reversing the patch reproduced the baseline tree. To return to full persistence in an isolated preview, clear `BF_LIVEHTML_INCREMENTAL_RECOVERY` on the next watcher start and keep its current receipt and build root. The conventional compiler can reconcile from the authoritative PO. The source checkpoint can also be reversed with `git revert dfe0f26dc` on the development branch.

> **Superseded (CP8 M4-b, `fe364f92b`, 2026-12-20; noted by M10).** Clearing `BF_LIVEHTML_INCREMENTAL_RECOVERY`
> no longer changes anything, because the switch is retired and ignored. Recovery is part of `BF_LIVEHTML_MIHR=1`,
> so unsetting `BF_LIVEHTML_MIHR` is now the way to leave that lane. See `conductor/cp8-analysis/report-switches.md` §5.

The production Vietnamese PO and the locally edited defaults RST matched their expected checksums. The main checkout and production services kept their existing state.

[Reversible patch](https://github.com/hoangduytran/blender-manual/commit/dfe0f26dc16e74f7a5fe27290faeb197b5c11df4.patch) · [Patch verification](measurements.md#verification-summary).

## Native restart and consolidation on the final checkpoint

The native acceptance runner exercised the final code on a relocated private cache through the original managed root path. Both fixture PO checksums passed after restoration.

| Case | Evidence |
| --- | --- |
| Cold watcher restart | Replaced an empty standalone Find seed and verified current page text, Find records, routes, anchors and serving generation in 23.37 s. The compact history and full legacy files were retained. |
| HTTP-only reload | Verified a new request returned the same live generation and matching records after the managed listener reloaded. |
| Native one-shot | Reused the recovered state and full legacy file identities in 0.69 s. |
| Bounded consolidation | Lowered the cap for one test to force rollover. It synced a 19,779,388-byte archive in 170.4 ms wall / 101.4 ms CPU for the full compile, retired the previous archive after commit, and kept the original legacy projection and PO snapshot bytes. |
| Restore after consolidation | Restored the original PO, restarted and verified the current page and Find generation with no pending render obligations in 23.81 s. |

The restart harness compares the legacy files' identity, size, modification time and SHA-256. Retiring an old archive can change the hard-linked projection's link count and change time.

[Final runtime and fixture verification](measurements.md#verification-summary).
