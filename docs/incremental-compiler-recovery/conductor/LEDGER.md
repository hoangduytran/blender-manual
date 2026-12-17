# Completion ledger — new_make_for_all_languages

Living traceability ledger for every requirement in the master design (revision 2.1 package, `tests/project_files/new_make_for_all_languages_revision_2.1/new_make_for_all_languages.md`). Update after every checkpoint.

**Baseline of this ledger:** `d43b97570` (`codex/mihr-authoritative-qualification`), reconciled 2026-12-16 by Conductor. Integrated checkout `feature/new_make_for_foreign_languages` is at `b4c5e16e6` (ancestor of `d43b97570`; 61 local commits not on `origin`). Draft PRs #1 (`codex/mihr-durable` → feature), #2, #3 open and untouched.

## Status vocabulary

| Code | Meaning |
| --- | --- |
| VERIFIED | Implemented and independently verified (by Conductor or reproducible retained evidence) |
| UNDERQUALIFIED | Implemented, qualification insufficient for the requirement as written |
| ISOLATED | Implemented only on an isolated branch/worktree, not integrated |
| PROTOTYPE | Prototype or experiment only |
| PARTIAL | Partially implemented |
| MISSING | Not implemented |
| DECISION | Blocked or awaiting explicit user decision |

## Independent verification performed by Conductor (2026-12-16)

| Check | Result | Evidence |
| --- | --- | --- |
| Regression suite at `d43b97570`, clean worktree, `PYTHONPATH=tools:build_files/extensions`, `pytest -n 6` | 560 passed, 1 skipped, 30 subtests, 79 s — matches the reported 560/30 | `evidence/regression-d43b97570-pythonpath.log` (Conductor scratch, copied to package) |
| Same suite without `PYTHONPATH` | 10 failed, 88 errors (`ModuleNotFoundError: translations` in Sphinx subprocesses) | The documented bare `python -m pytest -q tests` command is **not** self-sufficient. Fix item L-OPS-1 |
| Raw evidence presence | `matched-results.json` (4.57 MB), `regressions.log` (560 passed / 1 skipped), `verification.json` (640 saves, 64 cells, sync PASS, restoration PASS, 0 eligible reloads, rollback vi 15.43 s / fr 15.01 s) | `~/Downloads/BLENDER-MIHR-QUAL.91KDOr/` |
| Git ancestry | `d43b97570` = `b4c5e16e6` + 19 commits (`9a25386fe`…`d43b97570`); fast-forwardable | `git log feature..codex/mihr-authoritative-qualification` |
| Installed toolchain | Python 3.14.10 (pyenv_3140), Sphinx 9.1.0, Babel 2.18.0+blender.3 (patched), Furo 2025.12.19, Playwright importable | |

Note: one `sudo: a password is required` line appeared in the suite output without failing any test. Root cause: the shell profile aliases `sleep` to `sudo pmset sleepnow` (L-OPS-2).

## A. Objectives (§1)

| ID | Requirement | Status | Implementation / evidence | Remaining work |
| --- | --- | --- | --- | --- |
| O1 | Single-message save → correct HTTP median and P95 < 1 s per language | VERIFIED (qualified paths) / UNDERQUALIFIED (broad) | Historical scoped native vi 0.364/0.995 s, fr 0.319/0.926 s (50 saves). MIHR single message ≈110–127 ms median (`environment-git-final-qualification.md`) | ≥100 representative single-message saves per language across eligible **and** native-fallback edits (plan gate) |
| O1s | Eligible MIHR stretch: median < 150 ms, P95 < 250 ms | PARTIAL | 1–10 message concentrated cells ≈108–136 ms median; 10-sample cells cannot establish P95; distributed 5+ owners ≈250–480 ms | Larger cohort; multi-owner latency reduction |
| O2 | Cost proportional to change; no idle polling | PARTIAL | Scoped compiler, tracked documents, read audits (`tests/manual_read_audit`) | Idle loop wakes each 1 s (no FS I/O claimed, not asserted); zero-idle-read assertion missing (F-IDLE) |
| O3 | One shared physical resource collection, overrides, one watcher | VERIFIED (unit + native historical) | `tools/resources/*`, `tools/livehtml/watcher.py` | `locale/<lang>/images` vs `_images` spelling split (R-6) |
| O4 | HTML + Find visible together; separate durable/QA acks | VERIFIED (qualified MIHR + native-replace path) | `livehtml/serving.py` `ServingState`, `tests/search/test_serving_generation.py`; 640 matched saves | Native-fallback and lifecycle routes under the 10 ms tolerance not yet measured at scale |
| O5 | All languages same architecture, English renderable | UNDERQUALIFIED | en/vi/fr exercised; MIHR measured only vi/fr | English source-RST MIHR is out of scope by design; verify other configured locales present in `locale/` |
| O6 | Selection/Page/All, adaptive fragment/subtree/document, DOM patch | PARTIAL | Grouped + multi-doc paragraph MIHR ≤50 records/≤12 docs; DOM patch for plain paragraphs | No subtree route, no adaptive selector, plain paragraphs only (§9 below) |
| O7 | Find on actual text, no stemming, no new DB; preserve offline | PARTIAL | Resident Find present; native stemmer index still produced and patched per save | Stemmer retirement for managed LiveHTML (E-1…E-6) |
| O8 | REPEAT QA independent of browser; pills JS only | PARTIAL | `repeatable_builder.py`, `reading_hints.js` | External ZIP exporter not located/verified (G-1) |
| O9 | Preserve production source, caches, rollback | VERIFIED (process) | Rollback refs `codex/mihr-r19/r20/r21-local-rollback`, `codex/mihr-stable-rollback` | Keep |

## B. Entrypoints, configuration, layout (§3–§4)

| ID | Requirement | Status | Implementation | Remaining |
| --- | --- | --- | --- | --- |
| C1 | One config resolution, distinct fingerprints | VERIFIED (unit) | `tools/common/build_config.py` `MultiLanguageBuildConfig` | MIHR flags bypass the resolver (`os.environ.get` in `common/constants.py`); Git flags use it. Consolidate (C-3) |
| C2 | `make` interface ≡ launcher | UNDERQUALIFIED | `Makefile`, `tools/launcher.py` | Windows not run; documented as macOS-only for managed |
| C3 | Root ownership marker, locks, refuse traversal | VERIFIED (unit) | `resources/managed_command.py`, `test_managed_command.py`, traversal tests | Document lock order (§4 asks) |
| C4 | Legacy `build/` intact | VERIFIED (process) | | |

## C. Resources (§5)

| ID | Requirement | Status | Implementation / tests | Remaining |
| --- | --- | --- | --- | --- |
| R1 | English canonical producer; shared physical assets; foreign symlinks | VERIFIED | `resources/sphinx_static_assets.py`, `prepared_tree.py`; `tests/assets/test_shared_assets.py`, `tests/resources/*` | |
| R2 | Same-geometry image edit: no Sphinx, reload token | VERIFIED (unit + native) | `watcher.py` `refresh_shared_images`; `test_shared_modify_same_geometry_and_static`; `manual_shared_acceptance.py resources` | |
| R3 | Geometry edit → actual image users only | VERIFIED (unit), UNDERQUALIFIED (native) | `image_delta`, `affected_documents`; `test_shared_add_remove_rename_and_dimensions` | Native multi-language geometry case with shared vs overridden consumers |
| R4 | Locale override add/edit/remove affects owner only | VERIFIED | `test_override_lifecycle_only_one_link_and_no_build_same_size` | |
| R5 | CSS/JS → resource publish + browser refresh, no HTML | PARTIAL | token/marker unit tests, ETag `test_asset_revalidation_changes_after_replacement` | Browser-level refresh test missing (F-RES-1) |
| R6 | Override spelling: one of `images` / `_images` | PARTIAL | Watcher routes both; `resources/images.py:118` enumerates only `_images` | Reconcile code + docs (F-RES-2) |
| R7 | Mixed resource + document events in one batch | UNDERQUALIFIED | `test_simultaneous_and_po_only`; native CSS+PO batch in browser acceptance | Native mixed resource + RST batch |
| R8 | Generated per-language assets not overwritten through links | VERIFIED (unit) | `generated_assets.py`, `sphinx_static_guard.py` | |

## D. Events and lifecycle (§6, §6.1, §14)

| ID | Requirement | Status | Implementation / tests | Remaining |
| --- | --- | --- | --- | --- |
| L1 | One watcher; coalescing preserves Added/Deleted/Modified | VERIFIED | `watcher.EventStream`, `test_watcher_coalesces_edits_without_losing_structural_events` | |
| L2 | RST create / modify / delete / rename / dir rename | VERIFIED (native script) / PARTIAL (unit) | `source_inventory.py`, `document_removals.py`, `tracked_documents.py`; `manual_livehtml_lifecycle.py`, `manual_removal_matrix.py` | No unit test for `tracked_documents.py`; single-file rename unit test missing (F-LC-1) |
| L3 | Include ownership changes (add/remove `.. include::`) | PARTIAL | Edits to existing owners covered (`test_included_fragment_updates_only_owning_documents`) | Ownership-change tests (F-LC-2) |
| L4 | RR / PR / RR+PR semantics, 404 + Find retirement in one generation | VERIFIED (native-replace path) / PARTIAL (watcher removal) | `test_native_replace_retires_html_route_and_find_hit_together`; lifecycle script | Watcher-driven removal same-generation unit test (F-LC-3) |
| L5 | Overflow / lost trust → conservative reconciliation | PARTIAL | `MAX_PENDING_PATHS` raises "restart to reconcile" | OS-overflow simulation; offline RST/image/dir edits (only PO tested) (F-REC-1) |
| L6 | Strict idle: no scans/reads/writes | PARTIAL | Idle unit test asserts CPU < 0.5 s; native idle diff checks | Assert zero reads/stat/enumeration with read-audit; cover idle `prime()` (F-IDLE) |

## E. Translation compilation (§7)

| ID | Requirement | Status | Implementation / tests | Remaining |
| --- | --- | --- | --- | --- |
| T1 | Exact gettext identity incl. context, plurals | VERIFIED | `common/semantic_identity.py`; `test_contextual_rapid_saves_retain_latest_generation`, `test_plural_update_preserves_gettext_identity_and_flags` | |
| T2 | Guarded PO delta, fall back on structural/ambiguous | VERIFIED | `po_delta.CatalogueState` | |
| T3 | Formatting-only rewrite → zero MO/HTML | VERIFIED (unit) | `test_full_catalogue_rewrap_remains_native_and_exact`; receipt zero-pending path | Native editor "All" rewrite measurement (E-OPS) |
| T4 | Fuzzy / empty transitions | VERIFIED (fall back to conventional compiler + native render) | `effective_translation`; `test_empty_fuzzy_and_structural_translations_use_native_rendering` | Incremental handling of fuzzy/empty transitions (performance only) |
| T5 | Durable receipt / pending invalidations single owner | VERIFIED | `compiler_receipt.py`, `pending_invalidations.py` | |

## F. Rendering and MIHR (§8–§10)

| ID | Requirement | Status | Implementation / tests | Remaining |
| --- | --- | --- | --- | --- |
| M1 | Prewarmed native renderer, page proof | VERIFIED | `prewarmed_sphinx.py` | |
| M2 | Plain standalone paragraph fragment | VERIFIED | `mihr_paragraph_group.is_plain_paragraph/is_sentence`, `mihr_authoritative.reconcile_fragment` | `is_sentence` excludes most real sentences with `,;:()'"-/` etc. — eligibility far narrower than "independent paragraphs" (M-ELIG-0) |
| M3 | Inline emphasis/literal, abbr/kbd, external link, unchanged-target xref, custom inline role | MISSING | Rejected by shape check (`len(node)==1 and Text`) and `_PARAGRAPH` regex | Design §9 table: "fragment after native parity" (M-ELIG-1) |
| M4 | Definition-list term (no glossary/classifier) | MISSING | parent must be section/document | M-ELIG-2 |
| M5 | Image alt with unchanged URI/geometry | MISSING | | M-ELIG-3 |
| M6 | Flat bullet list → enclosing native subtree | MISSING | no subtree route | M-SUBTREE |
| M7 | Paragraphs inside admonitions/list items (safe enclosing subtrees) | MISSING | parent check rejects | M-ELIG-4 |
| M8 | Context/plural messages in MIHR | MISSING (by design: fallback until Sphinx lookup parity) | `\x00` prefix fails `is_sentence` | M-ELIG-5 |
| M9 | Adaptive selector (fragment / subtree / document), no trial of all routes | MISSING | | M-SELECT |
| M10 | Grouped ≤50 records, ≤12 docs, 256 occurrences, 48,000 chars | VERIFIED (50 bound), UNDERQUALIFIED (12/256/48k bounds untested) | `MAX_CHANGES`, `MAX_MIHR_DOCUMENTS`, `MAX_PARAGRAPHS`, `MAX_BASELINE_CHARACTERS` | Bound tests (M-BOUNDS) |
| M11 | Occurrence index reusable beyond prior native render | PARTIAL | Tables acquired only from a prior native render (`native_occurrences`), stored in receipt `mihr_fragment_base` | Index for broader scopes; cold/warm footprint |
| M12 | RST paragraph-only edits via MIHR | MISSING (design: future, requires structural diff) | Source edits always native | Keep native; low priority |
| M13 | Multi-page publication behind one serving switch | VERIFIED | `mihr_multi_render.reconcile_generation`, `ServingState` | |
| M14 | Durable ack separate from serving | VERIFIED | receipt ticket; fault tests | |

## G. Persistence (Git vs pickle) (§10, qualification baseline)

| ID | Requirement | Status | Implementation / tests | Remaining |
| --- | --- | --- | --- | --- |
| P1 | Native pickle remains default | VERIFIED | Git flags default False (`build_config.py:615-616`); `test_environment_git.py::test_git_persistence_is_off_unless_explicitly_requested` (one-shot and live, unset or 0) | |
| P2 | Exact receipt-SHA recovery, replace refs ignored | ISOLATED (on `d43b97570`) | `environment_git.py`, `environment_authority.py`; `GIT_NO_REPLACE_OBJECTS=1`; 49 fault cases | |
| P3 | Damaged history retained; fresh native fallback | ISOLATED | `test_torn_pinned_storage_refuses_a_stale_pickle_and_reanchors` | No garbage/truncated `environment.pickle` test (F-REC-2) |
| P4 | Retention / maintenance bounded | VERIFIED on the soak's real stores (CP-2); window still a DECISION | `EnvironmentGit.retain` at LiveHTML startup: newest 64 receipt pins by generation, the live receipt pin and HEAD; older pin refs deleted; `git repack -a -d` into one pack; damaged copies counted, never deleted; since `6506b7183` also removes Git's temporary pack files (`tmp_*`) under the store lock. Unit: `test_environment_git_retention.py` (8, incl. SIGKILL after ref delete, before and after repack, temporary-file removal: fails before the fix). Soak restart: vi 259 packs / 223 pins → 1 pack / 64 pins, fr 257 / 224 → 1 / 64, 0 damaged copies, last pre-restart pins `ae2ed90…` (vi) and `7be81fc…` (fr) still retained exactly. `maintenance_interrupt.py` on copies of those stores (keep 16): 8 SIGKILLs at 20/50/80/95 % of a reference retention (4 during repack): fsck clean, exact pin, `verify_authoritative` and recovered `all_docs` identical to the reference after every kill and after completion. **Defect found and fixed:** a kill during repack left `tmp_pack_*` of 3–35 MB that no later retention removed (before fix: final store 70.7 MB vs 35.4 MB reference); after the fix every completed store equals the reference size with 0 temporary files | Window (64) and damaged-copy retention are user decisions |
| P5 | Long-run storage growth, CPU, memory, logical bytes | VERIFIED for one 240-round session (CP-2); longer sessions not measured | Soak attempt 6 at `ce4178f38` (soak checkout; retention fix not in it): 240 rounds (192 concurrent vi+fr, 48 single), 432 measured saves, **0 native fallbacks**, 4 excluded warm-up rounds (first save native by design). Private store grew to 33.8 MB (vi) / 26.7 MB (fr) packed; per-save pins share most objects (dropping 48 of 64 pins did not shrink the pack). Worker queue: n = 440, median 0.49 ms, max 0.92 ms. Two 180 s idle windows: 0 log bytes, 0 batches. Process samples every 5 s (`samples.jsonl`, LiveHTML process group, 137 samples over the 694 s of measured rounds): RSS first 1.78 GB, peak 1.97 GB, last 1.30 GB (first-quarter median 1.83 GB, last-quarter 1.59 GB: no growth); CPU 35.6 s over 694 s; private parent (all three stores, before retention) 171.4 → 175.1 MB, 205 → 1,486 files; OS-reported bytes written by the group 8.7 GB (about 20 MB per save; per-process rusage counters, not device I/O). Idle windows: 0.5 s CPU, 0 bytes written, RSS flat. Evidence `~/Downloads/BLENDER-CONDUCTOR-SOAK.dp2XGt/` (attempt 6: `summary.json`, `rounds.jsonl`, `samples.jsonl`, `maintenance.out`) | A multi-hour session |
| P6 | Physical power loss / APFS journal replay | MISSING (unverifiable in software alone) | Simulated storage-loss model only | Declare as open limitation or schedule hardware test (DECISION) |
| P7 | Activation of Git persistence | DECISION | Opt-in only | User authorizes separately |
| P8 | Integration of `d43b97570` into the feature branch | VERIFIED (CP-1) | Fast-forwarded on user instruction; feature branch at `f50ba2ae6`, pushed for review. Suite 601 passed, 1 skipped, 30 subtests; 49/49 fault cases | Upgrade/rollback rehearsal `daae19dc9` ↔ `f50ba2ae6`: 0 out-of-date documents both ways ([CHECKPOINT-1](CHECKPOINT-1.md)) |
| P9 | Native-plus-Git mirror mode (`ENVIRONMENT_GIT` without `AUTHORITATIVE`) | DECISION | Reachable but never read back; re-stores a full `baseline.pickle` after each native render whose stamp changed; errors swallowed (`mihr_multi_render.py:329-338`) | Retire or restrict to the benchmark |
| P10 | Authoritative startup bootstrap fails loudly | VERIFIED (unit, CP-2) | `environment_authority.report_bootstrap_failure`: authoritative start raises `EnvironmentGitStartupError` with the native-recovery remedy; later failures `ERROR:` and mirror mode `WARNING:` on stderr. `test_environment_git_startup.py` (4) | Full Manual startup with damaged store (soak lane) |
| P11 | Cross-version caches | VERIFIED (rehearsal CP-1) | Upgrade `daae19dc9`→`f50ba2ae6` and rollback both loaded the other revision's environment pickles with 0 out-of-date documents; each revision writes and reads its own build-config snapshot (children inherit the same-version snapshot). Decision: no schema bump — a bump would make old and new refuse each other's snapshots without benefit, and silently ignoring unknown keys could drop flags such as `environment_git` | Repeat rehearsal at each checkpoint (`tests/conductor/upgrade_rollback_rehearsal.sh`) |
| P12 | Default-off guarantee (no Git, no guard, legacy sidebar, GC freeze only in fork children) | VERIFIED (code review + rehearsal CP-1: no Git repo or guard created with flags off) | Exception by design: a root whose receipt carries a pin runs native recovery through `git` with flags off (`render_acknowledgement.py:31`) | Git-disabled native recovery on Full Manual at `f50ba2ae6`: PASS 15.24 s, pages/doctrees untouched, pin and guard cleared ([CHECKPOINT-1](CHECKPOINT-1.md)) |
| P13 | Soak attempts 2–5 rendered every save natively | **Withdrawn — soak driver defect, not a product defect** (CP-2, 17 Dec) | First recorded as a configuration mismatch under authoritative Git. Instrumenting `reconcile_generation` in the disposable soak checkout showed the real cause: the soak's warm-up rounds wrote markers such as `soak -1.`, and `-` is outside MIHR's plain-sentence class (`is_sentence`), so `_changes()` returned None and every save was correctly routed native. The "configuration has changed" Sphinx message also appears in the benchmark lanes that run MIHR and is not a cause. Fixed in the soak driver (warm-up markers are digits only). Attempt 5 found two more driver mistakes the same way: rotating pages made every edit a first save of an uncovered page (native by design: the baseline covers the documents of the last native render), and the French page first chosen was not in the French baseline; the soak now edits rotating messages of `modeling/geometry_nodes/performance` in both languages. The first save after a one-shot re-anchoring build is native as expected (baseline not current) | — |
| P14 | Restart after MIHR saves | VERIFIED behaviour (CP-2), cost noted | MIHR saves do not update the startup TRANSLATION fingerprint (PO mtime), so the next LiveHTML start re-verifies vi and fr with native Sphinx (0 documents out of date) and re-anchors the Git store to a new native baseline commit; the receipt then carries no pin until the next save. Startup 70.6 s after the 240-round soak (includes retention of 259 packs) vs 23 s after a 4-save run. Served pages identical before and after restart except the DOM script's per-process generation id and reload token (`debug-6/page-*-restart.html`) | Decide whether startup should accept a MIHR-advanced catalogue without native verification |
| P15 | Git-disabled rollback of a Git-used root | VERIFIED (CP-2, Full Manual soak root) | One-shot build with Git flags off: `Managed build verified; build stages skipped` (0.6 s), pins and guards cleared, nothing pending. Then LiveHTML with Git off: starts in 4.6 s, first save native (5.9 s, baseline), second MIHR 486 ms, no pin, no Git mention in the log, private store byte- and mtime-identical (`debug-7/summary.json`) | |
| P16 | Acknowledgement drift within one LiveHTML session | **OPEN** (CP-2, 1-hour soak) | French concurrent ack median 856 → 976 ms first vs last quarter (+14 %), plateau after ~800 rounds; Vietnamese 514 → 562 ms. Worker wait for its child +47 ms; per-save Git commit 161 → 211 ms as one pack per save accumulates (2,172 packs, retention only at startup). Not yet a complete explanation of the French increase. Also: 2 of 2,168 queue waits above 1 ms (2.0, 4.7 ms). Evidence `~/Downloads/BLENDER-CONDUCTOR-SOAK.22sILT/drift-by-200.md` | Isolate on the Reduced Manual: Git vs pickle, fresh vs long-running worker, before/after retention and restart |

## H. Browser and Find (§11–§12.1)

| ID | Requirement | Status | Implementation / tests | Remaining |
| --- | --- | --- | --- | --- |
| B1 | Generation-validated DOM patch, reload fallback | VERIFIED (plain paragraphs) | `live_dom.js`, `live_dom_worker.js`, `livehtml/fragments.py`, `browser_http.py` | Patch kinds for new MIHR scopes |
| B2 | SharedWorker SSE, direct and polling fallbacks | VERIFIED | browser acceptance rev 2.0 | |
| B3 | Preserve focus, selection, scroll, sidebar, REPEAT | VERIFIED (Chrome, Firefox, WebKit, Safari small fixture) | rev 2.0 acceptance | Re-verify after new patch kinds |
| B4 | Find retry after dropped stream (250/600 ms), cancellation | VERIFIED in code + Playwright test; design still lists it as outstanding | `serve_docs._make_search_ui_snippet`, `test_find_retries_a_transport_failure_without_a_new_generation` (commit `84bc86178`) | Design text update (doc drift) |
| B5 | Expired generation → 409 + refresh link | VERIFIED (unit) | `serve_docs._expired_result` | |
| B6 | Open-panel refresh, missed-generation recovery | VERIFIED | `manual-generation` listener; `FragmentHistory.patches` | |
| B7 | Server-side search cancellation mid-stream | PARTIAL | Hits batched, broken pipe only at write; regex 3 s timeout | Low priority |
| B8 | 10 ms HTML/Find observable tolerance per save | **OPEN — target not met as measured; do not relax** (user, 2026-12-17) | Observed skew over 640 matched saves: median 4.87 ms, nearest-rank P95 19.78 ms, max 67.37 ms, 216 above 10 ms. **Root cause established (CP-2): observation latency, not a publication defect.** (1) `ServingState._publish_view` switches HTML, Find and the DOM journal by one `state.visible` assignment under one lock, and both readers take that lock; (2) in all 640 saves a single switch instant explains every observation (minimum common switch window +3.03 ms; 0 old responses requested after a new one arrived); (3) every skew is within the later endpoint's own observation window (0 of 640 unexplained; window median 14.67 ms, P95 32.08 ms; Find observed last in 495/640, its streamed response is slower). `tests/conductor/skew_attribution.py` | **Instrumentation added (CP-2, `16f54ae3b`):** opt-in `BF_LIVEHTML_SERVING_TRACE` records the switch instant and each HTML/Find request's admission, selected generation, Find computation end and completion with `time.monotonic_ns()`; `serving_trace_report.py` verifies every selection against the switch order and splits observed readiness into polling, admission, processing and transport. **Defect in the instrumentation (found and fixed CP-2, `1909c8e8d`):** the trace writer thread started on import, so the prewarmed Sphinx worker (which requires a single thread) refused every render and each traced save fell back to a native snapshot of the whole language (ack ≈8 s vs ≈0.5 s). This invalidates both traced lanes run so far, including the overnight 4-observer lane whose slowdown had been attributed to observer load (its watcher log shows 81 of 81 saves on the native fallback). Regression test `test_enabled_trace_starts_no_thread_until_an_event`. **Measured (CP-2, `1909c8e8d`, ABBA trace off/on/on/off, 1 observer per endpoint, 320 traced saves):** trace overhead +1.9 ms median ack difference over 16 cells (range −26..+21), inside lane repeat variation (−26..+36), so negligible at this resolution; internal: 328 switches, 176,407 requests, 0 selection inconsistencies, HTML/Find switch together; external: HTML readiness P95 15.6/14.4 ms, Find readiness P95 28.6/24.0 ms, per-save skew P95 14.4/15.9 ms (25–26 of 160 above 10 ms). Bottleneck: the first Find request on a new generation (≈9 ms median vs ≈2 ms steady), because the regex worker receives and re-searches the changed chunks on the request path after the switch. Candidate fix: transfer and re-run during `prepare()`. Evidence `~/Downloads/BLENDER-CONDUCTOR-CP2-B8/evidence/B8-SUMMARY.md`. The target stays open until externally observed readiness meets it |
| B9 | Separate timing milestones reported | VERIFIED (method) | matched tables | |
| B10 | Durable acknowledgement does not regress (native fr distributed 10) | **OPEN — do not relax; original slow save retained** (user, 2026-12-17) | Original: `b29cdff44` vs `614c0d38f`, n = 10 each, ack median 758 → 788 ms, P95 (= max) 928 → **1,327 ms** (kept on record). Matched profiled re-run at `48c561979` (n = 10): native ack median 665, P95 707 ms; Git lane 672 / 684 ms. Unprofiled re-run: 683 / 714 ms. **Not reproduced in 30 later saves.** Phase profile of the original 1,327 ms save (`distributed-10-edit` trial 2): no single phase regressed; the whole save was slow — pre-worker detection ≈ 492 vs 227 ms in the next trial, every child parse phase ≈ 1.5× slower with no involuntary switches, and one environment-pickle fsync 115 vs 22 ms. Consistent with machine-wide slowdown at that instant, not code. Native slow saves at `48c561979` (fr distributed-5 1,429 ms; concentrated-50 1,851 ms unprofiled) are of the same kind: the child's environment-pickle write took 1,131 ms vs 252 ms median while the worker recorded 9,012 involuntary context switches (CPU contention). Evidence: `CP2-ACKP…/evidence/b10-original-slow-save.txt`, `native-fr-slow-saves.txt`, `native-environment-tail.txt` | Keep open until the soak shows the P95 stays below 1 s for native fr distributed 10 at n ≥ 30; native pickle write is the most contention-sensitive phase (Git mode avoids it) |
| B11 | Git acknowledgement medians at `48c561979` vs `b29cdff44` | VERIFIED not a code regression (CP-2) | Profiled matched lanes: Git ack medians 30–70 ms higher at `48c561979` than the 16 Dec `b29cdff44` lane. Phase attribution: the increase is the Git commit step (median 147 → 186 ms); HTML phases unchanged. Same-day control re-run of `b29cdff44`: commit 175–177 ms, ack medians within ±15 ms of `48c561979` in 13 of 16 cells. About 28 ms of the shift is machine/storage drift between the two days; residual commit difference ≈ 10 ms. Evidence: `CP2-ACKP…/evidence/cells-git-control.md`, `git-unprofiled-tail.txt` | Watch the commit step in the soak |

## I. Stemmer retirement (§12)

| ID | Requirement | Status | Detail | Remaining |
| --- | --- | --- | --- | --- |
| E1 | Inventory native search producers | VERIFIED (Conductor inventory 2026-12-16) | `StandaloneHTMLBuilder.search=True`; `IndexBuilder` load/feed/dump on every native render; MIHR patches `searchindex.js` every eligible save (`mihr_authoritative._index_terms/_index_data`, `mihr_multi_render.NativeIndexUpdate`); stemmer JS from `prepared_tree.native_stemmers`; stock `search.html` served for `/search.html` without `q` | |
| E2 | NFC normalization parity | VERIFIED (unit, CP2) | `index_searcher.search_batch` normalizes the query to NFC; vi catalogue audited: 96,892 msgid/msgstr lines, 0 non-NFC; `tests/search/test_find_unicode_parity.py` | Re-audit fr and other catalogues when present |
| E3 | Tone-fold fallback snippets/highlights use original text | VERIFIED (unit, CP2) | `_record_matches` maps folded spans back with `_folded_offsets`; whole-word now checked on original text | Browser check of highlight on a folded query (CP6) |
| E4 | Retire managed stemmer processing after parity | MISSING | Plan: guarded `builder.search=False` in `managed_sphinx_hook` for managed LiveHTML, mode-aware asset lists, `/search.html` → overlay | One-time managed re-render; parity oracle must use same flag |
| E5 | Preserve unmanaged/offline/static native search | VERIFIED (not touched) | | Document offline behaviour |
| E6 | Route form, `/search.html`, slash shortcut, language switch to one Find UI | PARTIAL | `/search.html?q=` redirects; options dropped; stock page still served without `q` | |

## J. REPEAT QA (§13)

| ID | Requirement | Status | Detail | Remaining |
| --- | --- | --- | --- | --- |
| Q1 | Native `repeatable.po` / `.pkl.gz` / mismatch / fingerprint | VERIFIED | `repeatable_builder.py`; parity in rev 2.2 matched states | |
| Q2 | MIHR keeps QA artifacts correct | VERIFIED for qualified paragraphs (verified, not regenerated) | proof checks QA artifacts unchanged | Must regenerate when a future eligible scope can change REPEAT records |
| Q3 | External ZIP exporter located and contract verified | DECISION | Not found in Manual repo history (all branches), the PO editor (`find-replace`), `~/bin`, `~/.local/bin`, `Dev/programming`, `Dev/tran`. Only ZIP: `~/Downloads/BLENDER-MIHR-REV21.TJKqsp/repeatable-qa-verification.zip` (flat `repeatable.po` + `repeatable.pkl.gz`), a qualification round-trip, not an exporter. Known raw consumers: `tools/repeatable_links.py`, `tools/serve_repeatable.py` (retired presentation) | Ask user for exporter location; do not invent one |
| Q4 | Pills only in shared JS/CSS; no server REPEAT work | VERIFIED | `reading_hints.js`, `reading_hint_metadata.py` | |

## K. Recovery and sustained operation (§15, instruction §8)

| ID | Requirement | Status | Remaining |
| --- | --- | --- | --- |
| S1 | Interrupted compile / render / worker failure | VERIFIED (unit + faults) | |
| S2 | HTTP restart, watcher restart | VERIFIED (unit); native HTTP-only crash restart untested | F-REC-3 |
| S3 | Stale generation cannot acknowledge newer | VERIFIED | |
| S4 | Offline edits (RST, image, directory) | PARTIAL (PO only) | F-REC-1 |
| S5 | Cold-build matrix | UNDERQUALIFIED (skipped by default; passed once in consolidation, 247 s) | Re-run at current checkpoint (F-COLD) |
| S6 | Long sessions, memory bounds, queue soak, sleep/wake | MISSING | F-SOAK |

## L. Operations and documentation

| ID | Requirement | Status | Remaining |
| --- | --- | --- | --- |
| L-OPS-1 | Reproducible test command | VERIFIED (CP1) | `tests/conftest.py` sets import path and `PYTHONPATH`; bare `python3 -m pytest -q -n 6 tests` → 560 passed, 1 skipped, 30 subtests |
| L-OPS-3 | Test collection independent of enclosing directories | VERIFIED (CP-2) | An enclosing `blender-git/pytest.ini` (`norecursedirs = build_*`) silently dropped 73 `tests/build_config` tests in `$BLENDER_DOC_EN` (540 vs 613 collected). Repository `pytest.ini` now anchors the rootdir: 612 passed, 1 skipped, 30 subtests | |
| L-OPS-2 | Unexplained `sudo` prompt during suite | VERIFIED not a project issue (CP-2) | Root cause: the interactive shell profile aliases `sleep` to `sudo pmset sleepnow`; agent commands that used `sleep` triggered the prompt (it failed for lack of a terminal). Tests and tools do not call it. Agents must use `/bin/sleep` | None |
| L-OPS-4 | Benchmarks survive interruption without displacing shared fixtures; unattended runs resumable | VERIFIED (small fixture, CP-2) | Incident 17 Dec: app idle sweep (61 min) killed the session's process group mid-benchmark; `matrix.sh` restore could not run and the shared fixture stayed displaced (restored with approval; inventory identical). `tests/conductor/bench_txn.py`: owned APFS-clone fixture, fsynced manifest before the first mutation, refusal over unfinished runs or a changed root, idempotent `recover`, detached runner, per-lane `resume`. `tests/conductor/test_bench_txn.py` (5: completion, SIGTERM and SIGKILL of the detached group, crash before restore, lock refusal) | First Full Manual run through `bench_txn.py` |
| D1 | Master design, README, source map current | VERIFIED for Checkpoint 1 (closure, 17 Dec) | Package rev 2.4: master design opens with "Status after Checkpoint 1"; stale retry gate corrected; closure record [CHECKPOINT-1-CLOSURE.md](CHECKPOINT-1-CLOSURE.md). SOURCE_MAP still has no file-level map (keep as PARTIAL item for later checkpoints) |
| D2 | Production activation and rollback instructions | PARTIAL | Exists per checkpoint; consolidate |
