# R104-3: did F1's "stuck child" cells really exercise the fault?

Sources: `$S/cp8/f1/q/cells{,-r80}/<cell>/{run.txt,result.json,driver.txt,watcher-1.log.txt}`
(`$S` = `/private/tmp/claude-501/s/796286061145/scratchpad`). Harness of record: `$S/cp8/f1/tools/f1q.py`.

## Which cells the committed table quotes

The committed `qualification.md` F1-l table quotes the **`cells/`** runs (13:01–14:00), not `cells-r80/`:
`rm-rendering-stuck` 0.571 s and `rm-rendering-stuck-worker` 45.569 s are `cells/…/result.json`
(`"latency_seconds": 0.571`, `"latency_seconds": 45.569`). The `cells-r80/` runs of the same rows (12:12) report
0.619 s and 0.658 s; they are superseded and are judged below only so they are not mistaken for evidence.

## How a zombie target is (and is not) excluded by f1q.py

`descendants()` reads `/bin/ps -A -o pid=,ppid=,command=`; a zombie's command column is `<defunct>` (seen in
`cells/rm-rendering-stuck-worker` `descendants_at_signal`: `'<defunct>'`), so the `wanted()` filters
(`'sphinx-build' in c`, `'smart_mo_compile' in c`, `'prewarmed_sphinx.py' in c`) cannot select a zombie listed as
such. What f1q.py does **not** exclude: a child that becomes a zombie or exits between the `ps` read and
`os.kill` (a successful `kill` on a zombie raises nothing), and it never checks that the target reached state `T`.
So a passing row proves the fault only if its logs show the stuck state by other means.

## Verdicts

### 1. `rm-rendering-stuck` (committed evidence: `cells/rm-rendering-stuck`, 13:02)

- (a) SIGSTOP reached a live child: **probably, but not shown.** `result.json`: `"stuck_child": "...MacOS/Python
  /Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/sphinx-build -b html /priv"`. `os.kill` succeeded, and the
  `ps` line listed a real command, not `<defunct>`. The child then ended by a signal: watcher log line 170,
  `STAGE6 failed batch; retained for next source event: Sphinx vi exited -15`. So it was still alive when
  SIGTERM came, which means it was alive when SIGSTOP came. f1q.py never read its state, though.
- (b) Stuck state observed: **no.** No `ps` state was recorded. The latency (`"latency_seconds": 0.571`) and the
  `-15` exit are what a child that was never stopped would also give: the watcher's SIGTERM ends a running
  `sphinx-build` just as fast. No log line names the child as stopped.
- **Verdict: not shown from its own logs → re-run with f1q.v2.py (below): PASS, fault confirmed.**
- `cells-r80/rm-rendering-stuck` (12:12, superseded): same shape (`Sphinx vi exited -15`, 0.619 s), and the same
  gap.

### 2. `rm-rendering-stuck-worker` (committed evidence: `cells/rm-rendering-stuck-worker`, 13:02)

- (a) SIGSTOP reached a live worker: **yes, shown indirectly.** `"stuck_child": "...MacOS/Python -B
  /private/tmp/.../rm/tools/tra"` (a `prewarmed_sphinx.py ... vi` line; the filter needs both strings). A dead or
  exiting worker would have closed its pipe and failed at once. Instead the request ran until its timeout.
- (b) Stuck state observed: **yes.** Watcher log line 168: `STAGE6 prewarmed renderer fallback for vi: timed out`.
  `"latency_seconds": 45.569` against `RENDERER_TIMEOUT_SECONDS = 45.0` (`rm/tools/translations/prewarmed_sphinx.py:52`).
  `driver.txt`: `13:02:46 start 1` … `13:03:39 start 2`.
- **Verdict: fault exercised; the row stands. Not re-run.**
- Side observation (not R104-3's question): after the timeout, the native fallback failed with
  `FileNotFoundError: [Errno 2] No such file or directory` in `serving_call(... NATIVE_BEGIN ...)`, because the
  serving endpoint was already gone during the stop. The batch still failed and nothing was acknowledged.
- **`cells-r80/rm-rendering-stuck-worker` (12:12) did NOT exercise the fault:** `"latency_seconds": 0.658`, no
  timeout line, the log moves to the native `+ .../sphinx-build ...` and `Sphinx vi exited -15`. The worker was
  stopped after its request had already been answered or declined (`MIHR multi-document generation declined`).
  That run is superseded by the `cells/` run and is not quoted in qualification.md. It must not be cited.

### 3. `rm-compilation-stuck-compiler-nofast` (`cells/`, 13:01)

- `result.json`: `"stuck_child": null`, `"evidence": "log: STAGE6 batch started (warm compiler, in-process)"`. The
  log shows the in-process path (`STAGE6 batch complete`), and no `smart_mo_compile` child ran during the batch.
  `descendants_at_signal` contains no `smart_mo_compile`.
- qualification.md already says `stuck child: none seen within 15 s` and keeps the row only as "evidence of L9's
  first half". **Verdict: no fault, and none claimed. It is not stuck-fault evidence and must not be counted as
  such.** Note: the table sits under the heading "F1-l: repeated signal, stuck child, SIGKILL" with outcome
  `pass`. A reader could miscount it there. Suggest marking it "no child (in-process path); not a stuck-fault
  row". (Under f1q.v2.py this cell now fails by design: `no live stuck-child target within 15 s`.)

### 4. `rm-compilation-stuck-compiler-rejected` (committed evidence: `cells/…`, 14:00)

- (a) SIGSTOP reached a live child: **probably, not shown.** `"stuck_child": "...MacOS/Python /private/tmp/.../rm/tools/transl"`
  (`smart_mo_compile.py`, watcher log line 169). `os.kill` succeeded. No state was read.
- (b) Stuck state observed: **no.** The watcher log says only `STAGE6 failed batch; retained for next source
  event: MO compilation failed: vi`, the same line as the row without SIGSTOP
  (`rm-compilation-sigint-group-rejected`, 0.505 s). The `Shutting down.` line at 170 comes from `serve_docs`
  (`tools/serve_docs.py:1507`), not from the compiler. Latency 1.116 s vs 0.505 s is only a hint.
- **Verdict: not shown from its own logs → re-run with f1q.v2.py (below): PASS, fault confirmed.**
- **Failed attempt to disclose: `cells/failed-rm-compilation-stuck-compiler-rejected-135002` (13:49).** Session 1
  stopped (`latency_seconds 4.867`, exit 0, `"stuck_child": ".../rm/tools/transl"`), but its restart failed:
  `RuntimeError: LiveHTML exited 1 while waiting for restart ready`. Its watcher-2 log shows the cause:
  `ValueError: time data 'F1Q1797774586Z' does not match format '%Y-%m-%d %H:%M'` / `managed live: MO compilation
  failed: vi`. That harness version wrote an invalid `PO-Revision-Date`. f1q.py was then changed (mtime 13:50) to
  `a valid, new date` (`time.strftime('%Y-%m-%d %H:%M+0000', …)`). The session-1 `MO compilation failed: vi` of
  that attempt may itself come from the invalid header, not from the stop. The attempt is not evidence either
  way. Copies: `failed-attempts/failed-rm-compilation-stuck-compiler-rejected-135002/`.

### Earlier failed attempts (11:43, cells-r80)

- `failed-rm-rendering-stuck-114345`: `ProcessLookupError: [Errno 3] No such process` at
  `os.kill(stuck[0], signal.SIGSTOP)`. The target exited between `ps` and `kill`. This is exactly the race R104-3
  is about.
- `failed-rm-compilation-stuck-114345`: `RuntimeError: LiveHTML exited 1 while waiting for ready`. It failed before
  any signal. That was the old `compilation stuck` action, later replaced by `stuck-compiler`.
- Copies (run.txt, driver.txt, result.json): `failed-attempts/`.

## The harness fix: f1q.v2.py (`f1q.py` kept unchanged)

`$S/cp8/f1/tools/f1q.v2.py`, diff `f1q.v2.diff`. Before SIGSTOP, the target must have a `ps -o stat=` that exists
and does not start with `Z`. Otherwise it is skipped (`stuck_child_skipped`) and the search goes on.
`ProcessLookupError` is also recorded as a skip. After SIGSTOP, f1q.v2.py polls `ps -o stat=` every 5 ms for up
to 2 s; **if no `T` is seen, the cell fails**. It records `stuck_child_pid`, `stuck_child_stat_before`,
`stuck_child_stat_after_stop`, `stuck_child_stopped_after_s`, and `stuck_child_stat_at_signal`. The cell also
fails if the state is not `T` at the moment of the SIGINT. It records `stuck_child_timeline`: changes of state
after the signal, sampled every 20 ms, with `null` when the process is gone. If no target is found within 15 s,
the cell now fails instead of passing with `stuck_child: null`.

## Re-runs (f1q.v2.py, clone `$S/cp8/f1/q/rm`, `zsh $S/cp8/run-locked.sh build …`, one call each, not nested)

Same arguments as the matrix's cells (`$Q/rm <out> <phase> <action>`, plus `F1Q_REJECTED_EDIT=1` for the rejected
row). Outputs: `$S/cp8/f1/q/cells/r104-3-<cell>/`. Log: `rerun.log.txt`.

| cell | stat before | stat after SIGSTOP (delay) | stat at SIGINT | timeline after SIGINT | exit / latency | outcome |
|---|---|---|---|---|---|---|
| r104-3-rm-rendering-stuck | `Rs` | `Ts` (0.0022 s) | `Ts` | `[[0.002,'Ts'],[0.061,null]]` | 0 / 0.536 s | completed, pass |
| r104-3-rm-compilation-stuck-compiler-rejected | `R` | `T` (0.0021 s) | `T` | `[[0.002,'Z'],[0.036,null]]` | 0 / 1.214 s | completed, pass |

Both: `"forced": false`, `"false_acknowledgement": false`, `"restart_serves_edit": true`,
`"catalogue_restored": true`, `"survivors_after_10s": []`, `clean_after_stop` and `clean_after_restart_stop` all
clean. Watcher logs: rendering `STAGE6 failed batch; retained for next source event: Sphinx vi exited -15`;
compiler `STAGE6 failed batch; retained for next source event: MO compilation failed: vi`. Both end with
`LiveHTML stop requested by SIGINT x1; session cleanup finished, previous signal handlers restored`.

So, at the stop request, a live child was verifiably in state `T`. It left that state only by dying within 61 ms
(render) and 36 ms (compiler) of the signal. That confirms qualification.md's L10 note: a SIGSTOPped child dies at
once on the SIGTERM step, so the SIGKILL escalation is not reached.

## Clone provenance (not HEAD's F1 code)

`$S/cp8/f1/q/rm/tools` matches **no commit**. It is the round-83 F1 worktree: `5259d3ba1` plus the then-uncommitted F1
patch. That is the same code the original cells ran (`q/verify-rm-tools.txt`; matrix "verify: rm == wt"). Against
`52b5efd91` (F1 commit) it differs in 15 files under `tools/` (`build_files/` identical). Against HEAD
`7237f0349` it differs in 26. The closest commit is `a074575c4` (5 files differ: `launcher.py`, `livehtml/watcher.py`,
`livehtml/source_snapshots.py`, `translations/sphinx_ui.py`, and the new `livehtml/shutdown_signals.py`).
Shutdown-relevant differences from 52b5efd91: round-84's S2(a) (`session_step`/`raised_through`, deciding which
failure counts as the stop's outcome) is absent from the clone, and `serving.py` uses `pending_invalidations.FIELD`
where 52b5efd91 uses `ReceiptField`. The child-stop path (`run_child`, the stop-aware wait, terminate) is not among
those differences. The re-runs therefore re-qualify the same code as the original rows. They are **not** a run of
the committed F1 or of HEAD. The clone was not changed (the brief says to use it as is). Comparison trees:
`$S/cp8/r104-3/trees/`.

