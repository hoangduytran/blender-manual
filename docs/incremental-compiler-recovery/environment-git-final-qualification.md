# Authoritative environment recovery and multi-document latency

The control starts from `b45c32fd3`. The instrumentation checkpoint measures the same renderer in both native-pickle and authoritative Git modes. The next checkpoint removes sidebar warming from synchronized MIHR and keeps the cache available to the legacy Sphinx writer. Recovery qualification runs in disposable checkouts and build roots.

## Delay before HTML staging

The watcher prepares resident Find, sends the proof request over its private worker socket, and waits for the prewarmed Sphinx process. The process sends its response before refreshing resident environment state and warming Furo sidebar fragments. That work can continue after a completed batch and hold up the next request. The synchronized renderer returns from verified MIHR fragment processing before reaching the legacy sidebar lookup. If proof fails, it hands the generation to a separate native process, which also receives no fragments from that cache.

The reproduced first French concentrated 50-message restoration took 4,319 ms to acknowledge. The next request spent 3,591 ms waiting for the worker to read it. The previous request's sidebar warm-up overlapped 3,591 ms of that wait. Warming all 12 page-relative sidebars took 5,924 ms in that worker, including 3,078 ms of its Python garbage-collection pauses. Once the restoration renderer began reconciliation, HTML staging took 299 ms. These intervals use one monotonic clock across the processes. Wall time minus process CPU, scheduler counters and filesystem block counters provide indirect evidence of process scheduling and storage activity.

The same save with native pickle persistence took 5,898 ms to acknowledge. Of its 5,144 ms worker wait, 5,144 ms overlapped the preceding sidebar warm-up. The native environment phase took 233 ms. The outlier reproduces with both persistence backends.

The fix skips creating the sidebar cache for workers that can only use synchronized or authoritative reconciliation. It keeps the same serving transaction, per-language locks, named Git commits, staged file proofs and receipt write. The detailed measurements use `BF_LIVEHTML_MIHR_PROFILE=1`, which emits phase records for the worker queue, fork, Sphinx setup, document reads and fragment validation, file staging, native search indexing, GC and acknowledgement. Keep phase logging disabled for ordinary LiveHTML.

In the ten French concentrated control saves, document preparation had a median of 266.4 ms. This includes 108.0 ms for native index terms, 13.2 ms for loading doctrees and 9.0 ms for validating occurrences and rendering their translated fragments. Synchronizing the staged HTML and doctrees took 28.1 ms. The fix removes the worker queue's sidebar cost while keeping these proofs.

With Git persistence, the French concentrated 50-message median acknowledgement moved from 722.3 ms to 715.0 ms. The maximum fell from 4,319.0 ms to 757.5 ms, and the maximum worker queue fell from 3,591.1 ms to 0.7 ms across the French candidate run. The median worker high-water mark moved from 257.6 MiB to 200.0 MiB for this workload. The renderer's own peak RSS moved from 89.4 MiB to 123.4 MiB. Both Git cohorts produced 8.89 MB of logical output per save at the median.

With native pickle persistence, the corresponding median moved from 810.5 ms to 776.4 ms and the maximum moved from 5,898.4 ms to 812.8 ms. The maximum worker queue for that workload fell from 5,144.2 ms to 0.7 ms.

## Recovery coverage

The fixtures exercise process kills on both sides of Git pack and index synchronization, ref publication and synchronization, native page, doctree and native search-index replacement, native artifact directory synchronization and native environment materialization. Separate receipt tests kill its writer before replacement, after replacement and after directory synchronization. The receipt and Git generations are verified before recovery continues.

The storage-loss model restores the pre-rename compiler receipt after interrupting its writer, deletes or truncates the pack or index containing a pinned commit, and supplies a stale native pickle. These cases exercise possible persisted file combinations. Disk firmware behavior, physical power loss and APFS journal replay remain unverified. A successful native recovery must use the exact receipt SHA if it remains valid. On a verification failure, it must render the current translations with a fresh native environment, clear the guard after acknowledgement and retain the damaged private Git history for examination.

The replacement-ref regression first showed that an injected Git replace ref could cause a valid retained revision to be refused when the replacement manifest differed. The private Git commands now ignore replace refs. The pinned commit's manifest and object graph remain readable under their original SHA. The maintenance test adds an unacknowledged newer commit, refreshes the multi-pack index and proves that both the prior and current receipt revisions remain recoverable.

The 49 new fault-injection cases passed on macOS in 34.97 seconds with six pytest workers. Each fault scenario used a fresh disposable Sphinx checkout and private Git repository. The storage-loss tests disable both Git flags before the managed native wrapper takes over. They verify the native cache guard, current translations, a cleared receipt pin and a successfully re-anchored Git history.

The accumulated macOS run at `c999f43ef` passed 560 tests and 30 subtests in 63.96 seconds with six pytest workers. The optional cold-build matrix was skipped. This checkpoint routes the profiling switch through the common configuration resolver. A smoke check verified the default-off and explicit-on behavior, with the same recording mode used in the timings.

After the Full Manual Git candidate runs, the regular managed build ran with both Git flags and the private path override unset. The Vietnamese rollback took 15.43 seconds and the French rollback took 15.01 seconds, including startup and conventional build checks. Both materialized the receipt's environment, acknowledged the same compiler generation, removed the guard and pin, and reported no out-of-date Sphinx pages. The measured HTML and doctree kept their file identities and the primary page kept its content.

## Matched Full Manual measurements

The control was `614c0d38f` and the worker fix was `b29cdff44`. Both included the same profiling. Each language, layout, update size and persistence mode used five edits and five restorations of identical catalogue entries. Each save checked matching serving generations across HTML, resident Find and two Chrome tabs. The DOM milestone is the later of the two tabs. The receipt and batch milestones were observed independently.

P95 uses the nearest-rank method. With ten observations in each cell, P95 equals the maximum. Renderer CPU includes Git child CPU in the authoritative runs. Worker and renderer high-water memory are reported separately. Output bytes count modified or created files and the new Git pack and index, using logical file sizes. The tables show control → updated worker.

The four lanes completed 640 saves. The 320 saves with the updated worker recorded zero sidebar warm-ups. The largest worker queue was 0.685 ms with Git and 0.765 ms with native pickle persistence. Every eligible save kept matching HTML, Find and browser generations and avoided a full navigation. The fixture restored the two PO checksums, all RST checksums and the original warm root identity in each lane.

### Git timing in milliseconds

| Language | Layout | Messages | Owners | Samples per mode | HTML | Find | DOM | Ack | Batch |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Vietnamese | concentrated | 1 | 1 | 10 | 122.5 → 120.3 | 123.1 → 120.1 | 119.8 → 115.6 | 366.9 → 387.3 | 369.2 → 392.2 |
| Vietnamese | concentrated | 5 | 1 | 10 | 119.5 → 126.5 | 121.0 → 127.4 | 116.4 → 121.8 | 375.0 → 403.2 | 380.6 → 404.7 |
| Vietnamese | concentrated | 10 | 1 | 10 | 132.3 → 129.5 | 134.4 → 130.6 | 131.8 → 128.0 | 391.7 → 402.6 | 391.7 → 405.0 |
| Vietnamese | concentrated | 50 | 7 | 10 | 390.8 → 392.8 | 395.2 → 396.1 | 383.7 → 387.6 | 660.3 → 649.8 | 662.4 → 649.8 |
| Vietnamese | distributed | 1 | 1 | 10 | 124.1 → 113.3 | 124.6 → 114.7 | 118.8 → 112.8 | 380.7 → 391.1 | 383.2 → 394.1 |
| Vietnamese | distributed | 5 | 5 | 10 | 254.4 → 272.0 | 258.5 → 277.1 | 251.6 → 264.4 | 496.3 → 508.8 | 501.4 → 508.8 |
| Vietnamese | distributed | 10 | 10 | 10 | 356.4 → 373.7 | 364.1 → 379.1 | 354.9 → 367.3 | 616.1 → 630.2 | 616.1 → 632.8 |
| Vietnamese | distributed | 50 | 10 | 10 | 433.7 → 454.9 | 441.7 → 466.3 | 422.5 → 450.6 | 683.7 → 713.6 | 683.7 → 716.0 |
| French | concentrated | 1 | 1 | 10 | 119.7 → 108.8 | 119.9 → 108.6 | 115.1 → 107.2 | 359.6 → 381.0 | 360.0 → 383.8 |
| French | concentrated | 5 | 1 | 10 | 120.0 → 113.7 | 122.5 → 115.1 | 118.0 → 111.0 | 361.2 → 368.7 | 364.7 → 369.2 |
| French | concentrated | 10 | 2 | 10 | 178.8 → 199.3 | 180.0 → 201.9 | 174.9 → 194.7 | 397.8 → 426.2 | 400.3 → 431.4 |
| French | concentrated | 50 | 12 | 10 | 483.0 → 459.7 | 495.5 → 476.1 | 479.4 → 453.1 | 722.3 → 715.0 | 724.9 → 717.6 |
| French | distributed | 1 | 1 | 10 | 119.6 → 115.5 | 120.4 → 117.7 | 117.4 → 115.4 | 371.3 → 381.1 | 371.3 → 385.0 |
| French | distributed | 5 | 5 | 10 | 233.9 → 270.0 | 239.1 → 272.9 | 227.6 → 266.2 | 465.5 → 487.8 | 467.4 → 494.0 |
| French | distributed | 10 | 10 | 10 | 457.4 → 423.0 | 474.2 → 433.9 | 453.0 → 414.9 | 710.9 → 669.0 | 713.5 → 669.1 |
| French | distributed | 50 | 12 | 10 | 462.0 → 456.8 | 475.3 → 468.4 | 453.4 → 451.8 | 703.2 → 718.7 | 708.0 → 718.8 |

### Native timing in milliseconds

| Language | Layout | Messages | Owners | Samples per mode | HTML | Find | DOM | Ack | Batch |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Vietnamese | concentrated | 1 | 1 | 10 | 124.5 → 127.1 | 125.4 → 127.2 | 118.6 → 120.7 | 468.9 → 465.8 | 469.2 → 465.8 |
| Vietnamese | concentrated | 5 | 1 | 10 | 134.9 → 123.8 | 136.4 → 125.1 | 132.4 → 121.5 | 471.7 → 464.4 | 477.8 → 464.5 |
| Vietnamese | concentrated | 10 | 1 | 10 | 133.7 → 135.8 | 130.9 → 136.3 | 128.0 → 129.8 | 496.9 → 483.5 | 496.9 → 483.5 |
| Vietnamese | concentrated | 50 | 7 | 10 | 404.9 → 396.5 | 411.4 → 403.9 | 396.0 → 390.8 | 733.9 → 725.5 | 734.0 → 725.5 |
| Vietnamese | distributed | 1 | 1 | 10 | 128.2 → 127.3 | 128.7 → 128.5 | 124.4 → 124.7 | 464.1 → 466.2 | 466.3 → 466.2 |
| Vietnamese | distributed | 5 | 5 | 10 | 278.5 → 288.2 | 284.4 → 288.6 | 270.0 → 283.9 | 590.9 → 593.3 | 590.9 → 596.4 |
| Vietnamese | distributed | 10 | 10 | 10 | 384.4 → 402.8 | 391.2 → 411.2 | 375.3 → 396.8 | 704.4 → 706.0 | 704.4 → 706.0 |
| Vietnamese | distributed | 50 | 10 | 10 | 453.9 → 469.2 | 463.5 → 478.0 | 452.9 → 461.9 | 790.6 → 785.8 | 790.6 → 788.9 |
| French | concentrated | 1 | 1 | 10 | 118.6 → 109.3 | 118.4 → 111.7 | 114.3 → 105.2 | 458.2 → 450.5 | 458.2 → 450.5 |
| French | concentrated | 5 | 1 | 10 | 135.1 → 126.3 | 136.8 → 127.3 | 133.5 → 122.9 | 480.0 → 455.4 | 483.0 → 458.0 |
| French | concentrated | 10 | 2 | 10 | 209.4 → 220.7 | 211.7 → 221.5 | 206.1 → 214.7 | 522.2 → 522.3 | 522.2 → 525.3 |
| French | concentrated | 50 | 12 | 10 | 479.8 → 479.1 | 495.1 → 496.7 | 479.5 → 476.5 | 810.5 → 776.4 | 810.5 → 777.6 |
| French | distributed | 1 | 1 | 10 | 128.7 → 111.2 | 129.2 → 112.1 | 125.5 → 111.4 | 473.3 → 444.2 | 473.3 → 444.3 |
| French | distributed | 5 | 5 | 10 | 275.7 → 267.9 | 282.4 → 273.1 | 271.4 → 260.3 | 580.5 → 555.0 | 583.6 → 555.0 |
| French | distributed | 10 | 10 | 10 | 441.1 → 479.8 | 450.3 → 487.9 | 437.1 → 471.4 | 757.9 → 787.5 | 757.9 → 790.5 |
| French | distributed | 50 | 12 | 10 | 476.6 → 468.7 | 494.6 → 479.8 | 473.6 → 463.5 | 785.7 → 762.8 | 791.9 → 765.9 |

### French concentrated 50-message distribution

| Backend | Quantity | Control median | Updated median | Control P95 | Updated P95 | Control max | Updated max |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Git | HTML ready (ms) | 483.0 | 459.7 | 4059.0 | 526.8 | 4059.0 | 526.8 |
| Git | Find ready (ms) | 495.5 | 476.1 | 4072.5 | 545.2 | 4072.5 | 545.2 |
| Git | Browser DOM (ms) | 479.4 | 453.1 | 4056.2 | 525.5 | 4056.2 | 525.5 |
| Git | Durable acknowledgement (ms) | 722.3 | 715.0 | 4319.0 | 757.5 | 4319.0 | 757.5 |
| Git | Complete batch (ms) | 724.9 | 717.6 | 4319.2 | 757.5 | 4319.2 | 757.5 |
| Git | Worker queue (ms) | 0.5 | 0.6 | 3591.1 | 0.6 | 3591.1 | 0.6 |
| Git | Environment phase (ms) | 175.3 | 163.8 | 258.3 | 189.3 | 258.3 | 189.3 |
| Git | Renderer CPU (ms) | 355.6 | 367.9 | 378.1 | 375.2 | 378.1 | 375.2 |
| Git | Sidebar CPU (ms) | 38.7 | 0.0 | 5869.0 | 0.0 | 5869.0 | 0.0 |
| Git | Worker peak RSS (MiB) | 257.6 | 200.0 | 257.6 | 200.0 | 257.6 | 200.0 |
| Git | Renderer peak RSS (MiB) | 89.4 | 123.4 | 124.0 | 123.6 | 124.0 | 123.6 |
| Git | Output bytes (MB) | 8.9 | 8.9 | 8.9 | 8.9 | 8.9 | 8.9 |
| Native | HTML ready (ms) | 479.8 | 479.1 | 5607.6 | 529.9 | 5607.6 | 529.9 |
| Native | Find ready (ms) | 495.1 | 496.7 | 5616.3 | 542.3 | 5616.3 | 542.3 |
| Native | Browser DOM (ms) | 479.5 | 476.5 | 5604.9 | 532.5 | 5604.9 | 532.5 |
| Native | Durable acknowledgement (ms) | 810.5 | 776.4 | 5898.4 | 812.8 | 5898.4 | 812.8 |
| Native | Complete batch (ms) | 810.5 | 777.6 | 5905.1 | 812.8 | 5905.1 | 812.8 |
| Native | Worker queue (ms) | 0.5 | 0.5 | 5144.2 | 0.7 | 5144.2 | 0.7 |
| Native | Environment phase (ms) | 245.9 | 221.8 | 295.5 | 239.8 | 295.5 | 239.8 |
| Native | Renderer CPU (ms) | 539.3 | 524.1 | 556.3 | 543.2 | 556.3 | 543.2 |
| Native | Sidebar CPU (ms) | 45.1 | 0.0 | 6891.2 | 0.0 | 6891.2 | 0.0 |
| Native | Worker peak RSS (MiB) | 505.0 | 473.7 | 660.9 | 539.0 | 660.9 | 539.0 |
| Native | Renderer peak RSS (MiB) | 301.4 | 288.0 | 306.8 | 292.1 | 306.8 | 292.1 |
| Native | Output bytes (MB) | 25.5 | 25.5 | 25.5 | 25.5 | 25.5 | 25.5 |
