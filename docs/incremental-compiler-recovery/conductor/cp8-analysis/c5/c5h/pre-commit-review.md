# CP8 C5h: one stage-and-publish mechanism: pre-commit review

- **Base:** 7bc5d4d18 (C5e-1) plus the L3c-3 patch (`../L3c3/patch.patch`, sha256 67ff8bd24e308d18…), because both
  change `tests/architecture/test_architecture.py`. Worktree `C5h/wt2`, uncommitted.
- **Patch:** `patch.patch`, relative to L3c-3. It was produced with a temporary index holding HEAD + L3c-3, so the
  real index is untouched. 9 files, +251/−113; the sha256 is in the hand-off. Files: `files.txt`.
- **Architecture review:** `architecture-review.md`, written before the code:
  - §1–§6: inventory, API, differences D1–D9, plan;
  - §5a: the D3 proof (`d3_probe.py`, `d3-probe.txt`);
  - §7: the decisions and the as-built design.
- **Decisions applied:**
  - D6: already done in C5h-0;
  - D7: option (b), as ruled;
  - D3: proven before the code.

## §2 addition inventory

| Kind | Item | Why | Why not existing |
|---|---|---|---|
| Function | `common.durability.stage_file` | the one staged write of the batch publishers | it replaces `mihr_english._stage` and the body of `mihr_multi_render._write_stage`; `replace_file` renames at once, and these lanes stage a whole batch first |
| Function | `common.durability.publish_staged` | the one version-checked rename | it replaces `mihr_english._replace` and `mihr_multi_render._publish` |
| Keyword | `replace_file(nofollow=)` | D7 (b): passes `sync_directory`'s existing `nofollow` through | it lets `write_native_environment` use the owner's directory sync without losing the link refusal |
| Constant | `durability._PERMISSION_BITS` (0o777) | the permission mask of a staged file | `common` cannot import `translations.mihr_keys.PERMISSION_BITS` (layer) |
| Tests | 6 (4 in `test_durability.py`, 2 in `test_mihr_english.py`) | D3, D4/D5, the exclusive create, D7 | — |

No new module, lock, switch, format or framework.

## Growth

- **Production:** +82 / −59.
  - `durability` +52 / −2: two functions, about 11 lines of code; the rest is docstrings.
  - `mihr_english` +11 / −28.
  - `mihr_multi_render` +12 / −24.
  - `environment_git` +7 / −5.
- **Tests:** +169 / −54, including the fake and fault-injector updates.
- **`RENAMES`:** 24 → 21. **`RETIRED_SYMBOLS`:** 54 → 59. **Architecture checks:** `test_architecture.py`, 50 passed.
  - No import edge is added: both lanes already imported `common.durability`.
  - `mihr_english` no longer imports `PERMISSION_BITS` from `mihr_keys`, nor `os`.

## §3a seven fields

1. **Introduced:** `stage_file`, `publish_staged`, `_PERMISSION_BITS`, `replace_file`'s `nofollow`, and 6 tests.
2. **Superseded:** the two lanes' stage writers and version-checked renames; `write_native_environment`'s separate
   directory sync.
3. **Removed:**
   - `mihr_english._stage`, `_replace` and `_stat`;
   - `mihr_multi_render._sync`, `_publish` and the body of `_write_stage`;
   - their now-unused imports;
   - three `RENAMES` entries.
   - The five names are retired (qualified).
4. **Remains, and why:**
   - `prewarmed_sphinx._atomic_target_page.handle_page` keeps its `RENAMES` entry: Sphinx writes the page by path,
     and the rename waits for its write proof.
   - `mihr_keys.PERMISSION_BITS` stays for that function.
   - `mihr_multi_render._write_stage` stays as a three-line profiling wrapper.
5. **Temporary or experimental code remaining:** none.
6. **Permanent behavioural coverage preserved:** yes.
   - The C3b durability ports now exercise `stage_file` and `publish_staged`.
   - The English kill matrix, the multi-document, edit-pin and fault tests, and the environment-Git tests pass.
7. **Unnecessary complexity or duplication:** none; two copies of each mechanism become one.

## Test and fake updates (not behaviour changes)

- `test_mihr_english.py::test_a_failure_before_the_environment_…` patches `mihr_english.publish_staged` instead of
  `_replace`.
- The `test_mihr_authoritative_faults.py` injectors were updated:
  - the multi-document fault patches `mihr_multi_render.publish_staged`;
  - the receipt `sync_receipt` and the materialization `sync_folder` accept and forward `sync_directory`'s keyword;
  - the materialization boundary now hooks `durability.sync_directory`, because `write_native_environment` no
    longer calls `environment_git.fsync_path`. Its `directory-sync` before/after cases still end in SIGKILL, so the
    hook fires at the same boundary.
- In `test_incremental_compiler_native.py`, the per-file `durability.sync_directory` spy forwards keywords.
- In `test_durability.py`:
  - the `_syncs` fake accepts keywords;
  - the C3b ports call the owner;
  - the other-device double overrides `lstat`, because `publish_staged` `lstat`s the stage.

## Evidence

- **Focused suites:**
  - `test_mihr_english`, `test_durability` and `test_architecture`: 116 passed.
  - `focused.txt`, run under `run-locked.sh build`, 21 files covering every user of the changed modules: 401
    passed, 1 skipped, and 4 failed.
    - All four failures were test fakes or injectors that did not accept `sync_directory`'s new keyword, or that
      hooked the old `fsync_path` boundary. They were fixed as listed above.
  - `focused-faults.txt`, the same three files rerun under the lock: **103 passed**, 19 subtests.
- **Negative controls:** `controls.py` → `controls.txt`. All 12 were killed:

  | Control | Killed by |
  |---|---|
  | M1 `before is None` as "anything goes" | the absent-destination test |
  | M2 no device check | the other-device port |
  | M3 no identity check | the concurrent-change port |
  | M4 no `fchmod` | the bits port |
  | M5 version taken before the rename | the bits port |
  | M6 `nofollow=False` in `write_native_environment` | the D7 test |
  | M7 `replace_file` ignores `nofollow` | the D7 test |
  | M8 the stage checked with `file_version` | the other-device port, and also, run separately, the linked-stage test (`Linked render artifact … link/stage/tree`) |
  | M9 the stage opened with `'wb'` | the planted-link test |
  | M10 the English identity back to `catalogue_capture.signature` | the linked-environment test |
  | M11 / M12 a private rename planted in either lane | check d/f |

- **D3:** `d3-probe.txt` (architecture review §5a). The permanent tests are
  `test_an_english_edit_through_a_linked_build_root_publishes_every_target` (page, doctree, `searchindex.js`, Find
  and environment) and `test_an_environment_argument_spelled_through_a_link_is_refused_before_any_write`.
- **Full suite** (`full.txt`, through `run-suite.sh`, on 7bc5d4d18 + L3c-3 + C5h): **1667 passed, 2 skipped**, 50 subtests, exit 0, 209 s; load at the end 6.49 / 5.81 / 5.98. The skips are the opt-in integration matrix and the re-wrap case.
- **Not done here:** Reduced Manual LiveHTML qualification (an English edit and a translated multi-document edit
  with Git on and off, live). The kill matrix and the Git-on/off fault tests ran as focused tests above. Running
  live is for the Conductor to decide.

## Rebase onto e980f5a5c (L3c-3 pushed as 9aa951936 + docs)

- Worktree `C5h/wt3` at e980f5a5c. `git apply --3way` applied every file cleanly. The patch is byte-identical
  (sha256 2e871cd75ba08a13…): the code tree equals the earlier base.
- RETIRED floor stays at 59 (54 + 5). If the logging stack (floor 55) lands first, C5h rebases to 55 + 5 = 60.

## Review of C5h (review-c5h.md): fixes and records

The patch is now sha256 136284cd3fb6da4ba8e74f311cdd7ee4f6d94ecf57f418e6ef039950ba023481. It has 11 files, +310/−117,
based on e980f5a5c.

- **SF-1 (fixed).** `publish_staged` with `before=None` now requires `target.parent.resolve(strict=True) ==
  target.parent` before anything is renamed, and takes the device from `parent.lstat()`.
  - Test: the case was added to `test_a_staged_file_is_published_only_onto_its_own_canonical_target`. An absent
    target behind a linked parent is refused, `real/new.doctree` does not exist and the stage is intact.
  - Control M13 (no parent check): killed.
- **SF-2 (fixed).** New test `test_a_staged_file_syncs_all_its_data_and_takes_the_destination_bits[False|True]`.
  - It spies on `durability._sync` and records `(st_ino, st_size)` of the synced descriptor. It expects exactly one
    sync, of the staged file, at its full size, in both binary and text mode.
  - M14 (R1, no `sync_fd`) and M15 (R2, sync before flush): killed.
- **N1 (fixed).** There is now one mask, `common.durability.PERMISSION_BITS`, made public. `prewarmed_sphinx` imports
  it, and `mihr_keys.PERMISSION_BITS` is retired: it is in `RETIRED_SYMBOLS` as `mihr_keys::PERMISSION_BITS`, and the
  floor goes 59 → 60.
  - The layer direction holds: translations depends on common.
  - Field 7 (duplication) now really is "none".
  - Rebasing onto the logging stack (floor 55) makes the floor 61.
- **N2 (fixed, cheap).** New test `test_every_replaced_files_directory_is_synced_after_its_rename`, a trace of
  `publish_staged` and `sync_directory` in `mihr_english`.
  - After the batch of renames, the html and doctrees directories are synced. The environment is renamed last, then
    its directory is synced.
  - M16 (R7) and M17 (R8): killed.
- **N3 (fixed by the SF-2 test).** The test sets the destination to 0o640 and checks the staged file in both modes, so
  R12 (no `fchmod` in text mode) is killed by `[True]`.
- **N4 (recorded).** A missing multi-document destination is now a `RuntimeError` at publication; before, it was a
  `FileNotFoundError` at staging. No caller catches `FileNotFoundError` around `_publish_files` (the reviewer checked).
  The ticket stays pending and recovery is native.
- **N5 (recorded).** The profile phase `sync_staged_file` is renamed `stage_file` and now covers the write as well as
  the sync. Profiles from before and after C5h are therefore not comparable by phase name. This is to be noted with
  the next timing comparison. No consumer reads the old name.
- **Controls.** `controls.py`: M1–M17 all killed (`controls.txt`).

## Live LiveHTML qualification (Reduced Manual, disposable clone)

- **Harness.** `qual/qual.zsh` and `qual/check.py`, run under `run-locked.sh build` with a FIFO ticket.
- **Clone.** `$S/cp8/c5l/L3b/rm`, synced from `C5h/wt3` with the review fixes. durability, mihr_keys,
  prewarmed_sphinx and mihr_english are byte-identical to the worktree.
- **D3.** The checkout and the build root are reached through a symbolic link: `qual/rm-link` → clone, with the build
  root `build/c5h-qual` under it.
  - A link *below* the project root is not possible: `prepared_tree` refuses a symbolic link on the managed root's
    path with "Invalid managed build root" (attempt 1, `qual/attempt1-linked-build-root-refused.log`).
  - So D3's reachable production case is a linked checkout, and that is the case exercised here.
- **Git on and off.** Off means `--non-authoritative`, the pickled environment. It is the path that runs the
  environment's `publish_staged`; the Git mirror stays on. The harness cannot turn Git fully off while MIHR is on.
- **English lane.** Needs `BF_LIVEHTML_MIHR_ENGLISH=1` (constants.ENV_MIHR_ENGLISH). Attempt 2 omitted it and ran
  native; it is set from attempt 3 on.
- **Rows.** All exit 0, `check.py` ok, no new hidden entry (no stage left), errors 0, RST and PO checksums unchanged.

| Row | MIHR evidence | Outputs replaced in the row, regular, canonical, same through the link |
|---|---|---|
| english-git | `MIHR English edit published` 2× each for en, vi, fr; round 0 vi+fr, round 1 en+vi+fr | en page, doctree, searchindex.js and Find; vi and fr page, doctree and searchindex.js |
| english-nogit | the same | the same |
| multi-git (3 pages, vi+fr) | `native` false in all 4 measured rounds; `synchronized HTML staged` vi 6, fr 5 | page, doctree, searchindex.js and Find for 3 pages × vi, fr |
| multi-nogit | the same | the same |

- The vi and fr Find index (`searchindex.pkl.gz`) is not rebuilt by an English RST edit. It is built from the
  catalogues, which the edit leaves unchanged. This is expected; Find is replaced in the multi-document rows.
- **Run on the pre-review code.** The run before the review fixes (attempt 3) gave the same results. It is kept under
  `qual/pre-review-code/`.
- **Load.** 1-minute load 3.5–5.6 during the rows (build mode, limit 10). No timing claim is made.

## Full suite (final patch 136284cd…)

`run-suite.sh C5h/wt3 full-review.txt`: 1670 passed, 2 skipped, exit 0. That is 1667 plus 3 new test items: the SF-2
test is parametrized twice, there is one N2 test, and the SF-1 case is added inside an existing test. The two skips
are the known ones.

## Rebase onto the logging stack tip 56f692ffd (L3e, L3f, LOG-CHK, L3g)

- **Worktree.** `C5h/wt4`, detached at 56f692ffdd11a7bdd5936be37ce6653fce5e698b. `git apply --3way` applied 10
  files cleanly.
- **Conflict.** One, in `tests/architecture/test_architecture.py`, where both sides append to `RETIRED_SYMBOLS` and
  raise the floor. Resolved by keeping both: the logging `debug_log` entry and C5h's six. The floor is set to 61.
  `len(RETIRED_SYMBOLS)` is 61.
- **Patch.** `patch-56f692ffd.patch`, sha256 d4ed4fd585805d959accd8c5a4516c3691464e9ee6dd99b8179645cb7a592238,
  11 files, +310/−117. The code hunks are unchanged.
- **Collected tests.** 1694 = 1685 (logging tip) + 9 from C5h: 6 from revision 1 and 3 from revision 2, the two SF-2
  parametrizations and the N2 test. The SF-1 case sits inside an existing test.
- **Focused checks.** Architecture and durability: 87 passed. Controls M1–M17: all killed (`controls-56f692ffd.txt`).
- **Full suite.** Not run here; the Conductor runs the exact-commit suite.
