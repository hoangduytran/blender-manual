# D-2 (mandatory, security): bounded pool-backed Find search. Architecture review (before code)

Base origin c1c7ef8c3. Ruling: Conductor (D-2 is mandatory because `serve_docs --host` makes the server
reachable from other machines). Scope confirmed before coding: search/index_searcher.py, resident_index.py
(one import, same owner direction) and tests. No serve_docs.py change.
Lock check (G-L1..6): MODE `suite` (39063) at every run, never `measure`.

Problem: `index_searcher.run_parallel_search` (used by `serve_docs` `/api/search` when there is no resident
index) ran the user's Find regular expression in the shared multiprocessing pool with no time limit. A
catastrophically backtracking pattern held every worker indefinitely, and with a non-loopback `--host` this is
a remote denial of service. Done when such a search fails with TimeoutError within the bound, its workers are
stopped, and later searches work.
Existing implementation(s) found: the resident index's bound and stop-and-rewarm (`resident_index._RegexWorker`:
  `_REGEX_TIMEOUT = 3`; a stalled worker is stopped; the next search starts a new one). serve_docs already turns
  any exception during iteration into an ERROR + DONE event (serve_docs.py:1179-1182). Reused, with no new mechanism.
Authoritative owner: `search.index_searcher` owns the shared pool (`get_pool`/`shutdown_pool`) and now the bound
  `REGEX_TIMEOUT_SECONDS` (the one owner, per the Conductor). `resident_index` imports it in place of its private
  `_REGEX_TIMEOUT`.
Callers / new imports / direction: resident_index -> index_searcher already exists (ANCHOR_MARK, search_batch); one
  more name on the same import. index_searcher does not import resident_index (checked), so there is no cycle.
  Architecture suite: 55 passed.
Persisted format change: none.
Concurrency / recovery impact:
  - On timeout, `_stop_stalled_pool(pool)` terminates and joins the pool under `_pool_lock`, and only while it is
    still the shared pool (a pool already replaced or shut down is left alone). Same lock discipline as
    `shutdown_pool`. The next `get_pool()` starts a new pool (rewarm).
  - **Accepted cost (Conductor):** any other search running on the stopped pool loses its workers. It fails with
    TimeoutError at its own deadline (it does not hang), and the server reports the error once. Pinned by
    `test_search_sharing_a_stopped_pool_fails_within_the_bound`.
  - The bound runs from the start of the search over the whole request, as the resident path does. serve_docs
    collects all batches before sending, so consumer time is negligible.
New switch: none.
New concepts and why each is necessary: `REGEX_TIMEOUT_SECONDS` (it replaces `_REGEX_TIMEOUT`, one owner for both
  paths); `_stop_stalled_pool` (the stop half of stop-and-rewarm for the pool; `shutdown_pool` would also stop a
  newer pool created meanwhile).
Tests: new tests/search/test_parallel_search_timeout.py (2 tests). In test_resident_index the patch target was
  renamed `_REGEX_TIMEOUT` -> `REGEX_TIMEOUT_SECONDS`; the old name fails loudly (AttributeError), and was observed to.
  Negative control: with the limit removed, the test hangs, killed by a process-group kill after 30 s
  (run_bounded.py, own session; no orphan workers left).
Crossing: search/index_searcher.py, resident_index.py, test_resident_index.py and the new test are in no active M-item
  (M1 touches index_loader and test_serving_generation; M4 touches index_builder).
