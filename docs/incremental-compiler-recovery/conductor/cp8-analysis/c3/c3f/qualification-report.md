# CP8 C3f phase-2 qualification (Reduced Manual)

Code under test: the C3f working tree (base f75f32827 plus `phase2/patch.patch`), synced into
disposable Reduced Manual copies with `tools/reduced_manual/fixture.py sync` (exactly the 13
production files). Copies: `q/rmq` (C3f code) and `q/rmu` (switched between base and C3f code for
upgrade and rollback). The original Reduced Manual
(`/Volumes/NVME_9904TB/.../blender-manual-test`) was not modified. No Full Manual run, no
production store, no push of MIHR history.

**After the rebase onto 70e7c3016 and the review fixes** (`rebase/rebase-record.md`, `wt2`): the
matrix rows below ran the f75f32827-based tree. Later runs used the rebased tree: the memx C runs
(`memx/report.md`) and the N4 rollback oracle (`memx/u3o/`). The review fixes change no behaviour:
- SF1 drops an unused parameter.
- SF2 makes two imports top-level and gives `_render` the public name `render_marked`.
- N6 corrects a docstring.
- SF3, N5 and M9 change tests only.
So I did not rerun the whole matrix. The full suite was rerun in wt2.

**After the rebase onto c60669244** (wt3), a subset was re-run on the rebased code: c1, c6-evicted, c7,
c8, and u1 → u2 with its oracle (`rebase3/rebase-record.md`, `q3/`). Counts match the rows below. The
exception is c8, where one save was declined instead of partially published: the kill timing differed
under load 22, the total outcomes are the same, and all 9 kill points were consistent.

Driver: `q/matrix-p2.zsh` (PHASE=main, extra, upgrade, latency). It logs the load average at the
start and end of every row (`matrix.log`), samples memory with `/bin/ps` every 0.5 s, and its
`cleanup()` restores the pristine catalogues and `interface/selecting.rst`. Every row ended with
both catalogues at their pristine SHA-256 (`po-final.log`) and nothing to restore (`restore.log`
empty). Verdicts and counts: `tally.py` (the C3 tally, now reading `restore.log`); timings and
memory: `analyze_p2.py` into `summary.json`.

Counts are **publications / partial / declines / native renders / reconciliation errors**, from
all watcher logs of a run (warm-up, rounds, restart, Git-disabled saves).

**Load.** The machine was not quiet: load average 3.0 to 10.2 during the matrix (another session's
pytest ran concurrently). Latency was measured when the load was lowest and then repeated; see
item 13. Absolute times in this report are under that load.

## Results by owner item

| # | Owner item | Rows | Result |
|---|---|---|---|
| 1 | Single and multiple messages | c1 (1 message), c2 (5 messages), auth and nonauth | PASS. 27/0/3/3/0 each. Ack p50/p95: c1 342/366 ms, c2 438/519 ms |
| 2 | Single and multiple documents | c1; c3 (3 pages × 2), auth and nonauth; c6-cold-rotate-large (MARK pages, rotate) | PASS. c3 27/0/3/3/0; c6-cold 63/0/3/3/0 |
| 3 | On-demand binding past 48,000 characters | c6-evicted (`glossary/index`, evicted messages); c9-oracle-evicted | PASS. 43/0/3/3/0; `bind_published` ran 23 times (p50 94.6 ms); oracle identical. Phase 1 (same locator at f75f32827) measured the evicted glossary save at about +55 ms over a pooled save; this is the cost of on-demand binding and is unchanged by C3f |
| 4 | Evicted-message recovery | c6-evicted, c9-oracle-evicted; unit `test_an_evicted_message_is_bound_first_when_a_save_changes_it`, `test_an_identity_is_bound_whole_or_not_at_all` | PASS |
| 5 | Included-file refusal | unit only | The Reduced Manual has no `.. include::`, so no live row can exercise it. Covered by native unit tests: `test_native_fallback_keeps_external_dependency_support`, the partition included-source test, and the `INCLUDED` fragment in the multidoc and upgrade tests. **Gap, stated:** no live Reduced Manual evidence |
| 6 | Per-document native fallback | c7-fallback-mixed (`--refuse-page interface/undo_redo`), auth and nonauth; c8; c9-oracle-seed | PASS. c7 0/27/3/30/0: every save published the eligible pages and rendered the refused page natively. Oracle (partition saves 4) identical |
| 7 | Mixed eligible and ineligible sets | c7, c8, c9-oracle-seed | PASS (as item 6) |
| 8 | English RST and translated PO edits | c5-rst-only (5 rounds), c5-mixed (3 rounds `--po-after`); PO edits: every other row | PASS. RST edits visible in en, vi and fr every round (0/0/0/20/0; mixed 0/0/6/24/0, all native as designed for RST changes) |
| 9 | Git enabled and disabled | auth vs nonauth columns (c1, c3, c7); every soak's Git-disabled LiveHTML phase | PASS. Git-disabled phase: private store unchanged, Git never mentioned, first save native then MIHR |
| 10 | Existing paragraph-table receipts and historical pins | u1→u2 (table receipts and pins made by base code, served by C3f); u2-upgrade-oracle; `maintenance_interrupt.py` on u1 and u3 stores; unit `test_a_paragraph_table_receipt_upgrades_to_markers_and_matches_native`, `…serves_an_old_table_message_directly` | PASS. u1 receipt carried 25 table rows; under C3f every save used the marker path (19 `marker_render`, 19 `validate_occurrence_table`, 0 `validate_paragraph_table`); oracle identical. Pins: 12 before and 12 after retention in both stores, exact receipt SHA kept, 4 SIGKILLs during repack each, `git fsck --full` ok, recovered environment identical. No pin deleted, no receipt format change |
| 11 | Upgrade, rollback, interruption and recovery | u1 (base, table) → u2 (C3f) → u3 (rollback to base) → u4 (re-upgrade); c8-interrupt; c10 soak + `maintenance_interrupt` | PASS. All four 19/0/3/3/0. u3 shows base code working on the store and receipts C3f left (19 `validate_paragraph_table` spans, no marker span). Review N4: an oracle on the rollback was added on the memx copy (`memx/u3o/`). C3f code wrote the
receipts and pins in a soak; then 70e7c3016 code with the switch unset ran 4 MIHR saves on them
(4 `validate_paragraph_table`, 0 marker spans). Page body, doctree, self-containment and served Find
were identical to native for vi and fr. c8: all 9 kill points reached and consistent (0/59/7/68/0). Soak restart: pages identical except process ids; native rollback status 0 |
| 12 | HTML, doctree, Find and browser DOM consistency | c9-oracle-seed, -marked, -evicted, c9c-oracle-shared, u2-upgrade-oracle; every soak's DOM-update check | PASS. Page body, doctree and self-containment identical to a native build; served Find identical for all tokens; Sphinx index identical. The on-disk Find record file differs by 3 to 6 records in MIHR rows, as in phase 1 (oracle-marked-m1: 6, evicted-m1: 4): the harness notes that this on-disk file lags the in-memory served view in synchronized mode, and the served view is what it compares. Browser DOM: the soak checks the DOM-update script's generation id against the serving process; no real browser was driven |
| 13 | Latency on a quiet machine | Quiet window (`q4/`): 3 ABAB pairs, C3f (wt3) against base c60669244 with the paragraph table; glossary pairs; c11 | See below. All 11 runs started at load ≤ 2.5 and ended ≤ 3.5; none was dropped |
| 14 | Peak and resident memory per renderer | every row (`memory.txt`, `summary.json`) | See below |
| 15 | Native render and renderer-startup overhead | c11-native (`--native`, MIHR off); `warm_bench.py` | See below |

### Row c4 (shared message) and harness gap F1

**What F1 is.** C3 recorded it as finding F1 in
`docs/incremental-compiler-recovery/conductor/cp8-analysis/c3/qualification/report.md` (§Findings, and
row 4 of its results table: FAIL in all four columns). In `tests/conductor/soak.py`, `round()` decides
that a page is current by counting the round's token in the served page and comparing it with
`wanted = len(values) * token_occurrences(doc, …)`, where `values` are the edits of *that page's own
workload group* (soak.py, the `current()` check before line 361). The shared workload
(`cp2-shared/workloads-shared.json`) gives, per language, three messages to `modeling/curves/selecting` and an empty group (count 0) to `modeling/curves_new/selecting`; the three messages
also appear on `modeling/curves_new/selecting`. When both pages are checked (row c4), the second page has
no edits of its own, so `wanted` is 0. MIHR correctly serves the edited message there too, so
`count != wanted` and the wait times out as `pages lack ['modeling/curves_new/selecting']`: "lack" means
"not as the harness expected", not "missing the edit". `oracle_check.py` uses the same `round()`.
C3 left the harness unchanged, as instructed, and so did C3f.

**Why c4a, c4b and c9c cover the same behaviour.** The behaviour under test is one catalogue edit of a
message used on two pages, published to both pages in one generation.
- c4a checks `modeling/curves/selecting` with the same shared workload: PASS 27/0/3/3/0.
- c4b checks `modeling/curves_new/selecting` with the derived workload
  `$S/cp8/c3q/workloads-shared-via-curves_new.json` (the same three msgids, attributed to that page),
  so the harness now expects the tokens there: PASS 27/0/3/3/0.
- In both rows every MIHR publication reports `"document_count": 2` (27 of 27): each generation
  published both pages, whichever page the harness checked. So c4a and c4b are the same generations
  as c4, each with a correct expectation for one page.
- c9c runs the oracle on the shared workload (4 MIHR saves, `document_count` 2). The checked page's body,
  doctree and served Find are identical to a native build.

What none of them gives is a single run that checks both pages' tokens.

**Owner and retirement condition (review N7).** Confirmed by the Conductor.
- **Owner:** the Conductor, as owner of the qualification harnesses in `tests/conductor/`
  (`soak.py`, `oracle_check.py`).
- **Retirement condition:** `round()` computes the expected tokens per edited *message* across
  every checked page that renders it (from the workload's msgids), not per page group, and a soak
  of the shared workload over both pages (row c4) passes.
- **Retires with F1:** rows c4a and c4b and the derived workload
  `$S/cp8/c3q/workloads-shared-via-curves_new.json`, which exist only to work around it.
- **Date:** none set by C3f. The fix belongs to the next harness change (C5 or later) and was out
  of scope for C3 and C3f.

## 13. Latency

### Quiet window (04:00 UTC, other agents paused): the measurement of record

Setup:
- **Driver:** `q4/lat-q4.zsh`, on two disposable copies cloned from `q3/rm3q`.
- **A** = C3f (wt3 code) on `q4/rmA`.
- **B** = base on `q4/rmB`: 4a17fe984 tools (identical at c60669244), paragraph table,
  `BF_LIVEHTML_MIHR_MARKERS` unset.
- **Load rule:** before each run the driver waited until the 1-minute load was ≤ 2.5 (waits of 0
  to 210 s) and recorded `uptime` before and after. All 11 runs started at 2.07 to 2.47 and ended at
  2.07 to 3.48, so none went above 4 and none was dropped or labelled.
- Background apps (WindowServer, Chrome, Claude) kept running.
- Every run passed (`q4/tally.txt`), and the catalogues are pristine.
- No test suite ran during the window.

**Single paragraph** (bone_positioning, 40 rounds, one message, vi and fr concurrent). Ack per
language for MIHR saves in ms; warm-up rounds excluded. Pooled over 3 runs each, order A B A B A B:

| Variant | Language | n | p50 | p90 | p95 | max |
|---|---|---|---|---|---|---|
| A, C3f (markers) | vi | 108 | 350.0 | 406.6 | 441.7 | 482.0 |
| A, C3f (markers) | fr | 108 | 350.0 | 409.4 | 446.4 | 482.1 |
| B, base (paragraph table) | vi | 108 | 351.8 | 426.0 | 443.5 | 538.5 |
| B, base (paragraph table) | fr | 108 | 351.9 | 412.3 | 448.1 | 539.1 |

Per run, p50 for vi/fr:

| Pair | A | B |
|---|---|---|
| 1 | 350/350 | 340/340 |
| 2 | 350/343 | 352/358 |
| 3 | 349/350 | 366/357 |

Per-run p95 ranges 429–482 (A) and 431–483 (B). Every run has n = 36 per language.

**Glossary page** (`glossary/index`, 20 rounds: the evicted page, bound on demand under markers),
2 pairs:

| Variant | Language | n | p50 | p90 | p95 | max |
|---|---|---|---|---|---|---|
| A, C3f | vi | 36 | 429.1 | 480.3 | 581.8 | 646.9 |
| A, C3f | fr | 36 | 442.0 | 490.0 | 576.1 | 647.2 |
| B, base | vi | 36 | 377.0 | 443.1 | 480.2 | 494.8 |
| B, base | fr | 36 | 392.5 | 431.9 | 468.6 | 472.2 |

**What this shows.**
- **Single paragraph:** C3f and the paragraph table are the same within noise on a quiet machine:
  p50 within 2 ms and p95 within 2 ms, in favour of C3f.
  - The phase-1 figure of about +24 ms at p95 came from runs under load. It is not reproduced here,
    so I take it as load noise.
  - The locator work is still visible in the phases. `prepare_document` p50 is 15.8–16.1 ms (A)
    against 10.6–12.0 ms (B), which includes `marker_render` at 5.7–5.8 ms. That 5–6 ms is the cost,
    and it disappears in the ack's variance.
- **Glossary:** C3f is +52 ms (vi) and +50 ms (fr) at p50, about +100 ms at p95. This confirms the
  recorded ~+55 ms. The cost is the on-demand binding of the evicted page: `bind_published`, 23
  times, p50 59–61 ms; and `prepare_document` 44–45 ms against 20 ms. The paragraph table binds the
  glossary's plain paragraphs without eviction, but cannot update the list items, terms and captions
  that markers can.

Files (evidence folder `results/quiet-window/`, from scratch `phase2/q4/`): `latency.txt`, `latency.json`,
`analyze.txt`, `tally.txt`, `matrix-log.txt` (the driver's `matrix.log`), `uptime.txt` (every run's
uptime before and after), `warm/`. Driver `scripts/lat-q4.zsh`, analysis `scripts/lat_analyze.py`.

### Earlier measurements under load (superseded by the quiet window)

| Run | Load (start → end) | n | p50 | p90 | p95 | max |
|---|---|---|---|---|---|---|
| lat1 | 3.03 → 3.49 | 72 | 339 | 392 | 507 | 561 |
| lat2 | 3.49 → 4.28 | 72 | 362 | 465 | 475 | 543 |
| lat3 | 5.04 → 8.00 | 72 | 442 | 546 | 567 | 605 |
| lat4 | 8.00 → 6.42 | 72 | 459 | 539 | 574 | 688 |
| Phase 1, f75f32827, paragraph table | (phase 1) | 144 | 342 | 396 | 428 | 516 |
| Phase 1, f75f32827, markers | (phase 1) | 144 | 349 | 413 | 452 | 462 |

## 14. Memory

Sampled RSS (`ps`, every 0.5 s); no claim is made about physical disk I/O.

- **Prewarmed renderers** (forked per save): 4 to 70 MiB each while working; the per-language
  renderer servers reach 112 to 116 MiB. The same in every MIHR row, and the same under base code
  (u1, u3: about 55 and 112 to 114 MiB) as under C3f (u2, u4: about 57 and 113 to 115 MiB).
- **Native Sphinx** (per render): peak 112 to 130 MiB in every row, including c11 (126 MiB).
- **Launcher** (first LiveHTML start of each run): peak 498 to 619 MiB across the MIHR rows; 51 MiB
  in c11 (MIHR off: no renderers, no resident compiler). In the upgrade rows the launcher's peak was
  498/505 MiB under base code (u1, u3) and 591/587 MiB under C3f (u2, u4); medians 439/484 vs
  533/495 MiB. **Isolated (coordinator item 3, `memx/report.md`): run-to-run variability, not a
  C3f regression.** Nine alternating runs of one workload on one copy gave launcher peaks of 513 to
  590 MiB under base code with the paragraph table, 540 to 595 under C3f, and 545 to 648 under base
  code with markers. The same code varies by up to 77 MiB, and the C3f mean is +29 MiB (n = 3). The
  renderer servers, where the locator runs, are 113 to 116 MiB in every variant.

## 15. Native render and renderer startup

- Native render (c11, MIHR off, same workload as c1). In the quiet window (`q4/`, load 2.45 → 2.76),
  ack per language was:
  - vi: n 18, p50 2746, p90 2794, p95 2809 ms;
  - fr: n 18, p50 2651, p90 2694, p95 2711 ms;
  - against MIHR's 350 ms. Under load in phase 2: 2727 / 3298. c11 printed no `MIHR` line and no profile span: with BF_LIVEHTML_MIHR unset,
  nothing of the marker locator and no `warm()` runs.
- Renderer startup: `mihr_marker_render.warm` costs **13.5 ms (vi) and 13.7 ms (fr)** in the quiet
  window: median of 10 fresh processes each, range 13.4–14.3 ms, load 1.97 → 2.15, wt3 code
  (`q4/bench/`). Under load in phase 2 it was 15.1 and 14.8 ms; phase 1 measured 13.7 ms. Since C3f it runs whenever
  BF_LIVEHTML_MIHR=1 (previously only with the retired markers switch), once per renderer server.
- LiveHTML startup: in the quiet window, 4.26 to 4.64 s for C3f and 4.31 to 4.45 s for base, so no
  difference; 1.42 s for c11 (no renderers). Under load: 4.2 to 5.9 s.

## Known limitation: serial native fallback for 13 to 64 pages (owner 04:01, option c)

Under the old default (limit 12), a save of 13 to 64 pages went straight to a parallel native render.
Under C3f it takes the MIHR lane, which runs with one job (`SINGLE_JOB`). Live, 47 pages took about
1.75 s. If MIHR refuses such a save, the native fallback is a cold `sphinx-build -j 1`, because it
must write the durable proof through `i18n_shards`' `handle_page`. That takes about 11.5 s against
about 7.3 s in parallel for 47 pages (P39).

The owner chose to keep the serial fallback and its durable proof, and to add no parallel proof
mechanism during CP8.

## Follow-up investigation (does not delay C3f)

**Question:** could the existing authoritative recovery support a parallel native fallback for
multi-page saves without weakening integrity, acknowledgement or restart guarantees?

Examples:
- whether a parallel `sphinx-build` can be followed by an authoritative rebinding or proof step,
  instead of recording inside `handle_page`;
- whether pages left unbound by such a fallback are safe, given that markers bind them on demand
  at their next save.

Owner of the question: the Conductor (to schedule after CP8).

## Files

`phase2/evidence/`: `matrix.log`, `tally.txt`, `analyze.txt`, `latency.txt`, `summary.json`, the
scripts (`matrix-p2.zsh`, `analyze_p2.py`, `tally.py`, `warm_bench.py`), `bench/warm-*.json`, and
per run `command.txt`, `DONE`, `tally.json`, `summary.json`, `rounds.jsonl`, `oracle-report.json`,
`partition-interrupt.json`, `english-edit.json`, `maintenance.out`, `maintenance-interrupt.json`,
`last-pins.txt`, `po-final.log`, `restore.log`, `native-rollback.log` where present. No build root, no
private store, no symlink, no watcher log (2.1 MB, 290 files).
