# Defects found during CP8 closure (owner 13:03 rule: fixed immediately, reported under M4)

## D-1: a stale `sphinx.mo` under the fuzzy setting (correctness)
- **Commit:** a074575c4bb9f9ac001183114cb6b59b1224cbf9.
- **Defect:** `sphinx_ui._prepare` reused the compiled interface catalogue whenever its mtime was newer than the source. Changing `gettext_allow_fuzzy_translations` therefore kept the stale catalogue, and `managed_ui_fingerprint` fingerprinted the stale bytes.
- **Fix:** the catalogue is always compiled, and the file is replaced only when the bytes differ. The helper `_source_changed_ns` is retired, and the RETIRED floor goes to 63.
- **Gate tests:**
  - a fuzzy toggle changes both the MO and the fingerprint;
  - identical bytes keep the inode and mtime;
  - negative control: with the mtime reuse put back, the toggle test fails.
- **Evidence:** `d1/`.
  - Exact-commit run: 1703 = 1701 + 2 skipped, 0 uncommitted paths.
  - Independent review: ACCEPT (`audits/review-cp8-d1.md`).
  - Cost: about 0.32 ms per compile. This figure is indicative only.

## D-2: unbounded non-resident Find regex, a remote DoS under `serve_docs --host` (security)
- **Commit:** 610e9a8a1afe66990d461aa400097eb5fe94e9a0.
- **Defect:** `index_searcher.run_parallel_search` ran user regexes in the shared pool with no time limit. Under round-1 review, a `limit=1` early break also abandoned catastrophic batches.
- **Fix:** a cumulative 3 s deadline (`REGEX_TIMEOUT_SECONDS`, one owner, which `resident_index` imports).
  - A stalled pool is stopped, under an identity check, and rewarmed on the next search.
  - A `try/finally` settles the outstanding batches against the same deadline on limit, error or close.
  - A limit below 1 starts no batch.
  - `_REGEX_TIMEOUT` is retired, and the floor goes to 64.
- **Evidence:** `d2/`.
  - Exact-commit run: 1710 = 1708 + 2 skipped, 0 uncommitted paths.
  - Independent review, round 1: accepted with fixes (D2-1 blocking: the limit bypass).
  - Round 2: ACCEPT. The reviewer's probe: `limit=1` returns in 1.01 s, the pool is replaced, and 0 of 8 workers are busy afterwards.
  - Reviews: `audits/review-cp8-d2.md` and `review-cp8-d2-r2.md`.
  - Notes D2-N1..N3 are in DEFERRED-MAINTENANCE.md.
