# Independent review: CP8 C2c (uncommitted working tree on ad07ba8aa)

Reviewer: independent reviewer subagent, 2026-12-19. Read-only: no edits, no git state change, full suite not run.
Skill: `.cursor/skills/independent-review/SKILL.md`. The skill says to write the review to
`tests/project_files/audits/review-<sha>.md`. This review is in the scratchpad instead, because the brief made it
read-only. The Conductor should file it when committing.

## Scope

- Production: `tools/common/durability.py` (replace_file, FileVersion, docstrings), `tools/common/build_config.py`
  (to_json), `build_files/extensions/repeatable_builder.py`, `tools/translations/{mihr_authoritative,mihr_fragment,
  mihr_keys,mihr_multi_render,compiler_receipt}.py`, `tools/resources/{prepared_tree,resource_names}.py`,
  `tools/livehtml/watcher.py`.
- Tests and tooling: `tests/architecture/test_architecture.py` (new, 930 lines), `tests/translations/test_old_compiler_pickles.py`
  plus `tests/translations/data/compiler_pickles_94efaefa3/*` (new), `tests/translations/test_durability.py`,
  `tests/build_config/test_build_config.py`, `tests/manual_{phase_profile,read_audit}/sitecustomize.py`,
  `docs/.../reviewer-pack/scripts/dependency-graph.py` (new).

## Method

- I read the whole diff against HEAD and the complete new files. I also read the guidelines (§2, §17), the prior
  review `review-cp8-c2-ab537aa55.md` (§1.2, §1.4, §9) and the brief. No implementer notes file existed, so I used
  the diff.
- I ran the focused tests: `pytest -p no:cacheprovider tests/architecture tests/translations/test_old_compiler_pickles.py
  tests/translations/test_durability.py tests/build_config/test_build_config.py -n 4`: 118 passed in 3.1 s.
  `tests/architecture` run serially: 21 passed in 2.2 s. The slowest step is the 0.76 s graph build.
- pyflakes on every changed or new Python file: clean.
- I made my own scratch copy of the working tree (tools, build_files, manual/conf.py, tests/**.py and the switch
  inventory) in `/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c2c-review/tree`. Planted violations are
  scripted in `.../c2c-review/plant.py` and `plant2.py`. Each plant runs in a fresh copy against
  `all_violations(build_graph(copy))`. The unmodified copy reports 0 problems (control).
- `dependency-graph.py` run on my own `git archive ab537aa55` export reproduces the report exactly: 130 modules,
  444/319 edges, SCCs of 21 and 4, 197+5 elementary cycles, 5+1 two-module cycles, 42 private uses (37 names).
- Race simulation for `remove_stale`, two writers of one target (commands are in the findings).

## Planted-violation results (my own plants)

| Plant | Result |
|---|---|
| Function-level cycle `common.durability` → `translations.compiler_receipt` | detected (cycle, new members, layering) |
| Function-level 2-cycle between two new translation modules | detected |
| Upward import `common` → `translations`, top-level and `TYPE_CHECKING`-only | detected (both) |
| Second fsync + `os.replace` writer in `search/` | detected |
| New `subprocess.run(["git", ...])` runner | detected |
| Production `from tests.conductor import oracle_check` | detected |
| **New cycle among existing cycle members, closed through an allowlisted edge** (`mihr_reconciliation` → `environment_authority.compiler_identity`, function-level; also top-level `document_removals` → `smart_mo_compile`) | **missed** (B1) |
| Durable writer with the sync in a helper and the rename in another function | missed by test_architecture. It is caught instead by test_durability's `NOT_SYNCED_HERE` catalogue as a rename without a sync (S3) |
| `from os import replace` / `shutil.move` plus `os.fsync` | missed by check d. `os.fsync` is caught by `test_no_other_module_syncs_on_its_own`. A `sync_fd` plus bare `replace(...)` evades both (N) |
| Git argv `[GIT, ...]` with `GIT = "git"`, `"git ..."` with `shell=True`, `["/usr/bin/git", ...]` | missed (S4) |
| New Git runner inside an excepted module (`update_po`) | missed: exceptions are per module (S4) |
| `importlib.import_module("tests.conductor.oracle_check")` in production | missed (S5) |
| `import translations.smart_mo_compile` then `translations.smart_mo_compile._read_cache`; `getattr(m, "_read_cache")` | missed (N) |
| New `flock` in a second `__init__` of `livehtml/serving.py` | missed: functions are keyed by bare name, so `serving::__init__` covers every class (N) |

## Findings

### B1 · blocking · tests/architecture/test_architecture.py:541-562 `cycle_violations`: new cycles among existing cycle members go undetected

**Problem.** The check removes the 12 allowlisted feedback edges and then requires the rest of the graph to be
acyclic. A new edge whose cycle passes through an allowlisted edge therefore disappears together with that edge.

`CYCLE_MEMBERS_BASELINE` only catches new modules joining a cycle. A new cycle made entirely of the 25 current
members passes. This is the most likely way the graph will degrade during C3–C5, since the 21-module SCC is where
work happens.

**Evidence.** Both of these pass with zero problems:
- appending `def _zz(): from translations.environment_authority import compiler_identity` to `mihr_reconciliation.py`.
  This makes a 2-cycle with the allowlisted `environment_authority → mihr_reconciliation`.
- a top-level `from translations import smart_mo_compile` in `incremental_build/document_removals.py`
  (`plant2.py`).

**Fix.** Baseline the 70 runtime edges that currently lie inside an SCC. Fail when any edge inside an SCC is not in
that set, and fail on stale entries so the set can only shrink. A simpler alternative: a negative control that adds
the reverse of an allowlisted edge.

### B2 · blocking · tools/common/build_config.py:1238-1239 `MultiLanguageBuildConfig.to_json(..., remove_stale=True)`: the snapshot is not single-writer

**Problem.** `replace_file` documents that `remove_stale` is "Only for a target with a single writer". The new
comment says "One writer per snapshot". Neither holds:
- `invocation_snapshot_path` (build_config.py:976-981) says identical configurations share one file.
- `snapshot_path` (the "latest" snapshot) is written by every launcher invocation.
- `launcher.main` (tools/launcher.py:444) calls `announce(write=True)` → `write_snapshots()` without any lock, for
  every non-managed command (html, build, livehtml, stop …). Only managed PREPARING_COMMANDS take
  `session()`.

So two concurrent invocations on one build root (for example `make stop` during `make livehtml`, or two
terminals) can delete each other's in-flight temporary. The victim's `os.replace` then raises `FileNotFoundError`
and the launcher fails.

**Evidence.** In my simulation, writer B is between create and rename while writer A completes
`replace_file(..., remove_stale=True)`. B fails with `FileNotFoundError: build_config.json.1d77… -> build_config.json`.
Only before this change was it impossible: the old fixed `.tmp` name had other races, but cleanup never broke a writer.

**Fix.** Drop `remove_stale` here. The snapshot lives in the build root, not the served output, which is the
review's real concern (§1.4). Alternatively, make the cleanup safe for concurrent writers: remove only temporaries
older than a bound (mtime age), or hold a lock.

`repeatable_builder._write_text_atomic` is acceptable: one Sphinx build per output directory, and Sphinx itself
cannot share an outdir. Its docstring should state that assumption.

### S1 · should-fix · test_architecture.py: "baselines may only shrink" is enforced for some baselines only

- Stale entries fail for `ALLOWED_FEEDBACK_EDGES`, `LAYER_BASELINE`, `PRIVATE_BASELINE` and the
  durable/lock/git/PO exceptions.
- **No** stale check exists for `CYCLE_MEMBERS_BASELINE` (:99, :561), `ALLOWED_FORWARDING` (:109, :563) or
  `ALLOWED_UNRESOLVED_DYNAMIC` (:118, :565). With monkeypatched extra entries (`'common.utils'`, `'search.anything'`,
  a fake forwarding triple, a fake dynamic import), `cycle_violations` returns `[]`.
- No check stops an entry from being added: "may only shrink" is a comment, not a test. Pin the starting sizes
  (12 / 5 / 37 / 25 / 6) with an assertion such as `len(X) <= N`, lowered as entries go. A growth then needs a
  visible test edit with a reason.

### S2 · should-fix · test_architecture.py: entries without reason, owner or removal increment

§17 requires owner and removal checkpoint for every baseline entry. development-discipline requires
"rationale, scope, owner, retirement" for every quality-check exception.

| Collection | Missing |
|---|---|
| `PRIVATE_BASELINE` (:143) | reason (owner and increment present) |
| `ALLOWED_FEEDBACK_EDGES` (:72) | an explicit owner field (owner only in free text). `test_every_baseline_entry_names_an_increment` checks only increment, kinds, reason |
| `ALLOWED_FORWARDING` (:109) | owner, increment and reason (one comment line says C5) |
| `CYCLE_MEMBERS_BASELINE` | per-entry owner and increment |
| `DURABLE_WRITE_EXCEPTIONS`, `LOCK_EXCEPTIONS`, `GIT_EXCEPTIONS`, `PO_IO_OWNERS` | owner and retirement condition (reason present) |

Several exceptions are permanent by design, which is legitimate. They still need a named owner. "Permanent, owner X"
should be explicit.

### S3 · should-fix · a second rename catalogue beside test_durability (parallel standards)

- `tests/translations/test_durability.py` already catalogues every function that renames:
  - `NOT_SYNCED_HERE`, `_renames`, `_call_name`, `test_every_function_that_renames_files_into_place_syncs_or_is_classified`;
  - `test_no_other_module_syncs_on_its_own` for `os.fsync`.
- test_architecture.py adds a second catalogue (`DURABLE_WRITE_EXCEPTIONS`) with its own near-copies of `_renames`
  (:661) and `_call_name` (:656). The `replace_file` docstring now points to both.
- The two are complementary (sync + rename vs rename without sync), but they are one concern in two files with two
  matchers that can drift apart. The owner asked for "no parallel standards system".
- **Fix:** move the test_durability catalogue into check d (or make check d import its matcher), so there is one
  rename catalogue and one matcher.

### S4 · should-fix · test_architecture.py:686-693 Git check is easy to evade

- It only recognises a list/tuple whose first element is the literal `"git"` or a name matching
  `git_?(command|executable)`.
- Missed: `GIT = "git"; [GIT, ...]`, `"git …"` with `shell=True`, `["/usr/bin/git", ...]`.
- Exceptions are per module (`GIT_EXCEPTIONS`), so any number of new runners can be added inside `update_po`,
  `make_update` etc. unnoticed.
- **Fix:** also flag string constants equal to or ending in `/git`, and `git` as the first word of a constant
  string. Key exceptions by `module::function` like the durable/lock checks, or record the per-module count.

### S5 · should-fix · test_architecture.py:585-589 production → test import only sees `import` statements

- `importlib.import_module("tests.conductor.oracle_check")` (or a flat harness name) resolves to "external", so
  no dynamic edge is added. `graph.imports` records only `Import`/`ImportFrom`. Result: not detected.
- **Fix:** also apply the test-name check to constant dynamic-import arguments.
- §17 lists production → test imports as a hard failure.

### S6 · should-fix · test_old_compiler_pickles.py:51-63: the recovery-baseline test re-implements `replay`

- `test_the_old_recovery_baseline_is_accepted_as_replay_reads_it` copies part of `compiler_recovery.replay`
  (digest, unpickle, VERSION/RAW_HASH presence, `SEARCH_ENTRIES` type) instead of calling it.
- It does not exercise the `LAYOUT_FINGERPRINT` comparison, `_entry_key` over the old entries, or `_apply`. A
  future change to `replay` that breaks old baselines would not fail this test.
- The tier-cache test does call the real reader (`_read_cache`), which is the right pattern.
- **Fix:** commit the 94efaefa3 receipt (anchor) beside the pickles and call `replay(cfg, receipt)`.
- The provenance ("written by 94efaefa3") cannot be re-checked from the repository. Commit the generator
  (`head94_write.py`) to the reviewer pack, as was done for `dependency-graph.py`.
- Positive: the fixtures carry `search.*` `POEntry` objects (pickle GLOBAL). So the test will also catch a future
  move or rename of that class, which is a real compatibility hazard (§17 serialization; pre-existing format).

### S7 · should-fix · changed functions without PEP 257 docstrings

- `mihr_authoritative._write_owned` (:304) has a one-line docstring. It has no params, no return, and no raises
  (the `RuntimeError` "changed while preparing / before publication" is not documented).
- `mihr_fragment.FragmentRender.publish_page` (:277) has **no** docstring, but now returns `replace_file`'s bool
  (the cancel contract).
- `durability._create_temporary` (:241) has no Parameters or Raises section. The brief listed it for full PEP 257.

### N1 · note · replace_file extension: semantics for existing callers, the cancel path and justification

- **Existing callers** pass none of the new keywords, so their path is byte for byte the old one: same temporary
  creation, write, flush + `sync_fd` when durable, `os.replace`, directory sync, `BaseException` cleanup. The only
  change is the `bool` return, which existing callers ignore.
- **The two migrated MIHR writers** keep their old behaviour:
  - mkstemp 0o600, then exact bits via `fchmod` (was `Path.chmod`; same bits, umask not applied, tested at 0o664
    under umask 022);
  - same `.<name>.` prefix, data synced, no directory sync (`sync_parent=False`; the caller syncs);
  - concurrent-change check after the sync and before the rename;
  - same `RuntimeError` text "MIHR output changed before publication"; publish_page still returns False;
  - temporary removed on every path.
  - The write callbacks (`out.write(bytes)`, `pickle.dump`) work on the `BufferedWriter` the same as on the old
    `NamedTemporaryFile` wrapper (`w+b`). None of them reads back.
- **Cancel path** is safe. The unlink happens inside the `try`, so a failing unlink re-raises after a second
  suppressed attempt. The check-then-rename window (TOCTOU) is unchanged from the old code. These publications
  rely on the caller's render lock, not on `before_replace`; the docstring could say so.
- **Minor:** `os.fchmod(fd, permissions)` (durability.py:217) runs before `os.fdopen`. If it raises, the
  descriptor leaks (the handler only unlinks). Move it inside the `with` (`os.fchmod(stream.fileno(), …)`).
- **Justified, not speculative.** `permissions`, `before_replace` and the bool each serve the two writers they
  replaced (two hand-written stage/sync/rename copies removed). `remove_stale` serves the §1.4 action. But
  `replace_file` now has 8 keyword options; further options should be resisted.
- **Stale cleanup scope.** It removes only `prefix + 16 hex` regular files (no symlinks) in the target's directory,
  so it never removes another target's temporaries or `mkstemp` names. Concurrent writers of the *same* target are
  the only hazard (B2).
- **Prior-review action 1.** The writers the prior review asked to merge (`po_catalog`, `index_builder`,
  `prewarmed_sphinx:417`) were not merged. They are recorded as exceptions with reasons (dump_po writes by path;
  publication inside the render lock; Sphinx writes by path). Those reasons are plausible and §9.1 allowed "or
  list them as intended exceptions". Done.
- **§9.5 "generic wording in durability"** is not done: "Empty rendered artifact", "Render artifact changed before
  reconciliation", "Linked render artifact". The brief did not ask for it; it should be carried forward.

### N2 · note · layering of the moves: no new cycle

- `FileVersion` moved to `common.durability`. It is imported by `translations.mihr_authoritative` and
  `mihr_multi_render` (downward); `mihr_keys` no longer defines it, and nothing imports it from there.
- `SESSION_LOCK` moved to `resources.resource_names` (a leaf). It is imported by `resources.prepared_tree` and
  `livehtml.watcher` (downward); `prepared_tree` no longer re-exports it.
- The runtime SCCs are unchanged (21 and 4 modules), and test_architecture reports 0 problems.
- Leftover duplicate: `tests/conductor/partition_interrupt.py:78` still defines its own
  `SESSION_LOCK = '.stage6-session.lock'`. It should import `resources.resource_names.SESSION_LOCK` now that the
  constant has one owner (pre-existing).
- `_STAMP_SIZE` is removed; `durable_version` uses `FileVersion(*version).size`.
- The `has_expected_bytes` rename preserves the short-circuit: the file is read only for the same file and only
  with a digest.

### N3 · note · test_architecture.py size and form

- It is one module, stdlib only, with no framework, plugin or config file, which meets the requirement. It runs in
  about 2 s.
- But it is 930 lines covering seven checks, the graph walker and Tarjan. It is not "small". Its baselines and
  exceptions are about 40% of the file.
- That is acceptable. Do not grow it further; fold test_durability's catalogue in (S3) rather than add a third.
- The brief said private names should be "measured, not a failure yet". The test makes them a failure with a
  baseline instead, which is stricter and matches §17. Accepted.
- `dependency-graph.py` loads the walker from the test file, so the measurement and the check cannot drift.
  This is a docs script importing a test module, not production code, so it is fine.

### N4 · note · smaller points

- `compiler_receipt.py:596`: `rec[ReceiptField.MO_SHARDS] = …` puts an enum member key in the in-memory receipt.
  `canonical_json` uses `sort_keys` and encodes the member as its value, so stored bytes are unchanged (the
  insertion-order change does not matter either).
- `test_durability.py`: `test_the_single_writer_owners_remove_their_stale_temporaries` adds
  `build_files/extensions` to `sys.path` permanently (process-global). Its docstring mentions the build-config
  snapshot, but only the report is tested there; the snapshot test is in test_build_config. That test should change
  with B2.
- The `sitecustomize.py` probe paths now point at `tools/common/durability.py`, where `durable_json` lives. Correct.
- Other false negatives worth a line in the module docstring's "not detectable" list:
  - private names via dotted module attributes or `getattr`;
  - bare-name `replace(...)` from `from os import replace`;
  - functions keyed without their class (`serving::__init__` covers every class);
  - f-string `BF_*` names.
- No lost coverage: `mihr_keys.FileVersion` had no direct tests. The removed MIHR stage/rename bodies are covered
  by the new `_write_owned` test (exact bits, concurrent replacement refused, no temporary left) and the
  `replace_file` cancel test. There is no direct test of the `publish_page` cancel path through `_proof_unchanged`.
  I recommend one.

## Earlier findings (review-cp8-c2-ab537aa55 §9)

| Action | Status |
|---|---|
| 1 merge writers or list exceptions | resolved: two merged, the rest listed with reasons (N1) |
| 2 stale temporaries | partly: report OK; snapshot cleanup unsafe (B2) |
| 4 commit scripts and pickle fixture | resolved for scripts (reproduces exactly); fixture committed, replay not exercised (S6) |
| 5 small fixes | MO_SHARDS, SESSION_LOCK, _STAMP_SIZE resolved; docstrings partly (S7); generic wording open (N1) |

## Verdict

**Accept after fixes.** B1 and B2 must be fixed and re-checked. Each needs a negative control:
- B1: a planted reverse-of-allowlisted edge must fail.
- B2: the two-writer interleaving must not raise.

S1–S7 should be fixed before CP8 acceptance, because the owner's objective is prevention, and S1, S2, S4 and S5
are exactly the gaps through which the architecture would degrade unnoticed.
