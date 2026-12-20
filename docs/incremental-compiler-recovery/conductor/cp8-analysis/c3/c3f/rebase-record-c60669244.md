# C3f rebased onto c60669244 (C5 L1 0eede759c, L2 4a17fe984, records c60669244)

**Worktree:** `$S/cp8/c3f/wt3`.
- Made with `git worktree add --detach` at 4a17fe984.
- The C3f patch (`phase2/patch.patch` as of the wt2 hand-back) was applied with `git apply --3way`,
  and the index was then unstaged.
- After the Conductor's correction, the worktree was moved forward to c60669244 with
  `git checkout --detach`. 4a17fe984..c60669244 adds only documentation (LEDGER P134/P135, the
  c5/l1 and c5/l2 records, an audit), and none of those files is in the C3f patch.
- C3f adds no LEDGER row, so P136 is unused by it.
- `wt` and `wt2` are kept.

## Conflicts

One conflict, in `tests/architecture/test_architecture.py`, resolved by keeping both sides:
- **RETIRED_SYMBOLS:** L1's `environment_git` entries (`_retire_pins`, `RETAINED_PINS`,
  `PINS_DROPPED`, `environment_git::keep`), followed by the 9 C3f entries.
- **RETIRED_SYMBOLS_FLOOR:** 19 (L1) + 9 = **28**.
- **PRIVATE_BASELINE:** merged without conflict. L1 leaves it at 23; C3f removes the
  `mihr_multi_occurrences → mihr_marker_render._render` exception, giving **22**, which still holds.
  The architecture tests pass (39), including L1's `test_h_a_qualified_entry_whose_module_is_gone_fails`
  over every qualified entry.

All other files applied cleanly, including the 3 `watcher.py` hunks.

## Official architecture report (script)

| | 4a17fe984 | wt3 on 4a17fe984 | wt3 on c60669244 |
|---|---|---|---|
| runtime edges | 429 | 428 | 428 |
| top-level edges | 325 | 326 | 326 |
| runtime SCCs | (2), (14) | **(2), (14)** | **(2), (14)** |
| PROBLEM lines | 0 | 0 | 0 |

Files: `arch-report-4a17fe984.txt`, `arch-report-wt3.txt`, `arch-report-wt3-c60669244.txt`.

## Full suite (owner command, no path arguments, in wt3)

| Base | Result | Load | File |
|---|---|---|---|
| 4a17fe984 | 1,454 passed, 2 skipped = 1,456 | 9 → 10 | `full-suite-wt3.txt` |
| c60669244 | **1,454 passed, 2 skipped = 1,456** | 9 → 24 | `full-suite-wt3-c60669244.txt` |

The skips are the same env-gated pair as before.

## Reconciliation

- `collected-4a17fe984.txt`: 1,545. `collected-wt3.txt`: 1,456.
- `removed.txt` (177) and `added.txt` (88) are byte-identical to the wt2 lists (`rebase/`), which the
  coverage map covers id by id.
- 1,545 − 177 + 88 = **1,456**, as expected.
- c60669244 adds no test, so the counts are the same there.

## Post-rebase matrix subset (`phase2/q3/`)

Rows c1, c6-evicted, c7, c8 and u1 → u2 + oracle were run on the wt3 code.
- **Copies:** `q3/rm3q` and `q3/rm3u`, fresh APFS clones of the phase-1 copy `$C/rm`.
- **Driver:** `matrix-p3.zsh`, derived from `matrix-p2.zsh`.
- **Load:** 5 to 23.
- **u1** used the 4a17fe984 tools, which are identical at c60669244. All three syncs returned rc 0.

| Row | f75f-based tree (phase 2) | wt3 (rebased) | Same? |
|---|---|---|---|
| c1 one message | 27/0/3/3/0 | 27/0/3/3/0 | yes |
| c6 evicted (glossary) | 43/0/3/3/0 | 43/0/3/3/0 | yes |
| c7 fallback, mixed | 0/27/3/30/0 | 0/27/3/30/0 | yes |
| c8 interrupt | 0/59/7/68/0, 9 of 9 points, ok | 0/58/8/68/0, 9 of 9 points, ok | see below |
| u1 table (base code) | 19/0/3/3/0; 19 table spans | 19/0/3/3/0; 19 table spans, 0 marker | yes |
| u2 upgrade (C3f) | 19/0/3/3/0; 19 marker spans | 19/0/3/3/0; 19 `validate_occurrence_table`, 19 `marker_render`, 0 table | yes |
| u2 oracle | identical, 4 MIHR saves | identical (body, doctree, self-containment, served Find vi and fr), 4 MIHR saves | yes |

**The one difference: c8.** One save was declined instead of partially published, so 58 + 8 here
against 59 + 7 before. The total is 66 MIHR outcomes in both runs, and native renders are 68 in both.
- In c8, each kill and restart makes the next save decline, because there is no proven base yet.
- How many saves fall after a restart depends on where the kill lands in time. This run had load
  22 → 9 (it took 420 s against 227 s).
- `partition-interrupt.json` is `ok: true`, with all 9 kill points reached and consistent.
- I read this as timing, not behaviour.

Ack times are higher in the subset (c1 554/672 ms against 342/366) because the load was higher; they
are not latency evidence.

Files: `q3/tally.txt`, `q3/analyze.txt`, `q3/summary.json`, `q3/matrix.log`, and
`q3/runs/<row>/` (selected copies in `phase2/evidence/q3/`).
