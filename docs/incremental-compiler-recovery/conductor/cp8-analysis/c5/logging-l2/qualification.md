# C5 logging L2: qualification on current code (indicative; the machine is shared)

> **After the review fixes (R1–R4, N1–N4).** The main rows below ran on 943da929a with L2 before those fixes.
> - **With BF_VERBOSE unset**, the fixes add no record on the save path: no project path emits a Sphinx-adapter INFO
>   record. Those rows were not rerun.
> - **With BF_VERBOSE=1, R1 does add records** (review V1). The `debug_log` shims of serve_docs and index_builder
>   log at DEBUG through `sphinx.__main__`, which R1 raises to DEBUG under BF_VERBOSE. So their lines are now
>   printed; the `sphinx.search.*` loggers of index_loader and po_watcher rise too.
> - This is the intended effect of "DEBUG under BF_VERBOSE", and it partly restores the server messages under
>   BF_VERBOSE only. The section "V1" below reruns and measures it on current code.
> - The microbenchmark was rerun after the fixes (`bench-micro.txt`).

## V1: BF_VERBOSE rows on current code (dd3d91a77; same hour, ABAB)
- **Copies.** `q/rm-base` was synced from base5 (dd3d91a77) and `q/rm` from wt5 (dd3d91a77 + this patch) at 06:52.
  Before any row ran, `verify_current` checked them with `diff -rq` on `tools/` and `build_files/`.
- **Driver and data.** `matrix4.zsh` and `matrix4.out`. The runs are in `q/runs4/` (mirrored as `runs4/`),
  summarised in `qual-analysis-v1.json`.
- **Rows.** `BF_VERBOSE=1`, auth, 10 rounds of bone_positioning, run in the order base-verbose-1, l2-verbose-1,
  base-verbose-2, l2-verbose-2 between 06:52 and 06:57, at load 3.5 to 9.
- **Every row:** rc=0, catalogues OK, native rollback OK, Git-disabled phase clean, 0 tracebacks and 0 `_sock`
  messages. The `/tmp/manual-view-*` listing was unchanged (12 before and after).

| Row | vi median / p95 ms | fr median / p95 ms | Watcher log lines | Watcher log bytes | Process-format records |
|---|---|---|---|---|---|
| base-verbose-1 | 327 / 340 | 314 / 329 | 2128 | 442,601 | 0 |
| l2-verbose-1 | 347 / 368 | 331 / 342 | 2238 | 454,755 | 65 |
| base-verbose-2 | 316 / 319 | 335 / 336 | 2116 | 440,562 | 0 |
| l2-verbose-2 | 326 / 329 | 353 / 359 | 2194 | 447,100 | 65, plus 7 in the warm build |

**What appears.** All the new records are `DEBUG … sphinx.__main__`, in `LOG_FORMAT`, on stderr.
- **serve_docs**, once per server start (3 starts per soak run: the start, the restart and the Git-disabled
  phase), about 8 lines each:
  - the thread pool size;
  - the PO-watcher stage;
  - one URL line per language, and the search URL;
  - "Live-reload on";
  - "Press Ctrl-C to stop".
  The bind and failure messages are not among them; they belong to L3.
- **index_builder**, on each index rebuild, 5 or 6 per run (one per PO save, plus the warm build), 8 lines each:
  "Reading PO", the count of PO entries read, the RST headings scan, "Building records", the counts, "Writing
  index" and "Done".
- No `api/search` request line appeared, because the soak sends no search request. Under real use, serve_docs adds
  one DEBUG line per search request.

**Volume.**
- **Per run:** +66 to +110 watcher-log lines (+3 % to +5 %), and +6.5 to +12 KB (+1.5 % to +2.7 %).
- **Under default BF_VERBOSE:** nothing changes, as in the earlier series (0 records).

**Latency (indicative).**
- Medians, L2 minus base, pair by pair:

| Pair | vi | fr |
|---|---|---|
| 1 | +20 ms | +18 ms |
| 2 | +10 ms | +18 ms |

- The spread between repetitions of the same tree is 10 to 21 ms, so the difference is at the edge of this shared
  machine's noise.
- It is consistent with roughly 70 extra formatted records per run (about 5 µs each, `bench-micro.txt`), which by
  themselves cost well under 1 ms. No real overhead on the save path can be claimed from these four rows.

## Code under test
- The rows ran on 943da929a code with L2 before the review fixes. The current patch is against dd3d91a77; this
  section keeps the run-time facts. At run time, the patch was against origin HEAD 3472d419e. It is identical, apart from `index` lines, to the patch against
  943da929a. 3472d419e only adds `tests/conductor/legacy_view_quarantine.py`, so the code under test is the same.
- Two disposable Reduced Manual copies, synced at 05:51 by `q/matrix3.zsh`:
  - `q/rm` holds 943da929a + L2 (wt3);
  - `q/rm-base` holds 943da929a (base3).
- Before any row ran, `verify_current` checked with `diff -rq` that both copies' `tools/` and `build_files/` equal
  their source worktrees (`q/verify-*.txt`). No pre-L3 code was run in this series.
- Every row's `po-final.log` reports each catalogue OK against `$S/cp8/c3f/po.sha256`.
- No Full Manual run; no real build root or store was touched.
- The `/tmp/manual-view-*` listing was identical before and after the series (12 entries, `manual-view-before.txt`
  and `manual-view-after.txt`). The current code left no owner-less view folder.
  - Seven of those 12 (04:38–04:42) date from the earlier `l2-interrupt` row at 04:38–04:43, which ran on the
    pre-L3 copy of the 7e5fcab7f series.
  - They were left in place for the coordinator; `tests/conductor/legacy_view_quarantine.py` is the owner's tool
    for them.

## Rows (943da929a series: `q/runs3`, summary `qual-analysis.json`)
Each row is the soak: concurrent vi and fr, a restart, the Git-disabled phase, and the native rollback.
- All rows: rc=0, `native_rollback.status=0`, and the managed build was verified.
- Git-disabled phase: `git_mentioned=False`, `private_store_unchanged=True`.

| Row | Tree | Mode | vi median / p95 ms | fr median / p95 ms | Stop-time tracebacks |
|---|---|---|---|---|---|
| lat-base-1..3 | base | auth, 20 rounds | 317 / 327 / 438 | 403 / 334 / 448 | 0 |
| lat-l2-1..3 | L2 | auth, 20 rounds | 367 / 399 / 351 | 341 / 426 / 352 | 0 |
| l2-nonauth | L2 | Git non-authoritative | 330 / 336 | 337 / 340 | 0 |
| l2-native | L2 | native | 2733 / 2929 | 3121 / 3355 | 1 (child interpreter startup) |
| l2-verbose | L2 | `BF_VERBOSE=1` | 320 / 324 | 343 / 382 | 0 |
| base-verbose | base | `BF_VERBOSE=1` | 306 / 317 | 349 / 359 | 0 |
| l2-multidoc | L2 | 2 documents per save | 402 / 419 | 386 / 394 | 1 (BrokenPipe in the serving handler) |
| l2-interrupt | L2 | partition interrupt | n/a | n/a | 0; rc=0 |

**End-to-end save latency (indicative; separate from the microbenchmark).**
- Medians per repetition, base vs L2, in ABAB order:
  - vi: 317/327/438 vs 367/399/351;
  - fr: 403/334/448 vs 341/426/352.
- Means: base vi 361, fr 395; L2 vi 372, fr 373.
- Load was 3.4 to 7.2.
- The spread between repetitions (up to 120 ms) exceeds the difference between the base and L2. No overhead can be
  resolved, which is consistent with L2 adding no record on the save path.
- The two earlier series agree: 7e5fcab7f in `earlier-bases/qualification-7e5fcab7f.md`, and 4a17fe984.

**Microbenchmark (separate; `bench-micro.txt`, rerun after the review fixes on wt4, load ~6.5).**

| Call | Cost |
|---|---|
| Disabled stdlib `debug` (project namespace at INFO, root at WARNING) | 66 ns |
| Sphinx adapter `debug` | 313 ns |
| Enabled INFO record | 4.96 µs |
| `print` contract line | 718 ns |

**Records.**
- No row, L2 or base, with or without `BF_VERBOSE=1`, produced a record in the process format. This includes zero
  `watchfiles.main` INFO records, so fix 1 holds.
- The LiveHTML path has no stdlib logger yet. L3 (serve_docs) and L5 add records.

**Stop-time tracebacks.**
- Both come from the soak's group-wide SIGINT and match the F1 analysis; the details are in `F1/proposal.md`.
- In l2-native, a child interpreter was interrupted inside `site`, as also happened in the 7e5fcab7f series.
- In l2-multidoc, serve_docs' control handler got a BrokenPipe writing to the interrupted watcher, and two
  "MIHR repository could not record" lines carry an empty Git message.
- Neither involves L2's files.

## Blocker 2 (SocketIO `_sock`): reproduction and negative control
Scripts are in `socketio/`, run with Python 3.14.10 `-I`, using no project code.
- The repro (`repro_socketio_sigint.py`, 5 s) builds `socketpair().makefile('rb')` in a loop. A 0.3 ms timer
  raises `KeyboardInterrupt` only while the loop is inside `makefile`, as the default SIGINT handler would.

| Run | Interrupts inside `makefile` | Finalizer messages | Share |
|---|---|---|---|
| 1 | 7,705 | 1,625 | 21 % |
| 2 | 7,805 | 1,708 | 22 % |
| 3 | 7,837 | 1,655 | 21 % |

- Each message is byte-identical to the soak's: `Exception ignored while finalizing file <socket.SocketIO ...>` /
  `socket.py, line 799, in close` / `AttributeError: 'SocketIO' object has no attribute '_sock'`.
- Negative control (`repro_socketio_control.py`): the same loop without the timer ran 2,449,076 times with 0
  messages.
- **H3 is confirmed.** An asynchronous KeyboardInterrupt during `SocketIO.__init__` (`socket.py:707-708`) is
  sufficient and necessary for the message in this setting. The F1 proposal (`$S/cp8/logimpl/F1/proposal.md`) is
  written for the owner, and nothing is implemented. Nothing was suppressed.

Two earlier versions of the repro are recorded but not used:
- one raised from the handler unconditionally, so it also interrupted the interpreter's own unraisable-hook output;
- one ended with `SIG_DFL` on SIGALRM, rc=142.
Both reproduced the message, but their output was noisy. The final version arms the timer only inside `makefile`.

## Traced rows (`PYTHONTRACEMALLOC=25`)
All four rows ran on the 7e5fcab7f series, with rc=0, before the C5 L3/L3b rebase. With tracemalloc at depth 25 every
Python process runs 15 to 20 times slower: acknowledgement medians were 6.3 to 17.5 s, and startup took 140 to 150 s.

| Row | Seconds | vi / fr median ms | `_sock` messages | Tracebacks |
|---|---|---|---|---|
| trace-base-1 | 843 | 7085 / 7448 | 0 | 0 |
| trace-l2-1 | 908 | 6842 / 6334 | 0 | 0 |
| trace-base-2 | 1002 | 14434 / 17511 | 0 | 0 |
| trace-l2-2 | 889 | 6832 / 6783 | 0 | 0 |

The traced rows did not catch an occurrence:
- Before the rebase the message had appeared once, in about 12 untraced runs.
- The window is a few bytecodes long, and the restart stop happens only once per run.
- Tracing changes the timing.
- Repetitions 3 to 5 were capped, because of the run time and because the coordinator asked for a rebase onto
  943da929a.

The allocation traceback was therefore not observed in the soak. The cause rests on the stand-alone repro, which is
specific to the mechanism, and on its negative control.
