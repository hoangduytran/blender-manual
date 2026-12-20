# CP8 C5h: one stage-and-publish mechanism: architecture review (written before code)

- **Base:** 06bb78140. Worktree `$S/cp8/c5l/C5h/wt`, clean; no code has been written.
- **Code is held until L5 is committed.** C5h lowers the `RENAMES` ceiling in `test_architecture.py`, which L5 also
  edits.
- **Scope** (C5 plan §5 "C5h", Conductor brief): can one owner, `common.durability`, replace the duplicate
  stage/rename helpers in `mihr_english`, `mihr_multi_render`, `environment_git` and `catalogue_capture`?
- **Method:** the whole of each helper and each of its callers was read at 06bb78140. Line numbers are at that
  commit.

## 0. Summary for the Conductor

1. **English and multi-document lanes: unification is possible without weakening anything.** Both stage with
   `open('xb')`, fsync the data, rename, and leave the directory sync to the caller after the batch. The merged
   pair is stricter on the English path (§3): a device check, and refusal of a linked or non-canonical target.
2. **Found while reading: an existing durability gap on the English path.** The staged English **page** is written
   by Sphinx by path (`_write_page`) and renamed **without an fsync of its data**. The `RENAMES` reason for
   `mihr_english::_replace` ("data synced by _stage") is wrong for the page. Every other staged file of both lanes is
   synced.
   - The effect: after a power loss (a process kill is not enough), the page entry is durable (the directory is
     synced) but its data may not be. The environment already records the new read time, so Sphinx would not
     re-render it.
   - C5h would close the gap by syncing the staged page before its rename. That strengthens the guarantee, and I
     recommend it in the same increment.
   - **This needs the Conductor's acknowledgement, because it is a correctness finding, not consolidation.**
3. **`environment_git.write_native_environment`: this is the one item where the planned merge would remove a check.
   I have stopped there and am reporting, as instructed.**
   - Today the directory sync is `fsync_path(parent, directory=True)`, which is `sync_directory(nofollow=True)`.
     Using `replace_file`'s own sync (plan C5h; its current `RENAMES` reason) would drop `O_NOFOLLOW`.
   - Durability is unchanged: the directory is still synced.
   - What is lost is the refusal, raised after the rename, of a symbolic link in place of the doctree directory. A
     native pickle recovered through a linked directory would then succeed instead of raising.
   - Options:
     - (a) leave it unchanged, keep its `RENAMES` entry, and lower the ceiling 24 → 22 instead of 21;
     - (b) give `replace_file` a pass-through of `sync_directory`'s existing `nofollow`, so the refusal is kept;
     - (c) accept dropping it.
   - I recommend (b). It is a keyword argument of the existing owner, not a new mechanism. **A decision is needed
     before code.**
4. **`catalogue_capture` has no stage or rename helper.** Its only part in publication is `signature()`, which
   `mihr_english._stat` uses as the "changed while staged" identity. C5h moves that check to the durability owner's
   `previous_version`. `signature()` stays, because capture reads use it. The two identities differ in two ways
   (§3, D3); equivalence for the English targets is to be proven by a test before the switch.

## 1. Inventory of the helpers

### 1.1 `mihr_english._stage(path, destination, write)` (lines 158–164)

- **Mechanism:**
  - `path.open('xb')`, which is `O_CREAT|O_EXCL`: an existing name or a link is not opened.
  - `fchmod` to the destination's permission bits **only if the destination exists**.
  - `write(stream)`, `flush`, `sync_fd`.
- **Durability:** the data is synced (`sync_fd`, under `policy()`, with `F_FULLFSYNC` when strict). The stage
  directory is not synced; it is the caller's and is only renamed from.
- **Errors:** any exception propagates. The partial staged file stays in the caller's stage directory, which the
  owner removes; L3b discards killed stages.
- **Callers:** `publish_edit` (lines 468, 487): the doctree, and the environment when no edit pin.
- **Other staged files of the English lane:**
  - the page: `_write_page` → Sphinx `handle_page(outfilename=stage/page)`, **not synced** (finding 2);
  - the native index: `NativeIndexUpdate.stage` (shared with the multi lane; see 1.5), synced;
  - Find: `search.index_builder.write_index(records, stage/find)`, synced, with its own directory sync.

### 1.2 `mihr_english._replace(staged, target, before)` (lines 167–170)

- **Mechanism:**
  - `_stat(target)` (`catalogue_capture.signature`, `FileNotFoundError` → `None`) must equal `before`; otherwise
    `RuntimeError("… changed while the English edit was staged")`;
  - then `os.replace`. It returns nothing.
- **Durability:** no sync here. `publish_edit` syncs the doctree, page and output directories after the batch
  (lines 512–513) and the environment directory after the environment (line 516). `RENAMES`: `NOT_SYNCED_HERE`.
- **Device:** not checked. A cross-device rename fails with `EXDEV`, so nothing is published silently; the device is
  a precondition stated in the docstring ("stage is an empty directory on the output's device").
- **Absent target:** `before is None` and still absent means a new file is created. Only the page can be absent:
  `publish_edit` refuses a missing doctree or environment, and replaces the index and Find only when they existed.
- **Errors:** `RuntimeError` (not `Refused`). In the fork (`prewarmed_sphinx` lines 976–991), a non-`Refused`
  exception prints its traceback and exits non-zero, and the caller then renders natively. A `ValueError` from
  `signature` (a non-regular target) takes the same path.
- **Callers:** `publish_edit`, for the doctree, page, index, Find and environment, in that order.

### 1.3 `mihr_multi_render._write_stage(path, destination, writer, profile)` (lines 233–238)

- **Mechanism:**
  - `path.open('xb')`;
  - an unconditional `fchmod` to the destination's bits (it raises `FileNotFoundError` if the destination is
    absent);
  - `writer(stream)`;
  - `_sync`, which is `flush` + `sync_fd`, inside `profile.span('sync_staged_file', …)`.
- **Durability:** the data is synced; no directory sync.
- **Errors:** they propagate, and the stage stays for its owner's discard.
- **Callers:** `_prepare_one` (page, line 274), `_stage_native_tree` (doctree, line 285), `_stage_environment`
  (environment, line 714).

### 1.4 `mihr_multi_render._publish(stage, target, before)` (lines 241–246)

- **Mechanism:**
  - `file_version(target)` (lstat of a regular file, otherwise `RuntimeError`; `resolve(strict=True) == target`,
    otherwise `RuntimeError` for a linked or non-canonical path; `FileNotFoundError` when absent) must equal `before`;
  - **and** `stage.st_dev == FileVersion(*before).device`; otherwise `RuntimeError('Unexpected destination
    revision')`;
  - then `os.replace`, returning `file_version(target)`. The caller stores it in the receipt.
- **Durability:** no sync here. `_publish_files` syncs every parent after the loop (lines 755–757), then
  re-verifies all targets. `RENAMES`: `NOT_SYNCED_HERE`.
- **Absent target:** refused, because `file_version` raises `FileNotFoundError`. Every multi target exists by
  proof.
- **Errors:** `RuntimeError`/`FileNotFoundError`. The ticket stays pending, and recovery is native.
- **Callers:** `_publish_files`: the pages, doctrees, index and environment.
- **Tests:** `test_durability.py` lines 300–350 cover the bits kept, a concurrent change refused, a changed proof
  refused, and another device refused.

### 1.5 `NativeIndexUpdate.stage(path, destination)` (`mihr_multi_render` lines 198–225, shared by both lanes)

Text mode `'x'`, `fchmod`, `js_index.dump`, `_sync`. This is already one implementation used by both lanes. Under
C5h it would call the merged `stage_file` through a text wrapper; its behaviour is unchanged.

### 1.6 `environment_git.write_native_environment(env, target)` (lines 177–182)

- **Mechanism:** `replace_file(target, pickle…, sync_parent=False, prefix='.environment-')` (data synced, durable by
  default), then `private_git.fsync_path(target.parent, directory=True)`, which is
  `sync_directory(parent, nofollow=True)`.
- **Durability:** the data and the directory are both synced. This is the same durability as `replace_file`'s
  default, except for `O_NOFOLLOW` on the directory open.
- **Errors:**
  - `replace_file` removes its temporary on any exception that reaches Python. A killed process leaves
    `.environment-*`, which is the row 44 family (outside C5h).
  - `ELOOP` from a linked directory is raised **after** the rename, so the pickle has already gone through the
    link. The refusal is late, but it does fail the caller.
- **Callers:** `EnvironmentGit.materialize` (line 781, under the store lock), used by native recovery
  (`environment_authority`), and `tests/benchmark_environment_git.py`.
- **`RENAMES`:** `SYNCS_DIRECTORY`, with reason "C5: … use replace_file's own directory sync".

### 1.7 `catalogue_capture.signature(path)` (lines 125–130)

`lstat`; `ValueError` for a non-regular file; it returns the `file_stamp` tuple. It is not a writer. Its users are
capture reads (`read`, `shared`), `mihr_english` (`_stat`, the source checks at lines 429 and 492, and catalogue
versions), and `prewarmed_sphinx`.

## 2. Proposed owner API (in `common.durability`; no new module)

```python
def stage_file(path, destination, writer, *, text=False) -> None
    # open 'x' (exclusive, no link followed); fchmod to the destination's bits when it exists;
    # writer(stream); flush; sync_fd.
def publish_staged(stage, target, before) -> list[int] | None
    # before: previous_version(target) at staging (None: must still be absent).
    # previous_version(target) == before, and stage.st_dev == the device of before
    # (or of target.parent when before is None), else RuntimeError; os.replace; return previous_version(target).
    # No directory sync: the caller syncs each parent once after its batch (as both lanes do today).
```

- **Profiling:** the multi lane keeps its `profile.span('sync_staged_file')` around its `stage_file` call. The span
  then covers the write as well as the sync, a minor change to the profile's meaning that will be recorded. The
  alternative is `stage_file(..., on_sync=…)`; I don't recommend it, since a callback is overhead for a diagnostic.
- **What goes:** `mihr_english._stage`, `_replace` and `_stat`'s use for targets; `mihr_multi_render._write_stage`,
  `_publish` and `_sync`.
- **`RENAMES`:** `mihr_english::_replace` and `mihr_multi_render::_publish` are removed. `publish_staged` belongs to
  the durability owner, so it needs no entry. With option (b) or (c) for 1.6, `environment_git::write_native_environment`
  is removed as well (24 → 21); with option (a), 24 → 22.
- **`DIRECTORY_SYNCS` and `NOT_SYNCED_HERE`:** the "caller syncs the parents" contract moves from two `RENAMES`
  reasons into `publish_staged`'s docstring. Check d/f has to recognise `publish_staged` as an owner-side rename;
  it is in `DURABILITY_OWNER`.

## 3. Behaviour differences a merge would change

| # | Path | Today | After C5h | Weakens a guarantee? |
|---|---|---|---|---|
| D1 | English publish | no device check; a cross-device rename fails with `EXDEV` | the device is checked first; `RuntimeError` before any rename of the batch | no; earlier, clearer failure |
| D2 | English publish | identity `catalogue_capture.signature` (tuple); `ValueError` for a non-regular target | `previous_version` (list); `RuntimeError` for a non-regular target | no; both are non-`Refused` and go to native |
| D3 | English publish | a linked or non-canonical target path is accepted | `file_version` refuses `resolve(strict=True) != path` | no, stricter. **It must be proven** that every English target (doctree, page, `searchindex.js`, Find, environment) is canonical in managed and unmanaged builds; otherwise an edit that publishes today would fall back to native. Test: publish one English edit on a tmp root reached through a symlink, before and after |
| D4 | English publish | an absent page is created (`before is None`) | kept: `before is None` means "must still be absent"; the device is taken from the parent | no |
| D5 | multi stage | `fchmod` is unconditional (an absent destination raises at staging) | conditional; an absent destination is refused at publish (`file_version`), as now | no; the failure point moves from staging to publish, and the proof already requires the destination |
| D6 | English page | **staged page data not synced** | synced before its rename | **strengthens** (finding 2) |
| D7 | `write_native_environment` | directory synced with `O_NOFOLLOW` | (a) unchanged; (b) unchanged through the new pass-through; (c) followed | (c) drops a late link refusal; durability unchanged. **Decision needed** |
| D8 | multi profile | `sync_staged_file` spans the sync only | spans the write and the sync | no; a diagnostic only, recorded |
| D9 | error text | "changed while the English edit was staged" / "Unexpected destination revision" | keep "Unexpected destination revision for <target>" | no; only `test_durability.py` (lines 321, 339 and 349) matches the multi text and keeps matching; nothing matches the English text (grep over `tests/` and `tools/`) |

Ordering, atomicity and recovery are unchanged on both paths:
- Every file is staged and synced before any rename.
- Source and catalogue checks still precede the renames.
- The environment is still renamed last (English) or published before the parents are synced and re-verified
  (multi).
- Directory syncs stay one per parent per batch.
- `drop_native` still precedes any rename when a pin is committed.

## 4. Tests and negative controls (planned)

- **Existing tests to keep:**
  - `test_durability.py` lines 300–350, retargeted to `publish_staged`;
  - `test_mihr_english.py::test_a_kill_after_each_replaced_file_leaves_native_sphinx_a_correct_result` (line 345)
    and the English edit-pin tests (`test_mihr_edit_pins.py`);
  - `test_mihr_english_translated.py`;
  - the multi-document tests (`test_mihr_multidoc_native` group) and `test_language_renders.py`.
- **New:**
  - `publish_staged` refuses a changed target, a target that appeared (`before None`), another device, and a linked
    target;
  - `stage_file` keeps the destination's bits and creates with the umask when it is absent;
  - the English page is synced before its rename. With `BF_DURABILITY_TRACE`, a sync call site for the staged page
    appears before the rename. This is D6's permanent test;
  - D3's canonical-path test (symlinked root): an edit through a linked root is refused before and after, or
    published before and after. Whichever it is must be recorded and kept.
- **Negative controls:**
  - the directory sync after the batch removed in each lane: the trace test fails;
  - the identity check removed: the concurrent-change test fails on both paths;
  - the device check removed: the other-device test fails;
  - the page sync removed: D6's test fails.
- **Mutants:**
  - `before is None` treated as "anything goes";
  - the `fchmod` dropped;
  - a returned version taken before the rename.
- **Architecture:** `RENAMES` entries removed with the ceiling lowered in the same commit; a planted `os.replace` in
  either lane fails check d/f.
- **Reduced Manual qualification:**
  - an English edit and a translated MIHR multi-document edit, with Git on and off;
  - a kill after each rename (the existing kill matrix);
  - a native `materialize` with the chosen 1.6 option.
- **Review:** independent (durability).

## 5. Lanes and order

- **Files:** `common/durability.py`, `translations/mihr_english.py`, `translations/mihr_multi_render.py`, possibly
  `translations/environment_git.py` (options b and c), `tests/architecture/test_architecture.py` (`RENAMES`,
  ceiling), and the tests above.
- None is in L3c-1. `test_architecture.py` waits for L5, as instructed.
- `mihr_multi_render` is also in C5e's file list (the serving client at other lines). Your order puts C5h after L5,
  and after C5e if C5e is ready first.

## 5a. D3: the canonical-target proof, including linked build paths (60780cfae; before code)

Probe: `d3_probe.py`, output `d3-probe.txt` (run under `run-locked.sh build`, load 5.18 / 5.94 at start). It ran in
the L3c-3 worktree at 60780cfae; the derivations it reads are the same at c9408b06f.

**Derivation of each English target (production):**

| Target | Path | Why it is canonical when the build is reached through a link |
|---|---|---|
| doctree | `Path(app.doctreedir) / f'{doc}.doctree'` | Sphinx resolves `doctreedir` (`sphinx/application.py:214`, 9.1.0: `_StrPath(doctreedir).resolve()`) |
| page | `app.builder.get_output_path(doc)` | under `app.outdir`, resolved by Sphinx (`application.py:213`) |
| `searchindex.js` | `Path(app.outdir) / NATIVE_INDEX` | same |
| Find | `Path(app.outdir) / SEARCH_INDEX_FILENAME` | same |
| environment | `record.doctree_dir / ENV_PICKLE_FILENAME` (`prewarmed_sphinx` lines 581, 891 → `inputs.environment`) | `MultiLanguageBuildConfig.from_inputs` resolves the project root (line 876) and the build root (882); every constructor (`from_environment`, `from_json`, `derive`) ends there |

**Links below the build root.** The project creates links only under `_images` and `_static`
(`images.set_link` via `prepared_tree.image_links` and `static_assets`; `shared_assets.link_or_copy`, symlink or
hard link) and a hard link of a cached `.mo` (`compiler_recovery`). None is a target or a target's parent. A hard
link is a regular file at its own canonical path, so `file_version` accepts it. A real build tree (`build-managed/`,
read-only listing) has symbolic links only under `_static` and `_images`.

**Probe results:**
- Part A, `from_inputs` with the project root linked, the build root linked, and both: `build_root`, `output_dir`,
  `doctree_dir` and the environment's parent are canonical in all three.
- Part B, a live `publish_edit` on a tmp root reached through a symbolic link (`link/case-*` → `real/case-*`):
  - `app.outdir` and `app.doctreedir` are the resolved paths; doctree, page, `searchindex.js` and Find (absent in
    this one-page project, its parent canonical) are canonical;
  - today's identity (`catalogue_capture.signature`), environment as production derives it: **published**;
  - today's identity, environment given through the link: **published**;
  - C5h identity (`durability.file_version`), environment as production derives it: **published**;
  - C5h identity, environment given through the link: **refused** before any write (`RuntimeError: Linked render
    artifact`, raised by the `before` snapshot).
- **Conclusion: D3 holds for every production caller.** The only case that changes is an environment argument
  spelled through a link. No production caller does that: both pass `inputs.environment`, built from the resolved
  `record.doctree_dir`. The test fixtures pass `root / 'doctrees'` under pytest's `tmp_path`, which pytest resolves.
- **What would change:** a link placed *below* the resolved build root by hand (for example `.doctrees` replaced
  by a symbolic link). Today that publishes; after C5h it is refused, and the refusal is a non-`Refused`
  exception, so the fork exits non-zero and the caller renders natively (§1.2). That is a fallback with a correct
  result, not a failed save. The project never creates such a link.
- **The C5h-0 failure was on the stage, not a target.** `publish_staged` must not call `file_version` on the
  stage (the stage lives under `$TMPDIR` in the latency bench, `/var` → `/private/var`); it only takes the
  stage's `st_dev` from `os.lstat`. A test pins this: a stage reached through a link publishes.
- **Find was not exercised live** (no Find index in the minimal project). Its derivation is the same as
  `searchindex.js`. The permanent test below uses the `indexed` fixture so that Find is published too.

**Permanent tests (planned for the C5h code):**
- `test_an_english_edit_through_a_linked_build_root_publishes`: a root reached through a symbolic link, the
  environment as production derives it, Find present; every target published.
- `test_a_linked_environment_argument_is_refused_before_any_write`: no target changes, nothing staged is renamed.
- `test_a_stage_reached_through_a_link_publishes`.

## 6. Decisions needed before code

1. **Finding 2 (D6):** fix the unsynced English page inside C5h? Recommended.
2. **1.6 (D7):** option (a), (b) or (c) for `write_native_environment`'s `O_NOFOLLOW` directory sync? (b) is
   recommended.
3. The D3 proof is a precondition. **Done (§5a): every English target is canonical for every production caller,
   with the project root, the build root or both reached through links.**

## 7. Decisions and the as-built design (2026-12-20, on 7bc5d4d18 + L3c-3)

- **D6 (the unsynced English page):** fixed in C5h-0 (4d6f37164, `fsync_path(stage / S.PAGE)`). C5h keeps that
  call unchanged: Sphinx writes the page by path, so it cannot go through `stage_file`.
- **D7:** option (b), as the Conductor ruled. `replace_file(..., nofollow=False)` passes `nofollow` to its own
  `sync_directory`. `write_native_environment` uses `replace_file(prefix='.environment-', nofollow=True)` with its
  default directory sync, so it is no longer a rename site and leaves `RENAMES`. The late refusal of a linked
  doctree directory is kept: it raises `ENOTDIR` on macOS (`O_DIRECTORY|O_NOFOLLOW` on a link) and `ELOOP`
  elsewhere, as before.
- **D3:** proven (§5a). `publish_staged` only `lstat`s the stage.
- **D8:** the profile phase is renamed `sync_staged_file` → `stage_file`, because it now spans the write and the
  sync. No consumer reads the old name (a grep of `tools`, `tests` and `docs` finds none). `bytes` is set after the
  write, only when profiling is enabled.
- **Permission bits:** `common` cannot import `translations.mihr_keys.PERMISSION_BITS`, so `durability` names the
  same 0o777 as `_PERMISSION_BITS = S_IRWXU | S_IRWXG | S_IRWXO`. `mihr_keys.PERMISSION_BITS` stays for
  `prewarmed_sphinx._atomic_target_page`, which is outside C5h.
- **`_write_stage` in `mihr_multi_render` stays as a three-line profiling wrapper** around `stage_file`. It is not
  a second stage mechanism. Inlining the span at its three callers would repeat it three times.
- **Retired:** `mihr_english::_stage`, `::_replace`, `::_stat` and `mihr_multi_render::_publish`, `::_sync`. They are
  qualified, because the names are generic. RETIRED floor 54 → 59.
- **RENAMES:** 24 → 21 (`mihr_english::_replace`, `mihr_multi_render::_publish`,
  `environment_git::write_native_environment`). The `_atomic_target_page.handle_page` reason now names
  `common.durability.publish_staged`.
