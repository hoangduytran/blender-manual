# CP8 C5 PE-1: `common.scratch.process_exists` is total: architecture review

- **Base:** d8c2bdacb. Worktree `PE1/wt`.
- **Brief:** the Conductor's "`process_exists` hardening", raised in the L3c-1 review. Fold into L3c-2 only if the
  record justifies it.

## 1. Finding

`process_exists(pid)` calls `os.kill(pid, 0)` and maps `ProcessLookupError` to False ("dead") and `PermissionError`
to True. Probed on this machine (Darwin 25.6, Python 3.14):

| pid | `os.kill(pid, 0)` | `process_exists` today | Meaning |
|---|---|---|---|
| 0 | succeeds (own process group) | True | accidental |
| -1 | succeeds (every process we may signal) | True | accidental |
| -99999 | `ProcessLookupError` (no such group) | **False: "dead"** | a missing *group* is read as a dead *process* |
| 2**31 - 1 | `ProcessLookupError` | False | correct |
| 2**31, 2**63, 10**30 | **`OverflowError`** | **raises** | the caller's whole sweep stops |

Callers and what they can pass:

- `translations.mihr_repository.stale_temporaries` (index copies `.<lang>.<pid>-*.idx`): `pid` is `[0-9]+`, so never
  negative, but any length. A copy named with a 20-digit id raises `OverflowError` and stops `retain`'s whole
  temporary sweep (Git temporaries, other copies, creation stages): the run fails, nothing is removed.
- `translations.prewarmed_sphinx._stage_owner_alive` (English and environment stages): `owner.isdigit()`, so never
  negative, but any length: the same `OverflowError` stops `discard_stale_stages` at renderer start.
- `serve_docs` (reload markers): already bounds the id to 1..2**31-1 in `_process_id` (L3c-1), so unaffected.

The negative case is latent (no caller can produce it today), but the function's contract ("True when that cannot be
told") is wrong for it, and a future caller parsing `-?\d+` would remove a live owner's temporary. The overflow case
is reachable from a file name in a directory the sweep scans.

## 2. Design

Make the function total, inside its existing rule "True when it cannot be told":

- `pid <= 0` returns True before `kill` (0 and below name process groups, not a process).
- `OverflowError` joins `PermissionError` as "cannot be told", so True.

No caller changes; no new function, constant or switch. Keeping such a temporary is the conservative direction the
module's rule already takes for a reused id ("can only keep a temporary longer, never remove a live one").

Rejected: rejecting out-of-range ids with `ValueError` (every caller would need a handler, and the sweep would still
stop); bounding by `serve_docs._PID_MAX` (moves a serving constant into `common`, and macOS ids fit anyway; the
range check `serve_docs` does is about parsing its own marker, not liveness).

## 3. Fold or separate

**Separate item.** PE-1 changes one function in `common.scratch` and protects `mihr_repository` and
`prewarmed_sphinx`; L3c-2 changes `index_builder` and `shared_assets`, which do not call `process_exists` (they use
`OwnedScratch` lock liveness). Nothing in L3c-2 depends on PE-1, and a separate commit keeps each reviewable on its
own lane (C5 lifecycle vs C5 lifecycle-in-Sphinx).

## 4. Tests and negative controls

- `tests/test_common_scratch.py`: `test_an_id_of_zero_or_below_counts_as_running` (0, -1, -2 000 000 000) and
  `test_an_id_too_large_for_kill_counts_as_running` (2**31, 2**63, 10**30).
- Caller level (the sweep keeps the file and goes on): one extra entry in each existing sweep test,
  `test_index_copies_of_dead_processes_are_removed_and_others_kept` (`.vi.<2**63>-abc.idx`) and
  `test_a_stale_english_edit_stage_is_removed_and_nothing_else` (`<prefix><2**63>-huge`).
- Negative controls: N1 drop the `pid <= 0` guard; N2 drop `OverflowError`; N3 the base function.

## 5. Open finding (not fixed here)

`prewarmed_sphinx._stage_owner_alive` uses `str.isdigit()`, which is True for digits such as `²` that `int()`
refuses (`ValueError`), so a stage named `<prefix>²-x` would stop `discard_stale_stages` too. It is a parse fix in
the caller (`owner.isascii() and owner.isdigit()`), not liveness, and `prewarmed_sphinx` is also edited by C5e-1
and L3f; I propose it as a one-line addition to C5e-1, which edits that file anyway. Conductor to decide.
