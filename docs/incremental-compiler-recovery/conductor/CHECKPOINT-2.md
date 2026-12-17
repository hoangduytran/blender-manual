# Checkpoint 2 · Persistence, retention, instrumentation and sustained operation

Date: 17 December 2026. Branch `feature/new_make_for_foreign_languages`, from the accepted Checkpoint 1 at `c8346ed84`.

- Runtime changes in this checkpoint: `48c561979` (bounded retention, loud authoritative startup failure), `16f54ae3b` and `1909c8e8d` (opt-in serving trace), `6506b7183` (temporary pack files removed by retention).
- Report commit: the commit that adds this file. Pushed to `origin` for review; nothing merged into `main`.
- Git persistence remains opt-in. No production configuration, service or cache was touched.
- Preserved: the integrated checkout and its unrelated changes (`manual/getting_started/configuration/defaults.rst`, `build-managed/`), the shared fixture (`~/Downloads/BLENDER-LIVEHTML-20261215-131046`, restored once with approval and verified identical), every earlier evidence directory, and the Checkpoint 1 rollback references.

## Instrumentation (B8)

The user asked for better instrumentation, not a different publication mechanism. `tools/livehtml/serving_trace.py` (opt-in, `BF_LIVEHTML_SERVING_TRACE=<file>`) records on one monotonic clock:

- every publication switch;
- each HTML and Find request's admission, view selection and completion, by request id and server process;
- which generation each request selected.

`tests/conductor/serving_trace_report.py` joins the server trace to the observers and reports internal consistency (server only) separately from external readiness (observer). Readiness is split into polling (switch → request admitted), processing and transport.

**Defect found in my own instrumentation and fixed (`1909c8e8d`).** The trace writer thread started on import. The prewarmed renderer refuses to fork with more than one thread, so every traced save fell back to native Sphinx. This also explains the overnight four-observer lane (81 of 81 saves native, ack about 14 s); I had earlier attributed it to observer load, which was wrong. Regression test: `test_enabled_trace_starts_no_thread_until_an_event` fails without the fix.

### Overhead

ABBA order (off, on, on, off), 16 cells, 20 saves per cell and condition, one observer per endpoint, nothing else running except one recorded contamination (below).

| Comparison | Median over cells | Range |
| --- | --- | --- |
| Trace on − off, ack median | +1.9 ms | −26 … +21 ms |
| Same, excluding the contaminated saves | +2.5 ms | −8 … +21 ms |
| Off#2 − off#1 (repeat variation) | −2.7 ms | −26 … +36 ms |
| On#2 − on#1 (repeat variation) | +5.9 ms | −81 … +20 ms |

Verdict: the overhead cannot be distinguished from lane-to-lane variation. A positive bias of about 2 ms cannot be excluded (on > off in 10–11 of 16 cells). The request-path hook costs 2.4 µs enabled and 0.13 µs disabled.

### Results

Internal consistency: 328 switches and 176,407 traced requests; **0 selections inconsistent** with the recorded switch order. 15 requests were in flight during a switch; each selected the generation visible at its selection instant. HTML and Find switch at one instant (one assignment under one lock), so the internal gap is 0.

External readiness, switch → first new response at the observer, 160 saves per lane, nearest-rank percentiles:

| Measure | Lane on#1 median / P95 / max | Lane on#2 median / P95 / max |
| --- | --- | --- |
| HTML readiness | 7.3 / 15.6 / 22.7 ms | 7.2 / 14.4 / 17.5 ms |
| Find readiness | 12.0 / 28.6 / 55.5 ms | 10.6 / 24.0 / 56.6 ms |
| Processing of the first new Find request | 8.8 / 21.4 / 52.1 ms | 7.7 / 19.8 / 53.1 ms |
| Polling HTML / Find (P50 / P95) | 2.1 / 8.8, 2.2 / 7.3 ms | 2.3 / 8.8, 2.5 / 7.1 ms |
| Transport | < 0.4 ms P95 | < 0.4 ms P95 |
| Per-save Find − HTML skew | median 2.85, P95 14.4, max 43.7 ms | median 2.79, P95 15.9, max 45.2 ms |
| Saves with skew above 10 ms | 25 of 160 | 26 of 160 |

**Bottleneck:** the first Find request on a new generation takes 8–9 ms median (P95 20–28 ms) against about 2 ms in steady state. **Root cause** (code reading of `tools/search/resident_index.py`): the regex worker receives the changed chunks lazily with the first query on the new view, drops its cached results for those chunks and searches them again, all on the request path after the switch.

**Candidate fix, not implemented** (it keeps the single-assignment publication): transfer the changed chunks and re-run the worker's most recent query during `ServingState.prepare()`, which runs about 260 ms before the switch. The worker must keep the visible and prepared chunk sets apart so that old-view queries in between do not undo the transfer. This needs your go-ahead.

**B8 stays OPEN.** Publication is atomic; the 10 ms target per save is not met as observed.

## Sustained operation (soak)

`tests/conductor/soak.sh` / `soak.py` on a disposable worktree of the Full Manual (APFS clone of the owned fixture) at `ce4178f38`, Git authoritative, private store outside the checkout. Attempt 6, 12:00–12:20 UTC:

- 4 warm-up rounds, excluded by design (the first save after startup is native because the baseline does not yet cover the page).
- 240 measured rounds: 192 concurrent vi + fr, 48 single-language; each round edits five rotating messages of `modeling/geometry_nodes/performance` or restores them, waits for an idle watcher and 2 s think time, and polls the page until it shows the new text.
- One 180 s idle window after startup and one after the rounds.
- Then a restart (startup retention), a Git-disabled native rollback, and retention killed mid-repack on copies of the real stores.

| Cell | n | Ack median / P95 / max | Page current median / P95 / max | Native |
| --- | --- | --- | --- | --- |
| Concurrent vi | 192 | 519 / 859 / 1,259 ms | 874 / 1,190 / 1,532 ms | 0 |
| Concurrent fr | 192 | 866 / 1,165 / 1,526 ms | 877 / 1,193 / 1,535 ms | 0 |
| Single vi | 24 | 498 / 572 / 633 ms | 503 / 578 / 639 ms | 0 |
| Single fr | 24 | 471 / 590 / 872 ms | 475 / 593 / 875 ms | 0 |

- **Required target (save → correct HTTP below 1 s median and P95 per language):** met for single-language saves; **not met at P95 for concurrent saves** (page current P95 1,190 ms vi, 1,193 ms fr). In a concurrent round French is acknowledged after Vietnamese in the same batch, so its ack includes Vietnamese's render. Recorded, not relaxed.
- Drift, first versus last quarter (n = 54 each): vi ack median 591 → 511 ms, fr 901 → 860 ms. No degradation.
- Worker queue: n = 440, median 0.49 ms, max 0.92 ms. The sub-millisecond queue is preserved.
- Memory (LiveHTML process group RSS, 137 samples over 694 s): first 1.78 GB, peak 1.97 GB, last 1.30 GB; first-quarter median 1.83 GB, last-quarter 1.59 GB. No growth.
- CPU 35.6 s over 694 s of rounds. Idle windows: 0.5 s CPU, 0 log bytes, 0 batches, 0 bytes written each.
- Storage: private parent 171.4 → 175.1 MB over the rounds (1,486 files before retention); after the restart's retention one pack per store, 33.8 MB vi and 26.7 MB fr. Bytes written by the process group (per-process OS counters, not device I/O): 8.7 GB, about 20 MB per save.

Excluded, with reasons (kept in `attempt-1` … `attempt-5`, `debug-1` … `debug-7`): five earlier attempts and seven diagnostic runs were stopped because of mistakes in my soak driver, not the product. The first read the page before native publication. The next ones edited warm-up messages with a hyphen (outside MIHR's sentence class, so native by design), rotated pages (each first save of an uncovered page is native by design), and chose a French page outside the French baseline. The provisional finding P12 that blamed authoritative Git was withdrawn (ledger P13). The diagnosis came from instrumenting `reconcile_generation` in the disposable checkout; the instrumentation was removed afterwards.

**Limitation:** this is one 20-minute session; see the one-hour soak below.

### One-hour soak at `8c348734a` (includes the retention fix)

Same driver, fresh disposable root, 13:05–14:04 UTC: 1,200 measured rounds (960 concurrent, 240 single), 2,160 saves, **0 native fallbacks**, two 300 s idle windows.

| Cell | n | Ack median / P95 / max | Page current median / P95 / max |
| --- | --- | --- | --- |
| Concurrent vi | 960 | 551 / 752 / 1,802 ms | 946 / 1,193 / 1,807 ms |
| Concurrent fr | 960 | 940 / 1,174 / 1,789 ms | 949 / 1,196 / 1,810 ms |
| Single vi | 120 | 516 / 651 / 977 ms | 520 / 657 / 983 ms |
| Single fr | 120 | 498 / 615 / 778 ms | 501 / 618 / 781 ms |

Drift by 200 rounds (concurrent saves, nearest-rank P95):

| Rounds | vi conc n | vi ack median / P95 | fr conc n | fr ack median / P95 | vi page P95 | fr page P95 | native |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0–199 | 160 | 525 / 860 | 160 | 861 / 1188 | 1196 | 1199 | 0 |
| 200–399 | 160 | 511 / 612 | 160 | 870 / 980 | 985 | 988 | 0 |
| 400–599 | 160 | 541 / 711 | 160 | 910 / 1123 | 1130 | 1132 | 0 |
| 600–799 | 160 | 561 / 899 | 160 | 947 / 1232 | 1312 | 1315 | 0 |
| 800–999 | 160 | 569 / 813 | 160 | 982 / 1247 | 1292 | 1295 | 0 |
| 1000–1199 | 160 | 564 / 684 | 160 | 981 / 1120 | 1125 | 1128 | 0 |

- **French acknowledgement drifts up within a session** (first vs last quarter median 856 → 976 ms, +14 %; per 100 rounds 869 → 1,045 ms at the worst point), then plateaus after about 800 rounds. Vietnamese: 514 → 562 ms. Profiled so far: the worker's wait for its child grows by 47 ms (294 → 341 ms median, first vs last 300 saves), matching the per-save Git commit growing 161 → 211 ms while one pack per save accumulates (2,172 packs; retention runs only at startup). French in a concurrent round waits for Vietnamese, so it carries both. This does not yet explain the whole French increase; the cause is being isolated on the Reduced Manual (ledger P16, OPEN).
- Worker queue: n = 2,168, median 0.48 ms; **2 of 2,168 above 1 ms** (2.0 and 4.7 ms). Recorded; the sub-millisecond claim holds for 99.9 % of requests, not all.
- Memory: RSS first-quarter median 1.79 GB, last-quarter 1.02 GB, peak 2.35 GB. No growth. CPU 186 s over 3,540 s. Bytes written by the group (OS counters, not device I/O): 43.7 GB, about 20 MB per save.
- Restart: retention 1,086 packs and 1,083 pins → 1 pack and 64 pins per language, 0 temporary files, 0 damaged; startup 109 s. Pages identical except per-process ids.
- Retention killed at 20/50/80/95 % on copies of these stores (the soak driver did not pass the last pins to this step, fixed afterwards; run by hand with `--pin`): 8/8 fsck clean, exact pin, recovered environment identical; the two kills inside `git repack` left 7.4 and 8.7 MB temporary packs, and completion removed them (0 temporary files, final size equal to the reference).
- Git-disabled rollback and LiveHTML: as before (first save native 6.1 s, second MIHR 510 ms, private store untouched).

**Limitation:** this is one hour, not overnight.

## Retention, pins and interrupted maintenance

- **Startup retention on the soak's stores:** vi 259 packs and 223 pins → 1 pack and 64 pins; fr 257 / 224 → 1 / 64; 0 damaged copies. The last pins before the restart (`ae2ed90…` vi, `7be81fc…` fr) remain retained by exact SHA.
- **Retention killed mid-repack** (`tests/conductor/maintenance_interrupt.py`, copies of those stores, keep 16): SIGKILL of the retention process group at 20, 50, 80 and 95 % of a reference run, per language (8 kills, 4 inside `git repack`). After every kill: `git fsck --full` clean, exact pin present, `verify_authoritative` passes, and the recovered environment's `all_docs` equals the reference. After completion: 16 pins, one pack.
- **Defect found and fixed (`6506b7183`).** A kill inside `git repack` left a `tmp_pack_*` as large as the new pack (3–35 MB). No later retention removed it, so the 95 % case ended at 70.7 MB against a 35.4 MB reference. Retention now removes Git's temporary pack files under the store lock (every writer holds that lock, so such a file belongs to no running process) and reports the count. Regression test `test_temporary_pack_files_of_an_interrupted_repack_are_removed` fails before the fix and passes after. Rerun on the same stores: every completed store equals the reference size with 0 temporary files.
- **Storage growth per pin:** dropping 48 of 64 pins did not shrink the pack (35.4 MB either way). Pins share almost all objects; growth is bounded by content, not by the pin count.

## Restart and rollback

- **Restart after MIHR saves (P14).** MIHR saves do not update the startup translation fingerprint (PO mtime). The next start therefore re-verifies vi and fr with native Sphinx (0 documents out of date) and re-anchors the store to a new native baseline commit. The receipt carries no pin until the next save. Startup took 70.6 s after the 240-round soak (including retention of 259 packs) against 23 s after a four-save run. Pages served before and after the restart are byte-identical except the DOM script's per-process generation id and reload token. Whether startup should accept a MIHR-advanced catalogue without native verification is a design question for you.
- **Git-disabled rollback (P15).** A one-shot build with the Git flags off: `Managed build verified` in 0.6 s, pins and guards cleared, nothing pending. LiveHTML with Git off then started in 4.6 s; its first save was native (5.9 s, baseline), its second MIHR (486 ms) with no pin and no Git activity; the private store was byte- and mtime-identical afterwards.

## Benchmark transactions and unattended operation

Cause of the overnight stop: the desktop app's idle sweep ended my session after 61 minutes without a turn, and its teardown killed the benchmark's process group, so `matrix.sh` could not restore the displaced shared fixture. You approved the restoration; it was verified identical.

`tests/conductor/bench_txn.py` now runs every benchmark as a recoverable transaction:

- on an owned APFS clone (marker file), never the shared fixture;
- with an fsynced manifest written before the first mutation and advanced at each step;
- refusing to start over an unfinished run, a changed root or a changed fixture, with a start lock;
- with an idempotent `recover` that moves aside only what it can verify, and a per-lane `resume`;
- running detached (own session and process group) so a session teardown cannot reach it.

`tests/conductor/test_bench_txn.py` (5: completion; SIGTERM and SIGKILL of the detached group, then refusal, recover and resume; crash before restore; lock refusal) passed three times. A real-fixture SIGTERM and recover left the runtime trees identical to the shared fixture. `cleanup()` routines remove nothing they did not create; neither they nor a `finally` block can handle SIGKILL, which is why recovery is a separate, manifest-driven step. [RESUME.md](RESUME.md) holds the active task, PID, outstanding cells and the exact continuation procedure.

## B10 (native French distributed-10 ack)

Native (Git disabled) French lane at `8640e1fa4`, profiled, one observer, run detached through `bench_txn.py` with nothing else running (12:30–12:42 UTC). 15 trials per cell, edit and restore, so n = 30 per cell. All 245 cases PASS.

| Cell (native fr, `8640e1fa4`) | n | Ack median | P95 (nearest rank) | Max | Saves above 1,000 ms |
| --- | --- | --- | --- | --- | --- |
| concentrated-1 | 30 | 435 ms | 473 ms | 614 ms | 0 |
| concentrated-5 | 30 | 439 ms | 499 ms | 810 ms | 0 |
| concentrated-10 | 30 | 498 ms | 534 ms | 534 ms | 0 |
| concentrated-50 | 30 | 757 ms | 786 ms | 796 ms | 0 |
| distributed-1 | 30 | 440 ms | 468 ms | 469 ms | 0 |
| distributed-5 | 30 | 550 ms | 595 ms | 652 ms | 0 |
| distributed-10 | 30 | 659 ms | 691 ms | 706 ms | 0 |
| distributed-50 | 30 | 815 ms | 937 ms | 940 ms | 0 |

- The distributed-10 cell that produced the original 1,327 ms save: median 659 ms, P95 691 ms, max 706 ms. **Not reproduced in these 30 saves**, nor in the 30 matched saves of the earlier re-runs at `48c561979`.
- The original observation stays on record and **B10 stays OPEN** as you asked. Its phase profile showed no single phase regressing: the whole save was about 1.5× slower, which points to machine load at that moment rather than the code, but that is an inference, not a measurement.
- First attempt of this lane failed in 0.04 s and was recovered (`20261217T122759Z-a1c3da`): the verify worktree was still at `1909c8e8d` and `matrix.sh` refuses a HEAD that differs from the measured commit. Nothing ran; the clone was verified unchanged.

## Close-out on the Reduced Manual (program §2.1–2.5, 17 December 2026)

All runs below are on the Reduced Manual (`/Volumes/NVME_9904TB/MYPART/hoangduytran/Dev/programming/blender-manual-test`), vi and fr, authoritative Git persistence on (opt-in, test fixture only), one benchmark at a time, nothing else running. Percentiles are nearest-rank. Catalogue checksums were verified unchanged after every run.

### 2.1 Compaction

| Lane (commit) | vi median / P95 / max | fr median / P95 / max | Git commit first → last quarter |
| --- | --- | --- | --- |
| 300 rounds, 2 s pause, off (`5d65532cc`) | 484 / 559 / 647 ms | 861 / 971 / 1,090 ms | vi 144 → 174, fr 140 → 167 ms |
| 300 rounds, 2 s pause, on | 469 / 561 / 814 ms | 833 / 940 / 1,561 ms | vi 141 → 154, fr 138 → 147 ms |
| 160 rounds back-to-back, off (`39145044a`) | 337 / 413 / 495 ms | 589 / 686 / 809 ms | grows |
| 160 back-to-back, compaction synchronous | 339 / 444 / 765 ms | 589 / 753 / 1,013 ms | flat |
| 160 back-to-back, compaction in background (`c6a4e40ac`) | 339 / 412 / 458 ms | 592 / 682 / 931 ms | flat |

- **Bottleneck:** the environment Git commit grows with the pack count (one pack per save). **Fix:** geometric repack once 16 packs exist, after each completed batch (`bf7fe6266`).
- **Measured side effect, fixed:** run synchronously, the after-batch compaction delayed the next save by 160–430 ms whenever both stores compacted. Since `c6a4e40ac` it runs on a background thread, one at a time. Rounds that overlapped a compaction peaked at vi 412 / fr 775 ms. The fr 931 ms save overlapped none.
- **Kept open:** one vi Git commit of 367 ms in the 300-round on-lane, with no compaction before it. It is not attributed.
- Packs never exceeded 16 (1–4 after each run). Every lane had 0 idle batches. Restart retention, interrupted maintenance (fsck and identical recovery) and native rollback all passed. 0 native saves.

### 2.2 Receipt

- Before → after: receipt 9.9 MB → 28–44 KB; durable receipt step 106.5 → 27.6 ms (median); validation before serving 25.6 → 1.1 ms; single MIHR ack vi 650 → 483 ms, fr 653 → 478 ms.
- Per-save I/O: 62 of 64 saves serialized, read and wrote 0 bytes of diagnostics. The first save of each language per process serializes and reads the 9 MB record once and writes 0 bytes.
- Classification against the full source inventory: vi 61,721 excluded, 1,952 missing, 0 uncertain; fr 57,414 excluded, 2,150 missing. "Missing" references point at files that do not exist in the full Manual either. They are real catalogue diagnostics and are reported.
- Evidence: `receipt-before-after.json`.

### 2.3 Locale override lifecycle

- **Defect found and fixed (`25921de5b`):** the first override created in the test layout failed the build ("Incorrect resource link"). Stage 5D looked for overrides beside the build root instead of in the project.
- Clean repeat, one-shot managed builds, entries changed per step (shared / en / vi / fr):
  - unchanged: 0/0/0/0, 3.0 s;
  - create: 0/0/2/0;
  - modify: 0/0/0/0 (the link already points at the override; served bytes changed);
  - remove: 0/0/2/0, links back to `shared/`;
  - unchanged: 0/0/0/0, 0.15 s ("build stages skipped").
- Every build reported "zero native static copies" and "zero native image copies". English and French always served the shared bytes.
- **LiveHTML** (`--livehtml`), time until the HTTP server served the new vi bytes:
  - create 239 ms;
  - modify 4 ms;
  - remove 179 ms;
  - 1 batch per change; idle 10 s: 0 log bytes, 0 entries changed.
- **New finding, open:** during removal the vi image and stylesheet returned 404 for up to about 180 ms, until LiveHTML relinked them to `shared/`. Nothing was copied in that window; the link points at the removed file.

### 2.4 MIHR qualification

- **Defect found and fixed (`b27eb5b2d`):** Find wrote section anchors with its own approximation of Sphinx's ids, which kept underscores and accented letters. In the Reduced Manual, 35 of 472 section links named anchors absent from the page. MIHR's synchronized publication correctly refused those pages, so every save touching `rig_types/limbs` fell back to native. Find now calls docutils `make_id`: 470 of 472 links match, and none that matched before was lost. The remaining 2 headings contain a `:doc:` link.
- **One save, several documents:** 2 messages on each of `bone_positioning`, `rig_types/limbs` and `bone_roll`, 30 rounds, vi + fr.
  - 0 native saves. All 62 MIHR batches: 3 documents, 6 fragments, 3 HTML publications, 3 doctree writes.
  - Concurrent ack vi 367 / 422 / 467 ms, fr 665 / 711 / 739 ms. Single vi 397, fr 380 ms.
  - First → last quarter vi 368 → 366, fr 666 → 640 ms.
  - Restart pages identical; rollback verified.
- **Shared message:** the Reduced Manual had no shared message MIHR can patch.
  - The smallest real set, found on the Full Manual, is `modeling/curves/selecting` + `modeling/curves_new/selecting`: 3 shared plain sentences, +3 supporting docs, +16 images. They were added with the new `fixture.py --add-document` (`2f5ad5b0d`). No eligibility rule changed.
  - 30 rounds, 0 native saves. All 62 batches: 2 documents, 4 fragments, 2 publications.
  - Concurrent ack vi 362 / 438 / 472, fr 629 / 762 / 788 ms. Single vi 384, fr 379 ms.
- **Equivalence with conventional Sphinx** (`tests/conductor/oracle_check.py`, `f13fe77aa`): after MIHR saves, the same sources and edited catalogues were built with the project's ordinary build. Article HTML was compared byte for byte, and doctrees after removing the `translated` marker.
  - Multi-document: 6 of 6 pages identical.
  - Shared message: 4 of 4 identical. The edited text was present on both pages in both languages.
- Browser DOM patches and Find were verified by the existing synchronized checks on every MIHR save. A refusal would have forced native, and none occurred.

### 2.5 Regression

- `25921de5b`: 668 passed, 1 skipped, 30 subtests (`/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/cp2-regression.log`), run after the benchmarks.

## Correctness and recovery

- Regression suite at `8c348734a` (bare `python3 -m pytest -q -n 6 tests`, alone on the machine): **623 passed, 1 skipped, 30 subtests passed** in 70 s (Checkpoint 1: 601 passed, 1 skipped, 30 subtests). Log: `/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP2-SUITE/regression-8c348734a.log`.
- New tests this checkpoint: retention (8, including SIGKILL at three boundaries and temporary-pack removal), authoritative startup failure (4), serving trace (including the lazy-thread regression), benchmark transactions (5, run separately three times: 5/5 each).
- Retention interrupted 8 times on real stores: 8/8 recovered with exact pins (above).
- Rollback: Git-disabled build and LiveHTML on a Git-used Full Manual root (above). Checkpoint 1 rollback references (`daae19dc9`, `codex/mihr-r21-local-rollback`, `c8346ed84`) are unchanged.
- Fault cases from Checkpoint 1 (49) are part of the suite count.

## Remaining limitations

- B8 (HTML–Find 10 ms) and B10 (the original 1,327 ms French save) stay OPEN.
- Concurrent vi + fr saves miss the 1 s P95 page target by about 0.2 s; single-language saves meet it.
- The longest soak is one hour. The in-session drift (P16) is fixed by compaction on the Reduced Manual; the Full Manual hour was not repeated. One unattributed 367 ms Git commit; brief 404 while a locale override is removed under LiveHTML; French source locations stale on five pages (P18); 2 of 2,168 queue waits exceeded 1 ms; physical power loss and APFS journal replay remain unverified (simulated loss only).
- Restart after MIHR saves costs a native verification (P14).
- Decisions pending from you: retention window (64) and damaged-copy retention (P4), mirror mode (P9), the REPEAT exporter (Q3), the B8 candidate fix, and P14.

## Next checkpoint

On your 17 December instruction the next work moves to the **Reduced Manual** at `/Volumes/NVME_9904TB/MYPART/hoangduytran/Dev/programming/blender-manual-test` (the Add-ons subtree with complete catalogues, `TEST_MODE` through the existing resolver). Testing levels from now on: unit fixtures for algorithms and faults, the Reduced Manual for routine integration, recovery, retention and soak, the Full Manual only for corpus-dependent performance and major acceptance. The French drift (P16) is investigated there first; one focused Full Manual experiment follows only if it does not reproduce.

## Evidence

- B8: `/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP2-B8/evidence/` (`B8-SUMMARY.md`, `trace-report-3.json`, `trace-report-4.json`, `overhead-abba.md`, `CONTAMINATION.txt`).
- One-hour soak: `/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-SOAK.22sILT/` (`summary.json`, `rounds.jsonl`, `drift-by-200.md`, `maintenance.out`, `watcher-1.log`).
- 240-round soak, retention, restart, rollback: `/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-SOAK.dp2XGt/` (`summary.json`, `rounds.jsonl`, `samples.jsonl`, `maintenance.out`, `maintenance-before-tmp-fix/`, `debug-6/`, `debug-7/`).
- B10: `/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP2-B10/`.
- Interrupted-run restoration and cause: `/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/restore/` (`why-stopped.txt`).
- Contamination: trace analysis and a 3-test pytest at nice 10 ran during the on#2 vi lane (10:41:30–10:45 UTC); results are given with and without those saves.
