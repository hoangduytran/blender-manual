# CP8 C5d: the compiler knot dissolved (pending-state model into compiler_receipt): pre-commit review

- **Base:** origin 5259d3ba1 (code = 9996d1818, RC-2). Worktree `$S/cp8/c5l/C5d/wt`.
  - The work began on b93a55a18. The patch was carried to 5259d3ba1 unchanged: the upstream delta touches only
    `render_acknowledgement` and its test. `cmp` of both patches without their index lines: identical.
- **Patch:** `patch-5259d3ba1.patch`, sha256 eb6f0b30d06c187eb0c8e7ecba023aae5c8a4a4dead8b817f90a125495377cee. 21 files, +454/−325.
- **Architecture review:** `architecture-review.md` §1–§6 written before the code, and §7 (ruling and as built).

## §2 addition inventory

| Kind | Item | Why | Why not existing |
|---|---|---|---|
| Functions (moved) | `compiler_receipt.empty_pending_state`, `validate_pending`, `load_pending`, `prepare_pending`, `complete_pending` | the receipt owner owns the state it persists | moved from `pending_invalidations` (`empty_state`, `validate`, `load`, `prepare`, `complete`); the names avoid the existing `compiler_receipt.prepare` |
| Functions (moved and extracted) | `compiler_receipt.acknowledge_pending`, `reopen_pending` | the pure state transitions of `acknowledge_locked` and `reopen_locked`; their callers of `_docs`/`_integer` move with them, so those stay private (ruling) | the code is the former inline state logic, unchanged apart from working on a copy |
| Constant (moved) | `compiler_receipt.PENDING_SCHEMA` | the pending-state schema | was `pending_invalidations.VERSION`; `compiler_receipt.SCHEMA` already exists |
| Enum members (moved) | `ReceiptField.INVALIDATION_STATE`, `ReceiptField.MIHR_FRAGMENT_BASE` | receipt fields read by several modules | were `pending_invalidations.FIELD`/`FRAGMENT_BASE`; stored spellings unchanged |
| Test file | `tests/translations/test_pending_state_model.py` (38) | the slug fold's equivalence (33 values) and the purity of the extracted transitions | no test covered either |

No new lock, switch, format, framework, module, alias or re-export.

## Growth

- **Production:** +289/−256. Of `compiler_receipt`'s +246, about 200 lines are moved code, and the module and
  section docstrings are new.
- **Tests:** +165/−69, including the new 84-line model test (12 test files retargeted).
- **Collected:** 1701 + 38 = 1739 (expected; confirmed by the full run).
- **Catalogues:**
  - `CYCLE_EDGES` 2 → 0 and `ALLOWED_FEEDBACK_EDGES` 1 → 0, both ceilings 0;
  - `RETIRED_SYMBOLS` +16, floor 62 → 78 (named below);
  - `LOCKS`, `PRIVATE_BASELINE`, `LAYER_BASELINE` and `ALLOWED_FORWARDING` unchanged.
- **Import edges:**
  - removed: `compiler_receipt → pending_invalidations` (top level), and four function-level
    `pending_invalidations → compiler_receipt` imports;
  - added: one top-level `pending_invalidations → compiler_receipt` (downward; no cycle remains);
  - consumers of `FIELD`/`FRAGMENT_BASE` (`serving`, `environment_authority`, `mihr_multi_proof`) now read
    `compiler_keys.ReceiptField`. `compiler_recovery` and `incremental_compiler` call `compiler_receipt.load_pending`.

## RETIRED_SYMBOLS floor 62 → 78: the 16 qualified retirements

Every entry is `translations.pending_invalidations::<name>`. Each stops the name from being defined, used,
imported or read through `pending_invalidations` again, so no copy of the model can grow back beside its owner.

| # | Retired name | Now |
|---|---|---|
| 1 | `FIELD` | `compiler_keys.ReceiptField.INVALIDATION_STATE` |
| 2 | `FRAGMENT_BASE` | `compiler_keys.ReceiptField.MIHR_FRAGMENT_BASE` |
| 3 | `VERSION` | `compiler_receipt.PENDING_SCHEMA` |
| 4 | `empty_state` | `compiler_receipt.empty_pending_state` |
| 5 | `validate` | `compiler_receipt.validate_pending` |
| 6 | `load` | `compiler_receipt.load_pending` |
| 7 | `prepare` | `compiler_receipt.prepare_pending` |
| 8 | `complete` | `compiler_receipt.complete_pending` |
| 9 | `_ticket_current` | inside `compiler_receipt.acknowledge_pending` (private helper) |
| 10 | `_pin_covers` | inside `compiler_receipt.acknowledge_pending` (private helper) |
| 11 | `_integer` | `compiler_receipt._integer` (private to the model) |
| 12 | `_docs` | `compiler_receipt._docs` (private to the model) |
| 13 | `_slug` | `compiler_receipt._slug`, one rule over `safe_slug` (duplicate rule retired) |
| 14 | `_SLUG_SEPARATOR` | `safe_slug`'s `_POSIX_SEPARATOR` (duplicate constant retired) |
| 15 | `_UNSAFE_SLUG_CHARACTERS` | `compiler_receipt._UNSAFE_SLUG_CHARACTERS` (duplicate retired) |
| 16 | `_UNSAFE_SLUG_SEGMENTS` | `compiler_receipt._UNSAFE_SLUG_SEGMENTS` (duplicate retired) |

Private helpers that moved without a retirement entry (`_valid_fingerprint`, `_validate_generations`,
`_valid_pending`, `_needs_new_generation`, `_EPOCH_PATTERN`, `_MIGRATED_GENERATION`): check c already forbids reading
them across modules, and no second definition exists. If the Conductor wants every moved name pinned, they can be
added (floor 84).

## Lock proof (`lock-proof.txt`)

- The `LOCKS` block is unchanged.
- `flock`, `lockf` and lock-call counts per module are equal before and after: 11 and 0.
- `render_lock`, `ticket`, `ticket_locked` and `acknowledge` are AST-identical.
- `render_snapshot_locked` changed only by losing its function-level import.
- The moved model makes no lock or I/O call (AST call list recorded).
- All 19 call sites of `render_lock`, `acknowledge_locked` and `reopen_locked` are textually identical, so lock
  ordering is unchanged.

## §3a seven fields

1. **Introduced:**
   - the moved model in `compiler_receipt`, with `acknowledge_pending` and `reopen_pending` extracted from the
     locked transactions;
   - two `ReceiptField` members;
   - `test_pending_state_model.py`.
2. **Superseded:**
   - the model in `pending_invalidations`;
   - its slug rule;
   - the inline state logic of `acknowledge_locked` and `reopen_locked`;
   - `FIELD` and `FRAGMENT_BASE`;
   - the knot catalogue entries `_COMPILER_KNOT`, `ALLOWED_FEEDBACK_EDGES` and `CYCLE_EDGES`.
3. **Removed:**
   - all of the superseded code;
   - the four function-level imports;
   - `ORPHAN`, `deepcopy` and `uuid` from `pending_invalidations`;
   - the 'widened debt edge' plant. It is replaced by a plant that brings the knot back
     (receipt → render side): killed.
   - No alias or re-export.
4. **Remains, and why:**
   - In `pending_invalidations`: the render lock (the `LOCKS` owner), `RenderTicket`, `_read`, the tickets and the
     receipt rewrite around the transitions.
   - The historical generator `tests/translations/data/edit_pin_receipts_5ea90b0e2/generate.py` keeps
     `pending.FRAGMENT_BASE`. It runs only against an exported old commit and refuses current code (`record_edit_pin_locked`).
5. **Temporary or experimental code remaining:** none.
6. **Permanent behavioural coverage preserved:** yes.
   - Every consumer test was retargeted to the same keys.
   - Focused suite: 400 passed, 21 subtests (`focused.txt`; run 1 in `focused-run1-17failed.txt`). Full suite: 1739 collected, 1737 passed, 2 skipped (the matrix opt-in and the re-wrap skip), exit 0 (`full.txt`).
7. **Unnecessary complexity or duplication:**
   - none added; one duplicate removed (the slug rule).
   - `safe_slug`'s `is_absolute` test is redundant for strings (control K4 is an equivalent mutant: a leading '/'
     gives an empty first segment). That predates C5d and is recorded, not changed.

## Negative controls (`controls/controls.py`, `controls/controls.txt`)

| Control | Result |
|---|---|
| K1 the knot returns (receipt imports the render side) | killed (check a, 2 tests) |
| K2 `FIELD` defined again in `pending_invalidations` | killed (check h) |
| K3 `_slug` stops refusing `ORPHAN` | killed (equivalence test) |
| K4 `safe_slug` without its `is_absolute` test | survived: **equivalent mutant** (see field 7) |
| K5 a private model helper read across modules | killed (check c) |
| K6 `acknowledge_pending` mutates its input | killed |
| K7 `reopen_pending` mutates its input | killed |

## Focused run 1: 17 failures (fixed)

- **What failed:** `focused-run1-17failed.txt` lists 12 failures, plus 2 subtest failures, in
  `tests/incremental/test_pending_invalidations.py` and `tests/translations/test_pending_invalidations_native.py`. Both read
  `p.FIELD` through the alias `pending_invalidations as p`, which my reference grep missed: it searched only the
  aliases `pending` and `pending_invalidations`.
- **Fix:** both files now read `ReceiptField.INVALIDATION_STATE` (3 and 4 sites), and the two files pass
  (16 passed, 2 subtests).
- **Re-check of every alias:** `grep -rhoE "pending_invalidations as \w+"` finds the aliases `p` (4) and `pending` (5).
  No moved name is read through any alias in tools, tests or build_files. The one exception is the historical
  generator under `tests/translations/data/`, which runs only against an exported old commit.
- **Gap noted:** check h applies only to production modules, so test code reading a retired name is caught by the
  test run itself, not by the architecture check.
