# CP8 C5e-1: the 14-module knot dissolved: pre-commit review

- **Base (after review-c5e1): c9408b06f.** Worktree `C5e1/wt2`, uncommitted: the reviewed patch (sha256
  cc29b2bf1dcc4ad4, `patch-f4d9e815c-reviewed.patch`) applied with `git apply --3way` (clean), then the review
  fixes below (S1, N2). Earlier: f4d9e815c (`C5e1/wt`); first built on e3a681813 (`patch-e3a681813.patch`) and
  rebased with `git apply -3`. The conflicts were only in `test_architecture.py`:
  - L3c's `debug_log` retirements and my `_record_page_writes` entry are both kept, and the floor is 51 → 53 with R71-1 (corrected, review-c5e1 N4);
  - the ceilings keep L3c's logging values, with my four baseline values.
  The stage-sweep test also conflicted: PE-1's huge-id entry and my non-ASCII entry are both kept.
- **Patch:** `patch.patch` (sha256 cc29b2bf1dcc4ad4), `files.txt`. 13 files, +206/−204 (with R71-1).
- **Architecture review:** `architecture-review.md`, with the Conductor's Q1–Q3 decisions, the E4-drop reason, the
  Q3 rebase note and the `_stage_owner_alive` fix.

## §2 addition inventory

| Kind | Item | Why | Why not existing |
|---|---|---|---|
| Moved functions | `durability.safe_parts`, `durability.unlink_artifact` | E1: the no-follow durable unlink belongs beside `sync_directory` | moved, not copied |
| Moved function | `document_removals.record_page_writes` (public; with `_output_version` and 3 constants) | E2: below both users | moved; the private name is retired |
| Logger | `document_removals._logger` (Sphinx) | the moved log line; check i (Sphinx-side) | the module had none |
| Moved function | `common.scratch.parse_process_id` (from `serve_docs._process_id`, with `_PID_MAX`) | R71-1: one owner of the pid parse, used by `serve_docs`, `prewarmed_sphinx`, `mihr_repository` | moved; `serve_docs::_process_id` retired (floor 53) |
| Tests | `test_a_removal_syncs_the_directory_it_unlinks_from`; `test_a_process_id_is_ascii_digits_within_pid_t` (moved from the reload test, `'\u0663'` and `'²'` added); two non-ASCII stage entries; 2 planted back edges | pin the directory sync (the review's control C1 survived without it), the ASCII rule and the moves | none pinned these |

No new module, switch or mechanism. The baselines only shrink.

## SCC / architecture

- Runtime SCCs go from [2, 14] to **[2]**. Runtime edges 451, top-level 350 (`arch-after.txt`); 0 PROBLEM.
- Private uses go from 27 to 25 (22 → 21 distinct names).
- `LAYER_BASELINE` (3) stays for C5e-2.

## §3a seven fields

1. **Introduced:** as in the table above.
2. **Superseded:** `_record_page_writes`; `serve_docs._process_id`; the re-exported `MIHR_DURABLE_RENDER` imports;
   the `isdigit`/`int` parses in `prewarmed_sphinx` and `mihr_repository`.
3. **Removed:**
   - the old definitions and `serve_docs._PID_MAX`;
   - the two-spelling fallback import and `_I18N_SHARDS_MODULE`;
   - `smart_mo_compile`'s function-level import;
   - 30 baseline entries and `_KNOT`;
   - the stale plant.
4. **Remains, and why:**
   - `LAYER_BASELINE` is for C5e-2;
   - the compiler knot is for C5d;
   - the `extract_repeatable_records` forwarding is for C4p.
5. **Temporary or experimental code remaining:** none.
6. **Permanent behavioural coverage preserved:** yes.
7. **Unnecessary complexity or duplication:** none.

## Growth

- Net +2 lines.
- Code: +150/−146 across the eight source files. The moves are line for line; `parse_process_id`'s docstring
  and the new logger add the difference.
- Tests: +56/−58.

## Evidence

- **Focused suites** on f4d9e815c: architecture, incremental, multidoc native, prewarmed, render-acknowledgement
  native, durability and scratch, **206 passed**.
- **Controls** (`controls.py`, `negative-controls.txt`):
  - killed: C1 no directory sync; C2 links followed; C3 the stage sweep back to `isdigit()`/`int()`;
    P1 the parse without its ASCII test (`'\u0663'` read as 3); P2 the parse without its range; P4 `serve_docs`
    keeping its own parse (check h); C4 a back edge to `i18n_shards`; C5 forwarding back;
  - survived, equivalent: P3 `mihr_repository` back to `int()`. Its regex is ASCII-only and `process_exists`
    keeps 0 and over-large ids since PE-1, so behaviour is identical; the change removes a duplicate parse.
- **Planted back edges** in `NegativeControls`: each reports an unlisted cycle.
- **Full tree on f4d9e815c:** **1631 passed, 2 skipped (the known ones), 48 subtests; 1633 collected** (base 1627, +1 sync test, +12 parse cases, −7 cases moved out of the reload test). Load in `full-load.txt`: 9.87 at the start, 32.11 at the end.
- **pyflakes:** clean on all 13 files.
- **No Reduced Manual run.** These are moves of identical bodies, and the native Sphinx tests (lifecycle HTML,
  multi-document, render acknowledgement, prewarmed) exercise them in real builds.


## Review-c5e1 fixes (on c9408b06f)

- **S1 (should-fix): serve_docs's other two pid parses go through `common.scratch.parse_process_id`.**
  - `_reload_listener`: `int(marker text)` → `parse_process_id(...)`. The reload reader and the stale-marker sweep
    now parse one file alike. `_write_reload_marker` writes ASCII `str(pid)`, so no valid marker changes meaning.
    Newly refused: ' 3 ', '+3', '3_0', '0', '-3' (`int` accepted them; '0' would have made `os.kill(0, SIGHUP)`
    signal the process group, had 0 been in the listener list).
  - `_find_pids`: `[int(p) for p in … if p.isdigit()]` → `parse_process_id` per field, `None` skipped. A
    non-ASCII digit (`'²'`) no longer raises `ValueError` into the broad `except`, which reported "no listener".
  - Edits confined to those two functions (L3e also edits serve_docs). `parse_process_id`'s docstring names the
    lsof listener list as a caller.
  - **Tests** (`tests/search/test_reload_marker_lifecycle.py`): `test_t13_a_reload_signals_only_a_marker_that_spells_a_process_id`
    (6 cases), `test_t13_a_marker_of_a_listener_is_signalled`, `test_t14_a_listener_list_keeps_every_process_id_lsof_prints`
    (`'12 ² 34 ٣ 0'` → [12, 34]).
  - **Negative controls** (restored afterwards):
    - NC1, `_reload_listener` back to `int()`: KILLED, 5 of 6 cases fail (' 3 ', '+3', '3_0', '0', '-3'). The
      '٣' case does not discriminate: `MARKER_ENCODING` is ASCII, so decoding already refuses it; it is kept as
      documentation of the reader's contract.
    - NC2, `_find_pids` back to `isdigit()`/`int()`: KILLED (`[] == [12, 34]`).
- **N2:** the four test files import `MIHR_DURABLE_RENDER` from its owner `translations.mihr_reconciliation`
  (`test_mihr_authoritative_faults`, `test_mihr_one_document_native`, `test_mihr_multidoc_native`,
  `test_mihr_reconciliation_native`). Tests only.
- **N4:** the floor text in `architecture-review.md` and above corrected to 51 → 53.
- **N3, logging-lane item (not changed here):** `document_removals` keeps its pre-existing
  `print("MANAGED retired documents …")` (≈ line 248). The module now has a Sphinx logger (`_logger`, E2), so
  whether that line becomes a logger call is for the logging lane (LOG lane), not C5e-1.
- **RETIRED floor:** 53 here. L3c-3 (in review) also raises it; whichever lands second reconciles to 54.

## Rebase onto 3e24a2ed1 (origin after F2)

- Worktree `C5e1/wt3` at 3e24a2ed1; `patch.patch` applied with `git apply --3way`, every file clean. The new
  patch (sha256 91210283c1ceebb3…) differs from `patch-c9408b06f.patch` only in `index` lines and in the
  `serve_docs.py` hunk offsets (+1 line, from F2).
- `serve_docs`: F2 (5260af70e) changed 3 lines elsewhere; the merge is clean, and no `int()`/`isdigit()` pid
  parse remains (all four go through `parse_process_id`).
- Focused suites at 3e24a2ed1: 131 passed (reload markers, scratch, architecture, removals, and every test file
  F2 changed, including `test_serve_docs_bind_failure.py`).
- Full suite: the run queued on c9408b06f never got the shared lock and was cancelled when F2 landed. There is
  therefore no author full-suite run on this content; the author evidence is the focused suites (274 on
  c9408b06f, 131 here). The Conductor runs the exact-commit suite on the real parent.
