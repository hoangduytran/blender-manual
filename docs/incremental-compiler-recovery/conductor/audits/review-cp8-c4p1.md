# Independent review: CP8 C4p-1a (579ff72ad) and C4p-1b (b2e25212c)

```
Scope:    b98a75170..b2e25212c
          579ff72ad  tools/common/{build_config,constants,durability}.py, tools/livehtml/reload_response.py,
                     tools/serve_docs.py, manual/conf.py, build_files/extensions/repeatable_builder.py, tests
          b2e25212c  build_files/extensions/{repeatable_builder,repeatable_extract,repeatable_json,
                     reading_hint_metadata}.py, tools/common/constants.py, tests
Requirements: CONDUCTOR-RESUME-PROGRAM.md owner addenda 14:38–15:04; c4p-plan-v2.md; c4p-plan-v2-addendum.md
Method:   read both diffs in full and the touched modules at HEAD; traced every durable_json caller,
          every repeatable.po writer, every build-finished listener (MIHR listener gate, i18n_shards,
          managed hook), environment Git materialize/recover, serve_docs routing; ran the suites
          myself in a detached scratch worktree (c4p1-review/wt at b2e25212c); 14 production
          mutations (tools/mutate.py, muts.json); one crash/rollback probe
          (probe/test_probe_crash_rollback.py) with and without a candidate fix. Main checkout untouched.
Commands: pytest tests/repeatable/test_reading_hints_export.py tests/build_config/ tests/translations/test_durability.py
            -> 138 passed
          pytest tests/architecture -> 29 passed
          python3 tools/mutate.py tools/muts.json      (results below)
          pytest probe/test_probe_crash_rollback.py    (fails at HEAD, passes with the fix in S1)
```

Scratch paths (all under /private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p1-review/):
`tools/mutate.py`, `tools/muts.json`, `probe/test_probe_crash_rollback.py`.

## Findings

### Blocking

None.

### Should-fix

**S1 · `build_files/extensions/repeatable_builder.py:on_build_finished` / `_export_reading_hints` (lines ~428–479): the guard can keep a stale, valid `reading_hints.json` after a crash plus an environment rollback.**

- Problem. The skip guard uses `repeatable.po` naming the current REPEAT revision as a proxy for "the hints file is current". The hints are written *before* the catalogue. A kill between the two writes leaves new hints H2 and a catalogue that still names R1. If recovery then materializes the pinned R1 environment (`environment_authority.prepare_native` → `EnvironmentGit.materialize`, which restores the pickled revision as-is), and the re-read documents give R1's records again (the edit was reverted), `reason == NONE` and the file is valid. H2 is then kept indefinitely.
- Requirement. Owner 14:52: the file is "regenerated only when records change or the file is missing, stale or invalid". The docstring claims a stop between the writes always makes the next build derive again. That holds only while the environment keeps R2.
- Evidence. In `probe/test_probe_crash_rollback.py`:
  1. Build A.
  2. Copy `environment.pickle` (the pin).
  3. Edit a hint.
  4. Run build B with `_write_artifacts` raising `KeyboardInterrupt`.
  5. Restore the pin and revert the edit.
  6. Run build C.

  At HEAD it fails with `reading_hints.json is stale and valid` (byte 147 differs from `encode_reading_hints(records)`).
- Fix (checked). When `reason != PoRewrite.NONE`, unlink the catalogue before `_export_reading_hints`. It is regenerated a few lines later anyway, and a kill now leaves `MISSING`, which forces a derivation. With this two-line change the probe passes and `tests/repeatable/` passes except one test:
  - `test_repeatable_sphinx_build.py::test_a_failed_build_that_changed_records_removes_the_catalogue_and_report[negative-control]` fails, because that control expects the stale catalogue to survive. Adjust the control, for example by disabling the new unlink too.
  - Add the probe as a regression test, with its negative control (the fix disabled).
- Mitigation today. Nothing consumes the file until C4p-2, and its planned text/range integrity check would refuse most mismatches. So this is should-fix, not blocking. It must be fixed before C4p-2 lands.

**S2 · `repeatable_builder._export_reading_hints`, `except ValueError` branch: untested.**

- Evidence. Mutation M4 (drop `path.unlink` in that branch) **survived** all 159 tests in `tests/repeatable/`. That path leaves the previous build's hints in place when the records cannot be identified.
- Fix. Add a test whose store has two records sharing an ordinal (or a page outside `/<lang>/`). Assert the file is removed and the warning is logged. Its negative control is the M4 mutation.

**S3 · `tools/common/build_config.py:client_fingerprint` docstring (~line 1177), and plan v2 §2 "Events" / C4p-1a: the `X-Manual-Config` header does not exist.**

- Problem. Plan v2 put `HttpHeader.MANUAL_CONFIG` on the existing `/__livereload` response in C4p-1a. That is how poll-mode tabs learn of a configuration change after a server restart (owner 14:52: "Notify configuration changes through the existing LiveHTML event mechanism"). `grep -rn "X-Manual-Config\|MANUAL_CONFIG" tools` finds only the docstring and `MANUAL_CONFIG_LINK`. DOM mode is covered by the generation-prefix reload; poll mode is not.
- Fix. Either add the header now, with a test that the livereload response carries `client_fingerprint`, or record it as explicitly deferred to C4p-2 in the LEDGER and the deviation list. In either case, correct the docstring so it does not describe a header that does not exist.

**S4 · `manual/conf.py:setup` (S1 writer only in the non-`shared_stage5d` branch): managed static output has no `manual_config.json`.**

- Verified reason. `mihr_authoritative._listeners_are_native_or_managed` rejects a `build-finished` listener from conf.py, so connecting it under `shared_stage5d` would silently turn every page into a native render. Leaving it out of managed builds is correct.
- Consequence:
  - LiveHTML (managed or not) is fine: both `_serve_managed_page` and the unmanaged path go through `_serve_html`, which injects `<link rel="manual-config">`.
  - A one-shot managed static build (`BF_SHARED_STAGE5D=1` without live, `ManagedBuildOptions.one_shot`) produces output that, hosted statically, has no configuration. Pills are therefore always off there.
  - Unmanaged static builds and `STAGE5_NATIVE` workers (no `shared_stage5d` tag) do write it.
- Fix. Owner's call:
  - (a) record this as a documented limitation in the C4p deviation list or LEDGER; or
  - (b) have the managed launcher write the same document after publication, through `durable_json` from `build_config.client_document()`, which needs no Sphinx listener.

  Either way, add a test that pins the chosen behaviour.

**S5 · `tools/serve_docs.py:802, 983, 1174`: hidden function-level imports of `livehtml.reload_response` remain.**

- Problem. The module is now imported at top level (line 73: `etag_matches, serve_revalidated_asset`), yet `shared_path` and `resource_token` are still imported inside functions. This is inconsistent and keeps hidden imports the standards prohibit.
- Fix. Add them to the top-level import.

**S6 · Duplicate mechanism (transitional): UTF-16 offset code in two places.**

- `repeatable_json.py:166-168` and `_utf16_length` repeat `reading_hint_metadata.py:51-53` and the offset computation at :82 (`_UTF16`, `_UTF16_UNIT_BYTES`, `_BRACKET_DELIMITERS`, `len(text.encode(_UTF16)) // 2`).
- Fix. Either have `reading_hint_metadata._mark` use a public helper now, or put this pair explicitly on the C4p-3 retirement checklist so it cannot outlive the retirement.

### Notes

**N1 · `durability.durable_json` behaviour is unchanged for every existing caller.**
- At the base (b98a75170) it already skipped identical bytes (`is_unchanged ... return`). The refactor only moved the body into `replace_if_changed` and added `mode`, which defaults to `None`, the same private 0o600 `replace_file` default.
- No caller can have relied on an mtime bump from an identical write; the base never produced one. Callers checked:
  - `environment_authority` :158/:277/:457 (receipts, guard marker);
  - `compiler_receipt` :517/:618;
  - `pending_invalidations` :309/:356;
  - `fragment_owners` :94;
  - `incremental_compiler` :185;
  - `document_removals` :132/:134/:210/:237;
  - `search/index_builder` :497.
- `test_durability` and the M13 mutation (symlink refusal) confirm the contract.
- The commit message's "durable_json write only when bytes change" describes existing behaviour as if it were new.

**N2 · `_serve_static` removal is safe in unmanaged mode.**
- Path resolution (`_url_to_fs`, `os.path.isfile`) and content types (`mimetypes.guess_type` or `DEFAULT_CONTENT_TYPE`) are unchanged.
- Symlinks are followed by `open()` exactly as before; `_static` links into `shared/` give an ETag from the target's `fstat`.
- HEAD is 501 before and after, since there is no `do_HEAD`.
- `FileNotFoundError` in the race window now gives a 404 where it used to raise.
- Responses previously had no validator and no freshness, so browsers re-fetched in full. Now they get `no-cache` plus a weak ETag and a 304 on revalidation, which means fewer bytes.
- Side effect: unmanaged `serve_docs` now imports `reload_response`, and with it `resources.prepared_tree`, at module load. The architecture suite passes (29).

**N3 · `GET /api/get_config` behaves as specified.**
- It is read-only: GET only, other methods 501. There is no CORS header, the query string is ignored, an unconfigured server returns 404, and the language prefix gives 404.
- The weak ETag is the fingerprint of schema plus config, and a 304 carries the ETag and no body.
- Disclosure is three allow-listed fields: `pilling_repeatable`, and `languages` / `available_languages` as codes only. The canary test covers paths, port, host, `extra_serve_opts` and the private Git path. The ownership AST guard has a working negative control.
- Two test blind spots:
  - M7 (sending a body on a 304) **survived**, because `http.client` never reads a 304 body. Use a raw socket read if this should be guarded.
  - M6 (`If-None-Match: *` ignored) **survived** across `tests/build_config`, `tests/repeatable` and `tests/livehtml`, so the `*` branch of `etag_matches` is untested.

**N4 · The endpoint and the static file are not quite "the same bytes".**
- `manual_config.json` is `canonical_json(...) + "\n"` (via `durable_json`); the endpoint body is `canonical_json(...)` with no newline.
- The comments claiming "the same bytes" are inaccurate: `constants.py:146-148`, the `conf.py` docstring and the commit message. Both parse identically.
- Fix the wording, or serve the newline too.

**N5 · Size: a design risk; the owner decides.**
- The Full Manual vi file is 2,163,120 B: 11,296 deduplicated hint rows (841 KB) and 2,250 pages (1.32 MB), with 29,787 entries carrying 476 KB of 16-hex occurrence ids. Plan v2 estimated 150–250 KB, so this is about 10× the estimate.
- With pills on, every page navigation revalidates (304, cheap) but the browser must parse the whole 2.2 MB per page for roughly 1/2,250 of the data. There is no cross-navigation parsed cache.
- Options:
  - per-page sharding (`reading_hints/<page>.json`, all derived from the same function);
  - dropping the ids from the browser file (plan v2 §5 already offered this);
  - accepting it as is.

  C4p-2 should measure the parse time per page in the Playwright suite.

**N6 · Hand-edited but valid file.**
- Not detected, as the plan's limitation states. The output directory is build output, so the risk is low, and the C4p-2 text/range integrity check is the backstop.
- Until C4p-2 lands, nothing reads the file.

**N7 · Publication consistency (R6) is not in this range.**
- The native-publication window (new hints with old HTML) is planned for C4p-2b.
- Separately, materializing an older pin with no re-render leaves the hints of the newer records until the next build, as it does for `repeatable.po`. S1 covers the case where that build would otherwise *not* correct them.

**N8 · The `HTML_BUILDER_NAME` check in `_write_client_configuration` is untested.** Mutation M10 (writing on any builder) survived.

**N9 · Parallel language builds and fresh environments are fine.**
- Each language has its own outdir and process.
- A fresh environment always gets a new revision, so the catalogue is `STALE` and the hints are derived. The R4 "fresh environment" test confirms the bytes and stamp are kept.

**N10 · With `is_check_repeatable` off, the hints are derived on every build.**
- The catalogue is then never current (`MISSING`), costing about 0.3 s per Full Manual vi build in timing runs. That is correct but costly; disclose it in the measurement notes.

**N11 · Process hygiene.**
- 579ff72ad changed `tools/serve_docs.py` from 100755 to 100644 and b2e25212c changed it back. This is harmless, because the launcher runs it via `sys.executable`, but it is noise in bisects.
- `tests/repeatable/test_reading_hints_export.py` imports private helpers (`_app`, `_PO`, `_write_project`, …) from another test module.

**N12 · Layering is downward and the architecture suite passes.**
- `conf.py → common.durability` and `serve_docs → common.utils` both point downward; the suite passes 29/29.
- Moving `write_client_document` out of `build_config` and into the composition root (`conf.py`) keeps the configuration owner free of I/O. I consider that deviation from plan v2 an improvement.

**N13 · MIHR listener gate verified.**
- The `build-finished` priorities are: repeatable_builder 500, `i18n_shards._finish_render` 999 (proof sealing). So the hints are written under the render lock and before the proof is sealed.
- MIHR refuses REPEAT changes (`repeat_unchanged` / `verified_repeat`), so MIHR publications cannot change the derivation.

## Mutation results (production code, scratch worktree, restored after each)

| id | mutation | result |
|---|---|---|
| M1 | guard ignores `reason` | killed (`test_a_changed_hint_gets_a_new_file_and_a_new_etag`) |
| M2 | failed build keeps hints | killed |
| M3 | `replace_if_changed` always writes | killed (fresh-environment R4 case) |
| M4 | `ValueError` keeps the old file | **survived** → S2 |
| M5 | hints written private (0o600) | killed |
| M6 | `etag_matches` ignores `*` | **survived** → N3 |
| M7 | 304 sends a body | **survived** (client blind spot) → N3 |
| M8 | export call removed | killed |
| M9 | S1 writes on a failed build | killed |
| M10 | S1 writes for any builder | **survived** → N8 |
| M11 | validity check ignores language | killed |
| M12 | config link injected when unconfigured | killed |
| M13 | `durable_json` symlink refusal dropped | killed |
| M14 | unmanaged static without ETag (old `_serve_static`) | killed (`test_static_json_keeps_its_etag_until_rewritten[False]`) |

## Earlier findings

None recorded against this range. Plan v2 items:
- the X-Manual-Config header is missing (S3);
- `write_client_document` was moved to `conf.py` (N12, acceptable);
- schema 1 is used instead of 2, since no earlier file was published: acceptable.

## Verdict

**Accept after fixes.**
- S1–S3 must be resolved, and re-checked with S1's probe as a regression test, before C4p-2 consumes `reading_hints.json`.
- S4 needs an owner or conductor decision, recorded.
- S5 and S6 are small standards fixes; S6 may be scheduled with C4p-3.
- N5 (2.16 MB per-page parse) is flagged for the owner.

---

## Fix verification: 055f5e8cb (C4p-1c)

**Method.** I worked in a detached scratch worktree at 055f5e8cb (`c4p1-review/wt2`, since removed). Everything below I ran myself; I did not reuse the fixer's scripts.
- `pytest tests/repeatable tests/build_config tests/architecture tests/translations/test_durability.py` → **327 passed, 1 skipped**.
- The new permanent S1 test against the corrected builder and against the b2e25212c builder (`git show b2e25212c:build_files/extensions/repeatable_builder.py`).
- My original probe, updated for the moved helpers (`probe/test_probe_crash_rollback.py`).
- A second probe that kills right after the hints rename (`probe/test_probe_kill_after_hints.py`).
- Re-runs of M4, M6, M7 and M10 (`tools/muts4.json`).
- New mutations F1–F3 (`tools/muts2.json`, `tools/muts3.json`).

All paths are under `/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p1-review/`.

### 1. S1 is resolved

- **The change.** `on_build_finished` now runs `_remove_artifacts` whenever `reason != PoRewrite.NONE`, before `_export_reading_hints`. The catalogue is then written only if `is_check_repeatable` is on.
- **Why it works.** A stop anywhere after the removal leaves the catalogue `MISSING`. The next build therefore derives the hints from whatever records the recovered environment holds. This is the fix I proposed.
- **The permanent test** is `test_reading_hints_export.py::test_a_stop_before_the_catalogue_then_a_rollback_derives_the_hints_again`:
  - `[fix]` passes on 055f5e8cb;
  - with the b2e25212c builder, `[fix]` **fails** ("reading_hints.json is current after the recovered build");
  - its `[negative-control]` (the removal disabled) passes on both, as designed;
  - my original probe passes on 055f5e8cb (it failed on b2e25212c).
- **Durability of the unlink.** It is not followed by its own directory sync. It becomes durable through the directory sync of the hints rename in the same directory (`replace_file` with `sync_parent`), which happens whenever the hints change. When they do not change, there is nothing stale to protect. Acceptable.

**Should-fix (new, small): the permanent test does not guard the write order.**
- The test models the stop by raising in `_write_artifacts`, which comes after *both* the removal and the hints write.
- Mutation F3 moves the removal to after `_export_reading_hints`, which re-opens the hole for a kill between the hints rename and the removal. F3 **survives** all of `tests/repeatable/`.
- My probe `test_probe_kill_after_hints.py` kills inside the hints write instead (it wraps `repeatable_builder.replace_if_changed` to write, then raise `KeyboardInterrupt`). It passes on 055f5e8cb and **kills F3**.
- Fix: make the permanent test kill at that point, or add it as a second stop-point parameter.

### 2. The adjusted negative control in `test_a_failed_build_that_changed_records_removes_the_catalogue_and_report` still guards its purpose

- The fixer is right that the old planted `fail(app, records_by_doc)` took two arguments while `_write_artifacts` is called with four. It raised `TypeError` before writing the report, so the old control proved less than it claimed.
- The new control works as follows:
  - the failing step writes a report after the pre-hints removal;
  - the control disables only the *second* `_remove_artifacts` call, the failed-build pass, which the test asserts by checking that `removals == 2`;
  - the control then shows that the report survives.

  That is exactly the failed-build removal the test is named for.
- Mutation F1 (drop `_remove_artifacts` from the failed-build branch) is **killed**.
- Remaining gap (note): a failure *before* `build-finished`, for example in the write phase, reaches only the failed-build branch, and no test drives that path for the catalogue.

### 3. QA off: removing a catalogue that names another revision is safe

- **Before:** with QA off, a stale catalogue was kept unless this build changed the records.
- **Now:** it is removed whenever it does not name the current revision.
- **Code consumers.** The only code reader of `repeatable.po` is `mihr_authoritative.qa_artifacts`, and it returns `()` when `is_check_repeatable` is off. Nothing in code is affected.
- **Turning QA back on.** The catalogue is `MISSING` and is regenerated. A MIHR baseline stored under QA-on with the old catalogue version stops matching (`baseline_current` → False), which means one native render. That fallback is safe.
- **Translators** lose an export that described other records. That is the existing rule for changed records, now applied consistently.
- **Cost** is unchanged: with QA off the catalogue was already never current, so the hints are derived on every build either way (N10).
- **Test gap (note).** Mutation F2 (pre-hints removal only when `records_changed`, close to the old rule) **survives** `tests/repeatable/`. Neither the stale-revision-without-change case nor the new QA-off removal is pinned by a test.
  - F2 is not a defect by itself: a stale catalogue with unchanged records still forces derivation next time, because it stays `STALE`.
  - But F2 would re-open the hole in a two-rollback sequence: R1 materialized, hints derived, a kill, then the R2 pin materialized again.
  - Recommend a test where the catalogue names another revision, the records are unchanged and QA is off, asserting that the catalogue is removed.

### 4. The Git-off reasoning is sound

- With environment Git off there is no mechanism that puts an older `environment.pickle` back.
  - `write_native_environment` is reached only through `EnvironmentGit.recover` / `materialize`.
  - No restore or rollback function exists in `tools/translations`, `tools/livehtml` or `tools/incremental_build` outside `environment_git.py`.
  - `NativeSnapshot` restores HTML only.
- A kill therefore leaves the new revision's environment (pickled before the write phase), or Sphinx drops the environment on a failed build (fresh → new revision). Either way the old catalogue is `STALE` and the hints are derived again.
- The hole needs Git on. The fix is harmless with Git off.

### 5. S2, S5 and the test blind spots

All re-run by me on 055f5e8cb:

| Mutation | Result | Killing test |
|---|---|---|
| M4 (`ValueError` keeps the file) | **killed** | `test_records_without_stable_ids_remove_the_file_with_a_warning` (S2 resolved) |
| M6 (`*` ignored) | **killed** | `test_if_none_match_accepts_any_tag_and_lists_of_tags[/api/get_config]` |
| M7 (304 body) | **killed** | `test_a_304_sends_no_body_on_the_wire` (raw socket) |
| M10 (any builder) | **killed** | `test_only_html_builds_write_manual_config_json` |

- **S5 resolved.** `shared_path` and `resource_token` are now in the top-level import (`serve_docs.py:73`). No function-level `reload_response` import remains. The architecture suite passes.
- **S3** is resolved as a documented deferral to C4p-2: the docstring no longer names a header that does not exist.
- **N4** wording is corrected (same document value; the file ends with a newline).

### Process observation

According to `c4p1fix/regression-proof.sh`, the fixer ran the defective-versus-corrected proof by overwriting `build_files/extensions/repeatable_builder.py` in the **main checkout**, with a `trap` to restore it. It was restored; the main checkout status is clean apart from the owner's files. A scratch worktree is the safer method for future proofs.

### Verdict on 055f5e8cb

**Accept.** S1 is correct and its regression test fails on the defective implementation and passes on the corrected one.

Two small test-strength items remain, both should-fix before C4p-1 is closed or folded into the next commit:
- (a) a stop point inside the hints write (my second probe; it kills F3);
- (b) a stale-catalogue-without-record-change test (it kills F2).

Neither is a production defect at 055f5e8cb.
