# Fix-verification review: CP8 D-2, round 2 (D2r)

**Verdict: ACCEPT.** D2-1, D2-2, D2-3 and D2-7 are resolved. I accept the limit deviation. Three non-blocking notes remain.

## Scope
- Patch `S/cp8/deferred/D2r/patch.patch`, sha256 11fd1abb66000e59369cb7d4ff7cdb402a76c884828b448e7a505985911391fe (checked).
- Base a074575c4, which is D-1 committed on origin 5259d3ba1.
- Files: `tools/search/index_searcher.py`, `tools/search/resident_index.py`, `tests/search/test_parallel_search_timeout.py`, `tests/search/test_resident_index.py` and `tests/architecture/test_architecture.py`.

## Method
- I worked in a reviewer worktree, `S/cp8/review-rc2-d1/d2r` (a074575c4 + patch), now removed.
- The lock MODE was `build` (the F1 matrix), never `measure`.
- I wrote my own probes and mutants in `S/cp8/review-rc2-d1/tools/`: `d2r_probe.py`, `d2r_mutants.py` and `d2r_err.py`. Their outputs are `d2r-probe.txt` and `d2r-controls.txt`.
- The start method is spawn. No worker processes were left afterwards.

## Results

### Focused tests and count
- `tests/search` and `tests/architecture`: 194 passed.
- Collection: 1703 at a074575c4 and 1710 with the patch, so +7. This matches the author's LN-2 record.

### Probe (bound 1 s, 8 workers; one quick "aaaa" batch, seven catastrophic batches, `^(a+)+$`)

| Case | Result |
|---|---|
| `limit=1` (the old bypass) | 1 hit, no error, returned in 1.01 s. The pool was replaced, and 0 of 8 workers were busy 2 s later. Before the fix, 7 of 8 were busy and the same pool was still current. |
| consumer calls `close()` after the first batch | `close()` returned after 1.00 s. The pool was replaced, and 0 of 8 workers were busy. |
| `limit=0`, `limit=-5` | 0 hits in 0.00 s. No batch started, and the pool was untouched. |
| invalid regex `(` | `[]`. `search_batch` already handles it, and the pool was kept. |

### Mutants
I reran the mutants that survived round 1 and added new ones:

| Control | Result |
|---|---|
| R1 per-batch deadline (survived in round 1) | **killed**: `test_the_deadline_bounds_the_whole_search_not_each_batch` |
| R2 no identity check (survived in round 1) | **killed**: `test_a_late_timeout_leaves_a_replaced_pool_running` |
| R3 no settle in `finally` | killed: the limit test and the closed-search test |
| R4 settle waits but never stops the pool | killed: the same 2 tests |
| R5 the `limit < 1` guard removed | killed: `test_no_batch_starts_for_a_limit_below_one` |
| R6 the double-checked `get_pool` read restored | survived. The race window cannot be tested deterministically; verified by inspection (below). |
| R7 `received` never incremented | survived. This mutant is equivalent: `_settle_outstanding` then asks for more results than remain, `IMapIterator.next` raises `StopIteration`, which is an `Exception`, and the loop continues. Only extra iterations result. |
| R8 no time limit | killed: hung, and the process group was killed after 90 s |

The source was restored after the run (checked).

### Retirement guard (D2-7)
I added `_REGEX_TIMEOUT = 3` to `resident_index.py`. `tests/architecture` then failed `test_h_retired_symbols`. I restored the file and checked that its diff equals the patch's.

The entry is module-qualified (`search.resident_index::_REGEX_TIMEOUT`), and the floor went from 63 to 64. `_REGEX_TIMEOUT` has no remaining reference outside the retired list.

## Item by item

### 1. D2-1: resolved
- `run_parallel_search` wraps the loop in `try/finally`. The `finally` calls `_settle_outstanding(results, pool, deadline, len(args) - received)` (index_searcher.py, end of `run_parallel_search`). It runs for all three ways a search can end early:
  - the limit `break`;
  - an exception from `_next_result`;
  - `GeneratorExit`.
- It waits for each outstanding batch against the **same** deadline. On timeout, `_next_result` stops the pool (identity-checked), and settling returns.
- **Exception fidelity:** `_settle_outstanding` swallows `TimeoutError` and `Exception`, so it cannot mask the exception that is already propagating.
- **The timeout path:** the loop's own `TimeoutError` is followed by a settle on an already-stopped pool. That settle times out at once, because the remaining time is ≤ 0. `_stop_stalled_pool` is then a no-op, because the pool was already replaced.

### 2. The limit deviation: accepted
- My round-1 recommendation to clamp `from_qs` was secondary. The blocking defect was the outstanding batches, and the settle fixes that for every limit, including `limit=1`.
- Returning nothing for `limit < 1` without starting any batch is consistent with the resident path (`resident_index._wants_results`: `request.limit > 0`). `serve_docs` then sends `DONE total 0`.
- The Find UI never sends a limit below 1, so no client loses results.
- Leaving `from_qs` as it is avoids a second, divergent rule.

### 3. D2-2: resolved
`get_pool` reads, creates and returns `_pool` entirely under `_pool_lock`. It can no longer return the `None` that `_stop_stalled_pool` or `shutdown_pool` leaves behind. The cost is one uncontended lock per search, which is negligible.

### 4. D2-3: resolved
- The fake-pool tests pin the cumulative deadline: three batches of 0.6 × the bound fail within bound + 0.5 s.
- They also pin the identity rule: a late stop leaves a replaced pool running.
- Both of my round-1 survivors are now killed.

### 5. D2-7: resolved
Covered under "Retirement guard" above.

### 6. Latency trade-off: acceptable
- **Measured** (indicative, n=9; 40k synthetic records in 8 batches; a plain query, regex mode, bound 3 s):

| Query | limit | median | max |
|---|---|---|---|
| `modifiers` | 1 (hits its limit) | 44 ms | 103 ms |
| `modifiers` | 200 | 42 ms | 44 ms |
| `zzzz-none` (no hit, full scan) | 200 | 47 ms | 49 ms |

- A search that reaches its limit now costs about what a full scan costs. Its slowest sibling batch is a full scan of one batch, which every no-hit search already pays.
- `serve_docs` consumes every batch before sending, so the end-to-end latency it shows is unchanged.
- Only pathological patterns wait longer. They wait at most the 3 s bound, and that wait is the point of the fix.

## Notes (non-blocking)

**N1 · observability · `_settle_outstanding` → `_stop_stalled_pool`**
- **Problem:** when settling times out, the pool is stopped silently. The request still succeeds with its hits, and no record is written. The `limit=1` attack therefore resets the shared pool, and aborts concurrent searches, without any log entry.
- **Contrast:** a timeout in the main loop does reach `serve_docs`' ERROR record.
- **Suggestion:** a single WARNING in `_stop_stalled_pool` (pool stopped after N s), which covers both paths. It can be a separate change.

**N2 · blocking wait in `close()` and finalization**
- **Behaviour:** `close()` on the generator, or garbage collection of an abandoned generator, runs the `finally` and blocks for up to the remaining bound in that thread. I measured 1.00 s at a 1 s bound.
- **Why it does not matter today:** `serve_docs` always consumes the generator to its end.
- **Suggestion:** document this in `run_parallel_search`'s docstring for future consumers. It is already implied by "still waits for the outstanding batches until that deadline".

**N3 · carried over from round 1**
These were not asked to change:
- D2-5: the SIGTERM-only terminate and the untimed join under the lock, which matter only under the `fork` start method.
- D2-6: pool startup time counts against the deadline.
- ERROR plus a traceback for each main-path timeout.

The new error text, "Find search exceeded the search time limit", also fixes the round-1 wording note.
