# Independent review: CP8 C4p-4 (057cb039c) and C4p-4b (59ff879ff), on top of e17494ad5

Reviewer lane: independent-review skill (`.cursor/skills/independent-review/SKILL.md`). Read-only on the main
checkout. Every check below was run by me, in detached scratch worktrees and on a disposable Reduced Manual copy.
The author's scripts were read only to learn the switches. They were not reused as proof.

## Verdict

**Accept after fixes.** There are no blocking findings.

- **C4p-4b fixes the reported defect.** I reproduced the failure on e17494ad5 (liveall exits with rc 1) and the
  fix on 59ff879ff on a disposable Reduced Manual. After the fixed start, all three languages are 59/59 pages
  byte-identical to a fresh build. No pin ref and no commit was lost, and the guard retired.
- **R30-3 (auditor):** the native acknowledgement of a seed discarded for a reason other than its version is
  correct. It does not hide a defect in the output, and the seed's integrity checks still apply. Two things are
  lost: the reason, in one case, and a test that pins the protection.
- **C4p-4b claims to be "the same outcome as prepare_native choosing fresh".** That is true for the acknowledgement,
  but not for the render. A targeted (filenames) render over a discarded seed leaves the non-target pages
  unwritten (S1).
- **C4p-4's measurements and accounting reproduce.** Two documents overstate the results (S4).

## Scope

| Commit | Files |
|---|---|
| 057cb039c C4p-4 | repeatable_extract.py (two renames); 3 test files; REPEAT-JSON.md, MARKER-INVESTIGATION.md, report-switches.md, c4p4/retirement-record.md |
| 59ff879ff C4p-4b | i18n_shards.py `_start_render`; render_acknowledgement.py `run_sphinx`, `mark_seed_discarded`; test_mihr_older_env_version_pins.py; test_repeatable_builder.py (type-ignore comments only); REPEAT-JSON.md, retirement-record.md |

## Method (commands I ran)

- **Worktrees:** detached worktrees at 59ff879ff (suite), 59ff879ff (mutations), e17494ad5 and fee3681b8
  (reproduction), under `cp8/c4p4-review/`. All four were removed with `git worktree remove`.
- **Full suite at 59ff879ff:** `$PY -m pytest -q -n 4 -p no:cacheprovider -rf -rs`, with no paths.
  - **1503 collected; 1501 passed, 2 skipped, 0 xfailed; 32 subtests.**
  - The 2 skips are the opt-in integration matrix (`BLENDER_MANUAL_BUILD_TESTS`) and the documented conditional
    skip in `test_mihr_english_translated.py:235`.
  - The C4p-4 strict xfail is now a passing test. 1503 = 1501 + 2.
  - Evidence: `c4p4-review/evidence/full_head.txt`.
- **Sphinx 9.1.0 source:** `application.py` `_init_env`, `_load_existing_env` and `_create_fresh_env`;
  `environment/__init__.py` `BuildEnvironment.setup`; `builders/__init__.py` `build` and `write`.
- **Probe tests:** my own, not for commit; `evidence/test_review_c4p4b.py`. They run against real Sphinx
  subprocesses in the repository's RepeatWorkspace. The guard is installed in conf.py, as `manual/conf.py` does.
- **Mutations:** 5 of my own on the C4p-4b protection, a sanity mutant, and 2 on S4. Evidence:
  `evidence/mut.py`, `evidence/mut2.py`, `evidence/mutations.txt`, `evidence/mutations2.txt`.
- **Reduced Manual reproduction:** `rsync` copy without `build/` into `c4p4-review/rp/rm`; the original was not
  touched. Code was installed with the copy's `fixture.py sync --production <worktree>`. Evidence:
  `evidence/repro_*.txt`, `evidence/compare.txt` and `evidence/refs_*.txt` / `evidence/commits_*.txt`.
- **Accounting:** the committed six-category script (`cp8-analysis/c5/c5a/scripts/code_categories.py`), driven
  by my own aggregator (`evidence/acct.py`) per commit against its parent. Evidence: `evidence/acct.txt`.
- **Pin retention:** the union of every pin ref in the author's 14 store snapshots, checked against the live
  disposable store with `rev-list --all` and `cat-file -e`. Evidence: `evidence/dropped_pins.txt`.

## C4p-4b: persistence, recovery and concurrency

### Marker lifetime, staleness, concurrency and crash

- **Lifetime.** `mark_seed_discarded` touches `seed-discarded` inside `run_sphinx`'s own `TemporaryDirectory`. It
  is read once, after that child exits, and only when `recovering`.
  - A marker cannot outlive the call, and no earlier render's marker can be read: each call gets a new directory.
  - Languages do not share it. Each child gets its own `RENDER_PROOF_ENV`. `NATIVE_SEED` is set on the per-call
    `env` copy, never on the parent's `os.environ`.
- **Crash between write and read.** The child's status is nonzero, so `run_sphinx` returns before acknowledging.
  The receipt pin, the ticket and the guard remain, and the next start repeats the recovery. A crash after
  `acknowledge` and before `retire_native_guard` is the ordering that already existed, the same as in the fresh
  branch.
- **Lock.** The marker is written under the render lock in `_start_render`. Sphinx loads the environment before
  `builder-inited`, so outside that lock. That predates this change, and `guard_sphinx`'s token check covers it.

### Misclassification

- **A render Sphinx did not discard is never marked.** The marker needs `NATIVE_SEED` and `app.fresh_env_used`.
  In Sphinx 9.1, `_fresh_env_used` is set True only in `_create_fresh_env`.
  - **Config change, empirical:** a valid current seed plus a `conf.py` change logs "The configuration has
    changed" and stays durable ("MIHR durable document state acknowledged"), with no marker
    (`test_r30_3_config_change_is_not_a_discard`).
  - **Negative control:** a valid current pin with a pending generation is acknowledged durably, with no marker
    (`test_valid_current_pin_pending_stays_durable`).
- **A genuine MIHR failure is not turned into a native acknowledgement.**
  - The marker is consulted only when `recovering`.
  - A non-recovery durable render keeps its proof and fails loudly as before.
  - A prewarmed render passes `prewarmed=True`, and `PreinitializedSphinx` sets `_fresh_env_used = False`.
  - What C4p-4b converts is a proof that could not exist (a fresh environment has no seeded document state), not a
    proof that failed.

### R30-3: seeds discarded for reasons other than the version

In Sphinx 9.1, `fresh_env_used` with a seed set happens for these reasons:
- (a) `env_version` mismatch;
- (b) `source directory has changed` (srcdir is stored in the pickle);
- (c) any exception while unpickling or in `setup` (corruption that passed verification; retired node classes,
  review N2);
- (d) `guard_sphinx.load_verified` refusing a pickle whose file stamp no longer matches `NATIVE_SEED`, for example
  a concurrent writer between `prepare_native` and the child's load;
- (e) the file missing;
- (f) `-E`.

A configuration change is **not** a discard (above).

Probes:
- **Case (d):** the materialized pickle is rewritten before the child starts. The guard refuses it, and the render
  is acknowledged natively. The four pages are **byte-equal to an independent `-E -a` build**
  (`test_r30_3_valid_seed_swapped_before_load_is_acknowledged_natively`).
- **Case (b):** gives `source directory has changed` and a native acknowledgement
  (`test_r30_3_srcdir_change_is_a_discard`).

**Assessment: correct, no defect hidden in the output.**
- In every case the seed is not used. The fresh environment reads every page from the current sources, the same
  result `prepare_native`'s fresh branch selects for an unusable seed. It needs no seed integrity: the guard,
  `verify_authoritative` and `materialize` still refuse a bad seed. A tampered seed can never be rendered from.
- The non-durable recoveries were already acknowledged natively in these same cases before C4p-4b.
- The old "loud" failure was not an integrity diagnostic. It was proof unavailability, and it is not
  deterministic: for a transient (d), the watcher's retry re-materializes and would succeed.

What is lost (S2 and S3 below):
- A systematic cause would now be silent apart from one info line, and every recovery would become a full
  re-read. An example is a path-normalization difference that discards every seed for srcdir (`/tmp` →
  `/private/tmp` on macOS).
- No repository test fails if the protection is widened.
- In case (d) the log does not say why. `guard_sphinx` falls back without printing, so the only line is
  "discarded by Sphinx", which is inaccurate there.

### Same outcome as prepare_native choosing fresh?

- **Acknowledgement: yes.** `is_durable_render` is False, then
  `acknowledge(cfg, ticket, completed, success=True, native_environment=True)`, then `retire_native_guard`. There
  is no parallel recovery path, and the guard retires. Reproduction: the receipt pin was cleared at startup; the
  repository test asserts `not guarded` and `read_pin is None`.
- **Render: no** (S1). The fresh branch drops the filenames and adds `-E -a`. It also drops
  `ENV_TRACKED_DOCUMENTS` and `ENV_SOURCE_EVENTS`. The discarded-seed render keeps them:
  - `tracked_documents.install` protects itself ("environment freshness is unproven").
  - The filenames make Sphinx use `method='specific'`, which writes only the named pages and their dependents,
    although the fresh environment re-read every page.

### Pins preserved

- **Reduced Manual:** the 4 pin refs present after the fee3681b8 MIHR save are all kept after the failed
  e17494ad5 start and the fixed start.
- **Commits:** 0 of the 10 commits are unreachable afterwards (`evidence/refs_s1.txt` → `refs_s3.txt`,
  `commits_*`).

### Reproduction (Reduced Manual copy, my own driver)

1. **fee3681b8, cold liveall with authoritative environment Git, MIHR, the English lane and DOM.** Two live saves
   of a vi `node_wrangler` message: the first goes native (first-save decline, which also happens before C4p-4b),
   and the second goes through MIHR. The result is v5 receipt pin `ee108c95`. Then a clean `launcher.py stop`.
2. **Offline edit** of another vi message on the same page.
3. **Sync to e17494ad5 and start (control): rc 1.** Log: pin materialized, "version not current", "proof
   unavailable", "MIHR retrying", then the same again, then "managed live: Missing or invalid durable MIHR
   document state proof". The defect is reproduced.
4. **Sync to 59ff879ff and start.** It serves after 24 s. Log line 470: "MIHR Git environment of vi discarded by
   Sphinx; acknowledged natively". Both edits are served, and the receipt pin is cleared. Two further saves: the
   first goes native (the existing first-save decline) and the second goes through MIHR ("state published vi
   generation 6").
5. **Comparison.** A fresh managed `launcher.py build` of a second copy with the same catalogues: en, vi and fr are
   each **59/59 HTML byte-identical**. `reading_hints.json` and `manual_config.json` are identical, and there are
   0 `data-reading-hint=` hits.

### Mutations (production code of C4p-4b; repository tests = tests/translations + tests/livehtml, 807 tests)

| Mutant | Repository tests | My probe |
|---|---|---|
| M0 sanity: marker ignored in run_sphinx (the author's mutant) | KILLED | — |
| M1 marker whenever a seed is set (`fresh_env_used` dropped) | **SURVIVED** | KILLED (`stays_durable`) |
| M2 marker whenever fresh (`NATIVE_SEED` dropped) | survived (equivalent: outside a seeded recovery the durable flag is already off) | — |
| M3 every recovery treated as discarded | **SURVIVED** | KILLED (`stays_durable`) |
| M4 marker honoured outside recovery | survived (equivalent: the marker is written only when `NATIVE_SEED` is set, which only recovery sets) | — |
| M5 proof still opened over a discarded seed | survived (equivalent: `run_sphinx` ignores the proof) | — |

M1 and M3 turn *every* seeded recovery into a native acknowledgement, and no repository test notices (S2).

## C4p-4: measurements and documents

- **Eligibility (owner item 1).** The newly eligible messages (`marker_live` vi +174, fr +13; `methods_disagree`
  0) are reported apart from the actual publications. Those were measured on the oracle harness's subset of vi
  119 messages / 27 pages and fr 7 / 2, with 2 counted saves per language, all messages of a language edited in
  each save. STATUS states the subset honestly. MARKER-INVESTIGATION.md does not (S4).
  - The acknowledgement times are n = 2 per arm, with no percentiles (N2).
  - At head, `disk_find_records_identical=False` while served Find is identical. This is the documented
    synchronized-publisher difference and is disclosed.
- **env 5→6 upgrade and rollback (item 2).**
  - Reproduced in part: forward re-read and native recovery of a v5 pin, in my run.
  - REPEAT-JSON says "≈ 12.5–13 s longer than a warm start". That uses the 3.81 s restart as the baseline. The
    other measured restart, 6.92 s, gives 9.3–9.9 s (N3).
- **Accounting (item 3): reproduced exactly with the six-category script.**

  | Range | Physical | Executable | Declarations | Headers | Docs | Blank | JS | CSS |
  |---|---|---|---|---|---|---|---|---|
  | C4p only | **+265** | **+39** | 17 | 6 | 192 | 11 | +581 | −21 |
  | All 20 commits | +481 | +62 | | | | | | |

  These match STATUS §3.
- **Cold liveall (item 4).** I did not repeat it. My reproduction's cold start at fee3681b8 served after about
  30 s, consistent with 26.8 s. Not re-verified at e17494ad5.
- **Pin retention (`retention_attribution.txt`).**
  - Verified: the watcher logs give `pins_before` / `pins_dropped` of 65/1, 67/3, 67/3 and 67/3 in runs 16–19,
    which is 10.
  - The snapshot union shows exactly 10 vi pin refs gone, all `refs/mihr/…/vi`. All 10 commits still exist and
    are reachable from current refs.
  - The 4 / 6 attribution follows from the "prepared versus reused" lines I checked for runs 9, 13 and 16–19.
  - Note that `retain()` then runs `collect_unreachable()`. A dropped pin whose commit is *not* an ancestor of a
    kept ref would lose its objects. None did here (N4).
- **Privatised helpers.** `git grep` at 59ff879ff finds no remaining use of `is_sentence_like` or
  `explicit_reference_label` outside the `_`-names. The architecture test passes, and `PRIVATE_BASELINE` is
  unchanged.
- **S4 tests.** My mutants are killed: R2 (`:kbd:` colon kept) by
  `test_record_hint_of_a_shortcut_uses_the_label_before_the_key`, and R4 (delimiter check dropped) by
  `test_a_hint_span_that_is_not_one_delimited_group_is_left_out`.
- **The new v5-pin tests drive real renderers.**
  - They use a real v5 pickle recorded through the extension's lowered `env_version`. The real
    `prewarmed_sphinx._work` and `_start_english` run in subprocesses and real Sphinx raises
    `BuildEnvironmentError`.
  - The author's M0-equivalent is killed.

## Findings

| ID | Severity | File:function | Problem | Evidence |
|---|---|---|---|---|
| S1 | should-fix | render_acknowledgement.run_sphinx / i18n_shards._start_render | A durable recovery whose seed Sphinx discards keeps the caller's `filenames` (the watcher passes them for page edits). Sphinx therefore writes only the targeted pages and their dependents, although the fresh environment re-read every page. The fresh branch this claims to equal uses `-E -a` without filenames. Non-target pages keep output from the older code. For an env_version bump that changed output (as C4p-3 did), that is stale markup. Startup (no filenames, the reported defect) is unaffected. It is reachable mid-session when a receipt pin is pending and the seed is discarded (extension code changed while liveall runs, or case (d)). Before C4p-4b the same render failed loudly, and non-durable recoveries already behaved like this. Fix: re-render with `FULL_REBUILD_OPTIONS` without the filenames when the marker is present, or make the discarded-seed render write every found page. Add a test that a non-target page is rewritten. | `test_specific_render_over_discarded_seed_writes_every_page` fails: `y.html` keeps a planted stale marker after a discarded-seed render of `z`; `x.html` is rewritten only as a toctree dependent. Sphinx `Builder.write`: `method='specific'` writes `build_docnames` only. |
| S2 | should-fix | tests (C4p-4b protection) | No repository test pins that a *valid* seed in a recovery stays durable. M1 (marker whenever a seed is set) and M3 (every recovery treated as discarded) both survive 807 translations and livehtml tests. Either would silently turn every recovery into a full native re-read. The existing durable recovery (`test_git_commit_interruptions_keep_the_receipt_pin[git-exit-before-ack]`) asserts only `native.is_file()` and that the pin is cleared, not the durable acknowledgement. Add a negative control. | `evidence/mutations.txt` (M1 and M3 SURVIVED); `evidence/mutations2.txt` (both KILLED by `test_valid_current_pin_pending_stays_durable`) |
| S3 | should-fix | environment_authority.guard_sphinx; render_acknowledgement.run_sphinx (message) | R30-3 diagnostics: when the guard refuses a seed (token mismatch) nothing records why. The only log line, "MIHR Git environment of vi discarded by Sphinx", is inaccurate there: the guard discarded it. Since every discard now acknowledges natively instead of failing, a systematic discard (for example a srcdir normalization difference) would show only as slower recoveries. Recommend: the guard prints its refusal; the marker or the message carries the reason (Sphinx's "failed: …" line or "guard: seed stamp changed"); and the docs say that any discard, not only a version change, is acknowledged natively. | `test_r30_3_valid_seed_swapped_before_load_is_acknowledged_natively` log: only "discarded by Sphinx; acknowledged natively" and "[new config] 4 added"; `guard_sphinx` `load_verified` returns `_create_fresh_env()` silently |
| S4 | should-fix | docs: MARKER-INVESTIGATION.md (C4p-4 paragraph); REPEAT-JSON.md (C4p-4b note); retirement-record.md §3; 59ff879ff commit message | (1) MARKER-INVESTIGATION says "every counted save of them now publishes through MIHR". Only the harness subset of vi 119 of 174 and fr 7 of 13 was driven, with 2 saves per language. (2) REPEAT-JSON says the fix applies "for any environment-version change". It applies to any discard: srcdir, unpickling error, guard refusal. (3) Both REPEAT-JSON and the commit message say it is the same as choosing a fresh build, which holds only for startup (S1). | the doc text; STATUS §1 subset table; Sphinx `BuildEnvironment.setup` |
| S5 | should-fix | records (process) | The C4p-4b gate records are missing. No architecture-review or pre-commit-review record, and no updated STATUS, is in `cp8/c4p4/`: STATUS.md still says "one decision needed" and "1 xfailed". `full2.txt` gives 1503 collected / 1501 passed, matching mine. The Conductor should record the 4b gates and LEDGER P130 with the fix before publication (CLAUDE.md items 2 and 4). | `grep -ril "architecture.review\|pre-commit" cp8/c4p4` (excluding work/ and trash/): no hits |
| N1 | note | i18n_shards._start_render | This adds a new edge from `build_files/extensions/i18n_shards` to `translations.environment_authority` (a function-level import) for one string constant. The architecture test allows it. The marker constant and the "seeded" check could live in `render_acknowledgement`, which `_start_render` already imports. The docstring line added in 59ff879ff is about 150 characters long. **The main checkout holds uncommitted edits to `i18n_shards.py` (the docstring rewrapped) and `render_acknowledgement.py` (a `str \| Path` annotation), modified at 22:51, after the commit.** They are not mine and are not in the reviewed commits. The Conductor should decide whether they belong to a follow-up commit. | `git diff` in the main checkout; `git grep environment_authority e17494ad5 -- build_files` gives none |
| N2 | note | STATUS §1 (timings) | The acknowledgement times are n = 2 saves per arm, with no percentiles and no same-hour interleaving. They are indicative, not a controlled performance claim. | `runs_summary.txt` |
| N3 | note | REPEAT-JSON.md upgrade note | "≈ 12.5–13 s longer than a warm start" uses the 3.81 s restart. With the other measured restart (6.92 s) it is 9.3–9.9 s. State the baseline. | STATUS §2.1 table |
| N4 | note | environment_git.retain | Retention is count-based (64), and the version switches added 4 of the 10 dropped vi pin refs (this is disclosed). No commit was lost, because every dropped pin was an ancestor of a kept ref. `collect_unreachable()` would drop the objects of a dropped pin that is not one, for example an abandoned fork head. That is outside C4p, but relevant to the owner's "never delete historical pins". | `evidence/dropped_pins.txt` (10 reachable, 0 missing); `retain` docstring |
| N5 | note | test_repeatable_builder.py (59ff879ff) | Three `# type: ignore[import-not-found]` comments are unrelated to the C4p-4b subject. They are harmless. | the diff |
| N6 | note | test_mihr_older_env_version_pins.py docstring | "the result equals a clean build" is not asserted as a whole-page comparison. The tests check the new text and the absence of server markup. My Reduced Manual comparison (59/59 × 3) and the case (d) probe (4/4 equal to `-E -a`) support the claim. | the test body |

## Earlier findings (review-cp8-c4p3)

| ID | Status |
|---|---|
| S1 MIHR coverage before and after the gate | Resolved in the C4p-4 evidence (P33 method plus oracle runs). The document wording is overstated (S4 here) |
| S2 untested v5 pin on the prewarmed and English renderers | Resolved in 057cb039c (a real v5 pin; real renderers refuse it with `BuildEnvironmentError`) |
| S3 live docs and retirement record | Resolved in 057cb039c (REPEAT-JSON, report-switches, MARKER-INVESTIGATION, retirement-record with the R23-1 decision). The precision of the C4p-4b wording is S4 here |
| S4 unpinned `:kbd:` colon and `_hint_row` delimiter | Resolved in 057cb039c (my mutants R2 and R4 are killed) |
| N1 helpers made private | Resolved in 057cb039c (no outside use remains) |
| C4p-4 §2.3 finding (pending over an older pin) | Resolved in 59ff879ff for startup (reproduced), with S1–S3 here open |

## Clean-up

- The worktrees `wt`, `wt_base`, `wt_mut` and `wt_fee` under `cp8/c4p4-review/` were removed with
  `git worktree remove`. My probe test was moved into `evidence/` first.
- The disposable copies `cp8/c4p4-review/rp/rm` and `rp/rm_fresh` and the store `rp/store` are kept for
  inspection. They are not production caches. The original Reduced Manual was only read.
- No LiveHTML process is left: `launcher.py stop` returned rc 0, and `ps` shows no liveall.
- Nothing in the main checkout was modified by me, and nothing was staged or committed.
