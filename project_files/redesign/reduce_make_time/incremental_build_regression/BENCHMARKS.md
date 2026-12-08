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

## Phase 2: normal compiler path

Three consecutive matched paragraph-only edits on separate warmed compiler
caches; no `--force-rebuild`. All nine runs rewrote one shard each.

| Variant | Wall samples | Median / worst |
|---|---|---|
| A | 2.63, 2.55, 2.54 s | 2.55 / 2.63 s |
| C | 2.59, 2.63, 2.53 s | 2.59 / 2.63 s |
| D, routing reuse and diagnostics | 2.82, 2.79, 2.50 s | 2.79 / 2.82 s |

Raw evidence: `{A,C,D}/phase2-paragraph-{1,2,3}.log` under the replay
directory above. These samples show selectivity, not a demonstrated speedup
from D versus C. They are not matched complete HTML benchmarks.

## Matched warm Make + GUI merge helper

One priming run was excluded. A, C and D reused copies of the same warm
generation at the same absolute path; each variant has its own saved
build tree. The scratch harness runs the GUI's PO-file merge functions and
actual header writer without wx, then `make -e BF_LANG=vi html`. Build
times exclude the separately measured merge (1.45-1.72 s).

| Variant | Complete Make wall samples | Median / worst |
|---|---|---|
| A | 9.11, 8.74, 8.60 s | 8.74 / 9.11 s |
| C | 8.72, 8.58, 8.71 s | 8.71 / 8.72 s |
| D | 8.73, 8.79, 8.92 s | 8.79 / 8.92 s |

Each run changed one message in `addons/vr_scene_inspection.rst`, compiled one
domain, wrote one MO and reread one document. There was no global rewrite.
Five HTML entries were rewritten: the VR page, `addons/index.html`, and
`404.html`, `genindex.html`, and `search.html`. Main image loop: 12 examined,
0 copies, 12 relinks. Static: 42 link detachments and recreations, plus Sphinx
static generation. Physical byte write counts and peak memory were not measured.
B remains the historical 8.5 s median, not a new matched run.

Raw logs, HTML mtime lists and harness: replay subdirectory `D/`,
`phase2-*-build-*.log`, `phase2-*-merge-*.log`, `phase2-*-html-*.txt`,
`phase2_gui_merge.py`, and `phase2_warm_compare.sh`.

D controls (unchanged, byte-identical save, revision date only, translator
only) were **8.13, 7.34, 7.34, 7.46 s** respectively. Each reported the invalid
fragment domain as the reason for full compilation, compared 2,452 shards,
wrote zero, and reread zero documents. Raw logs: `D/phase2-control-*.log`.
The write defense succeeds here, but it does not achieve the no-work target.
