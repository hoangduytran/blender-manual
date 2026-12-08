# Benchmarks

Python 3.12, Sphinx 9.1.0, original production Python environment. Read-only
preserved incident shard tree and PO snapshot, cloned into separate A and C
trees. Change one ordinary translated paragraph and the translator header;
run the actual compiler with `--force-rebuild` to isolate the full-path defect.
Using the forced compiler path is not evidence that the live command used it.

| Variant | Compiler wall time | MO written | MO unchanged |
|---|---:|---:|---:|
| A: deployed byte comparison | 8.10 s | 2,452 | 0 |
| B: historical `5cd702b45` | Not freshly timed | Same relevant implementation as A | Not freshly measured |
| C: runtime equivalence | 6.02 s | 1 | 2,451 |

Raw replay directory: `/Volumes/1TB_BK/mini_sequoia/tmpdir/reread-replay.W5DBQI`.
Each variant's `compile.log` contains the wall time and counters.
Historical B figures from the December 6 matrix (Find off): 4.2 s warm no-op
median and 8.5 s single-PO-edit median. These are historical, not matched A/B/C
comparisons. Do not compare them directly against compiler-only timings.

The real Sphinx fixture reproduced mass invalidation on A and one reread on C.
The requested full production-sized warm A/B/C HTML matrix, three repeats,
peak memory, physical I/O trace and clean-build comparisons are outstanding.
