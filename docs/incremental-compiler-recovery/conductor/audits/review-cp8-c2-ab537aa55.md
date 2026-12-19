# Independent review: CP8 C2 at ab537aa55 (one owner per shared infrastructure responsibility)

Reviewer: independent thread, read-only. Date: 2026-12-19.

**Method**
- `git show` and `git grep` on the device.
- AST and dependency scripts run with system python3 on `git archive` exports of 94efaefa3 and ab537aa55; the exports were removed afterwards.
- One Sphinx 9.1.0 reproduction in a container venv, also deleted afterwards.
- Pytest cannot run here (the macOS pyenv), so the 933 passing tests are the agent's result, not mine.

## Verdict

C2 is sound. Every removed durable-write copy and file-stamp copy I compared keeps its fsync, rename and permission behaviour, and the moved helpers have the same code. The lock change, the restored tests, the lost-rename proof and the pickle tests all hold up.

Four things need follow-up:
1. "Single owner" is true for the copies that were merged, but 14 atomic-replacement sites remain outside `common.durability`. The C2 notes give a reason for only some of them (§1.2).
2. Uniquely named temporary files are now left behind by a killed process in two places that used to self-clean (§1.4).
3. The cycle and private-API counts can't be reproduced from the repository, because the scripts stayed in a scratch folder. My own count agrees within about ±5 (§6).
4. The most likely cause of the flake is translation state that Sphinx keeps for the whole process (§7).

## 1. common.durability as the single owner of durable writes and file stamps

### 1.1 The 11 removed durable-write copies keep their semantics

Old body compared with its new `replace_file` / `durable_json` call:

| Removed copy | Before | After | Same? |
| --- | --- | --- | --- |
| `compiler_receipt.durable_json` | link refused; identical bytes kept; `mkstemp` (0600), `sync_fd`, `os.replace`, directory sync; temporary removed | `durability.durable_json`, same order and checks | Yes. Only the error text changed, from "Linked compiler receipt refused" to "Linked record refused". |
| `compiler_receipt._durable_bytes` | link check, `mkdir`, `mkstemp`, `sync_fd`, replace, directory sync | link check and `mkdir` inline at `write_unresolved`, then `replace_file(path, data)` | Yes |
| `compiler_receipt.fsync_directory` | wrapper of `sync_directory` | direct `sync_directory`, at 9 call sites | Yes |
| `smart_mo_compile._atomic_write_bytes` | `mkstemp`; `durable`/`sync_parent` flags | `replace_file(..., durable=, sync_parent=)` | Yes |
| `environment_git.write_native_environment` | `mkstemp('.environment-')`, pickle, `sync_fd`, replace, `fsync_path(parent, directory=True)` | `replace_file(..., sync_parent=False, prefix='.environment-')`, then `fsync_path(...)` | Yes. Its own directory sync is kept. |
| `images.atomic_json` | `NamedTemporaryFile` (0600), `sync_fd`, replace, `sync_directory` | `replace_file` with defaults | Yes |
| `sphinx_ui` (managed UI file) | `NamedTemporaryFile`, `sync_fd`, replace, `sync_directory` | `replace_file(target, payload)` | Yes |
| `heading_cache` | `mkstemp(CACHE_TEMP_PREFIX)`, no sync | `replace_file(durable=False, prefix=CACHE_TEMP_PREFIX)` | Yes |
| `build_config` snapshot | fixed `.tmp` name, `write_text` (umask), no sync | `replace_file(durable=False, mode=OPEN_FILE_MODE)` | Yes for mode and sync. The temporary name is now unique (see §1.4). |
| `repeatable_builder._write_text_atomic` | fixed `.tmp`, no sync | as above | As above |
| `compiler_recovery.baseline` (via `write=` callback) | `_atomic_write_bytes(durable=True)` | `durability.replace_file(target, body)` | Yes. The `write` parameter is gone, and the callers were updated. |

`replace_file` itself (`durability.py:162-195`):
- It writes the data, then `flush`, then `sync_fd` (only when durable), then `os.replace`, then syncs the directory (when durable and `sync_parent`).
- On any `BaseException` it unlinks the temporary file and re-raises the original exception.
- With `mode`, `_create_temporary` uses `O_CREAT|O_EXCL|O_NOFOLLOW` and a random 16-hex suffix, so the umask still applies.

That matches all the removed copies.

### 1.2 Atomic replacements still outside the owner (14 sites)

Each of these still opens its own temporary file and calls `os.replace` at ab537aa55:

| File and line | Notes |
| --- | --- |
| `common/po_catalog.py:48-55` | Same-package helper with a durable PO write. It looks like a plain write, then sync, then rename, so it can be merged. |
| `search/index_builder.py:238-252, 409` | Find index write. Probably mergeable. |
| `translations/incremental_compiler.py:105, 176` | Two-phase: staged, then verified, then renamed. |
| `translations/mihr_repository.py:343` | Index copy into the private repository. |
| `translations/mihr_authoritative.py:306-316`, `mihr_fragment.py:281-291`, `prewarmed_sphinx.py:417-431` | Stage, then publish. These match each other closely. |
| `mihr_english.py:161`, `mihr_multi_render.py:254`, `prewarmed_sphinx.py:387` | Publication of an already-staged file (rename only). The notes leave these for C4 (D2). |
| `images.py:77-86` (`atomic_copy`), `images.py:117` (link swap) | A copy into a scratch directory, and a symlink swap. These are different operations and are fine to keep. |
| `reduced_manual/fixture.py` (5 sites) | Fixture tooling, outside the product. |

The C2 notes explain only the D2 pair (mihr_english vs mihr_multi_render).
- **Should merge:** `po_catalog`, `index_builder` and the three stage-sync-rename writers (`mihr_authoritative`, `mihr_fragment`, `prewarmed_sphinx:417`). They follow the same write, sync, rename pattern, and `replace_file(data=callable)` already covers it.
- **Should be named as intended exceptions in the C2 notes:** the rest (rename-only publication, the symlink swap, the fixture).

Until then, the claim that durability is "the one atomic replacement of the project" (the `replace_file` docstring) is not accurate.

### 1.3 File stamps

- The 9 removed copies now call `durability.file_stamp` / `file_version` / `previous_version` / `durable_version`.
- The four `mihr_reconciliation` helpers moved with identical logic. I compared them line by line: `_signature`, `_version`, `_previous_version` and `_durable_version` match the new functions, including the `O_NOFOLLOW` reopen, the digest check and the post-sync re-check.
- Lists and tuples are kept as before, so stored JSON is unchanged.

Stamps left on purpose, which the notes document:
- `compiler_receipt.py:218` (4 fields, `None` for a non-regular file);
- `i18n_shards.py:160` (a different 4-field order);
- `warm_start` directory stamps;
- `private_git.file_identity` / `compiler_recovery.py:52` (folder identity).

These are different identities, and that is acceptable.

Small points:
- `_STAMP_SIZE = 2` (`durability.py:64`) is a second definition of `FileVersion.size`. The comment says so. If `FileVersion` moved into `common.durability`, `mihr_keys` could import it, removing the duplicate.
- `durability` now holds MIHR-specific messages ("Expected a regular MIHR file", "Render artifact changed before reconciliation", "Linked render artifact"). That is harmless, but these generic owners should say "file" or "artifact", or take the wording from the caller.

### 1.4 Unique temporary files can now be left behind by a killed process

Before, `repeatable_builder._write_text_atomic` and `build_config` wrote to a fixed `<name>.tmp`. A process killed mid-write left that file, and the next run overwrote it. Now the name is random (`repeatable.po.<16 hex>`), and `replace_file` removes it only when an exception reaches Python. A SIGKILL or power loss leaves it there for good.

This matters for `repeatable.po`, because that temporary lives in the served `build/<lang>/` output, where the watcher kills renders as a matter of course.

This applies to every `replace_file` caller, but the other callers already used `mkstemp`, so for them nothing changed. Possible fixes:
- remove `<name>.*` siblings matching the `replace_file` pattern at the next successful write of the same target, which is cheap because the prefix is known; or
- keep the fixed name where only one writer can exist (both of these writers hold a lock or are the only writer).

## 2. common.utils as the single owner of canonical JSON

- `canonical_json` (`utils.py:37`) replaces `private_git.canonical_json` and `compiler_receipt._compact_json`.
- `COMPACT_JSON_SEPARATORS` and `JSON_LINE_END` now live in `common.constants`. The old copies are removed from heading_cache, watcher, http_names, serving_trace, repeatable_json, semantic_identity, compiler_receipt, mihr_markers and build_config.

Encoders left separate on purpose: `repeatable_json` (ensure_ascii False), `build_config.py:387` (ensure_ascii False), `heading_cache.py:137` (ensure_ascii False), and `search_fingerprint` (unsorted). Each writes stored bytes in its own format, so keeping them is right; changing any of them would change stored bytes or hashes. They now share only the separators constant.

## 3. The prepared_tree lock uses O_NOFOLLOW

- **prepared_tree lock.** `prepared_tree.lock` (`:207-219`) opens with `O_CREAT|O_RDWR|O_NOFOLLOW`, mode `LOCK_FILE_MODE` (0600). It supports shared and nonblocking modes; contention raises `RuntimeError`. The two inline copies (`_refresh_shared`, `prepare`) now use it, and `session`/`marked_root` moved here from the watcher. That removes the `livehtml.watcher` import from `prepared_tree.main`.
- **smart_mo language lock** (`smart_mo_compile.py:1997-1998`). It now uses `O_CREAT|O_WRONLY|O_TRUNC|O_NOFOLLOW`. Before, it followed a link, and `O_TRUNC` could empty the link's target; that was a real bug, and the fix is correct.
- **render_lock** (`pending_invalidations.py:225-226`). It now uses `O_NOFOLLOW` too, which also closes the race between its `is_symlink` check and the open. The comment says so.
- **Tests.** `ManagedRootLockTests` covers link refusal with the target untouched, 0600 mode, and both contention modes. `test_language_locks_refuse_a_linked_lock_file` covers the language lock.

Style: `lock` packs `try`, `flock` and `except` onto two dense lines, which doesn't match the rest of the module (§8).

## 4. Restored tests, negative controls and the lost-rename proof

**Replacement coverage** (`test_prepared_tree.py::SurvivingResourceHelpersTests`). All three gaps from my 87d80f89d review are covered:
- `inventory` refuses case-folded duplicates (`a.png` against `nested/A.png`) and source links.
- `collect` leaves out `translations.js` and `x.js.jinja`, and refuses `a.js`/`A.js` across two roots. The collision cases put the two names in different folders. That is correct for macOS: on a case-insensitive APFS volume, two names differing only by case could not exist in one folder, so a same-folder test would not test anything.
- `prepare` works through an aliased repository path, with an override and its removal.

The recorded negative controls (c2-notes sub-step 7a) are specific: each one flips exactly the protecting line. The note that the alias protection depends on a pair of `resolve()` calls is a useful finding.

**Lost rename** (`SharedCopyRecoveryTests`). The proof holds:
- The manifest stores `[sig(source), sig(target)]`, and `sig` includes inode and ctime.
- A rename whose directory entry is lost leaves the old inode under the name, so its signature cannot match, and the file is copied again. A lost first entry leaves no file, so it is copied again too.
- The test reproduces both states: it hard-links the old inode back, then deletes the target. The negative control (reuse checked on the source signature alone) fails as it should.
- The reworded `atomic_copy` docstring and durability-catalogue entry now state this guarantee and name the test.

One gap remains: between the crash and the next preparation, a language folder linked to `shared/` serves the old file. That is acceptable, because the next prepare repairs it, but the docstring should say that the stale copy is visible until then.

**Actual-static guard order.** `ActualStaticWorkerGuardTests` sends a wrong scratch together with an invalid code, and expects `RuntimeError`. Its negative control is the original combined condition.

## 5. Pickle plain-string test and old-pickle compatibility

`PickledPayloadKeyTests` (`test_incremental_compiler_native.py:753-800`) walks the tier cache, the deferred projection and the recovery baseline recursively, and fails on any `Enum` or str subclass. The notes found two protecting layers:
- the writer's `.value`;
- the normaliser in `CompilerReceipt.before_cache` (`getattr(k, "value", k)`, `compiler_receipt.py:530`).

Only disabling both makes the test fail, and the notes record that honestly. For C5 this means the `.value` calls at the cache writer are redundant while the normaliser exists. Keep one layer, preferably the normaliser, plus the test.

**Compatibility.**
- The committed test is synthetic: it rebuilds a cache with plain keys.
- The real check, which ran HEAD 94efaefa3's compiler and read its pickles with the new code, was done once in `/private/tmp/.../scratchpad/cp8/head94*` and is not in the repository.
- The claim is plausible, because older writers also wrote plain strings. To be reproducible, commit the two small pickles from that run as fixtures, or commit the script.

**Scope.** The test covers the compiler pickles only. Sphinx `environment.pickle` attributes set by the project (`RepeatableEnv.RECORDS`/`REVISION`, the search store) are set with `.value` names, and I found no enum-keyed dictionaries stored on the environment.

## 6. Reported cycle and private-API counts

**Not reproducible from the repository.** The dependency scripts (`depscripts/graph.py`, `analyze.py`, `private.py`) stayed in the scratch folder.

My own AST resolver covered `tools/` and `build_files/extensions/`, 126 modules, with imports at any depth:

| Measure | Agent (94efaefa3 → ab537aa55) | Mine |
| --- | --- | --- |
| Import edges | 392 → 412 | 396 → 419 |
| Top-level cycles | 0 → 0 | 0 → 0 |
| Cycle groups (function-level imports included) | 37 → 21 + 4 | 35 → 18 + 4 |
| Two-module cycles | 10 → 6 | 10 → 6 |
| Private cross-module name uses | 63 → 42 | 58 → 37 |

The direction and size of every change agree. The absolute numbers differ by a few, which fits a different resolver scope; theirs probably counts test or tool modules as well.

**Correction needed:** LEDGER P113's summary line is cut off, but it reads "63 → 42" consistently. Please commit the scripts, so the C5 and C6 counts can be checked.

## 7. The flake

Failure: `test_repeatable_generated_titles::test_a_todo_title_is_the_same_english_occurrence_in_every_language` failed once in the first working-tree run. No details were captured, and it passed in every run since.

**Most likely cause:** translation state that Sphinx keeps for the whole process. The test builds vi, then fr, in the same process, with no reset in between.
- `sphinx.locale.init` (Sphinx 9.1, `sphinx/locale/__init__.py:115-143`) keeps one translator per (namespace, catalog) in the module-level `translators` dict. A later build with another language does not replace it. It only adds the new catalog as a fallback.
- Python's `gettext` module also caches catalogs for the whole process.
- I reproduced this on Sphinx 9.1.0, building vi then fr in one process: vi shows "Todo", and fr shows "À faire".
- So fr shows "À faire" only because Sphinx's own vi catalog has no "Todo" entry: the lookup falls through vi to the fr fallback.
- If any earlier in-process build in the same pytest process loaded a `('general', 'sphinx')` catalog that does translate "Todo", fr would get that text instead, and the assertion `fr_todo[0].msgstr == "À faire"` fails. Examples of such builds: the project's managed UI translations (`test_managed_sphinx_ui`, which builds with `language='fr'` and custom locale dirs), or another language.
- Whether that happens depends on which tests ran earlier in the same process. That changes with `-k`, `--lf`, partial paths or test order. That would explain a one-off failure in a working-tree run that never repeats in the full clean suite.

The project already knows about this leak: `prewarmed_sphinx` deletes `gettext._translations` and non-Sphinx `locale.translators` entries before a render.

**Fix:** add an autouse fixture, in `tests/conftest.py` or `tests/repeatable/conftest.py`, around in-process Sphinx builds. It should clear `sphinx.locale.translators` before and after each test, as Sphinx's own test fixtures do, and drop the `gettext._translations` entries under `tmp_path`. To confirm the cause, run the test after `test_managed_sphinx_ui` in one process, without the fixture, and capture `-rA --tb=long` output as C6 plans.

This explanation is likely, not proven: there is no failure output.

## 8. Standing checks on the C2 code

**Magic literals and enums**
- `durability.py:64` `_STAMP_SIZE = 2` duplicates `FileVersion.size` (see §1.3).
- `durability.py:61` `_TEMPORARY_NAME_BYTES = 8` is fine.
- `prepared_tree.py:42` `SESSION_LOCK = '.stage6-session.lock'` belongs next to `LOCK_FILENAME` in `resource_names`. Both are lock file names of the managed root.
- `compiler_receipt.py:591` restored the field as `**{ReceiptField.MO_SHARDS.value: ...}` inside a keyword-argument call. It works, but it is the hardest way to read it. Build the dict, then assign `rec[ReceiptField.MO_SHARDS] = ...`, as the receipt already does for `INCREMENTAL_RECOVERY` (`:600-604`).

**Named booleans**
- `durability.py:263`: `if not is_same_file or (digest is not None and hashlib.sha256(stream.read()).digest() != digest):` mixes a named boolean with an unnamed compound that also reads the file. Use `has_expected_bytes = digest is None or hashlib.sha256(stream.read()).digest() == digest`. This was moved code, so this is not a regression.
- `durable_json`: `if path.is_file() and path.read_bytes() == data:` could be `is_unchanged`.

**Documentation (.cursor: summary, parameters, returns, raises, side effects)**

| Function | Gap |
| --- | --- |
| `durability.replace_file` | Good prose, but no parameter or raises structure. It does not say that the directory must exist (it does say it), that it raises `FileNotFoundError` otherwise, or what `prefix` does to the temporary name. |
| `durability._create_temporary` | No docstring. It should say why it exists: a temporary file that respects the umask, since `mkstemp` forces 0600. |
| `durability.durable_json` | Does not list `RuntimeError` for a link or the `mkdir` side effect in a raises/side-effects form. |
| `durability.file_version`, `previous_version`, `durable_version` | One line each. Raises (`RuntimeError` for a link, a non-regular file, an empty file, or a change during sync) and the side effect of `durable_version` (fsync) are missing. |
| `prepared_tree.marked_root` | No docstring. It creates the root and its marker as a side effect. |
| `prepared_tree.lock` / `session` | Parameters (`shared`, `nonblocking`, `build_root`) and the `RuntimeError` on contention are given only in prose. `session` does not say it creates the root. |
| `utils.canonical_json` | Fine. |

**Why-comments.** The ones in this commit are good: `render_lock` O_NOFOLLOW, the smart_mo lock, and `OPEN_FILE_MODE`.

**Abstraction added for its own sake.** Little. C2 is a net reduction of 34 code lines, and the new functions all have several callers.
- `previous_version` is a five-line wrapper, but it is used in about 10 places, so it is justified.
- The two-layer `.value` plus normaliser (§5) is the one piece of redundant machinery, and C5 should keep only one layer.

## 9. Actions

1. Merge `po_catalog`, `index_builder` and the three stage-sync-rename writers into `replace_file`, or list them in the C2 notes as intended exceptions. Then the "one atomic replacement" docstring is accurate (§1.2).
2. Clean up unique temporaries orphaned by a SIGKILL, at least for `repeatable.po` in the served output (§1.4).
3. Add the autouse fixture that resets Sphinx and gettext translators, and capture output for the flake (§7).
4. Commit the dependency-count scripts and the head94 compatibility fixture, so these claims can be checked from the repository (§5, §6).
5. Make the small fixes:
   - `MO_SHARDS` assignment style;
   - `SESSION_LOCK` placement;
   - `_STAMP_SIZE` duplicate;
   - generic wording in `durability`;
   - the docstring gaps listed in §8.
