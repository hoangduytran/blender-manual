# Independent review: CP8 C5 PE-1 (`common.scratch.process_exists` hardening)

```
Scope:    patch.patch sha256 abd1418d050374675087e9dacf5a506d4f09ae739b75cd00f401af33c7ca5a4f (verified) on d8c2bdacb:
          tools/common/scratch.py (process_exists), tests/test_common_scratch.py,
          tests/translations/test_environment_git_abandoned.py, tests/translations/test_prewarmed_sphinx.py.
Worktree: $S/cp8/pe1-review/wt (detached d8c2bdacb, git apply --check then apply); mutants in an isolated copy.
Method:   read the diff and every caller of process_exists (grep over tools/, build_files/, tests/); probe of raw
          os.kill(pid, 0) vs process_exists on Darwin / Python 3.14 (probe.py); probe of
          prewarmed_sphinx._stage_owner_alive / discard_stale_stages; 8 own mutants (mutants.py, mutants.txt);
          architecture report base vs after; pyflakes; full suite with the load recorded.
Rules:    .cursor/rules/*.mdc, independent-review, pre-commit-review §2/§3a, robustness-guidelines.
```

## Verdict

**Accept.** True ("cannot be told, keep") is the conservative answer for every production caller; no caller
waits on True. The change is two lines in the one liveness owner, and adds no edge or mechanism. One
should-fix item predates the patch and is correctly scoped to C5e-1 (F-2); I add one aspect to it that the
author's record does not mention (non-ASCII digits that `int()` accepts).

## Findings

| id | sev | where | problem | evidence |
|---|---|---|---|---|
| F-1 | note | `tests/test_common_scratch.py::test_an_id_of_zero_or_below_counts_as_running` | Only the `-2_000_000_000` case discriminates. `0` and `-1` pass without the guard, because `kill(0,0)` and `kill(-1,0)` succeed (own process group / every permitted process). My mutant P1 (`pid < 0`) survives as an **equivalent** mutant; the cases stay useful as documentation. | probe, `mutants.txt` |
| F-2 | **should-fix (pre-existing; C5e-1)** | `translations/prewarmed_sphinx._stage_owner_alive` | `str.isdigit()` is wider than `int()`. (a) A same-user folder `.english-edit-²-x` makes `int('²')` raise `ValueError`, which propagates from `discard_stale_stages` through `EnglishRenderer.__init__` (l.~833): **the renderer fails to start**. This crash path exists today and PE-1 does not change it. (b) Not in the author's record: Arabic-Indic or other Unicode decimal digits (`'٣'`) pass `isdigit()` **and** `int()` (→ 3), so the folder is judged by a PID that the producer (`stage_prefix`, ASCII `os.getpid()`) never writes. If PID 3 is absent and the stage is a leftover, it is **removed without proof**. Fix both with one parse: `owner.isascii() and owner.isdigit()` (as `serve_docs._process_id`) or a `[0-9]+` match, as `mihr_repository` already does. Both cases need a same-user folder under the doctree directory, so the severity is low. Deferring to C5e-1, which edits this file anyway, is acceptable if it is tracked in the ledger. | `probe.py`: `'²'` → `ValueError` from `discard_stale_stages`; `'٣'` → `_stage_owner_alive` False |
| F-3 | note | test helper `ResourceTemporariesTests.wait_for_exit` | The only `while process_exists(pid)` loop. It is bounded by `ORPHAN_EXIT_SECONDS` and gets a real child PID (> 0), so PE-1's new True paths cannot make it spin. Mutant P6 (dead read as alive) took 101 s and ended at the deadline: confirmed bounded. | `mutants.txt` |

## 1. Is True the conservative answer for every caller?

| Caller | Use of True | Can PE-1's new True loop or block? |
|---|---|---|
| `serve_docs.discard_stale_reload_markers` (l.1486) | `continue`: the marker is kept | No. `_process_id` already limits ids to 1..2**31−1, so neither new branch is reachable. |
| `mihr_repository` index-copy sweep in `retain` (l.527) | `continue`: the copy is kept | No. `[0-9]+` has no upper bound: before PE-1, a 20-digit id raised `OverflowError` out of `retain` (author's N2/N3 kill `test_index_copies_…`); now it is kept and the sweep goes on. |
| `prewarmed_sphinx._stage_owner_alive` (l.745) → `_discard_stages` | `continue`: the stage is kept | No. The same `OverflowError` fix applies (the stage test with `2**63`). |
| `tests/resources/test_resource_temporaries.wait_for_exit` | `while` loop with a deadline | Bounded (F-3). |

No caller treats True as "busy, wait and retry" without a bound. Every production use is
"skip this entry in a one-pass sweep", so keeping is the safe direction everywhere.

## 2. `kill(0, 0)` and `kill(-1, 0)`

Probed on Darwin (`probe.py`):

| id | raw `os.kill(id, 0)` | meaning | before PE-1 | after |
|---|---|---|---|---|
| 0 | ok | the caller's own process group | True (by accident) | True (guard) |
| -1 | ok | every process the caller may signal | True (by accident) | True |
| −own pgrp | ok | that group exists | True | True |
| -99999 | `ProcessLookupError` | no such **group** | **False: a wrong "dead"** | True |
| 2**31−1 | `ProcessLookupError` | no such process | False | False (unchanged, correct) |
| 2**31, 10**30 | `OverflowError` | not a C int | **exception** | True |
| 1 (launchd) | `PermissionError` | exists, another user | True | True |

- `kill(0,0)` and `kill(-1,0)` can only give a wrong "alive". That is the safe direction, and the guard now
  makes it explicit.
- Only a missing negative group gave a wrong "dead". No caller can pass a negative id today: the callers
  parse `[0-9]+`, `isdigit()` or `_process_id`. The guard is defence in depth that makes the docstring's
  contract hold for every int.
- `process_exists(False)` (a bool, which is an int) now returns True. No caller passes one.
- A positive id is never misread. A zombie (killed, not yet reaped) answers "alive", which only keeps a
  temporary longer.

## 3. The `isdigit()` crash path

**Yes, it exists today:** see F-2. PE-1 neither introduces nor fixes it. The `OverflowError` half of that path
*is* fixed by PE-1: the `99999999999999999999-x` stage is now kept. The author records the `'²'` case under
"Remains, and why" and proposes C5e-1. I accept the deferral, and add the Unicode-digit removal case (F-2b) to
the scope of that fix.

## 4. Negative controls and mutants

- **Author's controls** (`negative-controls.txt`; I did not reuse their script):
  - N1, no guard: the `-2e9` case fails.
  - N2, `OverflowError` not caught: the 3 large ids and both caller sweeps fail.
  - N3, base function: 6 fail.
  - The results are consistent with my probe.
- **My 8 mutants** (`mutants.txt`, 89 tests across scratch, prewarmed_sphinx, environment_git_abandoned, reload
  markers and resource temporaries):
  - Killed (6): P2 (guard returns False), P3 (guard removed), P4 (`OverflowError` → False), P5
    (`PermissionError` dropped), P6 (`ProcessLookupError` → True), P8 (every `OSError` read as dead).
  - Survived, equivalent (2): P1 (`pid < 0`; `kill(0,0)` gives True anyway) and P7 (`pid <= 1`; PID 1 gives
    `EPERM`, so True anyway, for a user who is not root).

## 5. Full suite under load

- Repo root, no path arguments (`python3 -m pytest -q -n 4 -p no:cacheprovider -rf -rs`).
- **1619 collected. Result: 1617 passed, 2 skipped (the known two), 0 failed, 48 subtests passed, 304.9 s.**
- Load average (1/5/15 min):

  | | time | 1 min | 5 min | 15 min |
  |---|---|---|---|---|
  | Start | 09:06:54 | 4.91 | **7.94** | 10.69 |
  | End | 09:12:00 | 13.29 | **11.42** | 11.51 |

  The 5-minute load was ≤ 10 at the start. It rose to 11.42 by the end, mostly from the suite's own 4 workers
  and other agents' processes; nothing failed.
- I waited for the 5-minute load to fall below 10 before starting (it had been 12.6).
- **Architecture report**, base d8c2bdacb vs patched:
  - Only two `lock common.scratch::…` lines differ, and only in their line numbers (91→96, 218→223).
  - 131 modules, 449/347 edges, the same SCCs, 0 `PROBLEM` lines.
- **pyflakes:** clean on the 4 files.

## 6. §3a fields

The commit message has all seven fields: Introduced, Superseded, Removed, Remains and why, Temporary or
experimental, Permanent coverage, Unnecessary complexity. They are accurate:
- There is no new symbol, edge or switch.
- The existing tests pass unchanged.
- "Remains" names the `isdigit()` parse and its destination (C5e-1).

Suggestion: extend that line with F-2b, Unicode digits that `int()` accepts.

## Cleanup

- The worktree was removed with `git worktree remove --force`.
- The probe, base archive, mutant copy and logs were moved to `$S/trash`.
- No process was signalled; the main checkout was not touched.
