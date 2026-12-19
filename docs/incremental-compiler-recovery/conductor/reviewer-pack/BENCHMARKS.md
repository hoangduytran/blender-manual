# Benchmarks: native Sphinx against MIHR on the Reduced Manual

All numbers were measured on 2026-12-18 on one Mac (Apple silicon, APFS). Each
run is a separate LiveHTML soak of the same workload. No other test or
benchmark ran during a measurement.

## Workload

- **Project:** the Reduced Manual (`../REDUCED-MANUAL.md`): 56 RST documents
  and complete vi (48,406 messages) and fr (45,246 messages) catalogues.
  Build root `build/tests`.
- **Each save:** two messages on each of three pages
  (`files/blend/open_save`, `interface/selecting`, `interface/undo_redo`),
  written to the catalogue in one save. The messages come from
  `data/workloads-seed.json`.
- **Rounds:** 30 rounds. Four of every five rounds save vi and fr at the
  same moment ("concurrent", 24 rounds). Every fifth round saves one
  language, alternating ("single"). Then the catalogues are restored, one
  language at a time (rounds 30 and 31). Six warm-up rows come first and
  are excluded: four concurrent (two rows each for vi and fr) and two
  single (rounds 9100 and 9101). They stay in `rounds.jsonl` with
  `"warmup": true`.
- **Acknowledgement time (`ack_ms`):** from the catalogue write to the
  moment the compiler receipt shows that generation rendered, with nothing
  pending. **Page-current time (`page_current_ms`):** until the served page
  contains the edit. Statistics: median, and P95 by nearest rank (with
  n = 24, the 23rd value).

## Results

Concurrent rounds (vi and fr saved together), milliseconds, n = 24 each:

| Run | Code | Renderer | vi median | vi P95 | fr median | fr P95 | Native saves |
|---|---|---|---|---|---|---|---|
| native3 | `11d69a198` | native Sphinx (MIHR and environment Git off) | 2,970 | 3,175 | 2,851 | 2,981 | 24 / 24 |
| live3b | `dc56019a3` (P43, per-language stores) | MIHR | 505 | 625 | 506 | 626 | 0 |
| live7 | `37f40a4ae` (P44) | MIHR | 466 | 562 | 466 | 563 | 0 |
| live8 | `d10f1e2a0` (P45) | MIHR | 455 | 516 | 464 | 510 | 0 |
| live9 | `11d69a198` (P46 increment 1) | MIHR | 461 | 539 | 462 | 564 | 0 |
| live10 | audit corrections (P47; see note) | MIHR | 482 | 547 | 471 | 547 | 0 |
| live11 | `058b81649` exactly | MIHR | 487 | 565 | 486 | 568 | 0 |
| live12 | `f5a0fcf30` (no catalogue copy with Git) | MIHR | 509 | 574 | 495 | 599 | 0 |
| live13 | P51 (included occurrences, copies retired at start) | MIHR | 505 | 588 | 509 | 587 | 0 |

Single-language rows (n = 4 per language, too few for a P95; these four
include the two catalogue-restore rounds, 30 and 31): native3 vi 2,781 /
fr 2,756 ms median; live9 vi 428 / fr 444 ms.

**Reading the table**

- On this workload, MIHR acknowledges a save about 6.4 times faster than
  native Sphinx (2,970 against 461 ms median for vi, live9 against native3).
- From P43 to P45 the median fell by about 40–50 ms and the P95 by about
  110 ms. Run-to-run noise is about ±30 ms, which is why live3b re-ran the
  P43 code in the same hour.
- live9's P95 is 23–54 ms above live8's. That is within the noise of a
  nearest-rank P95 at n = 24. It is not explained by the change, which only
  adds bookkeeping when a page is refused, and no page was refused here
  (0 `MIHR partition` lines in the logs). A repeated measurement would
  confirm it.
- live10 (11:50 to 11:52 UTC) measures the audit corrections. Its median is
  20 ms (vi) and 9 ms (fr) above live9, and its P95 is 8 ms above (vi) and
  17 ms below (fr). All of that is inside the ±30 ms run-to-run noise, so it
  shows no measurable change either way. It ran the corrected code before
  three behaviour-neutral extractions (`_stage_index`, `_mark_completed`)
  and type hints. live11 then ran the exact `058b81649` tree: 487 / 565 (vi) and
  486 / 568 ms (fr), also within noise of live9 and live10; all checks passed
  and both oracles made 4 MIHR saves.
- live9 ran from 11:08 to 11:10 UTC and native3 from 11:12 to 11:15 UTC.
  live8 ran at 10:51 UTC and live3b at 10:18 UTC.

### Per-document fallback, increment 2 (partition2; rounds 12:09–12:12 UTC on, 12:13–12:16 UTC off, 2026-12-18)

A different lane from the table above: the pickled environment (authoritative
Git environment off, `--non-authoritative`) and edits to one page
(`interface/undo_redo`) that carry an external link, which MIHR must refuse,
beside two pages it can render. Every one of those rounds therefore needs
native Sphinx. Partition on (`BF_LIVEHTML_MIHR_PARTITION=1`) publishes the two
eligible pages through MIHR and lets native Sphinx render the refused one;
partition off declines the whole generation to native Sphinx. Concurrent
rounds, n = 24 per language, milliseconds:

| Lane | vi ack median | vi ack P95 | fr ack median | fr ack P95 | rounds partitioned |
|---|---|---|---|---|---|
| partition on | 1,649 | 2,615 | 1,577 | 2,515 | 24 / 24 |
| partition off (whole native) | 1,846 | 2,354 | 1,667 | 1,965 | 0 |

Correctness: both conventional-build oracles `"ok": true`; pages identical
across a restart; native rollback clean; both catalogue checksums unchanged.

Reading: the median acknowledgement is 11% (vi) and 5% (fr) lower with
partition, and the P95 is 11% (vi) and 28% (fr) higher. The independent
review of `f5a0fcf30` traced the P95 to one event: rounds 16 and 17 of the
`on` lane (vi 4,266 and 2,615 ms, fr 3,927 and 2,515 ms). Without them the
slowest `on` round is 1,928 ms (vi), below the `off` lane's P95. With one run
per lane and no watcher log kept, the stall cannot be explained, so the run
shows neither a gain nor a loss at the P95.

Corrected statement: eligible pages do not become visible before the refused
one, and cannot by design. The served view is held from `native_begin` until
`native_commit`, so the generation appears at once (asserted in
`test_mihr_partition.py`). What partition can save is native work: native
Sphinx re-reads only the refused page ("0 added, 1 changed") instead of
every changed page, which would show in the acknowledgement time. Each
partitioned save also pays for `native_begin`'s copy of the language's
served HTML. Partition applies only to the pickled-environment lane; it
never runs with the Git-authoritative environment. Reruns with watcher logs,
alternating the lanes twice, are in `data/partition3-*`.
Increment 2 is qualified for correctness only.

**Reruns (partition3, 2026-12-18, lanes alternating on-a, off-a, on-b, off-b,
watcher logs kept, `data/partition3-*`).** Same workload and code as above
plus the review fixes; n = 24 per language per run:

| Run | vi median | vi P95 | fr median | fr P95 | partitioned | oracle | Find records |
|---|---|---|---|---|---|---|---|
| on-a | 1,565 | 1,807 | 1,478 | 1,692 | 24 / 24 | ok, 4 partitioned | identical |
| off-a | 1,810 | 2,128 | 1,661 | 1,865 | 0 | ok | identical |
| on-b | 1,538 | 1,781 | 1,455 | 1,571 | 24 / 24 | ok, 4 partitioned | identical |
| off-b | 1,803 | 2,081 | 1,640 | 1,900 | 0 | ok | identical |

With partition, both runs are faster than both whole-native runs at the
median (vi about 14%, fr about 11%) and at the P95 (vi about 15%, fr 9 to
17%). No stall like partition2's rounds 16 and 17 recurred, so that event
looks like a one-off; its cause remains unknown. The gain comes from native
Sphinx re-reading only the refused page. Find: the served index's records
equal the conventional build's in every run (`compare_find`, 4,001 vi and
3,824 fr records). Sphinx's own `searchindex.js` differs from the
conventional build's in every run, with partition on and off alike, so that
difference belongs to LiveHTML generally, not to partition; it is recorded
for CP6, where Find is in scope. Restart, rollback and catalogue checks pass
in all four runs. It stays off by default
and gets its own independent review before it is switched on. The oracle
reports 0 MIHR saves in this lane because every oracle round contains the
refused page.

### Served Find against a conventional build (live13, authoritative lane)

`oracle-find.out` asks the serving process's Find (`/api/search`) for each
round's token after the oracle's three rounds, and runs the same Find engine
over the conventional build's index. The places returned (page and section)
are identical for vi and fr: the current edit (R2Z) in 4 places, the earlier
ones in none. Two earlier attempts are kept: `oracle-find.run1.out` and
`run2.out` compared message identities, but the endpoint lists one hit per
place, and two edited messages share a section in `interface/selecting` and
`interface/undo_redo`, so 4 hits against 6 messages was an error in the check,
not in Find.

Finding for CP6: after an authoritative session, the Find index on disk
(`searchindex.pkl.gz`) still holds round 0's text while the served view holds
round 2's (`records_identical: false` in every authoritative oracle). The
synchronized publisher keeps the served view in memory; whether a restart
reads the lagging file before re-establishing the view is not yet checked.
In the pickled-environment lane (partition3) the file was current.

### Mixed-generation interruption and restart (P52)

`data/partition-interrupt/partition-interrupt.json` (script
`run-partition-interrupt.sh`, pickled-environment lane, partition on, refused
page `interface/undo_redo`). Each point: an edit in vi and fr, SIGKILL of the
LiveHTML process group when vi's output shows the point, restart.

| Kill point | Reached after save (ms) | Children stopped (s) | Restart to first answer (s) | First answer and idle consistent |
|---|---|---|---|---|
| MIHR preparation | 360 | 0.16 | 8.4 | yes |
| Partition decided | 346 | 0.16 | 7.9 | yes |
| Served view held | 396 | 0.17 | 8.0 | yes |
| Eligible pages published | 573 | 0.92 | 8.1 | yes |
| Eligible pages acknowledged | 672 | 0.91 | 8.1 | yes |
| Native reading | 1,373 | 0.74 | 7.4 | yes |
| Native writing | 1,272 | 0.33 | 7.2 | yes |
| Native acknowledged | 1,412 | 0.00 | 13.0 | yes |
| Published | 2,268 | 0.00 | 6.4 | yes |

"Consistent": every edited page serves the new catalogue (no page old while
another is new), and the served Find returns exactly the edited pages for the
new token and nothing for the previous one. A kill lands at or just after the
line that names the point (5 ms poll plus signal delivery).

### Kill everything, and restart without synchronized serving (P53)

`data/partition-interrupt-run3-kill-all` and `...-run4-kill-all-unsynchronized`:
the watcher's process group and every descendant session (prewarmed and
native renderers, HTTP server) are killed together. All 9 points consistent at
the first answer and when idle in both runs; 2 to 6 renderer processes killed
per point; restart to first answer 4.9 to 11.1 s.

### PO catalogue I/O (P54)

`data/po-io/po-io-bench.json`, Reduced Manual catalogues (vi 19.6 MB, fr
18.4 MB), median of 5 (20 or 200 for the small cases), milliseconds:

| Operation | vi | fr |
|---|---|---|
| `load_po(path)` | 279 | 371 |
| `po_delta` initial parse of captured bytes | 286 | 372 |
| Captured bytes to a private file, then `load_po` | 278 | 365 |
| `po_delta` inspection of one edit | 0.66 | 0.84 |
| Full `load_po` reload per edit | 327 | 364 |
| One record, Babel stream parse (`po_delta`) | 0.07 | 0.07 |
| One record through `load_po` and a temporary file | 0.21 | 0.22 |

The bounded inspection is about 500 times cheaper than a full reload per
save, so it stays. Routing its record parse through `load_po` would add a
file write and about 0.14 ms per changed record (up to 256 per save). Its
initial parse costs the same as `load_po` but needs Babel's parser classes to
detect duplicate identities, which `load_po` merges silently. Both use the
installed, customized Babel; `test_po_io.py` checks they agree. Tool-only
changes: `fixture.catalogue_facts` went from 80 ms (line counting) to 280 ms
(`load_po`) on the vi catalogue, with identical counts.

**Checks that passed in every MIHR run:** the conventional-build oracle (the
page HTML and doctree byte-identical to an ordinary build of the same
sources: `oracle-*.out`, `"ok": true`). Pages identical across a restart.
Native rollback with Git disabled. Both catalogue checksums unchanged
(`po-final.txt`).

**Checked in live7, live8 and live9 only:** retention killed mid-repack
recovers the exact pinned environment (`maintenance-interrupt.json`). In
live3b that file is empty (`{}`): the check did not run there, so live3b
gives no evidence for it.

### Per-document fallback with the authoritative Git environment (P55, partition-auth run 5, 2026-12-18 17:0x UTC)

Same workload as partition3 (three pages, `interface/undo_redo` refused, two
messages per page, vi and fr concurrently, markers and parallel languages on,
partition on), but with `BF_LIVEHTML_ENVIRONMENT_GIT_AUTHORITATIVE=1`. Nothing
else ran on the machine during the rounds (run 4 was discarded because the
regression suite overlapped its first rounds). Save to durable acknowledgement, ms:

| Lane | vi median | vi P95 | fr median | fr P95 | partitioned | oracle | served Find |
| --- | --- | --- | --- | --- | --- | --- | --- |
| authoritative Git (run 5) | 1,897 | 2,173 | 1,741 | 1,940 | 24 / 24 | ok, 4 partitioned | identical |
| pickled environment (partition3 on-a) | 1,565 | 1,807 | 1,478 | 1,692 | 24 / 24 | ok, 4 partitioned | identical |

The authoritative lane costs about 330 ms (vi) and 260 ms (fr) more per
partitioned save. That is the expected cost of committing the eligible part
to Git, then materializing that pin for the native part. Restart, Git-off
rollback (`git_disabled_livehtml`: start 2.7 s, private store unchanged) and
catalogue checksums all pass. No traceback appears in any watcher log. There
is no performance claim: the one-second target is still open (item 5).

**Kill and restart, authoritative.** `partition_interrupt.py --kill all` was
run at all nine points (`data/partition-auth-run5/interrupt`). It was
consistent at every point, at first answer and when idle, in both languages,
with 3 to 8 descendants killed per point. Restart to first answer:
- 7–13 s where a pin or a settled receipt exists;
- 25–29 s at `partition_decided`, `served_view_held` and `eligible_published`.
  There the guard was marked before any pin, so startup rebuilds the
  language's environment natively. This is the fresh-environment path of P55.

Runs that failed and led to fixes (kept):
- `data/partition-auth-attempt1`: the eligible pin was refused.
- `data/partition-auth-run2-pin-check`: the pin check accepted only finished generations.
- `data/partition-auth-run3-restart-failure`: guard without a pin, then the durable MIHR proof was requested from a fresh environment.

### Partial and completed pins (P57, partition-auth run 7, 2026-12-18 17:5x UTC)

This uses the same workload and lane as run 5, with explicit pin kinds and a
completed pin kept beside the partial pin. Nothing else ran during the rounds.

| Measure (per split save, concurrent rounds, n = 24 per language) | vi | fr |
| --- | --- | --- |
| Save to durable acknowledgement, median / P95 ms | 1,816 / 2,068 | 1,708 / 1,934 |
| MIHR pages / native pages per save | 2 / 1 | 2 / 1 |
| Git commits per save | 2 (partial, ~3.6 KB; completed baseline, ~652 KB) | 2 (~3.6 KB; ~617 KB) |
| Git bytes per save (pack and index files written and fsynced) | ~656 KB | ~621 KB |
| Git time per save, median ms | 478 | 544 |
| Pin recoveries per save (native part from the partial pin) | 1 | 1 |
| Full native rebuilds | 0 | 0 |

The Git bytes are the files the store wrote and synchronized, as Python measured
their sizes. They are logical bytes, not physical disk I/O. Almost all of
them are the completed environment: a complete native baseline pickle
committed after each native part. That commit is what lets a restart avoid
rebuilding the language, at about 0.6 MB per split save. A per-document
baseline layout could reduce it. That is open (item 5).

Soak, restart, Git-off rollback (private store unchanged), oracle (4 split
saves) and served Find (identical in both languages) all pass. Catalogue
checksums are unchanged.

**Kill and restart, run 7 against run 5** (restart to first answer, s; all 9 points consistent in both runs):

| Point | run 5 (no completed pin) | run 7 |
| --- | --- | --- |
| mihr_preparation | 8.99 | 8.12 |
| partition_decided | 26.1 | 8.37 |
| served_view_held | 28.69 | 12.51 |
| eligible_published | 24.65 | 8.35 |
| eligible_acknowledged | 7.62 | 7.59 |
| native_reading | 7.71 | 6.85 |
| native_writing | 6.85 | 6.97 |
| native_acknowledged | 13.23 | 12.71 |
| published | 6.99 | 11.41 |

Recovery work in run 7 (watcher logs): 6 restarts from the completed pin
(3 per language), 58 native parts from the partial pin, and 0 full native
rebuilds.

**Negative control for the restart gate** (`data/partition-interrupt-run5-no-gate-negative-control`). The kill check was run with `render_settled` forced to `True` in a scratch worktree (never committed) and restarted without synchronized serving. It was consistent at all 9 points. The pending pages were rendered before the first request anyway, so this check cannot show what the gate adds. The gate is covered by `test_render_settled.py`. A workload that can show it, a restart while the language cannot render, is not built yet.

### Separate measurements, completed-pin reconciliation and the restart gate (P58, runs 8 and 9, 2026-12-18 18:3x UTC)

Same lane and workload as run 7. Run 8 (30 rounds, oracle, kill check)
qualifies the correction; run 9 (12 rounds, soak only) repeats the soak
after a logging fix, because in run 8 the completed-environment split was
overwritten by the next store operation before it was logged. Nothing else
ran during either soak. Run 9, concurrent rounds without the 4 warm-up
rounds, n = 10 per language (as in `summary.json`; corrected after the
review of 6fb3e49aa, which found the first version counted the warm-ups;
ten rounds are a small sample for a P95):

| Measure (per split save), median / P95 | vi | fr |
| --- | --- | --- |
| Durable acknowledgement latency, ms | 1,773 / 2,067 | 1,715 / 1,991 |
| Visible publication latency (page current), ms | 2,536 / 2,753 | 2,867 / 3,094 |
| Environment serialization (Sphinx's own pickle in the native part), ms | 26.8 / 32.5 | 25.9 / 29.3 |
| Environment pickle size, bytes | 5,875,340 | 5,701,552 |
| **Partial commit** (MIHR part): logical bytes submitted to Git | 1,142 | 1,142 |
| Partial commit: new objects / pack bytes / index bytes | 8 / 2,268 / 1,296 | 8 / 2,268 / 1,296 |
| Partial commit: hashing and object construction (`git fast-import`), ms | 72.1 / 83.7 | 72.1 / 84.7 |
| Partial commit: refs (publish, pin ref, fsync), ms | 47.9 / 51.5 | 51.8 / 64.6 |
| **Completed commit** (after the native part): read / unpickle / records, ms | 0.8 / 23.9 / 2.2 | 0.8 / 25.1 / 2.0 |
| Completed commit: logical bytes submitted to Git | 5,884,927 | 5,711,139 |
| Completed commit: new objects / pack bytes / index bytes | 7 / 651,044 / 1,268 | 7 / 615,732 / 1,268 |
| Completed commit: hashing and object construction (`git fast-import`), ms | 162.8 / 172.8 | 195.4 / 416.0 |
| Completed commit: refs, ms | 27.7 / 35.8 | 31.9 / 35.7 |
| Pack and directory fsync, each commit, ms | 0.2–0.3 | 0.2 |
| Lock waiting: Git store locks, each commit / render lock, ms | 0.2 / 0 | 0.2 / 0 |
| Git time per save, all calls, ms (run 7 for comparison: 478 / 544) | 479 / 685 | 530 / 769 |

Reading the table:

- `git fast-import` hashes, builds and compresses the objects and writes
  the pack in one process, so those parts cannot be timed apart from
  outside it. The pack write is inside its figure.
- The completed commit submits the whole 5.9 MB native pickle; Git stores
  it as about 0.65 MB compressed. That is the second write the owner flagged.
  The partial commit submits only 1.1 KB (two freshness records and the
  manifest).
- The listed parts add up to about 330 ms of the 477 ms Git time for vi.
  The rest is the other Git calls of each operation (reading the manifest
  and checking refs) and the completed-pin bookkeeping, each a separate
  Git process.
- Lock waits are negligible in this single-writer lane (no contention).
- **The fsyncs take 0.2 ms because `fsync_path` uses plain `fsync`, which
  on macOS does not force the drive's cache to media (that needs
  `F_FULLFSYNC`).** Recorded as an open durability question, not changed
  here; no durability operation was removed. Physical power loss remains
  unverified.
- Byte counts are sizes as Python sees them, not physical disk I/O.

Run 8 (30 rounds; n = 24 concurrent rounds per language without warm-ups):
vi 1,761 / 2,157 ms, fr 1,705 / 1,952 ms, page current 2,605 / 2,925 ms median; 0 full rebuilds; soak, restart,
rollback, oracle (4 split saves, bodies and doctrees identical to native)
pass; kill check 9/9 consistent (restart 6.8–12.6 s); PO checksums
unchanged. Data: `data/partition-auth-run8`, `data/partition-auth-run9`.

**Restart-gate negative control** (owner 17:19 UTC; `scripts/run-restart-gate.sh`,
`scripts/restart-gate-fault-sitecustomize.py`, `data/restart-gate`). After a
kill at `eligible_acknowledged`, LiveHTML is restarted without synchronized
serving while Vietnamese rendering cannot complete, once with the gate as
committed and once with `render_settled` forced to `True` in the disposable
fixture copy (restored and checked afterwards). Three ways of making
rendering fail were tried:

| Run | Fault in every Vietnamese Sphinx run | Gate on | Gate off |
| --- | --- | --- | --- |
| 1 | raises at start | LiveHTML exits (`Sphinx vi exited 2`), nothing served | same |
| 2 | exits successfully at once | exits (`returned without a render ticket`) | same |
| 3 | runs and hands back its ticket, writes no page | exits (`left requested documents pending`) | same |

In each of these three runs an earlier check stopped startup before the
gate was consulted, because startup renders with `require_complete` when
MIHR verifies document state (`watcher.py`, `verify_document_state`). The
review of 6fb3e49aa pointed out that this holds only for that lane: with
MIHR off at restart (or a pending set MIHR does not support), a render that
leaves documents pending is accepted, and only the gate stops it. Runs 4
and 5 restart with `BF_LIVEHTML_MIHR=0` (`--restart-env`), with the
run 3 fault:

| Run | Restart | Gate on | Gate off |
| --- | --- | --- | --- |
| 4 | MIHR off | invalid: the kill point was not reached (see below), nothing pending | same |
| 5 | MIHR off | **LiveHTML refuses to serve**: `Cannot settle the startup generation for vi`, exit 1 | **LiveHTML serves** both languages 6.0 s after restart while Vietnamese documents are still pending in the receipt |

This is the difference the gate makes: with it, a language whose pending
documents cannot be rendered is never served; without it, the unacknowledged
pages on disk are served. In run 5 those pages happened to be complete
(the native part had written the refused page before the kill, only its
acknowledgement was lost), so the served view was consistent; the gate
does not depend on that timing. Run 4 was invalid because it ran with an
experimental change (the completed commit moved after publication, since
reverted): every save after the first fell back to a full native render,
so the kill pattern never matched.

**Moving the completed commit after publication (tried, reverted).** The
completed-environment commit (about 0.24–0.45 s) runs before native pages
are published. Moving it after publication made pages visible earlier, but
in run 4 every following save fell back to full native rendering: the
prewarmed renderer discarded by the native part is primed again only in
an idle second of the event loop, and the commit after publication consumed
that window before the harness's next save (1 s pause). The change was
reverted; the alternative needs the renderer primed independently of the
commit. Recorded for the native-continuation investigation (owner 17:19).

**Redundant PO reads (owner 16:36 UTC point 6; `scripts/run-po-reads.sh`,
`data/po-reads-run1`).** An audit hook on opens of the translator
catalogues, over an 8-round soak in the same lane: the LiveHTML process
read each saved catalogue twice per save, once in `LiveSnapshots._stage`
(`read_stable`, 28 opens, 532 MB in all) and once in
`incremental_compiler._read_source` (26 opens, 609 MB; 6 more at startup
`prime`). The renderer sessions, `smart_mo_compile` and the Find watcher
opened none in this lane. This is the baseline for the shared capture.

**Shared capture (P60, `data/po-reads-run2`).** `translations/catalogue_capture.py`
now owns the stable read of a catalogue and keeps the latest capture per
path in memory; the incremental compiler reuses it while the file's
identity (device, inode, size, modification and change times) is the one
it was read under, and reads again otherwise. Same 8-round probe soak:

| LiveHTML catalogue opens (8-round soak, both languages) | run 1 (before) | run 2 (shared capture) |
| --- | --- | --- |
| Snapshot capture (`read_stable`), saves | 28 opens, 532 MB | 26 opens, 495 MB (now the only read per save) |
| Incremental compiler (`_read_source`), saves | 26 opens, 495 MB | 0 (the capture is reused) |
| Startup `prime` | 6 opens, 114 MB | 6 opens, 114 MB (no capture exists yet at startup) |
| Total | 60 opens, 1,141 MB | 32 opens, 609 MB |

Durable acknowledgement did not change measurably (vi median 1,848 →
1,874 ms, fr 1,726 → 1,691 ms, n = 7 each): the snapshot read already ran
in a capture thread beside the compiler's read. The gain is I/O and memory
traffic, about 19 MB less read per language per save, not latency. Byte
counts are sizes as Python sees them, not physical disk I/O.

### Git diff against the in-memory byte comparison (P61, owner 16:31 note 4)

`scripts/gitdiff_vs_po_delta.py` on the Reduced Manual vi catalogue
(19 MB), one character inserted into 1 or 10 translations spread over the
file; medians of 9 (`data/gitdiff-vs-po-delta.txt`):

| Change discovery | 1 edit | 10 edits |
| --- | --- | --- |
| `po_delta` `CatalogueState.inspect` (resident bytes, in memory) | 1.1 ms | 3.8 ms |
| `git diff --unified=0` of two blobs already in the repository | 40.2 ms | 62.0 ms |
| `git diff --no-index --unified=0` of two files | 68.4 ms | 89.7 ms |
| Full `CatalogueState.load` (the fallback) | 277 ms | 277 ms |

Git diff costs 35–60 times the byte comparison for the value edits
`po_delta` already handles, before any record parsing or index update, so
it does not replace it (the note requires this measurement first). Git
diff, with a resident line index, could only pay off for the changes
`po_delta` refuses today (records added or removed, rewrapping), which now
fall back to the 277 ms reload. That extension is not built: no workload
has shown those changes to be frequent, and the note asks not to add
indexing without a demonstrated benefit.

### Durability policies: fsync and F_FULLFSYNC (P80, owner 18:52 UTC, 2026-12-19)

`common.durability.sync_fd` is now the only place where the build and
LiveHTML force data to storage. `BF_DURABILITY=standard` (default) uses
`fsync`; `strict` uses `fcntl(F_FULLFSYNC)` on macOS, which also asks the
drive to write its cache to permanent storage. Neither is a power-loss
test: the project's kill tests establish recovery from process
interruption only.

**Per call** (`tests/conductor/durability_benchmark.py`, 20 rounds, medians
in ms; `data/durability/sync-and-git-run1.json`):

| Volume (APFS) | fsync 4 KiB | F_FULLFSYNC 4 KiB | fsync 1 MiB | F_FULLFSYNC 1 MiB | Git fast-import 5.9 MB, `fsyncMethod=fsync` | the same, `writeout-only` |
|---|---|---|---|---|---|---|
| NVMe (PCIe), Reduced Manual and MIHR Git | 0.03 | 3.39 | 0.43 | 4.28 | 261.9 | 238.9 |
| 1TB_BK (USB), repository and evidence | 0.23 | 12.69 | 10.75 | 17.14 | 380.6 | 266.5 |
| Internal (Apple Fabric), scratch | 0.03 | 3.91 | 0.24 | 4.71 | 260.4 | 240.3 |

**Git already flushes the drive cache.** Our Git commands use
`core.fsync=all` with `core.fsyncMethod=fsync`. Git (2.36 and later; this
machine has 2.56.0 on macOS 26.6.2, `data/durability/git-version.txt`)
implements that method on macOS with `F_FULLFSYNC`. The measurement agrees: one environment-sized
`fast-import` costs 21–23 ms more than with `writeout-only` (plain fsync) on
the NVMe and internal drives, and 114 ms more on the USB drive. That is
about six to nine full flushes at the per-call costs above. Both policies
keep Git's setting, so the MIHR repository is strict under both. The
`standard` policy changes only our own Python writes (receipts, snapshots,
shards, pins, indexes, staging), as before.

**Per save: corrected (P82).** Live runs 11–14, first reported here, **did
not run the durability helper.** The Reduced Manual runs its own copy of
`tools/`, and `run-measure.sh` did not refresh it, so those runs used the
code of 323eca636, before `common/durability.py` existed, and
`BF_DURABILITY` had no effect. Their data is kept as
`data/durability/INVALID-stale-tools-*`. `run-measure.sh` now refreshes the
fixture first (`fixture.py sync`) and stops if that fails.

Runs 20–23 (same lane: 12 rounds, medians of the 10 concurrent rounds, one
vi and one fr save per round, 20 MIHR and 10 native pages per language, no
full rebuilds) ran on the current code with the opt-in sync trace
(`BF_DURABILITY_TRACE`; `data/durability/syncs-run2*.log.txt`):

| Run | Policy | Syncs per round (median, range) | Sync time per round | vi durable ack | vi page visible | vi Git ms | fr durable ack | fr page visible | fr Git ms |
|---|---|---|---|---|---|---|---|---|---|
| 20 | standard | 134 (134–205) | 12 ms | 1,797 | 2,624 | 520 | 1,697 | 2,959 | 596 |
| 22 | standard | 134 (134–205) | 12 ms | 1,844 | 2,639 | 525 | 1,696 | 2,954 | 545 |
| 21 | strict | 134 (134–202) | 1,017 ms | 2,126 | 2,961 | 756 | 1,896 | 3,312 | 792 |
| 23 | strict | 134 (134–202) | 1,035 ms | 2,133 | 2,975 | 774 | 1,936 | 3,322 | 822 |

- **One vi and one fr save cause 134 syncs** of our own (Git's are not
  counted). In one round of run 21: the watcher process 62 (511 ms under
  strict), each language's renderer 21 (about 230 ms), and four smaller
  processes 3–12. The trace records process and time, not the call site.
- **Strict costs about 7.5 ms per sync on the NVMe drive** (in contention;
  3.4–4.3 ms alone), about 1 s of flushing per round, spread over the
  processes. **Visible and durable latency rise by about 0.3 s**: vi ack
  +0.31 s, vi page +0.34 s, fr ack +0.22 s, fr page +0.36 s. Git's time
  per save also rises by about 0.24 s, because our syncs of Git's staging
  and refs fall inside it.
- On the USB drive (about 13 ms per strict sync alone), the same count
  would add well over 1 s.
- The PO catalogues were unchanged after all four runs.

**Recommendation (owner's decision), revised:** keep `standard` as the
default for now. Strict as measured costs about 0.3 s of visible latency per
save, against the one-second target. Next, find out which of the 134 syncs
per save are necessary: the trace gains the call site, and repeated syncs of
the same directory or of files that are rewritten again within the same save
are candidates for merging. Strict should be reconsidered after that, not
by removing necessary durability operations.

### After the first sync pruning (P85-P86, runs 25-28)

Same lane and settings as runs 20-23, at `65c9781d`: Git's own pack, index
and ref files are no longer synced a second time (Git flushes them itself),
and the native finish syncs the output root once.

| Run | Policy | Syncs per run | Strict flush time | vi ack | vi page | fr ack | fr page |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 25 | standard | 1,979 | 0.2 s | 1,777 | 2,614 | 1,707 | 2,940 |
| 26 | strict | 1,964 | 10.6 s | 1,969 | 2,792 | 1,794 | 3,152 |
| 27 | standard | 1,967 | 0.2 s | 1,777 | 2,556 | 1,667 | 2,891 |
| 28 | strict | 1,964 | 11.0 s | 1,978 | 2,865 | 1,857 | 3,221 |

Medians in ms, concurrent vi + fr rounds (n = 10 per language per run).

- Syncs per run fell from about 2,225 to about 1,968 (-12%). Total strict
  flush time per run fell from 15.1-15.4 s to 10.6-11.0 s (-29%), because
  the dropped syncs were the large pack files.
- **Strict now costs about 0.25 s per save on page latency, down from about
  0.35 s** (pairing each strict run with its neighbouring standard run: page
  +0.18 to +0.33 s, mean 0.26 s, against +0.34 to +0.37 s, mean 0.35 s,
  before). On acknowledgement it costs about 0.17 s (+0.09 to +0.20 s),
  down from about 0.27 s. Corrected after the independent review of
  1cf17efa9, which found that my first summary ("about 0.2 s") understated it.
- Standard did not change beyond noise.
- Recommendation unchanged: keep `standard` until the repeated directory
  syncs of receipts and MO compiles are reduced (P88 began with the MO
  batch).

### After the MO batch directory sync (P88, runs 29-32)

At `1857d2a0`, same lane.

| Run | Policy | Syncs per run | Strict flush time | vi ack | vi page | fr ack | fr page |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 29 | standard | 1,933 | 0.2 s | 1,853 | 2,767 | 1,781 | 3,110 |
| 30 | strict | 1,930 | 11.4 s | 2,065 | 2,902 | 1,932 | 3,264 |
| 31 | standard | 1,933 | 0.2 s | 2,031 | 2,753 | 1,809 | 3,100 |
| 32 | strict | 1,930 | 10.7 s | 2,219 | 3,025 | 2,014 | 3,405 |

- The MO batch removed 34 directory syncs per run (102 per-file directory
  syncs became 68 batched ones), about 2% of the remaining syncs. Total
  strict flush time did not change measurably (10.7-11.4 s).
- **Latency rose in both policies**, by about 0.15 s on pages, including
  standard, whose syncs total 0.2 s per run. The change cannot explain a
  rise under standard. This series ran with the owner's desktop
  applications active (load average about 4 afterwards; earlier runs were
  not recorded). **The cause is not established** (review of 6248bd934): it
  is recorded, not excluded, and not called noise. The next durability
  series records the load during each run and alternates before-and-after
  builds. Strict minus standard within this series: page +0.14 to +0.30 s
  (mean 0.21 s), acknowledgement +0.15 to +0.21 s. The figure to use for
  strict's cost stays **about 0.25 s per save** from runs 25-28.
- The MO batch synced only the directories of rewritten files, so a retry
  after a kill that found an identical file skipped that directory's sync.
  It now syncs the directory of every target, with a test (P91).
- Design items for the return to durability (review of 6248bd934, not
  started; search-index correctness and the Git-authoritative lane come
  first):
  - **a.** The render acknowledgement syncs again the MO files and
    directories that the compile step already synced: about 120 syncs per
    run.
  - **b.** Under strict, use a plain `fsync` per file and one
    `F_FULLFSYNC` just before each acknowledgement, instead of about 1,930
    full flushes. On APFS, `F_FULLFSYNC` flushes the device's write cache
    for the whole device. First check that every file is on one device,
    and how APFS orders the writes.
- Conclusion: the MO batch is a small, safe reduction. The large remaining
  sources are the per-publication directory syncs (`mihr_multi_render` 186,
  native finish 142) and the receipt acknowledgements (about 65 file and 65
  directory syncs each), which are separate durable acknowledgements.

### English RST edits: the timings depend on save spacing (P93-P94)

The MIHR timings for English edits (ENGLISH-RST §6h) **hold only when saves
are about 3 s or more apart** (review of f257bbf32). After a native render
the watcher discards its warm renderers and starts new ones once it is
idle; a renderer started after the next save cannot capture the edited
page's previous source, so that edit renders natively.

Reduced Manual, `interface/selecting`, `NONAUTH=1` (pickled environment),
build root `build/tests-t2`, medians of rounds 1 onward, visible ms:

| Run | Save spacing | Prime rule | en | vi | fr | Route |
| --- | --- | --- | --- | --- | --- | --- |
| 32 | `PAUSE=3` | one idle second | 479-505 | 1,042-1,154 | 1,218-1,387 | MIHR in every language |
| 31 | `PAUSE=1` | one idle second | 2,540-2,574 | 4,812-4,937 | 4,991-5,129 | native |
| 34 | `PAUSE=1` | 0.25 s gap (P94) | 1,283-1,592 | 2,849-3,139 | 3,030-3,321 | en and fr MIHR, vi native ("no captured source") |
| 38 (Git-authoritative, edit pins, P98) | `PAUSE=3` | 0.25 s gap | 470-527 | 1,254-1,316 | 1,449-1,497 | MIHR in every language |

`PAUSE` is the wait after every language is visible, so rounds are further
apart than the pause. With saves about a second apart, the gap change helps
but does not reach the 3 s figures: priming, the previous round's
background work and the edit compete. Capturing a page's source before it
is saved again (a resident capture) is the remaining step.

**Open (review of 6fef4932):** at a 1 s save spacing, vi still renders
natively in every round of run34, even with the 0.25 s prime gap: its
renderer captures the sources after the next save, so the edited page has
no captured source ("no captured source"). en and fr publish through MIHR.
The vi figure in run34 is therefore a native render, not a MIHR one.

## Reproducing

The run scripts in `scripts/` are exactly as they were run. They contain
this machine's absolute paths:

- `R`: the checkout;
- `T`: the Reduced Manual copy;
- `E`: the evidence folder;
- `B`: the benchmark helpers, whose contents are in `scripts/bench/`;
- `PY`: Python 3.14 with Sphinx 9.1.0.

Replace them with your own paths.

```bash
# 1. Prepare the Reduced Manual once, outside the checkout (it refuses a target inside it)
python3 -B tools/reduced_manual/fixture.py prepare --target "$T" --production "$R" --languages vi fr --catalogue fr=/path/to/fr/locale
```

```bash
# 2. Bring the implementation under test into the copy (only changed files are copied)
python3 -B tools/reduced_manual/fixture.py sync --target "$T" --production "$R"
```

```bash
# 3a. MIHR lane (scripts/run-mihr-repo-live9.sh): markers and parallel languages on
BF_LIVEHTML_MIHR_MARKERS=1 BF_LIVEHTML_PARALLEL_LANGUAGES=1 zsh scripts/run-smoke.sh "$OUT/smoke" --rounds 30 --idle 10 --pause 1 --page files/blend/open_save,interface/selecting,interface/undo_redo --per-page 2 --workloads data/workloads-seed.json
```

```bash
# 3b. Native lane (scripts/run-mihr-repo-native3.sh): the same, plus --native
BF_LIVEHTML_PARALLEL_LANGUAGES=1 zsh scripts/run-smoke.sh "$OUT/smoke" --rounds 30 --idle 10 --pause 1 --page files/blend/open_save,interface/selecting,interface/undo_redo --per-page 2 --workloads data/workloads-seed.json --native
```

```bash
# 4. The oracle check after a MIHR lane (restores the catalogues itself)
python3 tests/conductor/oracle_check.py "$T" "$B" "$OUT/oracle-bound" --page files/blend/open_save,interface/selecting,interface/undo_redo --per-page 2 --workloads data/workloads-seed.json
```

```bash
# 5. Summaries: the run writes $OUT/smoke/summary.json; this prints the table rows
python3 -c "import json,sys; r=json.load(open(sys.argv[1]))['rounds']; print({k: r[k] for k in ('concurrent/vi','concurrent/fr')})" "$OUT/smoke/summary.json"
```

`run-smoke.sh` does a warm one-shot build, starts LiveHTML, and runs
`tests/conductor/soak.py`. It then restarts LiveHTML, runs a native rollback
with Git disabled, and runs `tests/conductor/maintenance_interrupt.py` on
APFS clones of the private repository. It restores every catalogue it edits;
the final `shasum -c data/test-po.sha256` proves it.

The MIHR lanes live7, live8 and live9 were seeded with a copy of live3's
private parent (`cp -c -R -P`), so each one also exercised the migration
from per-language stores. live3b synced the P43 code from a detached
worktree of `dc56019a3` (`fixture.py sync --production <worktree>`).

## Data files

| Path | Content |
|---|---|
| `data/<run>/rounds.jsonl` | One line per save: languages, `ack_ms`, `page_current_ms`, native or not, compaction lines, environment pins |
| `data/<run>/summary.json` | Statistics, warm-up, idle windows, restart, rollback and Git-disabled results |
| `data/<run>/oracle-*.out` | Conventional-build oracle (MIHR lanes) |
| `data/<run>/maintenance-interrupt.json` | Retention killed with SIGKILL at 20, 50, 80 and 95 % of its duration; fsck and exact recovery |
| `data/<run>/po-final.txt` | Catalogue checksum check after the run |
| `data/live9/watcher-1.log.gz`, `data/native3/watcher-1.log.gz` | The full LiveHTML log of each lane in the comparison |
| `data/sessions3/repository-sessions.json` | Seven LiveHTML sessions over one repository: 13 of 13 expectations |
| `data/snapshot-copy-probe/RESULT.md` | Why the catalogue snapshot copies were kept (8.3 ms against 233 ms as Git objects) |
| `data/standards-scan.txt` | The AST scan behind `STANDARDS-COMPLIANCE.md`, before and after the corrections |
