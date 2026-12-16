# Native acceptance measurements


[Native acceptance report](native-acceptance.md) · [Design revision 1.9](REVISION_1.9.md).

## Initial matched run

| Lane | Saves | HTML median (ms) | Find median (ms) | Joint median (ms) | Durable ack (ms) | Complete batch (ms) | Full artifacts replaced |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| full | 4 | 122.4 | 122.7 | 122.9 | 531.0 | 988.4 | 8 |
| delta | 4 | 125.8 | 125.6 | 125.8 | 465.3 | 465.3 | 0 |

### Exact token checks and uncertainty

| Save | Actual response skew (ms) | Full-response upper bound (ms) | Verified-header upper bound (ms) | Receipt bytes | Compact bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1-contiguous-edit | 0.35 | 8.61 | 8.13 | 17802 | 5148 |
| 1-contiguous-restore | 0.12 | 8.81 | 7.81 | 21033 | 7970 |
| 1-spread-edit | 0.40 | 8.52 | 8.03 | 25046 | 10822 |
| 1-spread-restore | 0.19 | 8.94 | 8.87 | 28335 | 13674 |

All displayed warm saves had matching page and Find tokens. The header bound uses the first new headers from responses whose complete bodies later passed verification.

### Batch ranges and retained memory

| Lane | Durable ack range (ms) | Complete batch range (ms) | Compiler watcher RSS (MiB) | HTTP RSS (MiB) | Find worker RSS (MiB) |
| --- | ---: | ---: | ---: | ---: | ---: |
| full | 485.83–939.02 | 966.04–1367.02 | 196.98–445.20 | 163.45–452.09 | 122.73–122.92 |
| delta | 443.47–958.14 | 443.47–958.15 | 400.67–400.91 | 418.73–420.64 | 119.86–137.48 |

RSS values are post-save process snapshots. They depend on system residency as well as the memory retained by the implementation.

Fresh-process replay verified 48,406 records from 6 frames in 89.1 ms wall and 89.0 ms CPU.
A subsequent full compiler prime took 754.4 ms wall and 753.6 ms CPU.

All 6 paired saved states matched the persisted HTML, doctree, environment, native search, MO and REPEAT artifacts.

## Uninstrumented warm rerun

| Lane | Saves | HTML median (ms) | Find median (ms) | Joint median (ms) | Durable ack (ms) | Complete batch (ms) | Full artifacts replaced |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| delta | 4 | 118.8 | 120.0 | 120.0 | 440.3 | 440.3 | 0 |

### Exact token checks and uncertainty

| Save | Actual response skew (ms) | Full-response upper bound (ms) | Verified-header upper bound (ms) | Receipt bytes | Compact bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1-contiguous-edit | 1.14 | 9.99 | 8.41 | 17802 | 5148 |
| 1-contiguous-restore | 1.06 | 9.84 | 8.38 | 21033 | 7970 |
| 1-spread-edit | 1.24 | 10.45 | 8.70 | 25046 | 10822 |
| 1-spread-restore | 0.93 | 9.96 | 8.49 | 28335 | 13674 |

All displayed warm saves had matching page and Find tokens. The header bound uses the first new headers from responses whose complete bodies later passed verification.

### Batch ranges and retained memory

| Lane | Durable ack range (ms) | Complete batch range (ms) | Compiler watcher RSS (MiB) | HTTP RSS (MiB) | Find worker RSS (MiB) |
| --- | ---: | ---: | ---: | ---: | ---: |
| delta | 412.92–918.87 | 412.93–918.87 | 377.08–377.41 | 427.64–427.64 | 149.00–149.06 |

RSS values are post-save process snapshots. They depend on system residency as well as the memory retained by the implementation.

Fresh-process replay verified 48,406 records from 6 frames in 91.2 ms wall and 91.2 ms CPU.
A subsequent full compiler prime took 735.4 ms wall and 735.3 ms CPU.

All 6 persisted states match the full persistence control. All 29 runtime overlay files match this checkpoint.

## Legacy persistence profile

Uninstrumented whole legacy persist wall time was 472.10–479.70 ms. Own CPU was 254.35–268.64 ms.

| Profiled operation | PO snapshot | Legacy projection | Compiler receipt |
| --- | ---: | ---: | ---: |
| write | 13.76–14.48 | 15.85–20.90 | 0.00–0.00 |
| flush | 0.00–0.00 | 0.00–0.00 | 0.01–0.03 |
| fsync | 22.30–34.75 | 34.97–68.98 | 0.47–1.60 |
| replace | 0.38–0.50 | 0.35–0.47 | 0.08–0.14 |

Operation durations in milliseconds from the instrumented runs.

| Profiled computation | Wall range (ms) |
| --- | ---: |
| whole-map semantic hash | 345.35–367.23 |
| whole Search projection hash | 274.87–283.95 |
| projection serialization | 56.98–74.24 |
| receipt serialization | 0.07–0.08 |
| compression | — |

Each isolated persist replaced a 19,621,618-byte PO snapshot, 19,779,840-byte catalogue projection and 7,728-byte receipt.

## Filesystem and CPU audit

| Lane | Save | Receipt replacements | Snapshot/projection replacements | Replaced bytes | Actual write bytes | Recovery fsync calls |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| full | 1-contiguous-edit | 4 | 2 | 39,437,134 | 39,437,134 | 11 |
| full | 1-contiguous-restore | 4 | 2 | 39,436,362 | 39,436,362 | 11 |
| delta | 1-contiguous-edit | 3 | 0 | 39,357 | 39,357 | 6 |
| delta | 1-contiguous-restore | 3 | 0 | 50,040 | 50,040 | 6 |

### Recovery operation attribution

| Lane | Save | Receipt bytes per revision | Persist CPU (ms) | Semantic hash CPU (ms) | Search projection hash CPU (ms) | Pickle CPU (ms) | File fsync wall (ms) |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| full | 1-contiguous-edit | 1,342, 11,177, 11,429, 11,531 | 770.09 | 384.21 | 300.83 | 74.08 | 45.66 |
| full | 1-contiguous-restore | 1,342, 11,507, 11,099, 11,201 | 806.65 | 385.65 | 323.78 | 85.31 | 51.16 |
| delta | 1-contiguous-edit | 4,005, 17,550, 17,802 | 0.42 | 0.52 | 0.00 | 0.00 | 1.41 |
| delta | 1-contiguous-restore | 7,566, 21,441, 21,033 | 0.38 | 0.55 | 0.00 | 0.00 | 1.43 |

### Other ship-path operations

| Lane | Save | PO opens | PO parses | RST opens | RST parses | Find replacements | Environment replacements | Native index replacements |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| full | 1-contiguous-edit | 1 | 0 | 0 | 0 | 0 | 1 | 1 |
| full | 1-contiguous-restore | 1 | 0 | 0 | 0 | 0 | 1 | 1 |
| delta | 1-contiguous-edit | 1 | 0 | 0 | 0 | 0 | 1 | 1 |
| delta | 1-contiguous-restore | 1 | 0 | 0 | 0 | 0 | 1 | 1 |

Audited CPU and wall timings include tracing overhead. The matched uninstrumented run supplies latency.

## Verification summary

- Final regression run: 483 passed, 1 skipped, 1 deselected, 30 subtests passed in 133.79s (0:02:13)
- The eight environment-guard findings match cd46bfb0e by path and source statement.
- All 29 native recovery runtime overlay files match the final checkpoint.
- Both the Vietnamese and French fixture PO checksums matched after restoration. The production Vietnamese PO and locally edited RST also matched their expected checksums.

The reversible patch was checked in both directions against Git trees.

```text
Forward reproduces 4ca1f8f12016e12337cb0a4b1fe814b24897bebc
Reverse reproduces 4d2d654514081ed2242491b1071071cdcf86dd0b
```
