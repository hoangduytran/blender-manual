# CP8 C4p-2b: publication consistency of the reading-hint resources: STATUS

Base: dc62b87d9 (feature/new_make_for_foreign_languages). Nothing was committed, staged or pushed.
Uncommitted, in the main checkout. Untouched: manual/getting_started/configuration/defaults.rst,
tests/po_copies/20261218_blender-manual-manual-vi.po, build-managed/, tests/po_db, .cursor.

S = /private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p2b

- Design: S/design.md. R18-1 replaced its section on S4; see "Auditor round 18" below.
- Patch: S/patch.patch, which holds only the 11 files in S/files.txt.
- Full suite: S/full.txt. An earlier run is in S/full_run1.txt: 1428 passed, 2 skipped. It ran before the last
  typing-only edits, so S/full.txt, run on the final tree, is the evidence.

## Behaviours

1. **reading_hints.json follows the REPEAT revision, including restart, rollback and older pins.**
   - `on_env_updated` records `RepeatableEnv.READING_HINTS = (READING_HINTS_SCHEMA_VERSION, sha256)` of
     the derived bytes, with the revision and before Sphinx pickles. Refused records record `""`.
   - `build-finished` rewrites the file only when its digest differs from the recorded one, using
     `replace_if_changed`, so an unchanged file keeps its ETag.
   - Rollbacks and pins restore the whole pickle, so they restore the digest too.
2. **The hints do not depend on repeatable.po.**
   - The old catalogue gate is gone, and QA-off builds no longer re-derive on every build.
   - The C4p-1c crash fix (055f5e8cb) is kept: the S1 test still passes, now with three variants:
     fix, catalogue-kept and negative-control.
3. **Serving switches the hints together with the HTML (NativeSnapshot).**
   - `GENERATION_RESOURCES = (reading_hints.json,)` is copied into the native snapshot at `native_begin`.
     A symlink is refused, and so is a file that changes during the copy.
   - `ServingState.generation_resource` serves the snapshot copy, with the pre-copy stamp as its ETag,
     until `native_commit`.
   - `serve_docs` routes managed languages through it. `send_revalidated` is factored out of
     `serve_revalidated_asset`.
4. **manual_config.json (S4) has one owner.**
   - `MultiLanguageBuildConfig.write_client_document` is the only writer.
   - It is called by `write_snapshots()` on every launcher invocation (`launcher.announce`: managed or
     not, LiveHTML start, one-shot) with no Sphinx run. Only HTML builders write it.
   - It is also called by conf.py's unmanaged `build-finished`, which covers a bare sphinx-build.
   - There is no writer in launcher.py or managed_command.py, and reading_hints.json holds no
     configuration.

## Auditor round 18

- **R18-1, done.**
  - Reverted the warm_start fingerprint change and the `ManagedRenderAttr.CLIENT_CONFIGURATION` hook,
    together with their tests. warm_start.py, managed_sphinx_hook.py and their tests are back at
    dc62b87d9.
  - The writer now runs from the existing publication function, `write_snapshots`.
  - New test: `test_publishing_the_configuration_writes_manual_config_json_without_sphinx[html|latex]`.
    `sphinx.application.Sphinx` is set to None, and the test checks that a toggle rewrites the file, an
    unchanged value keeps the inode and mtime, and a non-HTML builder writes nothing.
  - Real-tool proof on the disposable Reduced Manual copy (S/measure/toggle.txt): `launcher.py snapshot`
    with IS_PILLING_REPEATABLE set to 1, 1, then 0 left the inode the same on the repeat and changed it on
    the toggle. The value read back as True, True, False. The Sphinx timing log was unchanged, so no
    render ran.
- **R18-2, done.** The new field is documented in the `RepeatableEnv.READING_HINTS` comment in
  tools/common/constants.py.
  - A pickle without the field, or with another schema, reads as absent. It gets the digest once, keeps
    its revision, and asks for the root document so that it is re-pickled.
  - `env_version` stays 5, so no cached records are discarded. Older code ignores the extra attribute.
  - Covered by `test_an_environment_without_the_recorded_digest_gets_it_once_and_keeps_it` and
    `test_a_recorded_digest_of_another_schema_is_derived_again`.
- **R18-3, done (code changed).** `build-finished` no longer records anything. The digest is set only in
  `on_env_updated`, before the pickle, so the docstrings and the code agree and the persisted value
  cannot lag.
  - The `_export_reading_hints` docstring covers the one divergence case: an encoder change without a
    schema bump. The file still gets the correct bytes, and only the derivation repeats until the records
    next change.
- **R18-4, done.** Added `durability.FileStamp = tuple[int, int, int, int, int]`. `file_stamp` and
  serving.py use it; the literal tuple no longer appears.
- **The watcher.py pyright errors are not mine.** "Index 0 is out of range for type tuple[()]" is at
  watcher.py:212/214 on dc62b87d9 too (checked in S/base). This change does not touch watcher.py.

## Evidence

- **Regressions on dc62b87d9.** The new and changed tests were run against an archive of dc62b87d9
  (S/base): 24 failed, 93 passed (S/base_regressions.txt and S/base_regressions_full.txt).
  - Every new behaviour test fails on base. The exceptions are guards that base already satisfied:
    the `[fix]` variant of `test_a_rolled_back_environment_with_the_check_off_restores_its_hints`,
    `test_unchanged_hints_keep_their_etag_through_a_native_publication`, and the `[latex]` variant.
  - The base copy of the test files predates the R18-1 rework. The current `test_client_config.py`
    still fails on base: the ownership test and `publishing...[html]`.
- **Protection-off proofs.** S/mutate.py applies 13 mutations to S/mutwork, one at a time, and every one
  is killed (S/mutations.txt).
  - The first M13 line shows SURVIVED against the wrong tests. With no recorded digest the code
    re-derives every build: correctness is kept and only the performance requirement is lost. It is
    killed by the no-re-derivation tests (last line).
  - The parametrised negative controls in the test files also fail with the protection disabled:
    `GENERATION_RESOURCES=()`, and `_trust_the_file`.
- **Static checks.**
  - Pyright on the 11 files: 84 diagnostics against 85 on base, none new (S/pyright_new.txt,
    S/pyright_base.txt; S/pyright_added.txt is empty).
  - Pyflakes: only the existing `tags` notices in conf.py (S/pyflakes.txt; S/pyflakes_added.txt is
    empty).
- **Measurement.** The Reduced Manual was copied into disposable roots S/measure/{before,after}, with
  base or new tools/build_files/conf.py. They were built with `launcher.py html --lang vi --local` and
  BF_CHECK_REPEATABLE=0, with timing wrappers in the scratch copies only. Production caches were not
  touched.
  - Before, every warm no-change build derived again: `_export_reading_hints` took 26.2, 22.5 and 25.0 ms.
  - After, warm builds took 0.18, 0.17 and 0.19 ms (a hash of the 168 KB file), with no derivation.
  - Cold builds took 24.4 ms, spent in `on_env_updated`.
  - The output bytes are identical. Logs are in S/measure/*.timing.jsonl and walls.txt.
  - Every launcher run exits rc=1 after Sphinx finishes, with "No completed compiler receipt" from
    render acknowledgement: `html --lang` was run without a prior compile. This happens identically in
    both copies, and the hooks being measured had already run.

## For the coordinator and the owner

- **New persisted state:** the pickled environment attribute `repeatable_reading_hints`. There is no new
  store and no SQLite. Declare it in the commit and the independent review, which is required because
  this is a persistence and serving change.
- **Test expectation change:** the S1 negative control used to disable the catalogue gate. It now trusts
  any file at the recorded digest, because owner 16:19 item 2 removed the dependence on repeatable.po.
- **Retirement candidate:** `repeatable_json.is_reading_hints_document` is no longer used in production.
  Retire it after qualification, under code-retirement.
- **Out of scope:** unmanaged `serve` (no ServingState) still serves the hints from disk. Its HTML and
  hints come from the same finished render, and there is no native window there.
- **Side effect of R18-1:** `launcher stop` and `snapshot` now also refresh `manual_config.json`. The
  write is idempotent and Sphinx-free.
- **architecture-review:** it asks the owner before a new persisted format. I went ahead because the brief
  named the Sphinx environment, and I am flagging it here.

Final full suite (S/full.txt, final tree, patch sha256 in S/patch.sha256): 1428 passed, 2 skipped, 0 failed.

---

# Round 2: independent review of cee5462b0 (review-c4p2b.md)

Uncommitted in the main checkout, on top of cee5462b0. Nothing was staged, committed or pushed.

- Patch: S/patch2.patch, which holds the 12 files in S/files2.txt, including one new test file.
- Full suite: S/full2.txt.

## B1: manual_config.json on every managed path

- Added `MultiLanguageBuildConfig.publish_client_documents()`. It loops `write_client_document`, the
  only writer, and runs for HTML builders only.
- It is called in two places:
  - `write_snapshots()`, which covers unmanaged commands, the non-verified managed path and the managed
    live start, through `launcher.announce` in `run_live`.
  - `managed_command.run_managed`, right after the builder check and before the warm-start check. This
    covers the verified early return, `snapshot`, and every other managed one-shot command.
- Not covered: managed live `stop` and `restart-server`, which publish nothing.

## B2: the publication no longer invalidates the receipt

- `build_config.CONFIGURATION_OUTPUT_FILES` (= {manual_config.json}) is the owner's public list of the
  files it publishes into language outputs.
- `warm_start.UNBUILT_OUTPUT_FILES` refers to that list, and `warm_start.outputs` drops those
  top-level rows from each language's output fingerprint. There was no existing per-file exclusion to
  reuse; `_tree` only skips directories and .pyc files.
- The client projection is still not a warm-start input (R18-1).
- The ownership AST test caught a first draft that named `CLIENT_CONFIG_FILENAME` in warm_start, so
  warm_start now imports the owner's list instead.

## Tests

New file `tests/resources/test_client_configuration_publication.py`. It uses the real configuration
record and the real receipt functions; only `warm.inputs` is fixed, and any child process fails the test.

| Test | What it checks |
|---|---|
| `test_a_verified_managed_build_publishes_a_toggled_setting_without_rendering[fix\|negative-control]` | Through `run_managed`: after a toggle, two builds are both verified, the file is current and the receipt still verifies. The negative control puts the file back in the fingerprint, and the second build renders. |
| `test_a_managed_snapshot_publishes_the_setting` | Managed `snapshot` publishes, writes no snapshot (`announce(write=False)`), and leaves the receipt unchanged and verifying. |
| `test_the_live_startup_publication_keeps_the_receipt_verified[fix\|negative-control]` | Runs `run_live`'s startup sequence for real: `warm.inputs` → `warm.matches` → `launcher.announce(write=True)`. It does not call `run_live` itself, which would open a server and watchers. |
| `test_an_unchanged_setting_keeps_the_file_and_the_receipt` | A guard: an unchanged setting keeps the file's inode and mtime. |

## F3, F4, F5 and N3

- **F3.**
  - Corrected the `_export_reading_hints` docstring: an encoder change without a schema bump keeps the
    old file trusted.
  - New test `test_the_encoding_of_this_schema_is_frozen`: golden bytes per schema (`_GOLDEN_HINTS`,
    entry 1), covering a hint, a toctree hint, an astral character and two sections.
- **F4.** Retired `repeatable_json.is_reading_hints_document`, under code-retirement.
  - Removed the function and its now-unused `os` and `Path` imports.
  - Deleted `test_validity_check_names_schema_and_language`, which covered only the retired behaviour.
  - The check in `test_the_export_is_not_gated_by_the_qa_switch` moved to a direct check: the file
    equals `encode_reading_hints("vi", records)`.
  - No other references remain in code, tests, Makefile or scripts. Historical project files were left
    untouched.
- **F5.**
  - `test_a_recorded_digest_of_another_schema_is_derived_again` now runs builds:
    1. Pickle the environment with schema + 1 and a stale file.
    2. Rebuild: one derivation, the tuple re-recorded at the current schema, and the file restored.
    3. Build again: no derivation.
  - design.md §C now states the implementation and marks the old draft as superseded.
  - The docstrings no longer say "every launcher invocation": in conf.py, the test_client_config test
    and the warm_start comment, they name the paths.
- **N3.** One policy for a linked hints file: it is absent (404), both in steady state and in the
  native snapshot. `_snapshot_resource` treats a non-regular file as absent, so it no longer stops the
  native publication. New test: `test_a_linked_resource_is_absent_inside_and_outside_the_native_window`.

## Evidence

- **Failures on cee5462b0** (S/base2_regressions.txt, S/base2_regressions_full.txt): 5 failed,
  106 passed. Every failure is behavioural, with no missing-name errors:

  | Test | How it fails on cee5462b0 |
  |---|---|
  | `verified…[fix]` | `{'en': False, …} == {True}`: the file is stale |
  | `verified…[negative-control]` | Stale file, the same failure as `[fix]` |
  | `snapshot` | Stale file |
  | `live…[fix]` | "start 1 would render" |
  | `linked…` | 200, where 404 is expected |

  - Guards that pass on base: `unchanged…`, and `live…[negative-control]` (base renders, as the control
    expects).
  - The F3 golden test and the F5 rename pass on base, as expected: they are test-accuracy changes, and
    their mutations are listed below.
- **Protection-off proofs** (S/mutate2.py; S/mutations2.txt): all 18 mutations are killed.
  - M1: no publication in `run_managed`.
  - M2: file back in the fingerprint.
  - M3: published for every builder.
  - M3b: an unchanged file rewritten.
  - M14: the old link policy in the snapshot.
  - M15: a linked file served in steady state.
  - M16: encoder bytes changed without a schema bump.
  - M17: another schema's digest trusted.
  - M4 to M13 from round 1, still killed.
  - The first M8 line was killed only because its test id had been renamed; the rerun against the right
    id is killed by an assertion.
- **Real managed builds.** S/managed/root is a disposable copy of the Reduced Manual with the
  working-tree tools, build_files and conf.py. Every build ran `BF_MANAGED_BUILD=1 launcher.py
  build|snapshot --langs "en vi" --local`. Results are in S/managed/summary.txt; logs are
  S/managed/m*.log.

  | Run | Command | pills | Result | sphinx | manual_config.json |
  |---|---|---|---|---|---|
  | m1 | build (cold) | 1 | not verified | ran | True |
  | m2 | build | 1 | verified | 0 | True, same inode |
  | m3 | build | 0 | verified | 0 | **False**, new inode |
  | m4 | snapshot | 1 | — | 0 | **True** |
  | m5 | build | 1 | verified | 0 | True, same inode |

  These cover the reviewer's m3 and m5 scenarios.
  - The live sequence: the reviewer's probe_watcher.py run with pills=0 reports "matches after
    announce: True" (S/managed/m6_probe_watcher.log). The next build, m7 with pills=0, was verified and
    ran no sphinx.
  - After the final rename of the owner list, tools were re-synced:
    - m8 rebuilt, because the tools inputs had changed.
    - m9 was verified.
    - m10 toggled to 0: verified and current.
    - m11 and m12 are snapshots at 0 and 1, both current.
    - m13 was verified.
    - The probe in m14 reported True.
    - m15 toggled to 0: verified and current.
- **Static checks** on the 12 files:
  - Pyright: 76 diagnostics against 76 on base, none new (S/pyright2_added.txt is empty).
  - Pyflakes: nothing new; only the existing `tags` notices in conf.py.

## Still open

- Real `liveall` startup was not run as a server. It is covered by its exact call sequence: the
  unit-level test, and the probe on the real tree.
- A side effect of N4 remains: unmanaged `stop` and `snapshot` refresh `manual_config.json`, and create
  output directories for languages that were never built. Managed `snapshot` now publishes too.
- The ≈0.3 s saving on the Full Manual is an extrapolation (N6), not a measurement.

Final full suite on the exact patch2 tree (sha256 5f7e3df1…, before and after the run): 1435 passed, 2 skipped, 0 failed (S/full2.txt).

---

# Round 3: fix verification of 580345c7f (V1–V3) and auditor round 21

Uncommitted, on top of 580345c7f. Nothing is staged. Patch: S/patch3.patch, holding the 6 files in
S/files3.txt. Full suite: S/full3.txt.

## V1: no publication ever creates a directory

- **The rule.** `publish_client_documents` writes only into language output directories that already
  exist. It creates no directory, so it never creates a root. That is enough for every case:
  - A managed `snapshot` on a fresh root creates nothing.
  - An unmanaged `stop` or `snapshot` no longer creates output directories for languages that were never
    built (N4).
  - `search-index` no longer finds an output directory for a language that was never built, and so no
    longer builds its index (cee5462b0's g1 did).
- **Publication after the build.** A cold build creates its outputs after the first publication, so two
  calls were added:
  - `run_managed`, after its build stages.
  - `watcher.run_live`, after the startup build, next to `publish_geometry`.
- **Real runs** on disposable copies (S/v1/summary.txt):

  | Run | Code | Result |
  |---|---|---|
  | f0 | 580345c7f | rc=0: an unmarked root with vi/manual_config.json |
  | f1 | 580345c7f | **rc=2**, "Refusing unmarked managed build root" |
  | f0 | final tree | rc=0, root absent |
  | f1 | final tree | rc=0: root marked, manual_config.json written |

  - Managed `liveall` cold start: the real server came up and both manual_config.json files were written
    with pills=1 (S/v1/live.log). It was then stopped with `launcher stop`.
- **Managed `search-index` on a fresh root is a separate defect that predates this work.** It also
  happens on **dc62b87d9**: rc=0, then `build` rc=2 (S/v1/si/summary.txt).
  - The cause is `write_snapshots` → `to_json` creating `build/tests/.build_config*.json` in the root
    with no marker. That is the configuration snapshot, not manual_config.json.
  - Not fixed: it is out of scope. It is reported for a later checkpoint.

## V2 and V3

- **V2:** `test_only_the_top_level_client_document_is_left_out_of_the_receipt`. Changing a nested
  `_static/manual_config.json`, in a directory that already existed, changes the fingerprint. It kills
  X3.
- **V3:** one sentence in the `publish_client_documents` docstring says why managed live
  `stop`/`restart-server` publish nothing.

## Auditor round 21

- **R21-1:** removed the alias. warm_start uses `build_config.CONFIGURATION_OUTPUT_FILES` directly, and
  the tests patch that name, without `raising=False`. The AST ownership test needed no change.
- **R21-2:** `raising=False` is gone.
- **R21-3:** the negative control uses a dedicated sentinel exception, `BuildStagesEntered`. `run`,
  `cmd_search_index` and `prepare_fn` (the first stage after the warm-start check) raise it, and it is
  the only exception caught.
- **R21-4:** trimmed docstrings and comments to their contracts.
  - Against 580345c7f: build_config −18 and warm_start −4.
  - Final net lines against dc62b87d9, production files (S/line_deltas.txt):

    | File | Net lines |
    |---|---|
    | repeatable_builder.py | +74 |
    | repeatable_json.py | −16 |
    | conf.py | −1 |
    | build_config.py | +29 |
    | constants.py | +10 |
    | durability.py | +4 |
    | warm_start.py | +3 |
    | reload_response.py | +14 |
    | serving.py | +81 |
    | watcher.py | +1 |
    | managed_command.py | +6 |
    | serve_docs.py | +26 |
    | **Total** | **+231** |

- **R21-5:** wrapped the long line in `outputs`' docstring.

## Evidence

- **New tests on 580345c7f** (S/base3_regressions.txt): 5 failed.
  - Behavioural failures:
    - `fresh_root[fix]`: an unmarked root was created.
    - `cold_managed_render`: en got output it should not have.
    - `publishing[html]`: en got output it should not have.
  - The two negative controls also fail there, because they patch `warm.CONFIGURATION_OUTPUT_FILES`,
    which 580345c7f's `outputs()` does not read. This is expected after R21-1.
- **Protection-off proofs:** 21 of 21 mutations killed (S/mutate3.py; S/mutations3.txt).
  - New: V1a (directories created again), V1b (no publication after the build stages), X3 (exclusion at
    any depth).
  - The earlier M1–M17 are all killed again.
  - The `run_live` post-startup call has no unit test. It is evidenced by the real managed `liveall` cold
    start.
- **Static checks on the 6 files:**
  - Pyright: 42 diagnostics against 42 on base, none new.
  - Pyflakes: nothing new.

Final full suite on the exact patch3 tree (sha256 4b46ee21…, matching before and after the run): 1439 passed, 2 skipped, 0 failed (S/full3.txt).
