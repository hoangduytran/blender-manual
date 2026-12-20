# Independent review: CP8 D-2 (bounded pool-backed Find search; remote DoS under `serve_docs --host`)

**Verdict: ACCEPT WITH FIXES.** There is one blocking finding, D2-1: a request can bypass the bound through the client-controlled `limit` parameter, and I reproduced it. The other findings are should-fix or notes.

## Scope
- Patch `S/cp8/deferred/D2/patch.patch`, sha256 0f760983b0901371ba63271d00729c55f6669ec7769a7368aa079208b08c81e7 (checked). Base c1c7ef8c3.
- Files: `tools/search/index_searcher.py`, `tools/search/resident_index.py`, `tests/search/test_resident_index.py` and `tests/search/test_parallel_search_timeout.py` (new).

## Method
I worked in a reviewer worktree, `S/cp8/review-rc2-d1/d2` (c1c7ef8c3 + patch).

I read:
- `index_searcher.py`: `get_pool`, `_stop_stalled_pool`, `shutdown_pool`, `run_parallel_search`.
- `resident_index._RegexWorker.search`.
- `serve_docs._handle_api_search`, lines 1064-1185.
- `SearchRequest.from_qs`.
- CPython 3.14 `multiprocessing.pool`: `IMapIterator.next` and `_terminate_pool`.

I ran:
- the focused tests;
- my own mutants (`tools/d2_mutants.py`, output `d2-controls.txt`);
- a bypass probe (`tools/d2_bypass.py`, output `d2-bypass.txt`);
- a startup probe (`tools/d2_startup.py`).

The start method here is `spawn` (macOS). No reviewer worker processes were left afterwards (`/bin/ps` checked; the only `spawn_main` processes are 6 days old and not mine).

## Results
- Focused run: `test_parallel_search_timeout.py`, `test_resident_index.py` and `tests/architecture` gave 73 passed.
- My mutants:

| Control | Mutation | Result |
|---|---|---|
| D1 | per-batch timeout (`next(timeout=REGEX_TIMEOUT_SECONDS)`, deadline not cumulative) | **survived** |
| D2 | raise without stopping the pool | killed (2 failed) |
| D3 | stop without the `_pool is pool` identity check | **survived** |
| D4 | stop without `pool.join()` | survived. This mutant is equivalent: `_terminate_pool` already joins live workers. |
| D5 | no time limit (`next()`) | killed (hung, process group killed after 60 s). This matches the author's NC1. |

- **Import cycle:** none. `resident_index → index_searcher` already existed (`ANCHOR_MARK`, `search_batch`). `index_searcher` imports nothing from `resident_index`, and the architecture suite passes.
- **Exception path:** `TimeoutError` raised inside `for hits in batches` is caught by `serve_docs.py:1180` (`except Exception`). That handler logs `api/search error` at ERROR with the traceback and sends one `{error, done: true, total}` event. The test pins the message ("time limit").
- **Retired name:** `_REGEX_TIMEOUT` has no remaining reference anywhere, including test string patches.

## Findings

**D2-1 · BLOCKING · index_searcher.py:405-415 `run_parallel_search` (the `break` statements at :410 and :415)**
- **Problem:** the bound is enforced only while the generator is still waiting for a batch. When the search stops early, the batches still running are abandoned with no deadline and no pool stop. Workers then run a catastrophic regex for good, which is exactly the DoS this fix closes.
- **How the attacker controls the early stop:**
  - The early stop happens through `remaining <= 0` or `total >= req.limit`.
  - `req.limit` comes straight from the query string. `SearchRequest.from_qs` does `int(qs['limit'])` with no lower bound, so 1, 0 and negative values are accepted.
  - With `limit=1`, `limit_per_batch = 1`, so the first batch that returns a hit ends the search.
- **Reproduction** (`d2_bypass.py`, bound patched to 1 s, 8 workers):
  - Batch 0 holds "aaaa" and the other batches hold `"a"*34 + "!"`, with the query `^(a+)+$`.
  - **limit=1:** the search returned 1 hit in 0.10 s, with no TimeoutError. 3 s after the bound, `_pool` was still the same pool and 7 workers were at 93-95 % CPU (cputime about 3 s, still climbing).
  - **limit=100:** TimeoutError after 1.01 s, and the pool was stopped.
- **Remote scenario:** `GET /api/search?q=<pattern>&regex=1&limit=1` with a pattern that matches some short message quickly and backtracks on long ones (for example `^(\w+\s?)+$`).
  - One request pins N−2 cores indefinitely.
  - The server answers DONE normally.
  - The pool is reset only when some later search times out, and that innocent search fails.
  - Repeating the request keeps the cores pinned for the cost of one request each, instead of one per 3 s.
- **Fix:** do not leave batches outstanding. In a `try/finally` around the loop (which also covers `GeneratorExit` when a consumer closes the generator), when fewer than `len(args)` results were received, either:
  - drain the remaining results against the same deadline and call `_stop_stalled_pool(pool)` on timeout; or
  - call `_stop_stalled_pool(pool)` immediately when any batch is still outstanding at the deadline.
- **Also recommended:** clamp `limit` to `≥ 1` in `from_qs`.
- **Test to add:** the limit=1 case above, asserting that the pool is stopped, or its workers idle, within the bound.

**D2-2 · should-fix · index_searcher.py:301-315 `get_pool`**
- **Problem:** the double-checked lock reads the global `_pool` twice: line 310 `if _pool is None` outside the lock, and line 315 `return _pool`.
- **Why it matters now:** before D-2, `_pool` became None only at server shutdown. Now `_stop_stalled_pool` sets it to None during normal serving.
- **Failure scenario:**
  1. Thread T1 passes line 310 with a live pool.
  2. T2, a timed-out search, takes the lock, terminates the pool and sets `_pool = None`.
  3. T1 returns None, and `None.imap_unordered` raises AttributeError, which the server reports as an error event.
- A related outcome: T1 receives a pool that T2 is about to terminate. `imap_unordered` then raises `ValueError: Pool not running`, or the tasks are lost and T1 waits out its deadline. These are errors, not hangs, so they are acceptable as the documented shared-pool cost.
- **Fix:** have `get_pool` return a local variable assigned under the lock, or always take the lock. The cost is negligible next to a search.

**D2-3 · should-fix (test gap) · tests/search/test_parallel_search_timeout.py**
- My D1 (per-batch, non-cumulative deadline) and D3 (identity check removed) mutants survive, so the deadline arithmetic and the "stop only the current pool" rule are not pinned.
- **D1 scenario:** there are more batches than workers, and each wave of batches answers just before 3 s. With k waves the search lasts about k×3 s, against a stated bound of 3 s.
- **D3 scenario:**
  1. Search A times out and stops pool P1.
  2. Search C starts pool P2.
  3. Search B, which also ran on P1, times out and terminates P2, killing C's healthy search.
- **Tests to add:**
  - For the deadline: batches that each sleep about 0.6×LIMIT, sequenced so that the total exceeds LIMIT, with an assertion of `TimeoutError` within LIMIT + margin.
  - For the identity rule: a `_stop_stalled_pool(old_pool)` call after the pool was replaced leaves the new pool running.

**D2-4 · note (shared-pool abort trade-off) · index_searcher.py:318-332**
- Stopping the shared pool aborts every concurrent search on it. Those searches fail at their own deadline, up to 3 s later, as the second test pins. This was accepted by the Conductor and is reasonable.
- The consequence for a remote attacker: one catastrophic request every 3 s denies Find to everyone with each request bounded. That is a rate-of-requests problem (the remaining DoS surface of `--host`), not an unbounded one.
- Combined with D2-1 it is worse, which is why D2-1 blocks.

**D2-5 · note (robustness) · `_stop_stalled_pool` → `pool.terminate()` / `pool.join()` under `_pool_lock`**
- **Mechanism:** `Pool.terminate` sends only SIGTERM and then joins workers without a timeout. Under the `fork` start method, workers would inherit `serve_docs`' Python SIGTERM handler, installed at serve_docs.py:1489 before the lazy pool creation. A worker inside the C regex engine never runs that handler.
- **Failure scenario:** `join` blocks forever while holding `_pool_lock`. Every later `get_pool` and `shutdown_pool` (server exit, serve_docs.py:1512) also hangs.
- **Why it does not apply today:** Python 3.14 defaults to `spawn` on macOS and `forkserver` on Linux, so workers start with default signal handling. The test passes here for that reason.
- **Hardening if `fork` is ever used:** `SIGKILL` the workers (`p.kill()`) after a short grace period.

**D2-6 · note (deadline arithmetic) · index_searcher.py:397-403**
- **Measured:** the deadline is taken after `get_pool()` but before the workers have started (spawn). The first search on a fresh pool took 0.20-0.24 s here against 0.003-0.024 s warm (`d2_startup.py`, indicative).
- **Not measured:** in `serve_docs`, spawned workers also re-import `__main__`. I did not measure that path.
- **Failure scenario:** if startup on a loaded machine approached 3 s, the search after a pool reset would time out and reset the pool again.
- **Arithmetic:** `max(0.0, deadline − now)` is otherwise correct. `IMapIterator.next(timeout=0)` still returns a result that is already available. Consumer time between yields counts against the deadline, but `serve_docs` collects all batches before sending, so it is negligible.

**D2-7 · note · logging and retirement**
- **Logging:** each timed-out request logs at ERROR with a full traceback (serve_docs.py:1181). An attacker can flood the log. Consider a WARNING without `exc_info` for `TimeoutError`, as a separate, non-blocking change.
- **Message wording:** the error text says "regular expression" even when a plain search hits the bound.
- **Retirement:** `_REGEX_TIMEOUT` is retired. Adding it to `RETIRED_SYMBOLS` (owner `search.resident_index`, raising the floor) would follow the D-1 precedent. This is optional.
- **Constant binding:** `resident_index` binds `REGEX_TIMEOUT_SECONDS` by value (`from … import`), so the resident test correctly patches the `resident_index` binding. The single-owner claim holds for the value, not for runtime patching.

## Verdict
**ACCEPT WITH FIXES.**
- **Must fix:** D2-1, by bounding or stopping outstanding batches on every exit path, including early `break` and generator close. Add a regression test with `limit=1` and a negative control.
- **Should fix:** D2-2 (`get_pool` returning None) and D2-3 (deadline and identity tests).
- **Notes:** D2-4 to D2-7.
