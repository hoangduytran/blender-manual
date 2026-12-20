# Independent re-review: C4p-4c (patch4 ⊇ patch3, uncommitted, on HEAD 202ff3c7a)

Scope: the fixes for review-c4p4 S1–S5 and N1/N3/N5, auditor R35-1 and R35-2, the owner's requirements of 23:25
and 00:02, and the code-retirement gate of 00:05.

Reviewer lane: `.cursor/skills/independent-review`. I worked read-only on the main checkout:
- `git diff` of the 9 files in files3.txt equals patch3.patch byte for byte;
- every check below ran in detached worktrees of 202ff3c7a with patch3 applied, under `cp8/c4p4c-review/`, or on
  my disposable Reduced Manual copy.

## Verdict (covers patch4)

**Accept after fixes. Nothing is blocking. Two items should be fixed in patch4 before the commit (C1, C2); both
are small.** Patch4 is patch3 plus check h. Its other eight production, test and doc file diffs are byte-identical
to patch3's (index lines aside), so everything below about patch3 applies to patch4.

Patch3 on its own: **accepted.** There are no blocking findings.

- **The owner's 23:25 requirements are met.**
  - A discarded seed now enters the existing fresh native build of `run_sphinx`, through the one helper
    `_fresh_native_build` that the fresh branch of `prepare_native` also uses. That build writes every page
    before acknowledgement.
  - A valid seed keeps its durable path.
  - No integrity check is weakened, and no parallel recovery mechanism was added.
  - Permanent tests cover both cases, compare with a fresh `-E -a` build, and come with protection-off proofs.
- **Open items:** two should-fix items (test-helper duplication and one record gap) and four notes. None blocks
  the commit.

## Method

| Check | Result |
|---|---|
| Full suite: 202ff3c7a + patch3, corrected command, no paths | **1506 passed, 2 skipped; 1508 collected** (= 1506 + 2). The skips are the opt-in integration matrix and `test_mihr_english_translated.py:235`. Matches full3.txt. Evidence: `c4p4c-review/full.txt` |
| My probes (not for commit): `c4p4c-review/evidence/test_review_c4p4c.py` | 5 of 5 pass (see below) |
| My mutants, in the disposable worktree `wt_mut` only (repository tests = tests/translations + tests/livehtml, my probe ignored) | see the table below; `evidence/mutations.txt` |
| Reduced Manual repeat on my disposable copy `c4p4-review/rp/rm`, with the original only read | see below |
| File times: architecture-review record against the code | see S5 |

## Earlier findings

### S1: fixed and verified

- **My stale-y.html probe, unchanged in intent** (`test_stale_y_probe_fixed`). The render is targeted at `z`
  over a v5 seed, with stale markers planted in x and y.
  - Neither page keeps its marker. All four pages equal an independent `-E -a` build.
  - Exactly two children ran. The second has `-E`, no `z.rst` argument, and neither `NATIVE_SEED` nor
    `MIHR_DURABLE_RENDER`.
- **The permanent test** `test_a_targeted_recovery_over_a_discarded_seed_writes_every_page` covers the same case.
- **Mutant M7** (fresh build without `-E -a`, filenames kept: the C4p-4b behaviour) is killed by 3 repository
  tests.

### S2: fixed

- `test_a_valid_current_pin_stays_durable_through_recovery` checks four things:
  - the durable acknowledgement is printed;
  - no fresh build runs;
  - no "failed:" appears;
  - the pages equal the clean build.
- My M1 (stop whenever a seed is set) is now killed by 21 repository tests.
- My M3 (every seeded recovery re-rendered fresh) is killed by 64.

### S3: fixed

- `guard_sphinx` records one of two reasons:
  - "Sphinx discarded it: <error>", captured with `sys.exception()` inside Sphinx's own `except` block through a
    temporary `_create_fresh_env` wrapper that is restored in `finally`;
  - "the native recovery guard refused it: …", which the guard also prints.
- `test_a_seed_the_guard_refuses_is_named_and_renders_the_fresh_build` covers the guard case.

### S4: fixed

MARKER-INVESTIGATION now states the subset (vi 119 of 174, fr 7 of 13, two saves). REPEAT-JSON and the retirement
record now say:
- any discard, with the reasons listed;
- the fresh build;
- the valid seed stays durable;
- the integrity checks are unchanged.

### S5: records exist; timing evidence is circumstantial

`architecture-review-c4p4bc.md` has mtime 23:23:26. The first patched code files were last modified at
23:24:21 (environment_authority), 23:24:33 (i18n_shards) and 23:24:52 (test_mihr_multidoc_native). Later edits:
render_acknowledgement at 23:40:34 and test_mihr_older_env_version_pins at 23:42:35. The pre-commit review,
patch3 and STATUS are all 23:51:15, after full3 (23:48:05).

What the times can and cannot prove:
- **Consistent with "written before the code":** the record uses the future tense ("to add") for the tests.
- **Not proof:** an mtime only shows the last write, so earlier edits to the code files cannot be excluded.
- **Design added afterwards:** the bounded retry of R35-1 (`_RENDER_ATTEMPTS`) is not in the architecture
  record. It appears only in the pre-commit record, and render_acknowledgement was changed 17 minutes after the
  architecture record (finding A2).

### N1, N3, N5: fixed

- **N1:** `i18n_shards` no longer imports `environment_authority`. The decision moved to
  `render_acknowledgement.stop_if_seed_discarded`, whose existing function-level import of `environment_authority`
  is the same as `run_sphinx`'s. There is no cycle, and the architecture tests pass.
- **N3:** the baselines are stated.
- **N5:** the three type-ignore comments are reverted.

### Auditor items

- **R35-1, verified.** `_RENDER_ATTEMPTS = 2`.
  - The second attempt has no `NATIVE_SEED`, because `_fresh_native_build` drops it, so it can never qualify as
    "discarded" again. The final `RuntimeError` is reachable only if that invariant breaks.
  - `test_a_recovery_renders_at_most_twice` forces exactly that case and asserts 2 renders and the raise.
  - M6 (retry without the fresh transformation) is killed by 6 tests.
- **R35-2, verified.** The pending-generation test asserts the whole line, "MIHR Git environment of vi not used
  (Sphinx discarded it: BuildEnvironmentError: build environment version not current); rendering a fresh native
  build". M8 (reason not recorded) result: see the table.

## The exit-76 protocol

- **No confusion with another exit.** The parent reruns only when three things hold together:
  - `NATIVE_SEED` is in the env;
  - the status is `SEED_DISCARDED_STATUS` (76);
  - the marker file exists in this call's own temporary directory.

  Probes:
  - A seeded child that exits 76 without the marker is returned as a failure. Nothing is acknowledged, and the
    pin, ticket and guard are unchanged (`test_exit_76_without_marker_is_a_failure`).
  - A marker with exit 1 is a failure too (`test_marker_with_other_status_is_not_a_trigger`).

  Sphinx exits 0, 1 or 2, and 75 is `PARTIAL_RENDER_STATUS`. No other 76 exists in `tools/` or `build_files/`.
  `run_sphinx` is used only by the launcher, `managed_command` and the watcher (with English edits through it);
  all of them pass `check=False` and treat nonzero as failure. The prewarmed path never sets the seed, and
  `PreinitializedSphinx` sets `_fresh_env_used = False`.
- **No partial output, lock or proof left behind.** Checked in a seeded child stopped over a v5 pin
  (`test_stopped_child_writes_nothing_and_holds_no_lock`):
  - no file under the output or doctree directories changed;
  - the proof directory held only `seed-discarded`, with no ticket;
  - the render lock could be taken immediately afterwards.

  The stop happens at `builder-inited`, before `render_lock` and before `render_snapshot_locked`.
  `SystemExit` is a `BaseException`, so Sphinx's event manager and `build_main` (which catch `Exception`) let it
  pass. The real run with `sphinx-build -j auto` confirms the exit status (below).
  Caveat (N-a): a builder-inited listener registered before `i18n_shards` can act first. `shared_assets` heals
  `_images` links at that point; this is idempotent, and live renders pass `SHARED_ASSETS_OFF`.
- **Crash or interrupt between the stopped child and the fresh build**
  (`test_interrupt_between_stopped_child_and_fresh_build_recovers`):
  1. A `KeyboardInterrupt` is raised in place of the second child.
  2. The receipt pin, the pending ticket and the guard all remain.
  3. The next recovery materializes again, stops, runs the fresh build, acknowledges and retires the guard.
  4. Its pages equal the clean build.

  Before the stop, `prepare_native` has already marked the guard and materialized the pin under the render lock.
  That is unchanged.

## Integrity and the parallel-path check

- **No integrity check weakened.** `verify_authoritative` and `materialize` are unchanged. In `guard_sphinx`,
  the token check is unchanged, and an unverified pickle still goes to a fresh environment, now with a printed
  reason. `load(path)` moved outside the old `try`, but Sphinx's loader catches `Exception` itself, so the
  behaviour is the same.
  - M9 (guard accepts an unverified pickle): result in the table.
- **No parallel recovery path.**
  - `_fresh_native_build` is the single argv/env transformation for both callers.
  - Acknowledgement and `retire_native_guard` are the existing code, re-indented under the loop.
  - C4p-4b's native acknowledgement of the seeded render is gone.

## Reduced Manual repeat (my copy; code from my worktrees)

1. **fee3681b8.** Liveall, then two vi saves: native, then MIHR. The result is v5 receipt pin `53d79c25`. Clean
   stop.
2. **Offline vi edit.**
3. **Sync to 202ff3c7a + patch3.** Liveall served after 61 s. The implementer reports 34 s; my run competed with
   a full suite and mutation runs. Log line 361: "MIHR Git environment of vi not used (Sphinx discarded it:
   BuildEnvironmentError: build environment version not current); rendering a fresh native build". There were
   no retries and no proof errors. Both edits were served.
4. **State after the start:** receipt pin cleared and guard file absent.
5. **Comparison with a fresh managed build:** en, vi and fr are **59/59 pages byte-identical**, and
   `reading_hints.json` and `manual_config.json` are equal.
6. **Pins:** 12 pin refs before, 14 after, none lost; 0 commits lost.

Evidence: `c4p4c-review/compare.txt`, `refs_*.txt`, `commits_*.txt`, and `c4p4-review/rp/log-c_s2_fix.txt`.

## My mutants (disposable worktree `c4p4c-review/wt_mut`)

| Mutant | Result |
|---|---|
| M1 stop whenever a seed is set (`fresh_env_used` dropped) | KILLED (21 failed) |
| M3 every seeded recovery re-rendered fresh | KILLED (64 failed) |
| M6 retry without the fresh transformation | KILLED (6 failed) |
| M7 fresh build without `-E -a` (filenames kept, the C4p-4b behaviour) | KILLED (3 failed) |
| M8 Sphinx discard reason not recorded | KILLED (3 failed) |
| M9 guard accepts an unverified pickle | KILLED (9 failed) |
| M10 fresh build keeps the durable flag | KILLED (5 failed) |
| M11 render never stops on a discarded seed | KILLED (4 failed) |

## Owner rule 00:02: where the mutations ran

- **Mine:** every mutant, in both reviews, was applied only in the disposable worktrees `c4p4-review/wt_mut`
  and `c4p4c-review/wt_mut`, by a script that reads, rewrites and restores the file inside that worktree. The
  integrated checkout was never edited. **Compliant.**
- **The implementer's:** `evidence/c4p4c/mutations.py`, and `evidence/c4p4b/mutations.py` and
  `evidence/item5/mutations.py`, which have the same structure. Each copies `tools/`, `build_files/`, `tests/`
  and the configuration files of REPO into `WORK/mutcopy-<time>`. It writes the mutant only to `copy / rel` and
  runs pytest with `cwd=copy`, so the integrated checkout is only read. It moves the copy to `WORK/trash`
  afterwards. **Compliant.**
- The uncommitted 22:51 edits to the main checkout (R30-4/R30-5) were the coordinator's hint and rewrap, not
  mutations. Patch3 now includes them.

## Code-retirement assessment of patch3 (owner 00:05)

### Introduced

| Item | Purpose |
|---|---|
| `render_acknowledgement.stop_if_seed_discarded` | Replaces `mark_seed_discarded`; it decides and stops in the child |
| `render_acknowledgement._fresh_native_build` | Extracted from the fresh branch, not new behaviour |
| `SEED_DISCARDED_STATUS = 76`, `FRESH_ENVIRONMENT_REASON`, `_RENDER_ATTEMPTS` | Status, default reason and bound |
| `environment_authority.SEED_DISCARD_REASON_ATTR` and the inner `create_after_failed_load` in `guard_sphinx` | Record the reason |
| Tests | 4 new ones and the `current_pin` fixture, `_render`, `_clean_build` and `_GUARD` in `test_mihr_older_env_version_pins.py`; `RepeatWorkspace.render` accepts a seeded child's 76 |

### Superseded and removed

- `mark_seed_discarded`;
- C4p-4b's `is_seed_discarded` native acknowledgement of the seeded render, including its keep-filenames
  behaviour (S1);
- the `i18n_shards → environment_authority` import;
- C4p-4b's three type-ignore comments.

### Consumers checked beyond static search

- **`mark_seed_discarded`:**
  - It is not named anywhere under tools, build_files, tests or manual, and appears in docs only as retired in
    the retirement record.
  - It was reachable only through `i18n_shards._start_render`, called on `builder-inited` from the extension's
    `setup`, and from `prewarmed_sphinx`, which emits `builder-inited` itself at lines 508 and 944. Both now go
    to `stop_if_seed_discarded`. On the prewarmed path it is inert, because `_fresh_env_used` is False and no
    seed is set.
  - There is no `getattr` or string-based dynamic reference.
- **Recovery paths:** every `run_sphinx` caller (launcher `build_language`, `managed_command`, watcher and English
  edits) gets the new loop.
- **`SEED_DISCARDED_FILENAME`:** not retired. It now holds the reason text.

### What remains, and why

- `FRESH_ENVIRONMENT_REASON` is needed when no guard is installed: managed builds without the `shared_stage5d`
  tag, `-E`, or a missing file.
- `_RENDER_ATTEMPTS` is the R35-1 bound.

### Temporary or experimental code

None:
- no debug output (the three `print`s are operational MIHR log lines in the existing style);
- no commented-out code;
- no hard-coded development paths (scanned the added lines);
- no mutation code in the patch.

### Tests of retired implementations

None remain:
- no test names `mark_seed_discarded` or "discarded by Sphinx; acknowledged natively";
- the C4p-4b keep-filenames behaviour is now asserted *against* by the S1 test.

### Duplication and complexity

- `_render` in `test_mihr_older_env_version_pins.py` duplicates most of `RepeatWorkspace.render`, adding only
  `filenames` and a `before_child` hook (A1).
- `older_pin` and `current_pin` repeat the same setUp, guard and `git_workspace` steps (A1).
- `_clean_build` deliberately writes `-E -a` itself rather than using `FULL_REBUILD_OPTIONS`, so that the
  reference stays independent of production. This is justified.
- The production change is the minimum for the design: one loop, one helper, one stop function and one guard
  wrapper.

### Permanent coverage

Preserved:
- the C4p-4b pending-generation test is strengthened;
- the native-recovery, renderer-refusal and history tests are unchanged in intent;
- the four new tests add the targeted, valid-seed, guard and bound cases.

### Documentation

- The live docs (REPEAT-JSON, retirement record) describe the new mechanism.
- No live doc still describes `mark_seed_discarded` as current.
- STATUS (scratch) keeps its C4p-4b history sections, marked as history.

### Architecture regression check

**Do not extend it for these symbols.** `tests/architecture` enforces:
- retired *modules*: an import of a missing internal module fails;
- retired *switches*: the `RETIRED_SWITCHES` line in the switch inventory.

It has no retired-function list, so adding one would be a new mechanism, which the owner did not authorize.

Reintroduction is already guarded in other ways:
- a revived import of `mark_seed_discarded` raises `ImportError` at the first translated render, and the suite
  renders translated pages;
- a revived C4p-4b *behaviour* (a native acknowledgement without the fresh build) is killed by the S1 test, as
  M7 and M11 show.

`SEED_DISCARDED_FILENAME` is still in use, so it must not be blocked.

## Patch4 delta: architecture check h (RET-2, R37-1) and records (RET-4, RET-6, RET-7)

Verified:
- `git diff` of files4.txt in the main checkout equals patch4.patch.
- The only file whose diff differs from patch3 is `tests/architecture/test_architecture.py`.
- With patch4 applied, `tests/architecture` gives **33 passed**.
- The full suite is reported as full4.txt (1510 passed, 2 skipped, 1512 collected = 1504 + 4 recovery tests + 4
  architecture tests). That is consistent with my patch3 run (1508 = 1504 + 4) plus the 4 check-h tests. The
  delta touches only the architecture test, so I did not run the full suite again.

**My earlier recommendation is superseded.** The C4p-4c section above said not to extend the architecture check.
The owner's 00:05 §5 asks for this kind of extension, and check h reuses the existing graph, `Entry` and
negative-control infrastructure rather than adding a framework. That is acceptable.

### Robustness of check h, probed by planting files in a temporary tree with `build_graph`

| Form | Result |
|---|---|
| `from … import mark_seed_discarded as m` | detected |
| `ra.mark_seed_discarded(...)` (attribute through an alias) | detected |
| `a.b.i18n_en_hint.c` (nested attribute) | detected |
| definition, lambda argument, comprehension target, `type` alias | detected |
| `PILL_NATIVE_CSS_CLASS` / `PILL_EN_CSS_CLASS` | detected |
| **`PILL_CSS_CLASS`** (a constant retired in 4f1512040: `PILL_CSS_CLASS: str = PILL_EN_CSS_CLASS`) | **missed**: `PILL_\w+_CSS_CLASS` needs at least one character between `PILL_` and `_CSS_CLASS` (C1) |
| keyword argument name `f(gains_reading_hint=…)`; `global` / `nonlocal`; `except … as name`; `match` capture | missed (`ast.keyword.arg`, `Global.names`, `ExceptHandler.name`, `MatchAs.name` are not read) (C2) |
| `getattr(ra, "mark_seed_discarded")`, `__all__ = ["gains_reading_hint"]`, `importlib` + string key | missed, because strings are excluded by design |
| scope | production only (`tools/`, `build_files/`, `manual/conf.py`); `tests/` is not checked |

**Is excluding strings justified?**
- **Yes for the pill class values.** `i18n-en-hint` is still a live browser class, and it is hyphenated, so it
  never equals the identifier `i18n_en_hint`.
- **But it leaves dynamic consumers (`getattr`, `__all__`, `importlib`) uncovered.** The owner asked
  specifically about those.
- **A cheap, precise extension:** treat a string constant as a name only when it is a valid Python identifier
  that fully matches a retired pattern. Docstrings and comments stay excluded. Today no production string
  equals a retired identifier (I searched `tools`, `build_files` and `manual/conf.py`: 0 hits), so the
  extension would raise no false positives.

**List completeness.** C4p-3 also retired functions that lived outside the retired module and are absent today,
for example `_install_reading_hints`, `message_reading_hint`, `is_reading_label`, `reset_navigation_cache`,
`ReadingHintTranslator`, `ReadingHintAttr` and `ReadingHintSide` (0 production hits each). They are not on the
list. The retired module itself (`reading_hint_metadata`) is covered by check a.

**The floor (R37-1) is sound.**
- `test_h_the_retired_list_never_shrinks` fails both a list one entry shorter and an entry without a reason.
- `RETIRED_SYMBOLS_FLOOR = 7` equals the current size, so it must be raised in the same change whenever an
  entry is added. The comment says so.

### Records

- **RET-4:** the implementer's `evidence/c4p4c/mutations.txt` header names the disposable copy
  `cp8/c4p4/work/mutcopy-1797725668` (now in `work/trash/`). It reports 11 of 11 killed. The script writes only
  inside that copy.
- **RET-6, the draft commit message (`commit-msg-c4p4c.txt`).** Accurate for the series 057cb039c, 59ff879ff,
  202ff3c7a and this commit, with two exceptions:
  1. "Unnecessary complexity or duplication: none" omits the duplicate test helpers (A1).
  2. The RETIRED_SYMBOLS sentence says `PILL_*_CSS_CLASS` is pinned, but `PILL_CSS_CLASS` is not (C1).
- **RET-1 deferral (keeping `retain(keep=N)` for tests until the first C5 retention commit).** The owner placed
  this under the C5 retention inventory at 00:02, so it has an owner-directed home. It is not an unjustified
  leftover.
- **RET-7:** the §7 SCC count (3 SCCs of 2, 14 and 4 modules, unchanged) is consistent with the removed edge:
  `environment_authority` lies outside every SCC. The 193 focused interruption runs were not repeated by me,
  because my own interrupt probe covers the new window.

## Findings

| ID | Severity | File:function | Problem | Evidence |
|---|---|---|---|---|
| C1 | should-fix, in patch4 | tests/architecture/test_architecture.py `RETIRED_SYMBOLS` | `PILL_\w+_CSS_CLASS` does not match `PILL_CSS_CLASS`, a constant retired in 4f1512040 (`tools/common/constants.py:458` at 4f1512040^). Planted `PILL_CSS_CLASS = "i18n-en-hint"` gives no violation. Fix: `PILL_(?:\w+_)?CSS_CLASS`, plus a negative-control case. Also correct the commit message's claim. | probe output: only `PILL_EN_CSS_CLASS` reported |
| C2 | should-fix, in patch4 | test_architecture.py `_names` | Not read: `ast.keyword.arg`, `ast.Global` / `ast.Nonlocal` names, `ExceptHandler.name`, `MatchAs` / `MatchStar` names. Dynamic string consumers (`getattr`, `__all__`, `importlib`) pass. Add those node types, and treat identifier-shaped string constants that fully match a pattern as names, with docstrings excluded (0 false positives today). Consider also adding the other absent C4p-3 symbols (`_install_reading_hints`, `message_reading_hint`, `is_reading_label`, `reset_navigation_cache`, `ReadingHintTranslator`, `ReadingHintAttr`, `ReadingHintSide`) and raising the floor. | probe table above |
| A1 | should-fix | tests/translations/test_mihr_older_env_version_pins.py `_render`, `current_pin` | **Duplicate test helpers** (owner 00:05 §1): `_render` re-implements `RepeatWorkspace.render` (test_mihr_multidoc_native.py:169), adding only `filenames` and `before_child`. `current_pin` repeats `older_pin`'s setup. Fold `filenames` and a child hook into `RepeatWorkspace.render`, and share one fixture builder with a version parameter. Not blocking: these are permanent test helpers, not experimental or retired code, and coverage does not depend on the duplication. | the patch; test_mihr_multidoc_native.py:169-188 |
| A2 | should-fix | records (architecture-review-c4p4bc.md) | The bounded retry (R35-1, `_RENDER_ATTEMPTS`) and its final `RuntimeError` are a design change made after the architecture record (render_acknowledgement modified at 23:40:34; record 23:23:26). The change is recorded only in the pre-commit review. Add an addendum to the architecture record. The file times are consistent with, but cannot prove, the record predating the first code edit. | `stat` times (S5 above) |
| N-a | note | i18n_shards.setup listener order | Builder-inited listeners registered before `i18n_shards`, such as `shared_assets.on_builder_inited` (`_images` link healing), run before the stop. This is idempotent and off for live renders. Nothing else writes before the stop (probe: 0 changed files). | shared_assets.py:441-471; probe |
| N-b | note | test_mihr_multidoc_native.RepeatWorkspace.render | Its `run` now accepts exit 76 from any seeded child, whatever status the test expects. This is needed because `run_sphinx` legitimately sees 76. The protection against "every seeded child stops" comes from the valid-seed test (M1 killed), not from this assertion. | the patch |
| N-c | note | render_acknowledgement.run_sphinx | Cost: a discarded seed costs one extra Sphinx start-up before the fresh build. This is documented in the pre-commit record. | — |
| N-d | note | the main checkout | The same owner files as before remain uncommitted (defaults.rst, po_copies, build-managed/) and must stay out of the commit. | `git status` |

## Clean-up

- The worktrees `c4p4c-review/wt`, `wt_mut` and `wt_fee` were removed with `git worktree remove`; `--force` was used only after checking that each held nothing but the applied patch. My probe file
  was moved to `evidence/` first.
- The disposable copies under `c4p4-review/rp/` are kept for inspection: `rm`, `rm_fresh`, `rm_fresh2` and
  `store`. They are not production caches.
- No LiveHTML process is left running.
- Nothing in the main checkout was modified, staged or committed.
