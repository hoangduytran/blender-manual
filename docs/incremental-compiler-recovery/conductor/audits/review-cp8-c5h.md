# CP8 C5h: independent review (identity-checked publication of staged files)

- **Reviewer:** independent; did not write C5h. Applied `.cursor/rules/*.mdc`, `independent-review`, `code-retirement`
  and `robustness-guidelines`.
- **Patch:** `$S/cp8/c5l/C5h/patch.patch`, sha256 `2e871cd75ba08a13b9ca00d8febb803c20c97bef0fc20f6ef665902cafbff14c`
  (verified). Applied with `git apply --3way` on e980f5a5c in fresh detached worktrees `$S/cp8/c5h-review/wt` (suite)
  and `.../mt` (mutants); 9 files, +251/−113, clean. Base comparisons in `.../bt` (e980f5a5c, unpatched).
- Line numbers below are in the patched tree.

## Verdict: **accept after fixes** (two should-fix items, both small; no blocker)

No durability ordering is weakened, every old call site moved to the owner, and the architecture report has no
PROBLEM line. The two should-fix items are a contract that `publish_staged` states but does not keep for an absent
target, and a missing test of the one property `stage_file` exists for: its data sync.

## Findings

### SF-1 (should fix): `publish_staged` renames through a linked parent when the target is absent, then raises

`tools/common/durability.py:518-523`. When `before is None`, `previous_version(target)` returns `None` at the
`lstat` (before `file_version`'s canonical check), so a target whose **parent is a symbolic link** passes the check,
`os.replace` publishes through the link, and only the post-rename `file_version(target)` (line 523) raises
`RuntimeError: Linked render artifact`. Reproduced: stage → `publish_staged(stage, link/new.html, None)` renamed the
file into `real/` and then raised.

- The docstring (line 516: "is linked … Nothing is renamed") and the commit message ("refuses a linked or
  non-canonical target") both claim the refusal happens before any rename. For an absent target it does not.
- English lane: `publish_edit` (`mihr_english.py:487`) is the only caller that can pass `before=None` (a new page).
  A raise there leaves tree and page renamed, their directories unsynced and the environment not replaced: the
  same state as the kill matrix's "after a replaced file", so native Sphinx recovers. **Not reachable in
  production** (§5a: the page path is under the resolved `outdir`), and before C5h the same input published with no
  error, so this is not a regression of production behaviour; it is a stated guarantee that does not hold.
- Fix: for `before is None`, check the parent before the rename, e.g.
  `parent = target.parent; if parent.resolve(strict=True) != parent: raise RuntimeError(f'Linked render artifact:
  {target}')` and take `device` from `parent.lstat()`. Add a case to
  `test_a_staged_file_is_published_only_onto_its_own_canonical_target`: absent target through a linked parent is
  refused and nothing is renamed. (Alternatively, narrow the docstring and commit message; the code fix is
  preferable and is two lines.)

### SF-2 (should fix): no test fails when `stage_file` stops syncing data

Mutants R1 (drop `sync_fd` in `stage_file`) and R2 (drop the `flush` before it, which leaves the text-mode native
index's buffered bytes unsynced) **survive** `test_durability`, `test_mihr_english` and `test_mihr_multidoc_native`.
This gap is **pre-existing**: the same mutant on the base's private `_stage`/`_sync` (B1) also survives. But C5h makes
`stage_file` *the* staged write of both lanes, and its data sync is its reason to exist, so it should carry its own
test: e.g. in `tests/translations/test_durability.py`, a spy on `durability._sync` (as
`test_the_staged_page_is_synced_before_its_rename` does) asserting that one sync of the staged file's descriptor
happens after the last write, in both binary and `text=True` modes (a spy that records `os.fstat(fd).st_size` at sync
time distinguishes R2).

### Notes (no change required; record or follow up)

- **N1, duplicated constant.** `durability._PERMISSION_BITS` (`durability.py:71`) and `mihr_keys.PERMISSION_BITS`
  (`mihr_keys.py:23`) are the same 0o777. The layer reason holds for one direction only: `prewarmed_sphinx` could
  import the owner's constant (made public) and `mihr_keys.PERMISSION_BITS` retire. §3a field 7 says "duplication:
  none"; either record this one as remaining, or retire it in a follow-up.
- **N2, English directory syncs untested (pre-existing).** R7/R8 (drop `publish_edit`'s batch directory sync or the
  environment directory sync) survive; B7/B8 survive on the base too. The multi lane's equivalent (R9) is killed by
  the kill matrix. Not caused by C5h; worth a trace test in a later increment.
- **N3, text-mode bits untested.** R12 (no `fchmod` for `text=True`) survives; the native index is normally 0o644,
  equal to the default umask result. Low risk.
- **N4, D5 error type.** A missing multi-document destination was `FileNotFoundError` at staging; it is now
  `RuntimeError` at publication. No caller catches `FileNotFoundError` around `_publish_files` (checked); the ticket
  stays pending and recovery is native, as before.
- **N5, profile phase.** `sync_staged_file` → `stage_file` and now spans the write. No code consumer in `tools/`,
  `tests/` (including `tests/conductor`) or `docs/`, and no analysis script under `$S/cp8`; only historical run logs
  (`$S/cp8/c4p4/.../watcher-*.log`) contain the old name, so profiles from before and after C5h are not comparable
  by phase name. Record it with the next timing comparison.

## Checks requested

1. **Durability ordering (line by line).**
   - English: every staged file is synced before any rename: tree and environment by `stage_file` (`sync_fd` at
     `durability.py:496`), page by `fsync_path` (C5h-0, unchanged), index by `stage_file(text=True)`, Find by its own
     writer. Renames tree → page → index → Find, then one sync per parent, then environment and its directory: the
     same order as the base. Kill after each step leaves the old or new version per file, never a partial file
     (rename of a synced inode).
   - Multi: `_publish_files` unchanged apart from the function name; parents synced after the loop, then re-verified.
   - `write_native_environment`: base = `replace_file(sync_parent=False)` + `fsync_path(dir)` = data sync, rename,
     `sync_directory(nofollow=True)`. After = `replace_file(nofollow=True)` = data sync, rename,
     `sync_directory(parent, nofollow=True)`. Identical sequence; an exception after the rename still propagates
     (the temporary unlink in `replace_file`'s handler finds nothing and is suppressed).
   - Unchanged or better; no physical power-loss claim is made or implied.
2. **Identity check.** `previous_version` (lstat, regular file, canonical path) equals the staged-against version,
   and the stage's `lstat().st_dev` equals the target version's device. Refuses a replaced target (R5 killed), a
   different device (R4 killed), a target that appeared when `before is None` (R14 killed), a linked existing
   target (R6 killed). TOCTOU: the window between the check and `os.replace` is the same as in both old helpers; no
   worse. Gap: SF-1.
3. **Permissions.** `fchmod(destination.stat().st_mode & 0o777)` when the destination exists (as the English
   `_stage`; the multi `_write_stage` raised instead, D5). When it is absent the file keeps `open('x')`'s
   0o666 & ~umask (tested at umask 022 → 0o644). setuid/setgid/sticky are masked off (R13 equivalent: never set on
   these outputs).
4. **Retired code.** No caller of `_stage`, `_replace`, `_stat`, `_publish` or `_sync` remains in `tools/` or
   `tests/`; no alias or forwarding shim; the five qualified retirements are enforced by the architecture test.
   `stage_file` (3 production callers + `_write_stage`), `publish_staged` (2 modules), `replace_file(nofollow=)` (1)
   and `_PERMISSION_BITS` (1) are each used. `os`, `sync_fd`, `PERMISSION_BITS`, `file_version` imports removed
   where unused (pyflakes clean on the four production files). `_write_stage` is a profiling wrapper, not a second
   mechanism.
5. **Updated fakes and fault injectors.**
   - `test_mihr_authoritative_faults._MATERIALIZE_FAULT` now hooks `durability.sync_directory`. `replace_file`
     calls the module global, and `materialize` makes no other durability-internal `sync_directory` call on the
     doctree directory, so the kill fires at the same point: after the rename, at the directory sync. Proof: the
     `directory-sync` cases still end in SIGKILL with `native.exists()` true; and R11 (no directory sync at all)
     is killed.
   - The multi fault patches `mihr_multi_render.publish_staged` (the name the lane calls); R9 shows the kill
     matrix still detects a missing directory sync.
   - The keyword-forwarding changes to `_syncs`, `sync_receipt` and the per-file spy are signature-only.
   - The other-device double now overrides `lstat`, matching what the code calls; R4 is still killed.
6. **D3 tests.** Meaningful: R3 (`file_version` on the stage, the C5h-0 `/var` failure) is killed by the
   linked-stage test; R6 (identity without the canonical check) by the linked-target test; M10 (author) by the
   linked-environment English test. `test_an_english_edit_through_a_linked_build_root_publishes_every_target`
   exercises all five targets including Find.
7. **§3a fields, baselines, report.** Seven fields present in `pre-commit-review.md` and `commit-message.txt`
   (field 7: see N1). `RENAMES` 24 → 21 and `RETIRED_SYMBOLS` 54 → 59 match the code; architecture tests 50 passed.
   `test_architecture.py` report: **0 PROBLEM lines**; its diff against the base is exactly the three removed rename
   sites (`environment_git::write_native_environment`, `mihr_english::_replace`, `mihr_multi_render::_publish`).
8. **Git persistence on/off, recovery.** `publish_edit`'s pin path is unchanged (`edit.check`, the environment
   identity before `edit.commit`, `drop_native` before any rename, the pin acknowledgement after). Multi proofs,
   receipts, acknowledgements and pending invalidations are untouched; `before`'s type change (tuple → list) is
   compared only with itself. The edit-pin, partial-pin, authoritative-fault and environment-Git tests pass in the
   full suite.

## Mutants (reviewer's own; `$S/cp8/c5h-review/mutants.py`, `out/mutants.txt`, `out/base-mutants.txt`)

| # | Mutant | Result |
|---|---|---|
| R1 | `stage_file` without `sync_fd` | **survived** (SF-2; base B1 survives too) |
| R2 | `stage_file` syncs before `flush` | **survived** (SF-2) |
| R3 | `file_version` on the stage | killed (linked-stage, other-device tests) |
| R4 | device check skipped | killed |
| R5 | identity check skipped | killed |
| R6 | lstat-only identity (no canonical check) | killed |
| R7 | English batch directory sync removed | survived (N2; base B7 survives) |
| R8 | English environment directory sync removed | survived (N2; base B8 survives) |
| R9 | multi batch directory sync removed | killed (kill matrix `html-directory-before`) |
| R10 | `replace_file` ignores `nofollow` | killed |
| R11 | `write_native_environment` with no directory sync | killed |
| R12 | no `fchmod` in text mode | survived (N3) |
| R13 | mask 0o7777 | survived (equivalent in practice) |
| R14 | `before is None` accepts an existing target | killed |
| R15 | English page without its C5h-0 sync | killed |
| R16 | returned version taken before the rename | killed |

Author's M1–M12 (`controls.txt`) are consistent with these.

## Tests run

- Focused (mt, unmutated): `test_durability`, `test_mihr_english`, `test_mihr_authoritative_faults`,
  `test_mihr_multidoc_native`, `test_architecture`, `test_incremental_compiler_native`, `test_environment_git`:
  **231 passed**, 19 subtests.
- Full suite (one run, `run-suite.sh`, exact e980f5a5c + patch, `out/full.txt`): HEAD e980f5a5c with the 9 patch paths uncommitted (staged by `git apply`; the
  record reads "uncommitted paths: 9", which is the patch itself). 1669 collected; **1667 passed, 2 skipped**,
  50 subtests, exit 0, 205.5 s. Load 2.13 / 2.45 / 3.08 at the start and 5.24 / 3.91 / 3.56 at the end. This is
  the same count as the author's run on 7bc5d4d18 + L3c-3 + C5h.
- Not run: Reduced Manual LiveHTML qualification (the author defers it to the Conductor); no Full Manual; no timing.
- Worktrees `wt`, `mt` and `bt` were removed after the review. Mutant scripts and outputs stay under
  `$S/cp8/c5h-review/` (`mutants.py`, `base_mutants.py`, `out/`).

## Verification (revision 2)

This checks the fixes only; it is not a new full review, and no full suite was run.

- **Patch:** sha256 `136284cd3fb6da4ba8e74f311cdd7ee4f6d94ecf57f418e6ef039950ba023481` (verified). Applied with
  `--3way` on e980f5a5c in a fresh worktree `$S/cp8/c5h-review/v2`: 11 files, +310/−117, clean.

**Verdict: accept.** SF-1 and SF-2 are fixed. N1, N2 and N3 are closed as well. Nothing new is open.

| Item | Change | Check | Result |
|---|---|---|---|
| SF-1 | `publish_staged` with `before is None` requires `target.parent.resolve(strict=True) == target.parent` and takes the device from `parent.lstat()` (`durability.py:521-527`) | my repro: `publish_staged(stage, link/new.html, None)` | **refused** before the rename ("Linked render artifact"); nothing appears in `real/`; the stage is kept; a canonical absent target still publishes |
| SF-1 test | a case added to `test_a_staged_file_is_published_only_onto_its_own_canonical_target` | mutant R17 (the parent check removed) | killed by that test |
| SF-2 | `test_a_staged_file_syncs_all_its_data_and_takes_the_destination_bits[False/True]`: a spy on `durability._sync` records the inode and size at sync time | R1, R2 | **killed** (each by `[False]`; the same assertion covers `[True]`) |
| N3 | the same test sets the destination to 0o640 | R12 | **killed** by `[True]` |
| N2 | `test_mihr_english.py::test_every_replaced_files_directory_is_synced_after_its_rename` | R7, R8 | **killed**. The test checks the order: the batch renames, then the html and doctrees syncs, then the environment rename, then its directory sync |
| N1 | `durability.PERMISSION_BITS` is public; `prewarmed_sphinx` imports it from `common.durability`; `mihr_keys.PERMISSION_BITS` is removed and retired as `mihr_keys::PERMISSION_BITS`; floor 59 → 60 | see below | complete |

**N1 in detail.**
- `git grep` (excluding `tests/project_files`) finds no `mihr_keys.PERMISSION_BITS`, no import of it, and no
  `_PERMISSION_BITS`.
- The only users of `PERMISSION_BITS` are `durability.py:71` (the definition) and `durability.py:493`,
  `prewarmed_sphinx.py:34` (the import) and `prewarmed_sphinx.py:472`.
- `common/durability.py` imports nothing from `translations`, so the layer direction is right:
  `translations` → `common`.
- There is no alias or re-export in `mihr_keys`.
- pyflakes is clean on the six production files.
- `RETIRED_SYMBOLS_FLOOR = 60` matches the six C5h entries.

**Re-run mutants** (outputs in `$S/cp8/c5h-review/out/mutants-v2.txt`)

| Group | Mutants | Result |
|---|---|---|
| Survived in revision 1 | R1, R2, R7, R8, R12 | **all killed** |
| Changed code, re-run | R3, R4, R5, R6, R14, R16, and the new R17 | all killed |
| Not re-run | R13 | its target string was renamed with N1; it is an equivalent mutant in any case |

**Tests.** Focused: `test_durability`, `test_mihr_english`, `test_architecture`, `test_prewarmed_sphinx`,
`test_mihr_multidoc_native` and `test_mihr_authoritative_faults` gave **203 passed**. The architecture report has
**0 PROBLEM lines**, and it is identical to the revision-1 report.

The `v2` worktree was removed after the check.
