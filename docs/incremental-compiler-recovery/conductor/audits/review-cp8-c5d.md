# Independent review: CP8 C5d (mandatory item M3, the last runtime import cycle)

**Verdict: ACCEPT.** I found no blocking finding. The non-blocking findings below can be fixed now or recorded.

## Scope

| Item | Value |
|---|---|
| Patch | `S/cp8/c5l/C5d/patch-5259d3ba1.patch` |
| Patch sha256 | eb6f0b30d06c187eb0c8e7ecba023aae5c8a4a4dead8b817f90a125495377cee (verified; byte-identical to `R/tests/project_files/c5-c5d/patch-5259d3ba1.patch`) |
| Patch size | 21 files, +454/−325 |
| Base | 5259d3ba13e6d1a0ff8ab2eeb74b96af1b1d7f08 |
| Records read | `architecture-review.md` §7, `pre-commit-review.md`, `lock-proof.txt`, `controls/` |

## Method

I worked in my own detached worktrees, `S/cp8/review-c5d/{base,new}`: the base, and the base with the patch applied
through `git apply --index`. I re-derived every check myself. I did not reuse the author's scripts as proof
(independent-review §24.1). My evidence is in `S/cp8/review-c5d-evidence/`.

1. **Differential behaviour probe** (`diff_driver.py`). The same deterministic battery ran against base and new,
   with `uuid.uuid4` seeded so that epochs are reproducible. It covers:
   - **Slug rule:** 200,020 values. These are random strings over `a b / . \ \x00 space é \ud800 : ~ \n ORPHAN`, of
     length 0–7, plus these edge cases:
     - 100,000-character strings, `'/'*5000` and `'a/'*5000`;
     - the non-strings `None, 0, 1.5, b'a', ['a'], ('a',)`;
     - `∕`, fullwidth dots, `C:\a`, UNC paths, a zero-width space and a combining dot.
   - **`validate`:** 20,000 random states under each status: `COMPILED`, `PREPARED`, `'bogus'` and the plain string
     `'compiled'`.
   - **`load`:** 5,000 cases. They cover a missing field, damaged state, the schema-1 migration with baseline
     documents, `PREPARED` with `PLANNED_SHARDS`, and unsafe slugs that raise outside the `try`.
   - **`prepare` and `complete`:** 5,000 chains, with and without `prepared`.
   - **End to end on real receipt files:** 3,000 cases of `acknowledge_locked` and `reopen_locked`. They use random
     tokens (wrong language, wrong epoch, wrong generation, wrong fingerprint), random documents, `success` values,
     `fragment_base`, `environment_pin`, `native_environment` and `partial`. Each case records:
     - the return value, or the exception type and message;
     - the exact bytes of the receipt file afterwards.
2. **Static comparison:**
   - an AST comparison of every moved function, before and after;
   - a byte comparison of the `LOCKS` block;
   - counts of `flock`/`lockf`/`render_lock(`/`durable_json(`/`_read(` per module.
3. **Consumer search:**
   - every alias of `pending_invalidations` (`p`, `pending`);
   - `getattr`/`setattr`/`monkeypatch.setattr`;
   - string references, `sitecustomize`, shell and Makefile;
   - stored literals `invalidation_state` and `mihr_fragment_base`.
4. **Collection per file**, base against new (`collect-*.txt`).
5. **Focused run:** every test file that imports a changed production module, 35 files. I left out
   `tests/repeatable/test_repeatable_sphinx_build.py` (a real build), which leaves 34 files. The command was
   `pytest -n 4`. The suite lock was free (owner mode `suite`, not `measure`).
6. **My own mutants** (`mutants.py`, `mutants.txt`), run on 12 consumer test files. The worktree was restored
   afterwards, which I verified.

## Results

### Behaviour is preserved bit for bit

- **Probe output:** the outputs of base and new are byte-identical. Both have sha256
  `7e4cf9ac6ea5b21f0562d48d033e202a64cefeb1a960ff5e2ba4887e5db124a4`, with 0 differences in every section.
- **Stored spellings:** `invalidation_state` and `mihr_fragment_base` are unchanged. `PENDING_SCHEMA == 1 == VERSION`.
- **Old receipts load:** receipts written by the base are read identically by the new code, and the reverse holds.
  - The written receipt bytes are identical in all 3,000 end-to-end cases, so each side reads exactly what the other
    writes.
  - The historical fixtures `tests/translations/data/edit_pin_receipts_5ea90b0e2/{before,after}.json` and
    `compiler_pickles_94efaefa3/vi.compile-receipt.json` still pass.
  - Mutants X1, X2 and X3 below show that those fixture tests pin each spelling and the schema.
- **Exception types and messages:** they are identical on every error path the probe reached. In the end-to-end
  set these are `RuntimeError` (stale ticket, fingerprint mismatch, superseded pin, no or damaged receipt) and
  `ValueError` (unsafe slug, outside the ticket, invalid generations).
- **Check order:** mutant X8, which swaps the ticket and the outside-ticket checks, survives the tests. The
  differential probe confirms that the patch keeps the original order.

### The moved code is AST-identical

- **Identical as moved:** `_integer`, `_docs`, `_valid_fingerprint`, `_validate_generations`, `_valid_pending`,
  `_needs_new_generation` and `_pin_covers`.
- **Identical after renaming:** `empty_pending_state`, `validate_pending`, `prepare_pending` and `complete_pending`
  match their old forms once the names `FIELD`, `VERSION` and the old function names are normalized.
- **`load_pending`:** differs only in `FIELD` → `ReceiptField.INVALIDATION_STATE`.
- **`_ticket_current`:** differs only in `cfg` → `language` (`cfg.language` → `language`).

### The extracted functions are pure and keep the old semantics

- **`acknowledge_pending`:**
  - It is the former inline block, in the same order. It works on a `deepcopy`.
  - The old code mutated the fresh copy that `_read` → `load` → `validate` returned, so the persisted result is
    the same.
  - The inline code discarded the return value of `validate(state, COMPILED)`, and so does the new code.
- **`reopen_pending`:** it returns `(added, state)`.
  - When nothing is added, it returns the caller's state object unchanged, and `reopen_locked` returns `set()` as
    before.
  - Otherwise it works on a copy and returns `validate_pending(copy)`. The old code stored the `deepcopy` that
    `validate` returned, so the persisted result is the same.
- **No locks, files or globals:** neither function takes a lock, touches a file or reads a global. The only side
  effect in the model is `uuid4` in `empty_pending_state`, which was there before.
- **Purity is tested:** the author's K6 and K7 kill a mutant that drops the copy.

### The `_slug` → `safe_slug` equivalence is total

- **Reasoning:**
  - The old rule refused non-strings, `ORPHAN`, the empty string, a leading `/`, `\` or NUL, and any `''`, `.` or
    `..` segment.
  - The new rule is `isinstance(v, str) and v != ORPHAN and safe_slug(v)`.
  - `PurePosixPath(s).is_absolute()` is true exactly when `s` starts with `/`. A leading `//` is also absolute.
  - `os.curdir` and `os.pardir` are `.` and `..` on every platform.
  - `PurePosixPath` accepts every `str`, including lone surrogates and NUL, without raising.
- **Probe:** over 200,020 values there were 0 differences, and both rules return only `bool` (74,297 `True`).
- **K4 is an equivalent mutant, as recorded.** Removing the `is_absolute` test from `safe_slug` changes nothing for
  strings: a leading `/` always yields an empty first segment.
  - It is not equivalent for non-strings. `PurePosixPath(non-str)` raises `TypeError`, while the mutant gives
    `AttributeError` or `False`.
  - That matters to callers of `safe_slug` that do not check for `str`, for example
    `mihr_multi_proof.py:61, 237`. It does not matter to `_slug`, which checks first.
  - The C5d claim ("equivalent within `_slug`'s domain") holds. K4 predates C5d.

### No consumer is missed

- **Searches:**
  - **Retired names:** no read through any alias (`p.`, `pending.`, `pending_invalidations.`) in `tools/`, `tests/`
    or `build_files/`.
  - **Dynamic access:** no `getattr` or `setattr` on the module.
  - **Monkeypatching:** the only `monkeypatch.setattr` on `pending_invalidations` is
    `tests/livehtml/test_language_renders.py:123`, which patches `ticket`, a name that still exists.
  - **Other files:** no `sitecustomize`, shell or Makefile references.
- **Stored literals in test harnesses** (`tests/conductor/soak.py:72`, `reduced_workloads.py:89`,
  `manual_*.py`): they use the unchanged spellings.
- **Remaining reference:** the historical generator `tests/translations/data/edit_pin_receipts_5ea90b0e2/generate.py:66`
  still reads `pending.FRAGMENT_BASE`. It runs only against an exported old commit, and the record says so. That is
  acceptable as historical evidence.
- **pyflakes:** the results on all changed files are identical before and after the patch; the patch adds no
  warning.
- **Imports:** `incremental_compiler` still uses `pending.render_lock`, so its alias import is live.
- **Import cost:** importing `pending_invalidations` now also loads `translations.compiler_receipt`. That module
  brings in no new `sphinx`, `babel` or `livehtml` module. It is the only addition to the import set I checked
  (`common.*`, `translations.*`, `livehtml`, `sphinx`, `babel`).

### Lock ordering and `LOCKS` are unchanged

I verified this myself rather than from `lock-proof.txt`.

- **`LOCKS` block:** its bytes are identical (same length and hash).
- **Call counts per module, base → new:**
  - `flock`: 1 → 1 in `pending_invalidations` and 0 → 0 in `compiler_receipt`;
  - `render_lock(`: 3 → 3;
  - `durable_json(`: 2 → 2 in each module;
  - `_read(`: 4 → 4.
- **Unchanged locking functions:** `render_lock`, `ticket`, `ticket_locked` and `acknowledge` are AST-identical.
  `render_snapshot_locked` lost only its function-level import.
- **The moved model:** it makes no lock or I/O call.
- **Call order:** the rewrite in `acknowledge_locked` and `reopen_locked` keeps its order, which is
  `_read` → transition → field updates → one `durable_json`.

### Count: 1739 collected, as stated

- **Totals:** base 1701, new 1739.
- **Per file:** collection is identical in every file except the new `tests/translations/test_pending_state_model.py`
  (+38). The 12 retargeted test files keep their exact counts, so no test was deleted.

### Focused run and controls

- **Focused run:** 34 files, **557 passed, 21 subtests passed**, exit 0, in 250 s (`focused-new.txt`).
- **The author's controls:** K1, K2, K3, K5, K6 and K7 are killed in the record. I re-examined K4 above.

| My mutant | Result | What it shows |
|---|---|---|
| X1 spelling `invalidation_state` changed | KILLED (`test_mihr_edit_pins::test_an_old_receipt_…identical_bytes`) | the stored spelling is pinned |
| X2 spelling `mihr_fragment_base` changed | KILLED (same test) | the stored spelling is pinned |
| X3 `PENDING_SCHEMA` 1 → 2 | KILLED (same test) | the schema value is pinned |
| X4 `reopen_locked` no longer drops the fragment base | **SURVIVED** | see F-2 |
| X5 `acknowledge_pending` skips its final validation | **SURVIVED** | see F-2 |
| X6 `acknowledge_pending` ignores `pinned` | KILLED (`test_mihr_partial_pins`) | |
| X7 `reopen_pending` returns an unvalidated state | **SURVIVED** | see F-2 |
| X8 the order of the stale-ticket and outside-ticket checks swapped | **SURVIVED** | the differential probe confirms the patch keeps the order; see F-2 |

## Findings

### F-1 · non-blocking (should-fix or record) · `tests/architecture/test_architecture.py:cycle_violations` (lines 873–882) and `NegativeControls.test_a_*`

**Problem.** With `ALLOWED_FEEDBACK_EDGES` and `CYCLE_EDGES` empty, three branches of check a have no live negative
control any more:

- "gained kind(s)" (line 878);
- "a widened debt edge" (line 882);
- "New import inside a cycle" for a listed pair (line 865).

The patch removed two controls:

- the "widened debt edge" plant;
- the "dropped feedback edge" case in `test_a_entries_must_still_match`.

Their replacement plant tests only "Unlisted runtime import cycle".

**Failure scenario.** A later change adds a feedback-edge entry, with a reason, under the ceiling rule. A
regression in the names or kinds comparison (lines 874–882) would then go unnoticed, because no test exercises it.

**Remedy.** Choose one:

- keep a synthetic control that passes a hand-built `allowed` dict and graph (as `test_a_entries_must_still_match`
  already does for extras); or
- retire the dormant allowlist machinery under `code-retirement`, since the ceiling is 0.

Record whichever is chosen.

### F-2 · non-blocking (note, coverage predates C5d) · `tools/translations/compiler_receipt.py:516`, `:556`; `tools/translations/pending_invalidations.py:152`

**Problem.** X4, X5, X7 and X8 survive the consumer tests. The behaviour is unchanged: the differential probe proves
base equals new on all those paths. But the tests do not pin:

- the fragment-base drop on reopen;
- the error order of the ticket checks;
- the final validations.

**Where the validation matters.**

- **In `reopen_pending`:** the probe shows a reachable `ValueError('Invalid pending document generations')`. It occurs
  when a document is reopened while `rendered_generation == compiled_generation`. The probe hit it in 137 cases,
  identically in base and new.
- **In production:** the only caller is `environment_authority.py:566`, under a partial pin, where something is
  still pending. So the state looks unreachable there today.

**Failure scenario.** A later simplification removes `validate_pending` from `reopen_pending`, "because the model is
pure and validated on load". The next `reopen_locked` on a fully rendered state would then persist a pending entry
at the rendered generation, which every later `_read` reports as "Damaged pending state". No test would fail.

**Remedy.** The extraction makes these cheap unit tests in `test_pending_state_model.py`:

- reopen on a fully rendered state raises `ValueError`;
- a stale ticket wins over an outside-ticket document;
- reopen drops `mihr_fragment_base` (in `test_pending_invalidations_native`).

### F-3 · non-blocking (note) · `tools/translations/compiler_receipt.py:487` `acknowledge_pending`

**Problem.** The pure model consumes a `RenderTicket`, which `pending_invalidations` (the higher module) defines.
It reads the ticket by duck typing, with no import, so no edge or cycle arises.

**Assessment.** This matches the ruling, which keeps `RenderTicket` with the render side. Moving the dataclass down
is not required, and doing it only for symmetry would breach the 13:25 principle. Recorded so that a later reader
does not "fix" it with an upward import.

### F-4 · non-blocking (note) · `pre-commit-review.md` K4 row

**Problem.** "Equivalent mutant" is true only within `_slug`'s domain (strings). For non-string arguments the
`is_absolute` call changes the exception type. Callers of `safe_slug` such as `mihr_multi_proof.py:61, 237` can pass
dictionary keys or list items without a `str` check.

**Failure scenario.** None today: JSON keys are strings. The record should say "equivalent for `str` inputs".

## The owner's 13:25 principle ("consolidate responsibilities, not names")

- **No private name made public:**
  - `_docs` and `_integer` stay private, and every caller of them now sits in `compiler_receipt`.
  - The new public names are needed by the other module: `acknowledge_pending` and `reopen_pending` (called by
    `pending_invalidations`), and `PENDING_SCHEMA` (used by the new test). `validate_pending` and the other moved
    functions were already public as `validate` and so on.
- **No alias, re-export or forwarding wrapper:** `acknowledge_locked` and `reopen_locked` keep real I/O
  responsibilities.
- **`PRIVATE_BASELINE`, `LAYER_BASELINE` and `ALLOWED_FORWARDING`:** unchanged.
- **Catalogues:** `CYCLE_EDGES` 2→0, `ALLOWED_FEEDBACK_EDGES` 1→0, `RETIRED_SYMBOLS` floor 62→78, as stated. I
  counted the 16 retired entries in the diff.

## Earlier findings

None open against this lane.
