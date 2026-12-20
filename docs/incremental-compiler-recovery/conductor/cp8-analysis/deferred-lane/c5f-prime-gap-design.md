# C5f: PRIME_GAP investigation and measurement design (read-only; base a0e684815)

Status: design only. **No code and no measurement run until M2 and M4 have landed** (both edit `watcher.py`).
Measurement only under `S/cp8/run-locked.sh measure` (load ≤ 2.5), never while a mandatory measure is queued.

## 1. What the constant does today
- `tools/livehtml/watcher.py:67` `PRIME_GAP_SECONDS = 0.25`; `:100` `IDLE_POLL_SECONDS = 1`.
- `run_live` event loop (:1633-1650): the `events.get` timeout is `MAINTENANCE_POLL_SECONDS` while maintenance is
  active, else `PRIME_GAP_SECONDS` when `needs_prime` is non-empty, else `IDLE_POLL_SECONDS`. On a timeout with no
  pending Find, PO or source work, every code in `needs_prime` is primed (`LanguageRenders.prime`, :942-980:
  English-edit renderer, `IncrementalCompiler.prime()`, `PrewarmedRenderer` spawn in the background).
- `needs_prime` is filled only when `self.fast` (`fast = managed and (mihr or BF_LIVEHTML_FAST)`, :1377):
  after `invalidate_warm` (:934), after a compiler fallback (:1079), and after a non-success render (:1197).
- History: LEDGER P94 (english run34) introduced 0.25 s after P93 (run31: with `PAUSE=1` the rounds stayed native
  because re-priming waited for a whole idle second). P94 result: en through MIHR every round, 1.28–1.59 s (was
  native, 2.5 s); vi 2.85–3.14 s, fr 3.03–3.32 s (were 4.8–5.1 s). The watcher comment (:1633-1638) says the gap
  stays "until it is measured (C5, owner decision Q5)". Plan §5 C5f / §6 risk 7: decide by measurement only.
- Interaction with M4: `fast` currently also covers `BF_LIVEHTML_FAST` without MIHR. M4 retires FAST, so after M4
  `needs_prime` exists only under MIHR. **The design must be re-read against the post-M4 `watcher.py`** (the
  conditions at :934, :1079 and :1197 may change), before any run.

## 2. Hypotheses
- H0 (keep): with the gap at 1 s, saves 0.3–1.0 s apart find the renderers cold more often, so more native
  fallbacks and longer edit-to-visible latency (the P93 finding).
- H1 (retire): since C4d the prime no longer reads sources, so the cost the gap was introduced against may be gone,
  and a 1 s idle poll is no worse.

## 3. Method (plan §5 C5f; interleaved A/B, same lane as P93/P94)
- Variants, each a disposable detached worktree of the same post-M2/M4 commit:
  - **A (base):** unchanged, gap 0.25 s.
  - **B (retired):** `needs_prime` waits `IDLE_POLL_SECONDS` (only the constant's use changes, in the measurement
    worktree, never in a commit).
- Lane: the Reduced Manual English lane of `reviewer-pack/scripts/run-english.sh` (en, vi, fr; MIHR; `NONAUTH=1`;
  `ENGLISH=1`), driven by `tests/conductor/english_edit.py`.
  - A private copy of the script points `R` at the variant worktree and `T` at a **disposable clone** of the Reduced
    Manual test checkout under `S/cp8/deferred/c5f/`. This avoids the shared `blender-manual-test` that other lanes
    use and keeps the variants' `tools/` apart.
  - Evidence goes under `S/cp8/deferred/c5f/runs/`, never `~/Downloads/BLENDER-*`.
- Save intervals (`--pause`): 0.3, 0.5 and 1.0 s, plus 3.0 s as the idle control, where both variants should be
  equal. `--rounds 6` per cell, as in P94.
- Order: interleaved ABBA per interval (A, B, B, A), so drift and thermal load cancel. Each run goes through
  `run-locked.sh measure`, and the uptime before and after is recorded.
- G-L check before each run: `read -r P MODE _ < S/cp8/suite.lock.d/owner`; wait if another `measure` holds it.

## 4. Metrics (from `english-edit.json` and the logs, per round and language)
| Owner condition | Metric | Source |
|---|---|---|
| Rendering eligibility | rounds published through MIHR / warm renderer vs native: `published` (`MIHR English edit published <lang>`), `native_snapshots`, `sphinx_runs`, "prewarmed renderer fallback" and "no captured source" lines | english_edit.py row fields; watcher log |
| Correctness | final page, `searchindex.js` and `searchindex.pkl.gz` equal to the native reference (en/vi/fr `*-final.log` all OK); `rst-status`, `po-final`, `repeat-po-kept` OK; the after-build reads nothing | run-english.sh checks |
| Edit latency | `visible_ms` per language: median and max per cell; `find_ms` | english_edit.py |

## 5. Decision rule (fixed before running)
Retire the constant only if **all** hold, at every interval 0.3/0.5/1.0:
1. Correctness: every check is OK in both variants.
2. Eligibility: B's native or fallback count ≤ A's, summed per language and interval.
3. Latency: B's median `visible_ms` per language ≤ A's median + max(5 %, A's paired spread). Paired by ABBA
   position.
Otherwise **keep** the constant, record the measurement in the C5f record and LEDGER, and update the comment at
:1633-1638 to cite it. If the load gate fails, or a cell is unreadable, the cell is rerun. It is never dropped
silently.

## 6. Cost and crossing
- About 4 intervals × 4 runs × (warm build + 6 rounds + after-build) ≈ 16 runs at a few minutes each: long. All of
  it runs under `measure`, so it serialises with mandatory measurements and never runs before M2 and M4.
- The module split (moving `LanguageRenders`, the aliases, `ServeOption`, the startup-order tests) is a separate
  step after the PRIME_GAP decision. It also waits for M2 and M4, and for M1/M3 since they touch the same files.
