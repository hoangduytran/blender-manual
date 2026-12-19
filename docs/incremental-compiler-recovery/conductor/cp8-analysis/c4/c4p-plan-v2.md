## CP8 C4p revised plan: central client configuration and provenance-bound `reading_hints.json`

This was read-only. No files changed. HEAD is ec8ab8b61. I read `CLAUDE.md`, the earlier C4p plan, the 14:16–14:52 addenda, the C4p-0 baseline (`/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p/work/tables.txt`, `records.json`, `tables.py`), and your two mid-task messages: the occurrence binding, and the 14:59 rule (plain JSON, no compression).

There are no Git conflicts. Seven items need the owner's decision or acknowledgement (§0).

---

### 0. Blockers, conflicts and owner decisions

**1. No existing generated configuration resource can serve static builds without breaking the no-rebuild rule.**
- `_static/documentation_options.js` is generated from Sphinx config and template context. Adding a key would make a setting toggle rewrite every page (`conf.py:403-409` already explains why `html_context` is kept empty). In `build/vi` it also reads `LANGUAGE: 'en'`, and `_static` files are symlinks into `shared/`. So it is probably not language-specific; I did not check the symlink on that exact file.
- `<build_root>/.build_config.json` (`build_config.py:970-973`, `to_json` :1234) is outside the served tree. It holds the absolute `project_root`, paths and ports, so it is server-only.
- **Recommendation (S1):** `build-finished` writes `<lang outdir>/manual_config.json`. It holds exactly the same bytes as the `/api/get_config` body, from the same `build_config` function. It is a derived export like `repeatable.po`, never read back.
- **Alternative (S0):** static builds have no configuration, so pills are always off there.
- The owner chooses. S1 adds one file and about 15 lines.

**2. Losses of records with an empty msgstr** (vi 2, fr 40, plus 3 fr chrome-navigation links). These pages show English text with an English parenthetical. There is no translation, so no reading hint is recorded. The owner has not explicitly approved this loss. I recommend approving it.

**3. Links in body text** (83 vi and 7 fr pilled today; 8 vi cross-reference spans would be gained). Two options:
- **(a) Bind by link target (recommended).** The link is pilled only when its text equals a recorded title occurrence of its target page or section. That provenance is recorded, so the 8 gains are possible but only when the text matches exactly.
- **(b) Strict.** Only navigation chrome and body toctrees are pilled. In-text links lose up to 83 pills and gain nothing.
- Your message asked for no cross-reference gains unless an occurrence is recorded. Under (a), the recorded occurrence is the target's title, not the link itself. The owner decides.

**4. The 404 page's sidebar gains pills** (vi 49, fr 4). Its links point to recorded pages, so provenance holds. This is reported as a difference.

**5. `file://` offline viewing loses pills.** Chromium blocks `fetch` on `file://`, so neither the configuration nor the hints load, and pills stay off. That matches the "no configuration means off" rule, but today's markers do work on `file://`. Static HTTP hosting is unaffected.

**6. The configuration never changes inside a LiveHTML process.**
- `serve_docs.main` resolves `build_config` once (`serve_docs.py:1490-1503`).
- `run_live` receives one immutable record (`watcher.py:1588`).
- `--reload` re-executes with the same `--build-config` argv (`serve_docs.py:1371-1376`).
- The resident SIGHUP path restarts the loop on the same objects (:1354-1362).
- So a "configuration change" means a new launcher invocation: server restart, then client reconnect. The plan covers only that case.

**7. One-time HTML rewrite.** Adding `js/manual_config.js` to `html_js_files` (`conf.py:329`) is an html-scope change. Deploy it in the same increment as the `env_version` bump, which forces one full re-read anyway. It is a code change, not a setting change.

**Compression (14:59).** The 22,553 B figure was only a measurement.
- `tools/serve_docs.py` and `tools/livehtml/*.py` have no Content-Encoding handling. The only gzip use is `watcher.py:283-284`, which reads `.svgz` geometry.
- Revalidation already exists only in managed mode: `_serve_static` (`serve_docs.py:1126-1130`) delegates to `serve_revalidated_asset` (`reload_response.py:110-145`), which sends a weak ETag, `no-cache` and 304.
- Unmanaged `serve_docs` (`:1131-1140`) sends no validator.
- **Plan:** plain, compact, ordinary JSON. Size is controlled by a deduplicated hint table and grouping by section (§5). No compression and no JS decompression.
- Optional owner choice: also use `serve_revalidated_asset` in unmanaged mode (one line). Default: leave it, because the file is fetched only when pilling is on, and only from localhost.

---

### 1. Configuration

**Owner.** The record is `tools/common/build_config.py:MultiLanguageBuildConfig` (:789-813). There is no class called `BuildConfig`.
- `from_environment` (:916-952) is "the ONLY place that interprets the build's environment variables".
- `pilling_repeatable` is resolved at :938 from `IS_PILLING_REPEATABLE` (`constants.py:153`), default False. Its field is at :805; the `# html` comment there is stale.

**Existing serialisation**
- Six projections, each with a fingerprint from `_fingerprint` (:385-389, sha256 of compact sorted JSON): `invocation` :1006, `sphinx_env` :1017, `sphinx_html` :1026, `translation` :1034, `post_build` :1053, `runtime` :1082.
- `snapshot()` :1201-1232, `to_json` :1234-1243 (via `replace_file`), `from_json` :1245-1272 (rebuilds only from `inputs`; projections are informational).
- `diff_snapshots` :1365-1386 iterates `_PROJECTION_ORDER` (:784).
- The Sphinx projection is `sphinx_values` :1128-1159. It carries `is_pilling_repeatable` at :1144, which `conf.py:365` consumes; it is registered with scope `""` at `repeatable_builder.py:557`.
- **`pilling_repeatable` appears in no projection.** Only `_inputs` :1185 and `describe` :1285 carry it, so the launcher's diff (`launcher.py:196`) cannot show a toggle today.

**Classification.** There is no client/server or sensitivity classification today. The projections separate rebuild scopes, not disclosure.

| Field | Classification |
|---|---|
| `pilling_repeatable` | client-safe, client-consumed |
| `languages` (codes only) | client-safe; already disclosed by the injected switcher (`serve_docs.py:130`, list from :1510-1512) |
| `available_languages` | client-safe; already disclosed by the injected switcher |
| `project_root`, `source_dir`, `build_root`, `locale_root` | server-only: absolute paths |
| Every `LanguageBuildConfig` path, and `po_stat` (:717-725) | server-only |
| `path_for_private_git_livehtml` (also in `runtime` :1087) | sensitive |
| `server.*`: host, port, `autobuild_base_port`, delay, `open_browser`, `extra_serve_opts` (free-form) | server-only |
| `jobs`, `verbose`, `builder`, `domain`, `no_intersphinx`, `check_repeatable`, `shared_assets.*` (roots), `translation.*`, `environment_git*`, `test_mode` | server-only |
| `live` | server runtime, not a property of the documentation; excluded so the static and served documents stay equal |
| `ManagedBuildOptions` (:611-634), the `BF_LIVEHTML_MIHR_DOM` environment variable, the serving socket, the owner PID | outside the record; server-only |

**Proposal: a seventh projection, not field metadata**
- Add `client_projection()` next to the other six, with `ClientField(StrEnum)` (`PILLING_REPEATABLE`, `LANGUAGES`, `AVAILABLE_LANGUAGES`).
- Add `client_fingerprint()` via `_fingerprint`, and `ProjectionName.CLIENT`, included in `snapshot()` and in `_PROJECTION_ORDER`, so `diff_snapshots` and `format_diff` report a toggle with no new code.
- Add `client_document() -> bytes`: `{"config":{…},"fingerprint":<sha256 of schema+config>,"schema":1}`, compact and sorted (the same `json.dumps` convention as `_fingerprint`).
- Add `write_client_document(output_dir)`, using `replace_file` and writing only when the bytes differ.
- No `BUILD_CONFIG_SCHEMA_VERSION` bump: `from_json` reads only `inputs`.

**Why not a field-level marker**
1. The projection *is* this module's established classification mechanism; a marker would duplicate it.
2. `languages` is a tuple of path-bearing records. A field flag cannot express "codes only"; a projection can (`language_codes`, :957).
3. It yields a fingerprint through the existing mechanism, which ETag and change detection need. No new revision system.
4. It is an allow-list: new fields are server-only by default.

**Sphinx boundary**
- The client projection never enters `sphinx_values`.
- Retire `RepeatableConf.IS_PILLING` and its uses: `constants.py:361-369`, `build_config.py:1144`, `conf.py:357-365`, `repeatable_builder.py:557`. Nothing in Sphinx reads it (earlier plan §1c).
- Under S1, `conf.py`'s existing `setup(app)` (:717) connects `build-finished`. When the builder is html and there is no exception, it calls `_build_config.write_client_document(app.outdir)`. `_build_config` is already in scope at `conf.py:52`.

### 2. LiveHTML HTTP server

**Routing**
- `DocsHandler.do_GET` (`serve_docs.py:782-871`) runs a liveness gate (:783-785), then fixed routes: `Route` StrEnum :641-646 (`/__livereload`, `/api/search`, `/shared/`), the live-DOM paths from `browser_http.py:21-24`, then language trees.
- There is no `do_POST`, `do_PUT`, `do_HEAD` or other method. `BaseHTTPRequestHandler` answers them **501**, so the endpoint is read-only by construction.
- Header and value names live in `livehtml/http_names.py`.

**JSON responses**
- `_send_live_dom` (:930-938): status, `Cache-Control: no-store`, `Content-Type`, `Content-Length`, `X-Manual-Generation`.
- `JSON_UTF8_CONTENT_TYPE` is at :690.
- ETag and 304 logic is in `serve_revalidated_asset` (`reload_response.py:110-145`).

**Endpoint**
- Add `Route.API_GET_CONFIG = "/api/get_config"`, dispatched before language detection.
- Add class attributes `DocsHandler.client_config: bytes` and `client_fingerprint: str`, set in `main()` from the resolved `build_config` (after :1503, beside :1567-1572). They are computed once, never read from disk.
- Response:
  - `200`
  - `Content-Type: application/json; charset=utf-8`
  - `Content-Length`
  - `Cache-Control: no-cache`
  - `ETag: W/"<fingerprint>"`
  - `304` when `If-None-Match` matches.
- Extract the existing validator parsing in `reload_response.py:128-131` into `etag_matches(headers, tag)` and use it in both places, so the logic is not duplicated.
- No CORS header. The query string is ignored. Not traced.

**Events**
- **DOM mode** (opt-in `BF_LIVEHTML_MIHR_DOM`, `watcher.py:1622`, `serve_docs.py:1445`):
  - Server-sent events go through `DomStreams` (`browser_http.py:42-147`), shared across tabs by `live_dom_worker.js`.
  - `ServingState.prefix = uuid4()` (`serving.py:269`) gives each server process a new generation epoch.
  - After a restart, `live_dom.js` `receive` → `compareGenerations` returns null (:134-141) → a fragment request → `409 reload` (`serving.py:377-379`) → `reload()` (:35-49).
  - **So a restart already reloads every open tab, and a reloaded page fetches the configuration again. No new code is needed;** a test proves it.
  - C4p-2 record (auditor R5-2, option (b)): `test_reading_hints_browser.test_a_dom_mode_restart_reloads_the_tab_which_reads_the_new_configuration` restarts a DOM-mode server on the same port with the setting flipped; the tab reloads (409) and reads get_config again. Its control keeps the old prefix and shows no reload. DOM events carry no fingerprint; `tools/live_dom.js` says why at its 409 branch.
- **Poll mode** (every other serve; also DOM mode without `EventSource`, `serve_docs.py:586-632`):
  - The `/__livereload` poll returns the page mtime (:940-979). A restart that changes only the configuration changes no mtime, so tabs would keep stale configuration.
  - **Plan:** add one response header to that *existing* response, `HttpHeader.MANUAL_CONFIG = "X-Manual-Config"` carrying the client fingerprint.
  - The injected snippet passes it to `window.ManualConfig?.observe(value)`.
  - This adds no polling, no event stream and no revision mechanism: the fingerprint is the projection's own.
- A presentation toggle never reaches Sphinx, MO compilation, REPEAT extraction or `repeatable.po`, because the value has left `sphinx_values`.

### 3. Browser JavaScript

**Inventory**

| File | How it gets settings today | After C4p |
|---|---|---|
| `build_files/theme/js/reading_hints.js` (114 lines; `conf.py:329`, every theme) | HTML marker attributes only; `apply()` runs on load (:109-113); `setEnabled` toggles CSS (:104-106) | Consumes `ManualConfig` |
| `version_switch.js` | `DOCUMENTATION_OPTIONS.LANGUAGE/VERSION` (:108, :181): page facts, not build configuration | Unchanged |
| `sidebar_*.js`, `image_viewer.js` | `localStorage` and the DOM only | Unchanged |
| `tools/live_dom.js` | `data-generation/language/route` on its injected script (:5): protocol state | Unchanged; its `apply(node)` call (:126) is kept |
| `tools/live_dom_worker.js` | Event-stream protocol state | Unchanged |
| Injected switcher, Find overlay, livereload snippets (`serve_docs.py:130, 249, 586`) | Server-rendered literals | The livereload snippet gains `observe(header)`. The switcher stays server-rendered (its list comes from the same owner), so it needs no asynchronous rendering. |

**Shared module: `build_files/theme/js/manual_config.js`**
- Added to `html_js_files` before `reading_hints.js`.
- API:

```
window.ManualConfig = Object.freeze({
  ready(),        // Promise<frozen config>; one in-flight promise (pending ??= load()); never rejects
  current(),      // frozen config or null
  subscribe(fn),  // fn(next, previous) on a fingerprint change; returns unsubscribe
  observe(fp),    // called by the livereload snippet; at most one refresh in flight, only if fp differs
});
```

- **Source.** `serve_docs._serve_html` injects `<link rel="manual-config" href="/api/get_config">` with the other snippets (`serve_docs.py:1157-1175`). Otherwise the static `new URL("manual_config.json", <html data-content_root>)` is used. Exactly one request per page; the server injection takes precedence.
- **Fetch.** `{cache: "no-cache", credentials: "same-origin"}`.
- **Validation.** `response.ok`; JSON parses; `schema === 1`; `fingerprint` is 64 hexadecimal characters; `config.pilling_repeatable` is exactly boolean; language arrays hold short code strings. Unknown keys are ignored.
- **Failure.** Any failure, a 404 or a network error gives frozen `DEFAULTS = {pilling_repeatable:false, languages:[], available_languages:[], source:"default"}`. No automatic retry; a later `observe()` with a new fingerprint allows one refresh.
- **Timing.** Nothing is fetched at script execution, because scripts in the head run before the injected link exists. `ready()` is first called from `DOMContentLoaded`.

**`reading_hints.js`**
- On `DOMContentLoaded` and `pageshow`: `await ManualConfig.ready()`. If off, return: no fetch and no element creation.
- If on: fetch `reading_hints.json` once (`cache: "no-cache"`, so a 304 in managed mode), validate, then apply.
- Subscribes to changes: on true→false it calls `remove()`, which unwraps every `[data-reading-hint-styled]` and normalizes only the touched parents. On false→true it fetches if needed and applies.
- `setEnabled` is removed, along with the CSS `[data-reading-hints-off]` rules (`theme_overrides.css:517-531`, :544-547).
- `apply(subtree)` stays the `live_dom` hook and is idempotent. `data-msgid` and `data-repeatable` are dropped (no consumer).

### 4. Static and offline builds

- **S1 (recommended):** `<lang>/manual_config.json` with the same bytes as the endpoint, written at `build-finished` by `conf.py setup` → `build_config.write_client_document`. Without it, defaults apply.
- **S0:** nothing is written, so static builds always have pills off.
- Either way `reading_hints.json` is fetched only when enabled.
- Under LiveHTML, a stale `manual_config.json` on disk is harmless, because the injected link wins.

### 5. Integration: `reading_hints.json` with provenance and occurrence binding

**Generation**
- `repeatable_builder.on_build_finished` (:386-422) mirrors `po_rewrite_reason` (:356-366). It rewrites when the file is missing, unreadable, invalid in schema or language, or names another REPEAT revision.
- It is **not** gated by `is_check_repeatable` and carries **no configuration**, so a setting toggle never touches it.
- Written by `replace_file`. Never read by the server except for the revision check of its own header field, as with `exported_revision` (:371-383).

**Inputs**
- The environment's records (the same `group_records_by_doc` input as `repeatable.po`).
- `repeatable_json.occurrence_ids(docname, records)` (:94), so the ids are the REPEAT JSON ids.
- `repeatable_json._page`'s rule for language-free pages (:115-120), which should be made public.
- `record_reading_hint(msgid, msgstr)`: `_message_hint` plus `_is_reading_label` moved from `reading_hint_metadata.py:91-127`.
- Only records with a non-empty msgstr and a reading-label hint are included.

**Schema (plain compact JSON, sorted keys)**

```
{"schema": 2, "language": "vi", "revision": "<REPEAT revision>",
 "hints": [[text, start, end, side], ...],        // deduplicated; text = normalized msgstr as shown;
                                                  // start/end = UTF-16 range of the delimited group in text
 "pages": {"addons/node_wrangler.html": {         // REPEAT JSON `page` (html_page without /<lang>/)
     "body": {"<section_id>": [[occurrence_id, tag, hint_index], ...]},   // ordinal order
     "toc":  [[occurrence_id, hint_index], ...]}}}                         // toctree records owned by this page
```

Title records sit in `body` under tag `title` and also serve as navigation targets.

**How the JavaScript locates an occurrence, with no linguistic interpretation.** It uses only page keys, section anchors, element kind, element order and whitespace-normalized string equality.

1. **Page.** The key is `location` relative to `data-content_root` (Sphinx 9 writes `<html … data-content_root="../">`, confirmed in `build/vi/addons/node_wrangler.html`); a trailing `/` becomes `index.html`. The file's `language` must equal `<html lang>`. Special pages (genindex, search, 404) have no `pages` entry, so their body gets no pills. **This removes the genindex gains (vi 192, fr 86).**
2. **Section anchor.** `section_id` is `nearest_section_id` = `ids[0]` of the enclosing section (`_doctree_extract.py:38-58`, used at `repeatable_extract.py:572`). Docutils' HTML5 writer emits that as `<section id="…">` (confirmed: `<section id="node-wrangler">`). The scope is `document.getElementById(section_id)` and must be a `section`. For `""`, the scope is `article[role=main]`, with candidates that have no `section[id]` ancestor. A missing or non-section anchor leaves that section's entries unpilled.
3. **Element kind.** A constant in the JS maps each REPEAT tag (`constants.py:463-480`) to its HTML host:

   | REPEAT tag | HTML host |
   |---|---|
   | `title` | `h1`–`h6`, `p.admonition-title`, `p.topic-title`, `p.sidebar-title`, `caption` |
   | `rubric` | `p.rubric` |
   | `term`, `field_name` | `dt` |
   | `caption` | `.caption-text` |
   | `emphasis` | `em` |
   | `strong` | `strong` |
   | `inline` | `span` |
   | `reference` | `a` |

   Candidates must be in the scope, have that scope as their `closest('section[id]')`, be outside protected tags, and be innermost.
4. **Text equality.** The candidate's normalized text excludes `a.headerlink` and `span.colon` (field lists render `Name<span class="colon">:</span>`, confirmed). It must equal the hint text. The baseline shows this keeps vi 1702/1702 and fr 137/137.
5. **Order and count.** For each (section, tag, text), the candidates in document order are paired with the entries in ordinal order, **only if the counts are equal**. Otherwise all stay unpilled and are counted in `ManualReadingHints.stats.ambiguous`. Ordinals are per-language traversal order (`repeatable_extract.py:701-714`), which also follows a translated `:sorted:` glossary.
6. **Integrity.** The range is mapped from normalized offsets to raw text nodes. The text in the range must equal `text.slice(start, end)`. A stale file therefore never mis-pills.
7. **Navigation.** Today `navigation_hints` (`reading_hint_metadata.py:157-183`) builds a global `{normalized msgstr: msgid}` from title and toctree records with brackets, keeping single-msgid labels only, and applies it to every reference and title rendered through `render_partial`. That is text-only, with no target binding. The new rule:
   - Applies to `a.reference.internal[href]` and captions in `.sidebar-tree`, `.toc-tree`, `.toctree-wrapper` and `.related-pages`. In `.related-pages` the host is the `.title` element. In-body links follow decision §0.3.
   - The target P is the page key of `href`, plus fragment F. For the current page, F is resolved via `getElementById(F).closest('section').id`.
   - Accepted hints = P's `title` entries (in section F if there is a fragment, otherwise any) ∪ the `toc` entries of the owning page O, each filtered by text equality.
   - O is the current page for `.toctree-wrapper`. For `.sidebar-tree`, O is the page of the parent `li`'s link, or `index.html` for `toctree-l1` and the sidebar caption. Furo's sidebar is the root toctree (confirmed: `p.caption > span.caption-text`, then `li.toctree-l1 > a`).
   - Pill only when exactly one distinct hint remains.

**Size**
- vi was 79,816 B for labels alone. Adding ids (16 hexadecimal characters), section grouping and indexes might bring it to roughly 150–250 KB of plain JSON; this is my estimate.
- C4p-1 measures and reports it.
- If that is too large, the owner may drop the ids from the browser file (they are not needed for matching), keeping them in tests only. Default: keep them, as the owner and you asked.

**Sub-increments (each committed separately)**
- **C4p-0:** done (baseline).
- **C4p-1a: configuration.**
  - In `build_config`: `ClientField`, `client_projection`, `client_fingerprint`, `client_document`, `write_client_document`; `ProjectionName.CLIENT` in snapshot and diff.
  - Retire `RepeatableConf.IS_PILLING` from `sphinx_values`, `conf.py` and `repeatable_builder` registration.
  - Endpoint in `serve_docs`, plus `etag_matches` extracted in `reload_response`.
  - `HttpHeader.MANUAL_CONFIG`; the header on `/__livereload`; the `<link rel="manual-config">` injection.
  - S1 writer in `conf.py setup`.
  - Python tests (§6).
- **C4p-1b: export.** `record_reading_hint` in `repeatable_extract`; the `reading_hints.json` writer (schema 2 above) in `repeatable_builder`; export tests. Server markup untouched.
- **C4p-2: browser.**
  - `manual_config.js`; `reading_hints.js` rewrite (§3, §5); the livereload snippet's `observe`; CSS cleanup.
  - Playwright suite.
  - Diff against C4p-0 with the same harness, as exact per-category counts. Expected: record nodes kept; non-record paragraphs −159 vi / −15 fr; empty msgstr −2 / −43; genindex +0; cross-reference spans +0 or ≤ +8 (§0.3); 404 navigation +49 / +4 (§0.4).
- **C4p-3: server retirement.** As in the earlier plan §3:
  - the whole of `reading_hint_metadata.py`;
  - the hooks at `repeatable_builder.py:266-267, 294-313`;
  - `prewarmed_sphinx._install_reading_hints` (:147-153, :625, :919);
  - the `sidebar_cache` key (:34-35, :176-178);
  - `mihr_authoritative.gains_reading_hint` (:350-361) and its callers `mihr_english.py:453-454` and `mihr_multi_render.py:270-278`;
  - `PILL_*` constants (`constants.py:423-436`);
  - `env_version` 5→6; the legacy nodes plain.
  - Confirm before removal that the MIHR gate has no other responsibility; the earlier plan §1d found it protects only marker equality (LEDGER P33).
- **C4p-4: combined qualification** (§6), plus docs, LEDGER O8/Q4, `REPEAT-JSON.md` §2, `report-switches.md`, and the §Q decision record.

### 6. Tests (each with a negative control)

**Python** (`tests/build_config/test_build_config.py`; the endpoint reuses the `FixtureHandler` pattern from `tests/repeatable/test_repeatable_serving.py:21-37`)

| Test | Negative control |
|---|---|
| `client_projection` keys equal `ClientField` exactly | Adding a field without listing it fails |
| Canary record: unique strings in every path, `extra_serve_opts`, the private Git path, the port; the document holds none of them, no `/` path and no port number | Planting `project_root` in the projection fails |
| Toggling `pilling_repeatable` changes only the `client` fingerprint; all other projections and the `sphinx_values` hashes are identical. Replaces `test_sphinx_config_identity:184-193` and `test_build_config:580-591` | Putting the value back into `sphinx_values` fails |
| `diff_snapshots` reports `client.pilling_repeatable` | — |
| Endpoint GET: body bytes equal `client_document()`; parses; correct headers | — |
| Endpoint revalidation: `If-None-Match` gives 304 with no body | A wrong tag gives 200 |
| Endpoint read-only: POST, PUT, DELETE, PATCH, HEAD give 501 | Adding a `do_POST` makes the test fail |
| Endpoint ignores query strings and is language-agnostic | — |
| `/__livereload` carries `X-Manual-Config` equal to the fingerprint | — |
| One owner: an AST check that only `build_config` reads `ENV_PILLING_REPEATABLE` and constructs `ClientField` documents | Planted second reader fails |
| Export writer: no setting value in the file; identical bytes for setting true and false | — |
| Export provenance: ids equal `occurrence_ids`; empty msgstr excluded | — |
| Export regeneration: rewritten when the revision is stale, the file is missing, or the JSON is corrupt; not rewritten when the setting toggles | — |
| Server HTML: no pill markup whatever the setting; 0 documents outdated on toggle; byte-identical `repeatable.po` and REPEAT JSON | — |
| `test_mihr_markers` gate replacement (earlier plan §4) | — |

**Playwright** (the `test_repeatable_serving` and `test_live_dom_find_browser.py:60` harnesses; bundled Chromium per the C6 note)

| Test | Negative control |
|---|---|
| One request: with five subscribers (`reading_hints`, plus four test subscribers calling `ready()` concurrently), exactly one `GET /api/get_config` per page, counted with `page.on("request")` | A module that fetches per call fails |
| Default off: 0 `[data-reading-hint-styled]` and 0 requests for `reading_hints.json` | Forcing true in the fixture gives non-zero |
| Enabled: the expected occurrences are pilled; a duplicate-text non-record element in the same section leaves both unpilled (ambiguity) | — |
| genindex and cross-reference spans unpilled | A planted record for them makes them pilled |
| Invalid responses (500, HTML 404, invalid JSON, `schema: 2`, string `"true"`, wrong-length fingerprint) give defaults and no pills | — |
| Missing, stale (another revision with mismatched text) or wrong-language `reading_hints.json` leaves the HTML unchanged; `innerHTML` equals the snapshot | — |
| Configuration change, poll mode: restart the fixture server on the same port with a new fingerprint; the next livereload response triggers exactly one refresh GET; pills are removed; `innerHTML` equals the server snapshot; no page reload | — |
| Restart and reconnect, DOM mode: restart `ServingState`; every tab reloads and fetches the configuration once each | — |
| Multiple tabs: two tabs (shared worker) each make one configuration request; each converges after the restart | — |
| Repeated MIHR DOM updates: three `live_dom` replacements plus `apply()` ×3 give one pill per occurrence and none nested | Planted nested pill is detected |
| Static mode (no injected link): reads `manual_config.json`; absent file means off | — |
| Static `file://` context: pills off, text readable | — |
| JavaScript disabled: literal brackets, no pill elements | — |
| Find text fragments still highlight across a pill | — |
| Git on and Git off: the same matrix on the Reduced Manual in C4p-4 | — |
| No disclosure: the response body of `/api/get_config` matches the canary check in the browser | — |

### 7. Architecture-test effects (`tests/architecture/test_architecture.py`)

- Remove the `PRIVATE_BASELINE` entry `(mihr_authoritative, ext.reading_hint_metadata, '_has_marker')` and lower its `CEILINGS` value from 25 to 24 (:361-365). SCCs unchanged at [2, 4, 14] (earlier plan §5).
- `RENAMES` unchanged: the new writers use `replace_file`. `SWITCH_INVENTORY` unchanged: no new `BF_` name. Reclassify `IS_PILLING_REPEATABLE` in `report-switches.md` as "user presentation setting, client projection".
- New layer edges: `serve_docs` → `build_config` already exists (:1384); `serve_docs` → `reload_response.etag_matches` (reload_response is already imported lazily).
- Add a permanent check (§17): a single configuration owner. Only `common.build_config` reads `ENV_PILLING_REPEATABLE` and builds the client document, with a negative control for a planted second reader.
- Retired-module check: a planted `import reading_hint_metadata` must fail (:1195).

### Critical Files for Implementation
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/tools/common/build_config.py
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/tools/serve_docs.py
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/build_files/extensions/repeatable_builder.py
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/build_files/theme/js/reading_hints.js
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/build_files/extensions/reading_hint_metadata.py
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/tools/livehtml/reload_response.py
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/manual/conf.py

## Conductor decisions (within owner rules 14:38-15:00)
- D1 static: S1. Each language's build output gets a derived manual_config.json written from the same client projection by the same owner. It is not a new authority; with no file present, pills are off.
- D2 empty msgstr: these pills are lost. No reading hint is recorded for them.
- D3 in-body links: option (a). Bind to the target's recorded title occurrence, and pill only when exactly one hint remains.
- D4 the 404 sidebar gains are reported as a difference.
- D5 file://: pills stay off (no configuration available).
- D6 The owner's 15:00 caching rules are binding:
  - fetch only when enabled;
  - ETag/304 for unchanged content, in unmanaged serve_docs mode too (reuse serve_revalidated_asset);
  - write only when the bytes differ;
  - no rewrite on an unrelated translation change or a setting change;
  - consistent with the REPEAT revision and the displayed generation;
  - JS reuses loaded data across DOM updates.

  Check whether the REPEAT revision changes on every build; if it does, the file must not embed it in a way that forces a rewrite.
