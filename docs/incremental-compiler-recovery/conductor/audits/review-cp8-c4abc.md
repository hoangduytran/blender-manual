# Independent review: CP8 C4a, C4b, C4c

```
Scope:   474236e36 (C4a), 8bb6a2e9f (C4b), 69c5cde51 (C4c) on 5ea90b0e2. Local, unpushed.
         tools/livehtml/{source_snapshots,english_edits,watcher}.py,
         tools/translations/{environment_authority,pending_invalidations,mihr_english}.py,
         tests/architecture/test_architecture.py, tests/livehtml/test_english_edits.py,
         tests/translations/{test_catalogue_capture,test_mihr_edit_pins,test_environment_git_startup}.py,
         tests/translations/data/edit_pin_receipts_5ea90b0e2/*
Verdict: accept after fixes. No blocking finding. Three should-fix items; the rest are notes.
```

## Method

I worked read-only. I made no edits to the repository and no Git state change; I used `git archive` exports only.
Scratch area: `/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4-review/` (`full/<sha>`, `full/nc*`, `full/m*`).
Interpreter: `PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3`.

**Code read**
- `git show` of each commit.
- `pending_invalidations._read`, `load`, `validate` and `render_snapshot_locked`, at the base and at HEAD.
- `environment_authority.receipt_pin` and `record_completed`.
- `ShardRunConfig` (`smart_mo_compile.py:306-360`).
- `EnvironmentGit.retain`, `compact`, `maintain`, `bootstrap` and `_locked`.
- `MihrRepository.locked`, `stage`, `merge_small_packs`, `remove_stale_temporaries` and `collect_unreachable`.

**What I ran**
1. **Old-receipt generator on the old code.** I ran `generate.py` against a 5ea90b0e2 export.
   - Against the 5ea90b0e2 export: `before.json` and `after.json` equal the committed fixtures except for the stat-derived fields `input_signature` and `unresolved_source_references.identity`. `inputs.json` is byte-identical.
   - Against the HEAD export, the generator refuses to run, as designed.
   - The HEAD `record_edit_pin_locked`, applied to my freshly generated old-code `before.json`, writes bytes identical to my freshly generated old-code `after.json`.
2. **`tests/architecture`** at 5ea90b0e2, 8bb6a2e9f and 69c5cde51: 29 passed at each.
3. **Graph walk** (`build_graph().pairs()`), my own:
   - runtime pairs 429 → 428 → 427;
   - cycle groups [3, 4, 14] at all three commits;
   - the `pending→authority` names went from {None, PIN_COMPLETE, PIN_PARTIAL, RECEIPT_PIN} to {PIN_COMPLETE, PIN_PARTIAL, RECEIPT_PIN};
   - `watcher→authority` became top-level (`None`), and `watcher→environment_git` is gone;
   - `mihr_english→pending` is gone.
4. **Planted imports**, each on its own HEAD export, `tests/architecture`. Each fails `test_a_no_unjustified_cycles`:
   - nc1: function-level `pending→authority.edit_pin_base_locked`;
   - nc2: top-level `from translations import environment_authority` in pending;
   - nc5: function-level `pending→authority` module import (the narrowed `None`);
   - nc3: function-level `authority→smart_mo_compile.ShardRunConfig`;
   - nc4: top-level `authority→smart_mo_compile`.
5. **Focused tests at HEAD:** 101 passed.
   - `test_mihr_edit_pins`, `test_english_edits`, `test_environment_git_startup`, `test_catalogue_capture`, `test_environment_git`;
   - `incremental/test_pending_invalidations`, `test_language_renders`, `test_source_snapshots`, `test_pending_invalidations_native`.
6. **My own mutants**, run against the focused set above:
   - m1: drop `previous.pop(FRAGMENT_BASE)` in `record_edit_pin_locked` → the old-receipt test **fails**.
   - m2: `needs_edit_preparation` ignores `PIN_PARTIAL` → `test_under_authoritative_git_only_a_complete_or_edit_pin…[pin2-True]` **fails**.
   - m3: `compact` iterates no shard → **nothing fails** (S2).
   - m4: `LanguageRenders.build` passes `startup=False` → **nothing fails** (S2).
7. **Test counts** in the implementer's exact-commit suites: 1108, then 1109 (+1), then 1116 (+7). No test was deleted. In the diffs, every assertion that was changed was ported verbatim; none was weakened.

## Findings

| id | severity | file:function | problem | evidence |
|---|---|---|---|---|
| S1 | should-fix | `tools/translations/environment_authority.py:compact` (docstring) | The lock strategy is wrong. The docstring says "`EnvironmentGit.compact` takes the store's lock; the next save's Git commit waits for it while a repack runs". In fact `EnvironmentGit.compact` never takes the store lock (`_locked`). `merge_small_packs` runs under `MihrRepository.maintenance()`, which is the **shared** repository lock plus the maintenance lock, explicitly "beside writers". Only `remove_stale_temporaries` takes the exclusive repository lock, briefly. A commit (`commit_authoritative` → `_locked` → shared repository lock plus the store lock) therefore does not wait for the repack. The sentence is inherited from the old watcher docstring, but now it sits in the owner's docstring. | `environment_git.py:848-863`; `mihr_repository.py:482-488`, `:519-534` |
| S2 | should-fix | `environment_authority.compact`; `watcher.LanguageRenders.build` → `bootstrap(startup=self.startup_search)` | The tests do not cover these two paths. Mutant m3 (compaction does nothing) and mutant m4 (the after-render bootstrap always passes `startup=False`) both pass every focused test. This is a gap that predates C4c: the closures had no tests at base. Now that `compact` is a public module function, cheap unit tests are possible: compact the pin's store, compact the language's own store when there is no pin, and skip a missing repository. | runs m3 and m4 above; no test references `compact` or the bootstrap call in `build` (grep) |
| S3 | should-fix | `tests/architecture/test_architecture.py`, `ALLOWED_FEEDBACK_EDGES[(compiler_receipt, environment_authority)]` | The retirement label is inconsistent. The conductor's Q4 decision puts the move of `RECEIPT_PIN` and `RECEIPT_COMPLETED` to `compiler_keys` in C4h. Plan §5 says C4h takes `ALLOWED_FEEDBACK_EDGES` from 9 to 7, which retires this edge as well as `pending→authority`. Only `pending→authority` was relabelled `'C4'`; this entry still says `'C5'`, though its reason text says "move to compiler_keys". | `test_architecture.py:115-116` versus `:111-114`; plan §5 and "Conductor decisions" Q4 |
| N1 | note | `tools/livehtml/source_snapshots.py:LiveSnapshots._stage` (docstring, C4a) | Imprecise lock wording. The docstring says "the repository's per-language lock keeps concurrent stages of different languages apart". In fact each language has its own index lock, so different languages are staged concurrently, under the shared repository lock. The per-language lock serialises use of the *same* language's index. The catalogue read itself runs outside any lock, which is correct because the capture is a stable read. | `mihr_repository.py:203`, `:331-346` |
| N2 | note | `environment_authority.edit_pin_base_locked` (C4b) | Equivalence holds. `render_snapshot_locked` calls `_read` unchanged, so every error is the same `RuntimeError`: no compiled receipt, unmigrated state, or damaged state. Its only extra work is building a `RenderTicket` from fields `_read` already validated, so it raises nothing new. `previous[FIELD]` is content-equal to `_read`'s `state`, because `validate` returns `deepcopy(previous[FIELD])` and `_read` raises on damage. `_is_settled_acknowledgement` only reads it, and `receipt_pin` already reads `receipt[FIELD]` raw. The lock assumption is unchanged: the caller holds `render_lock`, and nothing is acquired inside. | code read; m1 and the HEAD tests |
| N3 | note | `environment_authority.record_edit_pin_locked` (C4b) | The durable write is identical: same path (`compiler_receipt.receipt_path(cfg)`), same `common.durability.durable_json`, which fsyncs, and the same mutation order (`pin`, then `pop(FRAGMENT_BASE)`, then `receipt_pin` read-back). Bytes are identical, as the generator cross-check (Method 1) proves. | Method 1 |
| N4 | note | `tests/translations/data/edit_pin_receipts_5ea90b0e2/generate.py` | The fixture test is meaningful. `before.json` holds a `mihr_fragment_base` and a complete pin, so a dropped `pop` or a changed field order fails it (m1). One overstatement: the module docstring says the fixed epoch makes the output "not depend on the run". `input_signature` and `unresolved_source_references.identity` carry device and inode numbers, so a rerun differs in those fields. The committed test is unaffected because it compares new code against the committed bytes. Suggested wording: "independent of the run apart from stat-derived identities". | Method 1 |
| N5 | note | `environment_authority.needs_edit_preparation` (C4b) | Same semantics. `PinKey` is a `StrEnum` with `KIND = 'kind'`, so `pin.get(PinKey.KIND)` equals the old `pin.get('kind')`. Tests that monkeypatch `environment_authority.needs_native_preparation` and `read_pin` still intercept, because the calls resolve through module globals. Its lock note ("none", as `read_pin` does) is accurate. | m2 |
| N6 | note | `watcher.run_live` → `environment_authority.bootstrap(startup=...)` (C4c) | The flag is read at the right time. The old closure read `renders.startup_search` lazily inside the call, up to three times. The new code evaluates it at each call site, at call time: `self.startup_search` and `renders.startup_search` are the same object. The flag is set to False only on the coordinator thread, after the startup bootstrap loop, so it cannot change during a call. Captured values are never stale: none is stored. | `watcher.py:1279`, `:1560`, `:1626`, `:1647` |
| N7 | note | `watcher.run_live`, `environment_shards` (C4c) | Same languages as before: `codes` filtered by `config.for_language(code).is_translated`, the old filter in both closures, in the same order. English and any untranslated language get `None` through `.get`, as the old `... if record.is_translated else None` did. Differences, both benign: (a) the dict is now built unconditionally, also with environment Git off, and outside the old `try`. `from_build_config` is only `for_language`, which `run_live` already depends on for every code. (b) The `ShardRunConfig` objects are now long-lived and shared between the coordinator thread and the compaction thread. They are frozen, but `published_includes` and `included_sources` are `cached_property` values read from disk. No upkeep path touches them (grep: they are used only in `compiler_receipt.before_cache`, `smart_mo_compile` and `incremental_compiler`). Passing these session-lived objects to compile code later would freeze fragment ownership at the first read. Suggest one comment line at `watcher.py:1435` saying they are for upkeep only. | `smart_mo_compile.py:347-358`; grep |
| N8 | note | `environment_authority.bootstrap`, `ENVIRONMENT_PICKLE` | Equivalent: `sphinx.application.ENV_PICKLE_FILENAME == 'environment.pickle' == common.constants.ENVIRONMENT_PICKLE`. Running on the 3.14 environment confirms it. | Method |
| N9 | note | `retain`, `compact`, `bootstrap` threads (C4c) | Thread and lock behaviour is unchanged, because the bodies are the same: <br>• `bootstrap` and `retain` run on the coordinator thread, in the same places as before. <br>• `compact` runs on the watcher's single compaction thread, which keeps its at-most-one guard and its `except` wrapper. <br>• `record_completed` takes `render_lock` as before. <br>• The `retain` docstring's "the store's own locks" is loose: retention uses the shared repository lock first, then the exclusive one for `collect_unreachable`. It is not wrong. | code read |
| N10 | note | commit message of 69c5cde51 | It says "AST-identical apart from parameters". The implementer's own `c4c-ast.txt` reports that 2 functions differ beyond the listed substitutions. The differences are the removed `shard = …` line and the hoisted imports, all justified, but the message overstates. C4b's message is accurate ("apart from the necessary read"). | `$S/cp8/c4/c4c-ast.txt` |
| N11 | note | architecture ratchets | No ceiling grew. `ALLOWED_FEEDBACK_EDGES` stays at 9; `ALLOWED_FORWARDING` went 6 → 4, and each ceiling equals its collection size. The forward cycle edge `authority→pending` gained `render_snapshot_locked` and `FRAGMENT_BASE`. `CYCLE_EDGES` does not ratchet names, so nothing records this. The direction is the intended one (authority depends on pending's state); it is recorded here. The remaining forward `prewarmed_sphinx→render_acknowledgement MIHR_DURABLE_RENDER` (still `'C5'`) is the third Q6 name. It is due when C4d touches `prewarmed_sphinx`, which takes the ceiling from 4 to 3. | walker output, Method 3 |
| N12 | note | `tests/translations/test_environment_git_startup.py` | The new tests use private `EnvironmentGit._head()` and `_git()`, and import `workspace` from a sibling test module. This is an existing test-side pattern and is outside `PRIVATE_BASELINE`, which covers production code. | diff |
| N13 | note | docstrings | The moved and added functions have PEP 257 summaries, and each states its lock strategy. Two exceptions: S1 is wrong, and N1 is imprecise. `EnvironmentEdit.check` and `acknowledge` now state "render lock held", which is correct. | diff |

## Answers to the brief's questions

1. **Edit pins (C4b):**
   - `edit_pin_base_locked` is exactly equivalent, including errors and locks (N2).
   - The write is the same path, bytes and fsync (N3).
   - The fixture test is meaningful, and the generator was demonstrably run on the old code: I reproduced it (N4).
   - `needs_edit_preparation` keeps the same semantics (N5).
2. **Upkeep (C4c):**
   - Threads and locks are unchanged (N9), but the `compact` docstring is wrong (S1).
   - The startup flag is passed at call time; the old read was lazy but never stale (N6).
   - The shards cover the same languages, including English (N7).
   - The constant is equivalent (N8).
3. **Architecture:**
   - The feedback edge is narrowed, and planting a function-level module import trips it.
   - `ALLOWED_FORWARDING` went 6 → 4, and no ceiling grew.
   - The `'C4'` label is right for `pending→authority`, but missing for `compiler_receipt→authority` (S3).
   - Both planted imports fail, the pending→authority and the authority→smart_mo_compile, at function level and at top level.
4. **Coverage:**
   - No test was weakened or deleted.
   - Gaps: `compact`, and the after-render `startup` argument (S2).
5. **Docstrings:** S1 and N1.

## Earlier findings

None carried into C4a–C4c.
