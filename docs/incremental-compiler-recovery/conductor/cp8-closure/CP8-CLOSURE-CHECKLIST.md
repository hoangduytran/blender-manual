# CP8 closure checklist

Owner scope freeze 13:03; origin `32135210a`, 2026-12-20. Working copy, refreshed as items close.

This list is finite. CP8 closes when every **mandatory** row has its acceptance evidence. Each **deferred** row goes to the deferred maintenance ledger and is not scheduled as CP8 work. Existing evidence is reused where its inputs have not changed.

## 1. Completed (published, independently reviewed, exact-commit qualified)

| Area | Items | Evidence |
|---|---|---|
| C1–C4 | dead experiments, switch retirements (4 lanes), C3f paragraph-table retirement, C4 adaptive rendering + C4p | LEDGER up to P13x |
| C5 consolidation | C5a, C5b, C5e-1 (14-module cycle), C5h-0, C5h (single stage-and-publish owner), C5k, L3, L3b, L3c-1/2/3, L4, L5, PE-1, R66-1, filesystem inventory (P133) | LEDGER P132–P159, `cp8-analysis/c5/*`, `audits/review-cp8-*` |
| Logging (owner 03:06) | L2, L3a–L3g, F2, LOG-CHK (check i enforcement) | P140–P158 |
| Process | serialised FIFO test lock, load gates, uncommitted-path record (R74–R78) | `c5-infra/`, §Q |
| Closed findings | R71-1, R74-1, R75-1..5, R76-1, R78-2, C5h D3, shared_assets follow-up, D1/D2, L4-1, check-i N1/N2 | auditor classification 13:05 |

Tests at origin: 1694 collected, 1692 passed, 2 skipped. Floors: RETIRED_SYMBOLS 61, RENAMES 21.

## 2. Remaining mandatory items

| # | Item | Status | Blocking dependency | Acceptance evidence required | Est. effort* |
|---|---|---|---|---|---|
| M1 | **C5e-2**: last 3 layering exceptions; `fragments` move; protocol owner `common/serving_control` | ✓ DONE 11de7ad55 (P160): review accept-after-fixes, exact 1698 = 1696 + 2 | none | review accepted; exact-commit suite; `LAYER_BASELINE` 0; `index_loader` shown outside conf's closure | 0.5 h |
| M2 | **F1** clean LiveHTML shutdown + **RC-1** (server outliving watcher) | ✓ DONE 52b5efd91 (P168): review r3 ACCEPT, exact 1798 = 1796 + 2 | none | R81-1: reuse the lat2/lat3 pairs (load 2.27–2.47), discard the 5.12 cell, and rerun only if R82-2 changes the shutdown path, R81-2 restart checks, R82-1 stuck-child cells or a recorded reason with test T3, R82-2 rc −2 explained or limitation L7; 16-cell matrix; RC-1 test plus negative control; independent review; exact suite; matrix evidence in a separate docs commit | 3–4 h |
| M3 | **C5d** compiler knot: the last runtime 2-SCC, and the feedback edge `pending_invalidations → compiler_receipt` | ✓ DONE 18e50140a (P165): review ACCEPT, exact 1750 = 1748 + 2; CYCLE_EDGES 0, FEEDBACK 0 | after M1 (import lines) | cycle catalogue empty; lock-order and recovery tests (stale ticket, crash before `durable_json`, old receipts load); independent review; exact suite | 3–4 h |
| M4 | **C5c + C5g2**, owner-approved 15:04 Q1: retire `BF_LIVEHTML_FAST` with its warm-native writer and background Find (~750 lines); fold SYNC_FIND/DOM/INCREMENTAL_RECOVERY into `BF_LIVEHTML_MIHR`; retire STAGE5D/6 and PARTITION; resolve the mode once | ✓ DONE M4-a ef521cb22 (P169), M4-b fe364f92b (P173): reviews ACCEPT; exact 1796 = 1794 + 2; Q1-Q5 pass | after M1 and M3 (shared readers) | switch count lowered; three supported modes qualified live on the Reduced Manual (static, LiveHTML native, LiveHTML MIHR); retirement assessment; independent review; exact suite | 6–8 h |
| M5 | **RC-2 / RC-3**: source of abandoned socket directories in test checkouts | fix DONE 9996d1818 (P161, review ACCEPT, exact 1701); legacy folders quarantined reversibly (205, restore verified; P164) | none | the writer is found and fixed with a test; any leftovers handled only by the 04:05 reversible quarantine, with the inactive window verified before and after | 1–2 h |
| M6 | **RC-6** | ✓ DONE f00c82f4d (P166): review r3 ACCEPT, exact 1759 = 1757 + 2 | none | Skip 1 (`test_mihr_english_translated.py:235`, re-wrap × index) is structurally not applicable: a re-wrap leaves the index unchanged, so there is no kill point. It cannot be enabled; this is recorded. Skip 2 (`test_incremental_matrix.py`) runs `make html-direct` on this repository's own `manual/` (a Full Manual English build that edits an original RST), so it is **not authorized** here. Owner 13:07 APPROVED adapting it to a disposable Reduced Manual clone. Its assertions are kept, coverage differences are documented, it is never presented as Full Manual, and no original RST or PO file is touched. | 1 h |
| M7 | **RC-5 / LG-1** logging end-to-end latency | **stopped, blocked by machine load (P175): too few valid pairs for a result (descriptive medians −5 to +5 ms); owner decision needed** | after M4 (M4 changes the LiveHTML hot path; auditor 13:10) | interleaved base-vs-head pairs under `run-locked.sh measure`, load ≤ 2.5 | 1–2 h |
| M8 | **FS-5 / FS-6** | ✓ CLOSED by the auditor at 13:10 on the P133 evidence | none | FS-5: owner of `.stage7-search-sections.lock` is `search.heading_cache.build_live_sections` (`filesystem-inventory.md` row 14, lock = `cache_path.with_suffix('.lock')`). FS-6: committed read-only listing `inventory/mihr-git-inventory.md` (P133). Ask the auditor to close both on that evidence. Re-verify the inventory at acceptance. | 0.2 h |
| M9 | **RC-4** | met since 10:42 | — | every exact record shows HEAD, 0 uncommitted paths and load; confirmed at S2 | 0 |
| M10 | **C5z / docs reconciliation**: graph report after C5; C5j private-API exceptions (link to the deferred lane's list, not a second copy); reconcile `CODE-CONSOLIDATION-REPORT.md`, the architecture description and the LEDGER; historical evidence kept | **done: 38352eb0b (P174)** | M1–M4 | reconciled docs commit; auditor check | 2–3 h |
| M11 | **S2: combined CP8 qualification and standards audit** | not started | M1–M10 | all mechanisms together on the Reduced Manual (three modes, Git on/off, interruption and recovery, concurrent languages); independent standards audit; RC-1..RC-6 closed; known limitations recorded (LOG-CHK N4) | 4–6 h |

\* Agent working time, given as estimates only. Serialised suite and lock waits are extra, at about 4 min per exact suite.

**Mandatory total: about 21–31 hours of engineering time**, then CP6 Find JSON (S3).

## 3. Deferred: APPROVED by the owner at 13:07, with conditions (see DEFERRED-MAINTENANCE.md)

These are previously planned C5/C6 items. Under the scope freeze they are discretionary restructuring or cosmetic work, and they do not affect correctness, durability, recovery or an acceptance requirement. They are in the deferred ledger. C5g2 stays mandatory (M4), and C5j's private-API exceptions are documented in M10.

| Item | Why deferral is safe |
|---|---|
| C5f: move `LanguageRenders` out of the watcher; `PRIME_GAP` measurement; startup-order tests | Module split only. Startup ordering is already covered by the F1 matrix and the live rows. |
| C5g: `prewarmed_sphinx` P1–P12 consolidation | Duplicate reduction. C5g2 (in M4) already removes the warm-native writer. |
| C5i: declaration overhead, single-file enums, `getattr` patterns | Cosmetic. The `debug_log` part is already done in logging. |
| C5j: `incremental_compiler` ↔ `smart_mo_compile` private names | The largest unknown, and API tidying only. |
| C6: test-helper consolidation and separation of benchmarks and diagnostics | Test hygiene. RET-5 stays in the ledger. |

## 4. Deferred maintenance ledger (non-blocking)

R81-3, R81-4, R82-3, R78-1, R78-3, LOG-CHK N4 (known limitation, stated at S2), F2-2, C5e-2-F1 (`MAX_PROOF_BYTES` untested, predates C5e-2), L3c-3 N2/N4, C5h N4/N5, L3g N1/N2, L3e S-4..S-6, RET-5, the `document_removals` print, R84-1 (the `.stage7-search-sections.json` name is defined twice: heading_cache and warm_start), and the items in section 3 if they are confirmed. Committed as `docs/incremental-compiler-recovery/conductor/DEFERRED-MAINTENANCE.md`.

## 5. After CP8

S3 CP6 Find JSON → S4 integration and performance → S5 CP9. The Full Manual run, cutover and integration into main each need the owner's explicit approval.


## Defect fixes found during closure (reported under M4, owner 13:03 rule)
- D-1: stale `sphinx.mo` under the fuzzy setting (correctness): ✓ a074575c4 (P162).
- D-2: unbounded non-resident Find regex, a remote DoS under `--host` (security): ✓ 610e9a8a1 (P163).
