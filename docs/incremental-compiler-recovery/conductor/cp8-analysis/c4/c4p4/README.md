# CP8 C4p-4 series evidence: qualification, pending-startup recovery, pin retention stopgap

This directory records four commits:

| Commit | Subject | Exact-commit suite |
|---|---|---|
| 057cb039c | C4p-4: qualification of the reading-hint programme (owner 21:32), review-c4p3 S2-S4/N1 | exact/057cb039c-exact.txt: 1500 passed, 2 skipped, 1 xfailed; 1503 collected |
| 59ff879ff | C4p-4b: a pending generation over an older-version pin is acknowledged natively | exact/59ff879ff-exact.txt: 1501 passed, 2 skipped; 1503 collected |
| 202ff3c7a | LiveHTML startup deletes no completed receipt pin (owner 23:25, auditor round 33) | exact/202ff3c7a-exact.txt: 1502 passed, 2 skipped; 1504 collected |
| 6a7c8b7d9 | C4p-4c: a recovery seed Sphinx does not use renders the fresh native build (review-c4p4 S1-S5, owner 23:25) | exact/6a7c8b7d9-exact.txt: 1512 passed, 2 skipped; 1514 collected (full tree, detached worktree of the exact commit) |

All suites were run from the repository root with no path arguments: `python -m pytest -q -n 4 -p no:cacheprovider -rf -rs`.

Independent reviews:
- `../../../audits/review-cp8-c4p4.md` reviews C4p-4 and C4p-4b. Finding S1, the stale untargeted pages after a targeted render over a discarded seed, blocked publication. C4p-4c fixed S1–S5.
- `../../../audits/review-cp8-c4p4c.md` reviews C4p-4c. Its findings C1, C2, the string coverage, A1 and A2 were fixed before 6a7c8b7d9 was committed.

Selection policy (owner 21:32 item 6): only selected logs, reports, scripts and measurements are copied here. Build roots, work directories, mutation copies, symlinks and trash are not. Files over 1 MB are stored gzip-compressed (rows_{base,head}.json.gz). So is every `*.log` file, because the repository's `.gitignore` excludes `*.log`. Run `gunzip` before re-running `evidence/item1/summarize_runs.py`. Paths inside the logs refer to disposable copies that no longer exist.

## Contents

| Path | What it holds |
|---|---|
| `exact/` | Exact-commit suite outputs (see the table above) |
| `records/architecture-review-c4p4bc.md` | Architecture review. It covers C4p-4b (recorded retrospectively, review S5), C4p-4c, the RET-2 retired-symbol check, and Addendum A2, which was written before the review-c4p4c changes |
| `records/pre-commit-review-c4p4bc.md` | Pre-commit review of C4p-4c together with the unpushed series. It holds the §2 addition inventory, the §3/§3a code-retirement assessment, the §4 validation, and the RET-1/R37-1 decisions |
| `records/commit-msg-c4p4c.txt` | The 6a7c8b7d9 commit message, including the seven-field retirement summary (repeated below) |
| `records/STATUS.md` | The implementer's qualification status and the LEDGER drafts |
| `records/full.txt` … `full5.txt` | Pre-commit full-suite runs for each round (full5 is the C4p-4c run) |
| `records/pyright_*`, `pyflakes_*`, `pr_*_extra.txt` | C4p-4 static checks, base against new |
| `evidence/item1/` | Owner 21:32 item 1: MIHR eligibility after gains_reading_hint was removed. Gate scripts (eligibility_gate.py, join_gate.py, gate_oracle.py, gate_workloads.py, validate_edits.py, run_all*.zsh, summarize_runs.py), newly_eligible.json, marker_coverage_{base,head}.json, rows_{base,head}.json.gz, runs_summary.txt, and the eight oracle runs under runs/ |
| `evidence/item2/` | Item 2: the env_version 5 → 6 switch under authoritative Git. Runs run2–run12, the one-shots, store snapshots, compare_fresh.txt, startup_perlang.txt, probe_v5_seed.txt, and scripts. `pending_startup/` holds runs 13–19 of the pending-generation failure that C4p-4b and C4p-4c fixed, with failure_lines.txt |
| `evidence/item3/` | Item 3: line accounting for 579ff72ad^..e17494ad5 (accounting.txt/json, measure/ per-commit CSVs, scripts/c4p_accounting.py) |
| `evidence/item4/` | Item 4: the real cold liveall (summary.json, report.json, logs, cold_live.py) |
| `evidence/item5/` | Item 5: C4p-4 mutations (5 of 5 killed) and the pyright/pyflakes checks |
| `evidence/c4p4b/` | C4p-4b: mutations.py/.txt (2 of 2 killed). `pending_startup_fixed/` holds the real re-run (key_lines.txt, r1/r2 drives and watcher logs, snaps, sync logs, scripts) and **retention_attribution.txt** |
| `evidence/c4p4c/` | C4p-4c: mutations.py/.txt/.log.gz (16 of 16 killed, in a disposable copy), focused_recovery_interruptions.txt (193 passed), arch_report_before_202ff3c7a.txt and arch_report_after.txt, retired_symbols_real_tree.txt (0 findings, 14 entries), pyright/pyflakes. `pending_startup/` holds the real re-run (SUMMARY.md, key_lines.txt, compare_fresh.txt, r1/r2, snaps, sync logs, scripts) |
| `retention-stopgap/protection-off-worktree.txt` | Protection-off proof for 202ff3c7a, run in a disposable detached worktree that was then removed. With `RETAINED_PINS = None` the test passes. With 64, `test_startup_retention_keeps_every_completed_pin` fails (KILLED) |
| `retention-stopgap/reachability-soak.txt` | Pin refs and reachable commits of the soak stores (vi 64/259, fr 64/257, en 0/1) |
| `retirement-record.md` | The §1 code-retirement record for C4p (review-c4p3 S3), committed with 6a7c8b7d9 |

**Excluded on purpose:** `protection-off.txt` from the retention stopgap. That proof ran inside the integrated checkout, which the owner's rule forbids for protection-off proofs. `retention-stopgap/protection-off-worktree.txt` supersedes it: the same mutation, run in a disposable worktree that the proof names.

## Key results

- **Eligibility (item 1).** Newly eligible marker_live messages: vi +174, fr +13.
  - The oracle-harness edits covered vi 119 messages on 27 pages and fr 7 messages on 2 pages.
  - At base: 0 MIHR, all native.
  - At head: 2 of 2 saves were MIHR with no native fallback, and the oracle was identical.
  - Acknowledgement time for vi went from 9.5 s to 1.6 s.
- **env_version 6 (item 2).**
  - 56 of 56 documents are re-read per language in each direction.
  - v5 pins are refused by both renderers and recovered natively.
  - No pin or commit is lost.
  - Pages are identical to a fresh build, with no markers.
- **Pending generation at startup over a v5 receipt pin.**
  - At 057cb039c: the durable native render failed twice and liveall exited (item2/pending_startup).
  - At 59ff879ff: acknowledged natively. Review S1 then found the untargeted pages stale.
  - At 6a7c8b7d9 (C4p-4c, c4p4c/pending_startup/SUMMARY.md): served in 34.0 s with the line "not used (Sphinx discarded it: BuildEnvironmentError: build environment version not current); rendering a fresh native build", and no retries.
  - en, vi and fr each had 59 of 59 pages byte-identical to a fresh build.
  - Pin refs went from 4 to 8 and reachable commits from 9 to 18, with none lost.
  - A valid current seed stays on its durable MIHR path (test_mihr_older_env_version_pins).
- **Retention attribution (c4p4b/pending_startup_fixed/retention_attribution.txt).** Under the former 64-pin window, 10 vi pin refs were dropped. 4 of them are attributable to the version switches and 6 to session volume. No commit was lost. 202ff3c7a withdrew the window (owner 23:25). Whether startup retention is still needed is a C5 inventory question.
- **Accounting (item 3), C4p only:**
  - production: +265 physical, +39 executable, +61 AST statements, +17 declarations;
  - JS +581;
  - CSS −21;
  - tests +3547;
  - docs +8628.
- **Cold liveall (item 4).**
  - Startup takes 26.8 s.
  - manual_config.json is current for en, vi and fr.
  - reading_hints.json is served with 200 and 304.
  - Toggling the pills and restarting publishes with no render.
  - The stop is clean.
- **Architecture.**
  - There are 3 SCCs both before and after.
  - Runtime edges went from 432 to 431.
  - Check h (RETIRED_SYMBOLS, 14 patterns, floor 14) finds 0 retired symbols in the real tree.

## Code-retirement summary for the series (RET-6)

1. **Introduced:**
   - stop_if_seed_discarded;
   - _fresh_native_build (extracted from existing code);
   - SEED_DISCARDED_STATUS, FRESH_ENVIRONMENT_REASON, _RENDER_ATTEMPTS;
   - environment_authority.SEED_DISCARD_REASON_ATTR;
   - architecture check h (RETIRED_SYMBOLS, RETIRED_SYMBOLS_FLOOR = 14);
   - tests for older-version pins (057cb039c), the pending generation (59ff879ff), retention keeping every pin (202ff3c7a), and S1–S3/R35 (6a7c8b7d9).
2. **Superseded:**
   - 59ff879ff's native acknowledgement of a seeded render that Sphinx discarded. The fresh native build replaces it.
   - The 64-pin startup retention window (202ff3c7a, owner 23:25).
3. **Removed:**
   - mark_seed_discarded;
   - run_sphinx's is_seed_discarded acknowledgement path;
   - the i18n_shards → environment_authority import (59ff879ff);
   - the three unrelated type-ignore comments that 59ff879ff added in test_repeatable_builder.py;
   - public names: is_sentence_like and explicit_reference_label are now private (057cb039c);
   - the test helper _render, folded into RepeatWorkspace.render;
   - the duplicate current_pin setup, replaced by one builder, _receipt_pin.

   RETIRED_SYMBOLS also pins the earlier C4p removals: gains_reading_hint, PILL_(…_)CSS_CLASS, i18n_en_hint, i18n_native_hint, is_reading_hints_document, UNBUILT_OUTPUT_FILES, _install_reading_hints, message_reading_hint, is_reading_label, reset_navigation_cache, ReadingHintTranslator, ReadingHintAttr and ReadingHintSide.
4. **Remains, and why:**
   - EnvironmentGit.retain's explicit keep count. Only tests use it (RET-1), and the first C5 retention commit removes it.
   - SEED_DISCARDED_FILENAME, the marker that carries the reason.
5. **Temporary or experimental code remaining:** none in this series beyond the RET-1 item above.
6. **Permanent behavioural coverage preserved:** yes. The C4p-4b pending-generation test is kept and strengthened, and no test was removed.
7. **Unnecessary complexity or duplication:** none. The fresh-build transformation exists once, and the duplicate test helpers found in review (review-c4p4c A1) were merged.

## Boundaries observed

- No Full Manual run, no production cutover, nothing merged into main.
- The owner's uncommitted files were not touched.
- No historical pin was deleted.
- Protection-off proofs ran only in disposable copies or worktrees, and each proof names where it ran.
- The pin-retention policy is left to C5, following the owner's 23:25 list.
