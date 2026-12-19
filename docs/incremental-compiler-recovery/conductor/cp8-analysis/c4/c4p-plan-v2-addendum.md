## Addendum to the C4p plan: the owner's 15:00 points as requirements, each with a test

This was read-only; no files changed. This addendum replaces the `reading_hints.json` generation and serving parts of my previous report (§5 "Generation" and the `revision` field of the schema, and §0's compression note). Everything else stands.

### Finding: the REPEAT revision cannot go inside the file

The revision is a fresh random value (`repeatable_builder.on_env_updated`, :316-344: `uuid.uuid4().hex`). It is replaced whenever any document's records differ (`_settle` :147-154 compares the full record tuples, `source_line` and `ordinal` included), when records are pruned or removed, and once for any environment without a revision (a fresh environment, such as after the `env_version` bump).

So it does **not** change on every build: a build that re-reads documents with unchanged records keeps it (:339-341). But it **does** change for changes unrelated to hints:
- a line shift in RST;
- a new record that carries no hint;
- a msgstr change in a record that still has no hint;
- a new environment with identical records.

Putting it in the file would rewrite the file and change its ETag on all of these. **The file therefore carries no revision.** The schema is `{"schema":2,"language":…,"hints":[…],"pages":{…}}`, as in my previous report without `revision`.

### Consistency check that still holds

**The file is a pure function of the records.** Its bytes are exactly `encode(derive(env records))`:
- only records with a non-empty msgstr and a reading-label hint are included;
- per page, section, occurrence id, tag and hint;
- the encoding is canonical (sorted keys, compact separators, as in `repeatable_json._dumps` :76-79).

**When it is checked.** At `build-finished` on every translated HTML build, independent of `is_check_repeatable`, the builder computes the bytes and compares them with the file on disk:
- If the bytes are equal, it does nothing: the inode, mtime and ETag are unchanged.
- If they differ, or the file is missing, it writes through `common.durability.replace_file` (:195).

**Why it holds.**
- The file equals the derivation from the environment's current records after every completed build. That includes a rollback or restore of the MIHR environment commit, because no stored revision is trusted.
- The REPEAT revision is still the mechanism that marks a record change: it drives `repeatable.po`. The hints file needs no copy of it, because the comparison is exact.

**Failure path.** This mirrors the existing path for `repeatable.po` (:407-410). A failed build that changed records removes the hints file. A missing file means unchanged HTML, so the browser never pairs new records with old pages.

**Cost guard.**
- C4p-1 measures the full derivation for vi on a quiet machine.
- If it exceeds 50 ms, the derivation runs only when one of these holds:
  - `_state(app).change` is set;
  - `po_rewrite_reason(...)` is not `NONE` (:356-366);
  - the file is missing or does not parse, or has the wrong schema or language.
- Limitation in that fallback: a hand-edited but valid file is not detected. The browser's integrity checks (text equality and the range slice) still prevent a wrong pill.

### The owner's 15:00 points as requirements

**R1. `reading_hints.json` is fetched only when the resolved `get_config` response enables pilling.**
- `reading_hints.js` awaits `ManualConfig.ready()` and fetches only when `config.pilling_repeatable === true` (strict boolean). Defaults, invalid responses and the static S0 case mean no fetch.
- Test (Playwright, counting requests with `page.on("request")`):
  - the configuration says false: 0 requests;
  - absent, a 500 response, or `"true"` as a string: 0 requests;
  - true: exactly 1;
  - false → true after a fingerprint change: exactly 1;
  - true → false → true: 1 in total, because the data is reused.
- Negative control: a `reading_hints.js` that fetches at load fails the false case.

**R2. An unchanged resource keeps its ETag and returns 304 when revalidated.**
- The existing `serve_revalidated_asset` (`reload_response.py:110-145`) builds the ETag from `file_stamp` (`durability.py:354-361`: device, inode, size, mtime, ctime). Because the file is never rewritten when its bytes are unchanged, its stamp and ETag persist.
- Gap and fix: today the managed path uses it (`serve_docs.py:1127-1130`), but unmanaged `serve_docs` sends no validator (:1131-1140). **Use `serve_revalidated_asset` in both modes.** This reuses the existing mechanism; the change is that `_serve_static` always delegates.
- Test (Python, with the `FixtureHandler` harness from `test_repeatable_serving.py:21-37`): GET, then GET with `If-None-Match` gives 304 and no body, in both managed and unmanaged mode. Then rebuild with unchanged records, and the ETag and the 304 are unchanged.
- Negative control: touching the file (mtime) changes the ETag. This proves the test is sensitive to rewrites.

**R3. A changed resource gets a new ETag.**
- `replace_file` gives a new inode and mtime, so a new stamp.
- Test: change a translation whose record has a hint (msgstr `X [A]` becomes `Y [A]`), rebuild; the bytes differ, the ETag differs, and the old ETag gets a 200.

**R4. The file is not rewritten merely because an unrelated translation changes.**
- Test (Sphinx fixture, recording stat before and after). Each of the following gives an identical `file_stamp` and therefore an identical ETag:
  1. a paragraph translation change (no record changes, revision unchanged);
  2. a msgstr change in a record without a hint (records and revision change, hint set unchanged);
  3. inserting RST lines that shift `source_line` (revision changes);
  4. a fresh environment with identical records (new revision).
- In cases 2–4, the test also asserts that `repeatable.po` *was* regenerated, which proves the revision really changed.
- Negative control: embedding the revision in the file fails cases 2–4.

**R5. Changing the pilling setting does not rewrite `reading_hints.json`.**
- The setting is in no Sphinx value: `is_pilling_repeatable` leaves `sphinx_values`, and the file contains no configuration.
- Test: build, toggle `IS_PILLING_REPEATABLE`, build again. The file's stamp is identical, 0 documents are outdated, and the bytes of `repeatable.po` and REPEAT JSON are identical. Only the client fingerprint and `manual_config.json` (static S1) change.

**R6. Publication stays consistent with the REPEAT revision and the displayed document generation.**
- **MIHR publications.** They cannot change the file. MIHR refuses any save that changes REPEAT records (`repeat_unchanged`, `mihr_multi_render.py:280`; `_check_repeat` in `mihr_english`), so the hint set is invariant across MIHR generations.
- **Native publications (the gap).**
  - The serving view protects only `*.html`: `PAGE_GLOB` (`serving.py:45`) is all that `NativeSnapshot` backs up (:495-507). Non-HTML files are served directly from disk (`serve_docs.py:858-871`).
  - So between the native render's `build-finished` and `native_commit` (:561-584), a reader could get new hints with old HTML.
- **Plan:** reuse the existing snapshot and commit mechanism.
  - `native_begin` also backs up `<output>/reading_hints.json` (a regular file, not a link) into the same `NativeSnapshot`.
  - While `state.fallback` is set, a request for that path is served from the snapshot copy through `serve_revalidated_asset`. This extends `ServingState._page`'s fallback selection (:303-323) to this one named file.
  - At `native_commit` the fallback is dropped, so the HTML and the hints switch at the same visibility point. The DOM clients then reload: `_publish_view` with `patches=None` sets `incompatible_revision` (:331-342), and `live_dom` reloads on a 409 reload. Poll clients reload on the token. A reloaded page revalidates the file (200 or 304).
- Tests:
  - Python, `ServingState`: during `native_begin`→`native_commit`, a new on-disk file is not served and the snapshot copy is; after commit the new one is.
  - Negative control: without the snapshot, the old-HTML/new-hints pair is observable.
  - Playwright: a page loaded during the window shows no wrong pill. The integrity check leaves mismatches unpilled, counted in `stats.ambiguous`.

**R7. The JavaScript reuses the loaded data across MIHR DOM updates, unless the relevant resource changes.**
- The data is loaded once per page and held in the module.
- The `live_dom` hook `ManualReadingHints.apply(node)` (`live_dom.js:126`) and the `manual-generation` event (:209-211) reuse it and never fetch.
- The resource can only change through a native publication, which reloads the page (R6). A `pageshow` from the back-forward cache revalidates once with `cache: "no-cache"`, giving a 304.
- Tests (Playwright, DOM-mode harness `test_live_dom_find_browser.py:60`):
  - 5 MIHR fragment updates: 0 extra requests for `reading_hints.json`; pills are correct after each update, one per occurrence.
  - Native publication: the page reloads, then exactly 1 revalidation.
- Negative control: a client that refetches on `manual-generation` fails the zero-request assertion.

**R8. Reuse the existing HTTP serving, caching and publication mechanisms.**
- Serving: `DocsHandler` (`serve_docs.py:730`) and `_serve_static`.
- Caching: `serve_revalidated_asset`, `CacheDirective.NO_CACHE`, weak ETag (`http_names.py`).
- Writing: `replace_file`.
- Publication: `NativeSnapshot` / `native_commit` and the existing DOM and poll reload paths.
- No gzip (confirmed absent: Content-Encoding appears nowhere in `serve_docs.py` or `livehtml/`; `watcher.py:283` only reads `.svgz`). No compressed variants, no new cache layer, no new route for hints.
- Architecture test:
  - a planted `Content-Encoding` or `gzip` use in `serve_docs` or `livehtml` fails;
  - a planted `reading_hints.json` reader under `tools/` or `build_files/extensions/` fails, other than the builder's own bytes comparison and the serving fallback.

### Changes to the sub-increments
- **C4p-1b:** the write-if-different derivation, without a revision field (R2–R5); the R4 and R5 tests; the cost measurement.
- **C4p-1a:** `_serve_static` always uses `serve_revalidated_asset` (R2), with tests.
- **C4p-2:** R1 and R7 in the JavaScript, with Playwright tests.
- **C4p-2b (new, small):** the snapshot of `reading_hints.json` in `NativeSnapshot` and its serving during the fallback (R6), with tests. This touches `serving.py`; it is a publication and concurrency change, so it needs an independent review.
- **C4p-4:** run R1–R8 on the Reduced Manual for vi and fr, with Git on and off.

### Critical Files for Implementation
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/build_files/extensions/repeatable_builder.py
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/tools/livehtml/serving.py
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/tools/livehtml/reload_response.py
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/tools/serve_docs.py
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/build_files/theme/js/reading_hints.js