# Independent review: CP8 C5 L4 (retire `<lang>.po.snapshot`, option R-A)

```
Scope:     uncommitted L4 patch on 3472d419e ($S/cp8/c5l/L4/patch.patch, files.txt: 14 files)
Reviewer:  independent reviewer (skill independent-review), 2026-12-20
Verdict:   ACCEPT AFTER FIXES (no blocking finding; two should-fix items to resolve before commit: S1, S2)
```

`$S` is `/private/tmp/claude-501/s/796286061145/scratchpad`.

## Method

- I read `.cursor/rules/architecture.mdc`, `development-discipline.mdc` and the skills `independent-review`,
  `code-retirement` and `pre-commit-review` (§2, §3a).
- I made two disposable detached worktrees of 3472d419e: `$S/cp8/c5l4-review/wt` with `git apply patch.patch`,
  which applied cleanly and gives the same 13 modified files plus 1 new file as `files.txt`, and
  `$S/cp8/c5l4-review/base` with no patch. I used none of the author's scripts. My own probes and mutants are in
  `$S/cp8/c5l4-review/probe/`.
- I read the whole production diff (`smart_mo_compile.py`, `incremental_compiler.py`, `build_config.py`) and its
  context: `_shard_locked_body`, `_shard_locked_body_impl`, `_shard_tier4_run`, `_emit_shards`,
  `_write_shard_if_changed`, `_unlink_stale_shards`, `_existing_shard_slugs`, `_add_empty_shards_for_untranslated`,
  `_touch_rsts_for_doc_hash_diff`, `_changed_doc_slugs_from_hashes`, `_partial_cache_inputs`,
  `compiler_recovery.replay`, `pending_invalidations.render_lock`, `i18n_shards._env_get_outdated`,
  `durability._create_temporary`, `build_config.from_json`, `warm_start` and the launcher diff.
- Commands:
  - full suite: `python3 -m pytest -q -n 4 -p no:cacheprovider -rf -rs` from the root of `wt`;
  - `--collect-only`;
  - `python3 tests/architecture/test_architecture.py` on both trees;
  - `pyflakes` on the 7 changed Python files;
  - a repository-wide `git grep` for each removed symbol;
  - the new test file run on the base;
  - probes P1–P8 and the permission probe, run on base and on L4;
  - mutants R1–R14;
  - an assertion run for M12.

## Findings

### Blocking

None.

### Should-fix

**S1 · should-fix (fix before commit) · `smart_mo_compile._touch_rsts_for_changed_shards`: an unreadable shard
now fails the compile in the recovery fallback.**

The fallback catches only `FileNotFoundError` around `read_bytes()`. Any other `OSError` (`PermissionError`,
`EIO`, `NotADirectoryError`) on a shard on disk raises out of the compile. `_emit_shards` →
`_write_shard_if_changed` deliberately treats an unreadable target as "differs" and rewrites it, and that is how
the base self-heals.

Evidence (probe `test_zz_l4_review_perm.py`, `x.mo` set to mode 0, identity migration, `z` changed):

| Tree | Result |
|---|---|
| base | `compiled; touched ['z']` |
| L4 | `raised PermissionError; touched []` |

This path runs only when the cache is unusable, which means in recovery. So this is a small but real weakening of
recovery, which the owner's condition rules out. Fix: treat any other `OSError` as changed, matching
`_write_shard_if_changed`:

```python
except FileNotFoundError: continue
except OSError: changed.add(slug); continue
```

Add the probe's case to `test_touch_recovery_native.py`, with its negative control.

**S2 · should-fix · `tests/architecture/test_architecture.py`: the retired symbols are not added to
`RETIRED_SYMBOLS`.**

Skill `code-retirement` §4a requires extending the existing check so that retired symbols cannot come back. L1
(`_retire_pins`, …) and C3f (`render_paragraph`, …) set the precedent. L4 removes `_write_po_snapshot`,
`_publish_po_snapshot`, `_touch_rsts_for_snapshot_diff`, `_changed_msgids_vs_snapshot`, `_msgid_to_translation`
and `catalogue_in_git`, but adds no entry and does not raise `RETIRED_SYMBOLS_FLOOR` (still 28). The pre-commit
record says "`RETIRED` need no entry", which contradicts §4a. Add the entries and raise the floor.

- `snapshot_path` is too generic to retire globally: `MultiLanguageBuildConfig.snapshot_path` is live. Leave it
  out, or use a qualified `common.build_config::` entry only if the checker can express it.
- The names above have no remaining production references. I checked with `git grep`: only docs and history
  remain.

### Should-fix (lower priority; may be done in the same change)

**S3 · `tests/translations/test_touch_recovery_native.py`: the permanent test covers only one cause of an
unusable cache.**

All six tests make the cache unusable by an identity migration (`migrate_cache`). The commonest causes,
`<lang>.pkl` deleted or corrupt while the receipt records a previous compilation (so there is no environment
purge), have no permanent test. My probes P1 (cache deleted) and P2 (cache corrupt) pass on both base and L4:
`touched ['y']`, environment kept. Adding them is cheap: parametrise the gap test and the unchanged-catalogue
control over migrate, delete and corrupt.

- A rejected replay has no unit test here. It is covered by the existing recovery tests and by Reduced Manual
  rows R1 and R2.

### Notes

**N1 · Superset analysis (verify item 1).** For every cause, I traced whether a changed or moved message, or a
removed document, can be missed. The new fallback is equivalent to the snapshot diff for content changes, and a
superset for metadata changes. It is **not** a strict superset in one case, which `i18n_shards` covers instead.

- **Content changes are equal.** Every source document has a shard, empty when untranslated
  (`_add_empty_shards_for_untranslated`). A document's effective translations are exactly its shard's content.
  Paths are resolved through the same `included_sources` mapping as `_msgid_to_locations`.
  - Probes, base = L4:
    - P1 deleted cache, lost translation: `['y']`;
    - P2 corrupt cache: `['y']`;
    - P5 unchanged with deleted cache: `[]`;
    - P7 message deleted from the PO: `['x']`;
    - P8 fuzzy: `['x']`.
  - Permanent tests:
    - lost translation `['y']`;
    - changed translation `['z']`;
    - moved message `['x','y']`;
    - unchanged `[]`;
    - first run `[]`.
- **Removed document.** Its RST is gone, so neither design can touch it. L4 reports it, and M2/R1 is killed by
  the report test.
- **Interrupted previous compile, with a partial or mixed-generation shard directory.**
  - Each shard is published atomically by `durability.replace_file`. The temporary names are a prefix plus 16
    hex digits, never `*.mo`, so `_existing_shard_slugs` never sees one.
  - In every path the touch runs before emit (full: `_touch_rsts_for_doc_hash_diff` or the fallback, then
    `_emit_shards`; partial: step 3 before step 4).
  - A shard already rewritten by an interrupted run was therefore either touched by that run (touching mode), or
    is newer than Sphinx's last read, so `i18n_shards._env_get_outdated` outdates its document.
  - The old copy was written before `_write_cache`, so after an emit-then-crash it already matched the new
    catalogue. P4 (crash in `_write_cache`, then a migrated cache) gives `[]` on **both** trees. There is no
    regression here.
- **Shard directory missing (the one non-superset case).** P3: shard directory removed, migrated cache, `z`
  changed.

  | Tree | Touched |
  |---|---|
  | base | `['z']` |
  | L4 | `[]` |

  Every shard is then recreated, with an mtime later than any earlier Sphinx read, so `i18n_shards` outdates
  every translated document: a wider set than the base's touch. No page goes stale, but in this case the
  touch's "belt and braces" role is lost.
  - The function docstring says a document without a shard on disk is "a new document, which Sphinx reads
    anyway". That is inaccurate for an existing document whose shard went missing: it is re-read because of the
    new shard's mtime, not as a new document.
  - The section comment at `smart_mo_compile.py:606–614`, under the heading "Snapshot-based RST touching", still
    names "build env populated before the shard tree existed" as a case the touch self-heals.

  Recommendation: correct both texts. Optionally, with `has_previous_compilation`, touch existing documents that
  have no shard on disk.
- **Metadata change.** The design claims that L4 over-includes (it touches every document when plural metadata
  changes). That is the safe direction. My P6 probe did not manage to change the serialized header, so this
  claim is not independently confirmed.

**N2 · M12 (verify item 5).** The removal of `retained` from the fallback is sound.

- By reasoning: a non-empty `retained` requires `source_layout_changed`, which returns False when the cache is
  None. A current cache reaches `_shard_tier4_run` only after `_partial_cache_inputs` has validated
  `DOC_HASHES`, so `_touch_rsts_for_doc_hash_diff` then never returns None. A migrating cache is set to None
  before this point.
- By experiment: with `assert not retained` inserted in the fallback branch, `tests/translations`,
  `tests/incremental` and `tests/build_config` gave 767 passed and 2 skipped. The file was restored and `cmp`
  confirmed it identical.

**N3 · Mutants (own script `probe/mut.py`; results in `$S/cp8/c5l4-review/mutants-review.txt`).**

| Mutant | Result |
|---|---|
| R1 (= M2), deleted shards not counted | killed by the removed-document test |
| R5, retire call removed from the compile | killed |
| R2, orphan not excluded | **survived**: it only inflates the "no resolvable RST" count. Optional: a test with a changed orphan message under the fallback |
| R7, `persist` destination-path check removed | **survived**: pre-existing gap (the base check was `_managed_paths(self.root, *paths)`), not introduced by L4 |
| R11, `prime` retires only after a valid generation | survived: an ordering difference only; the compile also retires |
| R13, compare only slugs listed as existing | survived: equivalent mutant |
| R14, fallback also run after the hash path | survived: equivalent, the same touch set |

The author's round-2 table (11/11 killed) agrees with what I could re-derive.

**N4 · Nothing else read the snapshot (verify item 2).**

- **Removed symbols.** `git grep` over the whole tree, for `_write_po_snapshot`, `_publish_po_snapshot`,
  `_touch_rsts_for_snapshot_diff`, `_changed_msgids_vs_snapshot`, `_msgid_to_translation`, `catalogue_in_git`,
  `SNAPSHOT_PATH`, `TranslationCacheSuffix.SNAPSHOT`, `po.snapshot` and `source_bytes`, finds no production or
  test reference except the new test's `hasattr` negative and the build_config compatibility test.
- **Remaining mentions are history or docs:**
  - `MIHR-REPOSITORY.md` §1 row and §10 (updated);
  - the C5 inventory;
  - `report-oversized.md`;
  - `reviewer-pack/scripts/run-mihr-repo-live12.sh`;
  - the C5b `live-start/*.build_config.*.json` evidence.
- **Unrelated names.** `MultiLanguageBuildConfig.snapshot_path`, `po_watcher` `snapshot` and `sidebar_cache`
  `snapshot` are different things.
- **`snapshot_contexts` and `write_po_atomic` are still used elsewhere,** so their removal from the compiler's
  imports is correct (tests, `po_shortcuts`).
- **Profiling labels.** The `manual_phase_profile` and `manual_read_audit` labels were renamed consistently.
- **Stale doc item (should be corrected).** `MIHR-REPOSITORY.md:109`, plan item 4 ("Replace the full catalogue
  copy … with the published blob, if the measured cost allows"), is now stale: mark it superseded by L4.

**N5 · The removed `snapshot_path` field (verify item 3).**

- `from_json` rebuilds from `inputs` and never reads projections. The new test shows that an old snapshot
  carrying `translation.snapshot_path` round-trips to an equal config and that `diff_snapshots` reports exactly
  that field. Row L's log shows the launcher printing it once (`snapshot_path: '…' -> '<absent>'`).
- `manual_config.json` is the client projection (exact `ClientField` keys) and never carried the field.
- No receipt or compiler artefact stores it: `git grep` finds none in `tools/`.
- The field change alters `translation_fingerprint` and the warm-start record, which costs one cold warm-start.
  The warm-start record already includes the `tools/` tree, so any tools change already costs the same.
- No shim. Accepted.

**N6 · `retire_po_snapshot` (verify item 4).**

- **Links are left alone:** `is_file() and not is_symlink()`. `test_a_linked_legacy_copy_is_left_alone` covers
  it, and M7 is killed.
- **Both call sites hold the language lock:**
  - `_shard_locked_body_impl`, under `_main_shard`'s `flock` on `lock_path`;
  - `IncrementalCompiler.prime`, under `pending.render_lock`, which takes the same `<cache_dir>/<lang>.lock`.
- **Concurrency with old code.** Every old-code writer of the copy also held that lock:
  - `_publish_po_snapshot`, inside `_main_shard`;
  - `DeferredCache.persist`, whose `os.replace` runs under `render_lock`.

  Unlink and rewrite are therefore serialised. The worst interleaving is an old process re-creating the copy
  after the new code retired it. Nothing new reads it, and the next new-code compile removes it. An old process
  that later diffs against such a stale copy over-touches, which is safe.
- **Possible tightening.** The `is_file()`→`unlink()` gap is not `missing_ok`. Only lock holders remove the file,
  so this is harmless today, but `unlink(missing_ok=True)` would be the defensive form.
- **Retirement condition.** It is stated (code docstring, `MIHR-REPOSITORY.md` §10, commit message), but it is
  not yet in the ledger or §Q, and it has no measurable trigger. Record it, with its owner, when the Conductor
  writes LEDGER P139.

**N7 · Full suite and architecture (verify item 6).**

- **Full suite.** `$S/cp8/c5l4-review/full.txt`: **1504 passed, 2 skipped**, 48 subtests, exit 0. The 2 skips
  are the known ones: the integration matrix, and the re-wrap case in `test_mihr_english_translated`.
  `--collect-only`: **1506 tests collected**.
- **Architecture.** The reports `arch-before.txt` and `arch-after.txt` are identical apart from the
  `_main_shard` lock line (2001 → 1919). Both trees show:
  - 130 modules;
  - 436 runtime edges and 334 top-level edges;
  - the same 2 runtime SCCs (sizes 2 and 14);
  - 27 private cross-module uses (22 names).

  So L4 adds no edge and no cycle. `pyflakes` is clean on the 7 changed Python files.
- **Gap test on the base.** 5 of the 6 tests pass. The one that fails, `test_a_removed_document_…`, only pins
  L4's report line: the base prints "snapshot diff empty". This satisfies the owner's condition that the gap test
  and its controls pass on both designs.

**N8 · Records (verify item 7).**

- **The seven §3a fields are accurate.** Minor omissions: the commit message's "Removed" list leaves out the
  `snapshot_contexts`/`write_po_atomic` imports and the `DIRECTORY_SYNCS` entry (the pre-commit record has them).
  "Unnecessary complexity: none" holds.
- **Evidence checked:**
  - `evidence/qual.json` is identical to `qual.out`, parsed.
  - **Invalid run 1** (`evidence-run1-invalid/`) is correctly marked invalid. G0 exited 1 ("English shared
    resource inventory is missing", because `html --lang vi` was refused by the managed build), and LB was
    interrupted by `KeyboardInterrupt` (`qual-run1-invalid.out`).
  - **Void row L** is correctly voided: `served_s 0.0` with the substring marker. L2 (`qual-l2.json`) repeats it
    with the unique marker `Q7L2Z` and a planted 19,621,618 B copy: absent after start, save and stop, and served
    in 2.08 s.
  - The remaining rows match the record: G0, LB, MB, G1 `[addons/node_wrangler]`, G2 23 = 23 expected, G3 tier 1
    `[]`, LG, R1 "recovery rejected", R2 fallback `[addons/node_wrangler]`.
- **Two limits on what the Reduced Manual rows prove** (the record states the first one itself):
  - (a) The conventional rows are **managed** builds (`launcher.py build --langs en,vi`). With no usable cache
    the receipt plans every document (`affected_document_count: 56`, "56 changed"). So "page rebuilt" in G1, G2
    and R2 would hold even with no touch. These rows qualify the touch set, not the gap's page outcome. The page
    outcome for an unmanaged build rests on the unit test (touch asserted) plus Sphinx's mtime rule, and on
    `i18n_shards`.
  - (b) G2 clears only the *single-line* translations that reference `addons/rigify/basics`. The record and the
    commit message say "one document's translations cleared", which is slightly stronger than what was done.
    Reword it, or show that the document's shard became empty.
- **MB measurement.** It has n=3 with ranges and no percentiles. It is used only to size the removed work, not
  as an L4 performance claim, so this is acceptable as stated.

**N9 · Report location.** Skill `independent-review` names `tests/project_files/audits/review-<sha>.md`. The
brief directed `tests/project_files/c5-l4/review-c5l4.md`. I followed the brief. The Conductor may copy the
report to `audits/` at commit time.

## Owner and Conductor conditions (§Q)

| Condition | Status |
|---|---|
| Retirement does not weaken recovery, Git-disabled included | Holds, **except S1** (an unreadable shard now fails the compile); fix S1. N1: the shard-directory-missing case is covered by `i18n_shards` rather than the touch |
| Permanent gap test, written first, passes on base and L4 | Yes (the gap case and its controls pass on both; the sixth test pins L4's report). S3: widen it to cache deleted or corrupt |
| Negative controls, unchanged documents not touched | Yes (unchanged catalogue `[]`, changed → only `z`, first run `[]`, link left alone); P5 confirms this for a deleted cache |
| Old config carrying `snapshot_path`, no permanent shim | Yes (N5) |
| `retire_po_snapshot` only removes old copies, with a retirement condition | Yes; record it in the ledger (N6) |
| Reduced Manual: Git-off touching, LiveHTML Git off and on, recovery replay | Done (G1–G3, L2, LG, R1, R2), with the limits in N8 |

## Verdict

**Accept after fixes.** Resolve S1 (with a test) and S2 before the commit. S3 and the wording corrections (N1
docstring and section comment, N4 `MIHR-REPOSITORY.md:109`, N8 G2 phrasing) are recommended in the same change.
After the fixes, re-run the focused tests and the S1 negative control. A re-review of S1 alone suffices.

## Earlier findings

None open for L4. This is the first review of this increment.

## Housekeeping

Both review worktrees were removed with `git worktree remove --force`. Probe files moved to `$S/trash`. The main
checkout was not touched.

## Verification of fixes (patch sha256 37095d49…, against 3472d419e)

**Method.** I made a fresh disposable worktree, `$S/cp8/c5l4-review/v2`, and applied the patch cleanly: 13
modified files and 1 new file. I ran my own probe and my own mutants (`probe/mut2.py`, with results in
`$S/cp8/c5l4-review/mutants-v2.txt`), not the author's scripts.

| Item | Result |
|---|---|
| **S1** | **Resolved.** `_touch_rsts_for_changed_shards` now adds the slug to the changed set on any other `OSError`. My probe `test_zz_l4_review_perm.py` now gives `compiled; touched ['x', 'z']`. Before the fix it raised `PermissionError`. The new permanent test `test_an_unreadable_shard_on_disk_counts_as_changed` runs for all three causes and checks that the shard is rewritten with the correct bytes. My mutant V1, which removes the `OSError` branch, is **killed** by that test. |
| **S2** | **Resolved.** The patch adds six `smart_mo_compile` entries (`_write_po_snapshot`, `_publish_po_snapshot`, `_touch_rsts_for_snapshot_diff`, `_changed_msgids_vs_snapshot`, `_msgid_to_translation`, `catalogue_in_git`) and the qualified entry `common.build_config::SNAPSHOT_PATH`. That makes 28 + 7 = 35, which matches `RETIRED_SYMBOLS_FLOOR = 35`. My mutants V2 (redefine `_msgid_to_translation`), V3 (re-add `TranslationField.SNAPSHOT_PATH`) and V4 (`getattr(cfg, 'catalogue_in_git')` in `incremental_compiler`) are all **killed** by `test_h_retired_symbols`. The claim about generic names is confirmed: `MultiLanguageBuildConfig.snapshot_path` is live (`build_config.py:1002`, `:1267`, `:1332`; `launcher.py:186–188`), and so is `LauncherCommand.SNAPSHOT` (`launcher_command.py:25`; `launcher.py:596`; `managed_command.py:19`, `:76–77`). Neither name can be retired globally. |
| **S3** | **Resolved.** `TouchRecoveryTests` (identity migration), `DeletedCacheTouchRecoveryTests` and `CorruptCacheTouchRecoveryTests` each run the whole set. `migrate_cache` first asserts that the receipt exists, so a previous compilation is recorded and the environment is not purged. The gap test asserts that the environment sentinel is kept in all three causes. |
| N1 wording | **Resolved.** The docstring now covers a missing shard and a missing shard tree, and credits `i18n_shards`. The section comment is renamed "RST touching (touching mode only)" and states the shard-tree case. |
| N4 | **Resolved.** `MIHR-REPOSITORY.md` plan item 4 is struck through and marked superseded by L4. |
| N6 | **Resolved.** `unlink(missing_ok=True)`. The retirement condition is stated in the code, `MIHR-REPOSITORY.md` §10 and the commit message. Recording it in LEDGER and §Q is left to the Conductor, as the pre-commit record says (line 161). **Still open for the Conductor.** |
| N8 | **Resolved.** The commit message's "Removed" list now names the `snapshot_contexts` and `write_po_atomic` imports and the `DIRECTORY_SYNCS` entry. The G2 row now says "every single-line translation… cleared; multi-line entries were left, so its shard did not become empty". The paragraph explaining that G1, G2 and R2 qualify the touched set, not the page outcome, is added. |
| N2, N3, N5, N7, N9 | No change was needed. The surviving mutants listed in N3 (R2, R7, R11, R13, R14) remain as analysed. R7 was already a gap on the base. |
| Full suite | `$S/cp8/c5l4-review/full-v2.txt`: **1519 passed, 2 skipped** (the known two), 48 subtests, exit 0. **1521 collected**, as expected. |
| Architecture | Unchanged: 130 modules, 436 runtime and 334 top-level edges, the same 2 SCCs, 27 private uses. |
| Static checks | `pyflakes` is clean on the changed production files, the new test and the architecture test. |
| Mirror | `tests/project_files/c5-l4/pre-commit-review.md` is identical to the scratchpad copy. |

**Remaining notes (none blocking):**
- The module docstring of `test_touch_recovery_native.py` still says the cache is unusable "(here: a semantic
  identity migration…)". It now covers three causes, so this is a one-line wording fix.
- The unreadable-shard test depends on `chmod 0` denying reads. If the suite were ever run as root, it would fail
  rather than skip. A `skipIf(os.geteuid() == 0)` guard would make this explicit.

**Verdict after verification: ACCEPT.** S1, S2 and S3 are resolved and checked independently. The only open item
is recording the `retire_po_snapshot` retirement condition in LEDGER and §Q, which belongs to the Conductor.
