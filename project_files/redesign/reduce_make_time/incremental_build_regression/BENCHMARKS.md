# Benchmarks

In each synthetic warm edit: one changed PO message, one source reference, three shards written and three documents reread. Direct ordinary case: shared source and two direct includers. Nested case: fragment routes to the two direct document includers and one transitive document; no fragment shard. The unrelated HTML timestamp is unchanged. These are fixture work counts, not a full-scale timing or complete HTML-write count.

Phase 5 did not complete a fresh matched timing matrix or a GUI-to-HTML measurement. Phase 4 observations below are historical, not Phase 5 results. The cache-hit guard adds one PO stat; no latency claim is made. The routing profile motivates validation of raw reference membership and source state before reusing the existing relationships, rather than re-resolving every filename before deciding on a partial compile.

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

## Phase 3 E: migrated warm production-sized scratch

Used a copy of D's existing PO, shards, translation cache, HTML and saved
doctrees at the same scratch path. Kept the old generation. A normal Make
invocation migrated the cache: 16 MO writes, 2,435 unchanged shards, one bogus
fragment shard removed, 16 documents reread, and a legitimate full navigation
rewrite. The migration took 272.23 s and is excluded below.

| Case | E complete Make wall | Compiler |
|---|---|---|
| Unchanged | 6.18, 4.34, 4.39 s (median 4.39, worst 6.18) | tier 1 |
| Identical content saved | 4.51 s | tier 2 |
| Revision date only | 6.93 s | tier 3 |
| Translator only | 6.18 s | tier 3 |
| VR paragraph edit | 9.05, 9.68, 9.67 s (median 9.67, worst 9.68) | partial, one MO |

All no-effective-change cases wrote no MO and reread no sources. Every edit
reread one document and did not request a global rewrite. Only the VR page's
bytes changed among the five tracked HTML outputs; the parent index and the
three auxiliary pages were byte-identical. The one profiled edit took 9.96 s.
Selected nested function timings: read stage 1.670 s, document writing 1.060 s,
auxiliary pages 0.903 s, genindex 0.682 s, search index 0.502 s, inventory
0.050 s, static Sphinx generation 0.048 s, static detachment 0.003 s,
deduplication 0.084 s, image pass 0.005 s, and Repeat grouping plus fingerprint
0.053 s. These are inclusive, not exhaustive or additive. Physical bytes
written and detailed startup/serialization timings were not measured.

Raw evidence: phase3-migration.log, phase3 warm and edit logs, phase3-html-*,
phase3-profile.log and the probe in the reviewer bundle.

## Phase 4: matched E/F

Restored the same warm build and master PO before F, at the same absolute
path. Each sample used the actual offline Make command; the edit was the
headless GUI merge-helper replay. The one-time E-to-F verification took
10.21 s, checked 2,451 shards, wrote zero, and reread zero documents. No
global rewrite was scheduled. This is separate from E's original fragment
migration from deployment.

| Case | E samples; median / worst | F samples; median / worst |
|---|---|---|
| Unchanged | 4.55, 3.91, 4.33; 4.33 / 4.55 s | 3.90, 4.04, 4.42; 4.04 / 4.42 s |
| Paragraph | 10.21, 10.49, 10.34; 10.34 / 10.49 s | 9.85, 10.38, 10.57; 10.38 / 10.57 s |

All unchanged builds took tier 1. All edits compiled one shard and reread
one document. The small timing differences do not establish a speedup or
slowdown. In the additional instrumented edit, two source-stamp calls walked
the tree 4 times and made 9,812 stat calls in E (0.201 s); F walked twice
and made 4,906 calls (0.178 s). Both variants still opened 2,452 sources
for parent discovery, about 5.98 MB of UTF-8 payload (E 0.682 s, F 0.711 s).
Reference resolution excluding nested parent discovery took 2.290/2.347 s;
PO parsing took 0.290/0.329 s. These are single instrumented samples,
not additive full-build timings. A parsed-tier validity check still needs
trusted routing; the Sphinx environment cannot be assumed current.
