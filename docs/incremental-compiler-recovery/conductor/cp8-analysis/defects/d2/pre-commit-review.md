# Pre-commit review: CP8 D-2 rebased onto D-1 on 5259d3ba1, with the review-d2 fixes

- Base: origin 5259d3ba13e6d1a0ff8ab2eeb74b96af1b1d7f08 + D1r/patch.patch. Worktree S/cp8/deferred/D2r/wt (detached).
  Chain check: a fresh worktree at 5259d3ba1 took D1r then D2r cleanly and matched D2r/wt byte for byte.
- Architecture review: D2/architecture-review.md (single owner of the bound, shared-pool abort accepted),
  plus this addendum. Changes stay inside search.index_searcher, the RETIRED_SYMBOLS entry and tests; no new
  import edge, no new mechanism.
- Review fixes:
  - D2-1 (blocking): `try/finally` around the batch loop; `_settle_outstanding` waits for the batches still
    out until the same deadline and stops the pool if one still runs. It runs on the limit break, on an
    exception, and on GeneratorExit (consumer close). It never raises: the search already has its outcome.
    Limit clamp: implemented as "a limit below 1 starts no batch" in run_parallel_search, not as a clamp in
    SearchRequest.from_qs. Reason: resident_index._wants_results already treats limit <= 0 as "no results";
    a clamp to 1 in from_qs would change that path to return one hit. Both Find paths now agree, and no work
    is started. If the Conductor prefers the from_qs clamp, it is a one-line follow-up.
    Cost: a search that reaches its limit now returns once its other batches answered (at most the bound);
    for ordinary searches the batches run in parallel and finish together.
  - D2-2: get_pool reads and creates under the lock and returns the value read there.
    No deterministic race test (a thread interleaving test would be timing-dependent); the code path is
    a single locked read.
  - D2-3: test_the_deadline_bounds_the_whole_search_not_each_batch and
    test_a_late_timeout_leaves_a_replaced_pool_running (fake pool; kill the reviewer's D1 and D3 mutants).
  - D2-7: `('search.resident_index::_REGEX_TIMEOUT')` in RETIRED_SYMBOLS, qualified (a generic-looking
    private name), floor 63 -> 64. Error text now says "Find search exceeded the search time limit"
    (it is not only regular expressions). The ERROR-traceback rate limit is NOT done: it lives in serve_docs
    (a file M2 and M4 cross), so it is recorded as a note for the lane, not trivial here.
  - D2-5 (fork SIGTERM) and D2-6 (spawn start-up inside the deadline): notes, unchanged.
- G-L check: owner file absent at 13:44:09 (no lock held), so focused runs proceeded.
- Focused: test_parallel_search_timeout, test_resident_index, test_managed_sphinx_ui, tests/architecture:
  83 passed (under run_bounded 240 s). New file alone: 7 passed in 5.9 s. pyflakes clean.
- LN-2 collection: 5259d3ba1 1701; +D-1 1703; +D-2 1710 (+7 in the new file).
- Negative controls (controls.txt): NC-A no settling -> 2 failed (limit=1, closed); NC-B per-batch deadline
  -> 1 failed; NC-C no identity check -> 1 failed; NC-F no limit guard -> 1 failed; NC-E no time limit ->
  HUNG, process group killed after 60 s; NC-G `_REGEX_TIMEOUT` redefined -> architecture failure. Sources
  restored and checked with cmp. No worker processes of mine left (`/bin/ps`; the one spawn_main left is
  6 days old and not mine).
- LN-3: neither sitecustomize patches index_searcher or resident_index names (grep); not triggered.
- §3a retirement audit: commit-message.txt.
