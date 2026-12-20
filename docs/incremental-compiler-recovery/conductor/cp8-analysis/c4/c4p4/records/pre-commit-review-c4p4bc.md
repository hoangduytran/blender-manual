# Pre-commit review: C4p-4c (uncommitted, patch5.patch), with the unpushed series 057cb039c, 59ff879ff, 202ff3c7a

Skill `.cursor/skills/pre-commit-review/SKILL.md` (§1-§7, §3a of 2026-12-20). Base HEAD 202ff3c7a. Nothing staged or
committed by me; the Conductor commits. Files: files5.txt (10 paths; the owner's defaults.rst, po_copies,
build-managed/ and .cursor excluded). The coordinator's R30-4 hint (now on `stop_if_seed_discarded`) and
R30-5 docstring (rewritten for the new behaviour) are kept. Architecture review written before the code:
architecture-review-c4p4bc.md (C4p-4c design; RET-2 addendum written before the check; addendum A2,
written before the review-c4p4c fixes, records the R35-1 bounded retry after the fact and the C1/C2/string/A1
design).
Draft commit message: commit-msg-c4p4c.txt.

## §1 Diff (git diff HEAD, the C4p-4c delta)
| File | + | − |
|---|---|---|
| tools/translations/render_acknowledgement.py | 102 | 59 (mostly re-indentation of the unchanged acknowledgement body under the bounded loop) |
| tools/translations/environment_authority.py | 32 | 6 |
| build_files/extensions/i18n_shards.py | 9 | 14 |
| tests/architecture/test_architecture.py | 151 | 2 |
| tests/translations/test_mihr_older_env_version_pins.py | 185 | 20 |
| tests/translations/test_mihr_multidoc_native.py | 21 | 6 |
| tests/repeatable/test_repeatable_builder.py | 3 | 3 (N5 revert to 057cb039c) |
| docs: REPEAT-JSON.md, MARKER-INVESTIGATION.md, c4p4/retirement-record.md | 48 | 20 |

## §2 Addition inventory (each: why necessary; why existing code does not cover it)
Production:
- `render_acknowledgement.stop_if_seed_discarded(app, directory)`: the decision, in the Sphinx child, that the
  seed was not used (`NATIVE_SEED` set and `app.fresh_env_used`), before anything is read. Necessary: only the
  child knows whether Sphinx used the seed; before reading is the only point where nothing stale is written.
  Existing: C4p-4b's `mark_seed_discarded` recorded it but let the render go on (S1); replaced, not kept.
- `render_acknowledgement._fresh_native_build(argv, env, filenames)`: extraction of the argv/env transformation
  prepare_native's fresh branch already did inline; now used by that branch and by the discarded-seed re-render.
  Necessary: one definition of the fresh native build (no parallel recovery path). Not a new mechanism.
- `SEED_DISCARDED_STATUS = 76`: the child's exit status telling run_sphinx to run the fresh build. Necessary: the
  outcome crosses a process boundary; follows the existing `PARTIAL_RENDER_STATUS = 75`. No existing status means it.
- `FRESH_ENVIRONMENT_REASON`: the reason when the guard recorded none (no guard, missing file, `-E`). Named
  constant instead of a magic string.
- `_RENDER_ATTEMPTS = 2` and the final `RuntimeError` (R35-1): the re-render is one bounded retry, explicit
  rather than relying on the seed being dropped.
- `environment_authority.SEED_DISCARD_REASON_ATTR` and guard_sphinx's inner `create_after_failed_load`: the
  reason Sphinx discarded the seed. Necessary: Sphinx only logs "failed: <error>"; the guard already wraps
  Sphinx's loader (it is the owner of the seeded load), so it is the one place that sees the error. Public name
  (no private cross-module access).
- Removed import: `i18n_shards → environment_authority` (59ff879ff; N1).
Tests:
- Check h in tests/architecture/test_architecture.py: `RETIRED_SYMBOLS` (14 patterns, each an `Entry`;
  `PILL_(?:\w+_)?CSS_CLASS` covers PILL_CSS_CLASS too, C1), `RETIRED_SYMBOLS_FLOOR = 14`, `_names` (every
  binding form: Name, Attribute, def/class, arg, alias, keyword, Global/Nonlocal, ExceptHandler, MatchAs,
  MatchStar, MatchMapping.rest; identifier-shaped string constants outside docstrings, reusing check f's
  `_docstrings`), `retired_symbol_violations`, `retired_list_violations`; 6 tests (real tree with 0 findings,
  evidence/c4p4c/retired_symbols_real_tree.txt; negative controls for definitions/imports/attributes/PILL,
  every binding form, identifier strings (getattr, __all__, importlib), docstrings and prose not flagged, the
  floor). Necessary: RET-2, nothing stopped a retired name coming back. Reuses the existing Graph
  (one AST per module), Entry and NegativeControls._tree; modelled on check g. No new framework.
- test_mihr_older_env_version_pins.py: one fixture builder `_receipt_pin(version)` behind `older_pin` and
  `current_pin` (A1; the conf.py installs the guard like manual/conf.py), helpers `_pages`, `_clean_build` (the
  independent -E -a reference the owner required), and 4 tests (targeted discard, valid seed durable, guard
  refusal, bounded retry). The former `_render` duplicate is gone (A1).
- test_mihr_multidoc_native.RepeatWorkspace.render (the existing helper, extended, not duplicated): optional
  `documents` (targeted filenames) and `before_child` hook; accepts exit 76 only when NATIVE_SEED is set; its
  log collects every child of one render.
No new module, class, switch, persisted field or recovery mechanism.

## §3 / §3a Code-retirement assessment (whole unpushed series: 057cb039c, 59ff879ff, 202ff3c7a, C4p-4c)
Affected existing modules inspected: render_acknowledgement, environment_authority (guard_sphinx, prepare_native),
i18n_shards._start_render, environment_git.retain, the three run_sphinx callers (watcher, launcher,
managed_command), and the docs that describe them.
```
Introduced:  C4p-4c: stop_if_seed_discarded, _fresh_native_build (extracted), SEED_DISCARDED_STATUS,
             FRESH_ENVIRONMENT_REASON, _RENDER_ATTEMPTS, SEED_DISCARD_REASON_ATTR, check h (RETIRED_SYMBOLS,
             RETIRED_SYMBOLS_FLOOR = 14); 057cb039c: older-pin renderer tests, S4 tests; 59ff879ff: pending-
             generation test; 202ff3c7a: test_startup_retention_keeps_every_completed_pin.
Superseded:  59ff879ff's native acknowledgement of a seeded render Sphinx discarded (now the fresh native
             build); the 64-pin startup retention window (202ff3c7a, owner 23:25).
Removed:     mark_seed_discarded; run_sphinx's is_seed_discarded acknowledgement branch; the
             i18n_shards -> environment_authority import; the 3 unrelated type-ignore comments of 59ff879ff
             (test_repeatable_builder.py); public is_sentence_like / explicit_reference_label (057cb039c, now
             _is_sentence_like / _explicit_reference_label); test helper `_render` and the duplicate
             current_pin setup (A1). Pinned as retired by check h, with the earlier C4p removals:
             gains_reading_hint, PILL_CSS_CLASS / PILL_EN_CSS_CLASS / PILL_NATIVE_CSS_CLASS, i18n_en_hint,
             i18n_native_hint, is_reading_hints_document, UNBUILT_OUTPUT_FILES, mark_seed_discarded,
             _install_reading_hints, message_reading_hint, is_reading_label, reset_navigation_cache,
             ReadingHintTranslator, ReadingHintAttr, ReadingHintSide (each verified absent from production).
Remains, and why: EnvironmentGit.retain's explicit keep count (count-deletion path, tests only):
             RET-1, justified for now, removed in the first C5 retention commit. SEED_DISCARDED_FILENAME:
             the marker that carries the reason from the child.
Temporary or experimental code remaining: none besides RET-1 (justification and retirement condition above).
             No debugging output, mutation code or development paths in the change (mutation scripts live
             only in the scratch evidence directory).
Permanent behavioural coverage preserved: yes. No test removed; the 59ff879ff pending-generation test is kept
             and asserts the exact reason line (R35-2); the earlier v5 renderer tests unchanged.
Unnecessary complexity or duplication: none left. The fresh-build transformation exists once; the
             reason is recorded only by the existing guard; the duplicate test helpers found by review-c4p4c
             (A1) were merged into RepeatWorkspace.render and one fixture builder.
```
Docs: REPEAT-JSON, MARKER-INVESTIGATION and the retirement record no longer describe mark_seed_discarded or
the 64-pin window as current; history mentions stay in dated records.

## §4 Validation
1. Architecture checks: tests/architecture 35 passed (checks a-h, negative controls).
2. Focused (development evidence only; the gate is full5.txt): native recovery and interruption tests,
   evidence/c4p4c/focused_recovery_interruptions.txt: **193 passed** in
   test_mihr_authoritative_faults.py, test_mihr_multidoc_native.py (incl. git-exit-before-ref/after-ref/
   before-ack receipt-pin interruptions, before/after-replace materialization kills), test_damaged_environment_
   native.py, test_render_acknowledgement_native.py, test_mihr_edit_pins.py, test_mihr_partial_pins.py,
   test_compiler_receipt_native.py, test_pending_invalidations_native.py, test_environment_git_retention.py
   (SIGKILL during retention/repack), test_mihr_older_env_version_pins.py. 91 of the 193 are interruption,
   kill, exit, crash, damage or fault cases (`-k "interrupt or kill or exit or crash or damaged or fault"`).
3. Protection-off proofs (RET-4: each names where it ran):
   - C4p-4c: evidence/c4p4c/mutations.txt, header names the disposable copy (re-run for patch5:
     `/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p4/work/mutcopy-1797726710`, moved to work/trash by
     cleanup()). Result: **16 of 16 killed** (review M1, M3; S1 x3; S3 x2; R35-1; R35-2; RET-2; R37-1; C1;
     C2 keyword; C2 global/nonlocal; identifier strings; docstring exclusion).
   - 202ff3c7a stopgap: `$S/cp8/retention-stopgap/protection-off-worktree.txt`, disposable detached worktree
     `/private/tmp/claude-501/s/796286061145/scratchpad/cp8/retention-stopgap/wt-202ff3c7a`: passes with
     RETAINED_PINS = None, fails with RETAINED_PINS = 64 (KILLED); worktree removed with `git worktree remove`
     and that literal path.
4. Static: pyflakes clean on all changed Python files; pyright no new errors except the 3 import-not-found
   errors restored in test_repeatable_builder.py by the N5 revert (they existed at 057cb039c).
5. Recovery fault-injection: item 2 above; plus the real pending-startup run (evidence/c4p4c/pending_startup/).
Full suite, corrected command, no paths: full5.txt, **1512 passed, 2 skipped, 1514 collected** (202ff3c7a: 1504; +4 recovery
tests, +6 architecture tests).

## §5 Independent review
Required (recovery change, new architecture check). Auditor rounds 35-37 reviewed the rework; a full
independent review of patch4 is for the Conductor to arrange before commit.

## RET-1 / R37-1 decisions
- RET-1: the count-deletion path (`retain(keep=N)`) stays for tests until the first C5 retention commit, which
  removes it.
- R37-1: RETIRED_SYMBOLS is a floor, not a ceiling (`RETIRED_SYMBOLS_FLOOR = 14`, `retired_list_violations`).
  A ceiling would make adding a retired symbol a reasoned exception while making removal free, the opposite of
  what the list protects. Taking it out of CEILINGS without a floor would let an entry be deleted silently.
  Removing an entry needs the owner's approval (comment beside the floor). Negative control:
  test_h_the_retired_list_never_shrinks (a list one shorter fails; an entry without a reason fails); its
  mutant is killed.

## §7 Report
```
Production lines added / removed:  +143 / −79 (render_acknowledgement, environment_authority, i18n_shards)
New modules / classes / functions: 0 / 0 / 2 module functions (stop_if_seed_discarded, _fresh_native_build)
                                   + 1 inner function in guard_sphinx; mark_seed_discarded removed
New internal dependencies:         none; removed i18n_shards -> environment_authority (runtime edges 432 -> 431)
Cycle change:                      before 3 SCCs (2, 14, 4 modules) at 202ff3c7a -> after 3 SCCs (2, 14, 4);
                                   render_acknowledgement -> environment_authority already existed and
                                   environment_authority is outside every SCC (test_architecture.py report:
                                   evidence/c4p4c/arch_report_before_202ff3c7a.txt, arch_report_after.txt)
New configuration switches:        none
Superseded implementations retired: mark_seed_discarded and 59ff879ff's discarded-seed acknowledgement
Test coverage change:              +4 recovery tests, +6 architecture tests (check h); none removed
Validation:                        see §4
Independent review:                auditor rounds 35-37 and re-review review-c4p4c (accept after fixes): R35-1,
                                   R35-2, RET-2, RET-4, RET-6, RET-7, R37-1, C1, C2, strings, A1, A2 addressed
Remaining limitations:             one extra Sphinx start-up per discarded seed; generic reason without a guard
                                   (managed builds without shared_stage5d); RET-1 until C5
```
