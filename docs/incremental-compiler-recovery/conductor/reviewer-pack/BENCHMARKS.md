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
partition, but the P95 is 11% (vi) and 28% (fr) higher, so this run does
not show a performance gain. The soak measures when the whole generation is
acknowledged, not when the eligible pages become visible, so the benefit the
increment is for (eligible pages before the refused one) is not measured
here. Increment 2 is qualified for correctness only. It stays off by default
and gets its own independent review before it is switched on. The oracle
reports 0 MIHR saves in this lane because every oracle round contains the
refused page.

**Checks that passed in every MIHR run:** the conventional-build oracle (the
page HTML and doctree byte-identical to an ordinary build of the same
sources: `oracle-*.out`, `"ok": true`). Pages identical across a restart.
Native rollback with Git disabled. Both catalogue checksums unchanged
(`po-final.txt`).

**Checked in live7, live8 and live9 only:** retention killed mid-repack
recovers the exact pinned environment (`maintenance-interrupt.json`). In
live3b that file is empty (`{}`): the check did not run there, so live3b
gives no evidence for it.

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
