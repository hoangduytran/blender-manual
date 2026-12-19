> **Superseded** by `c4p-plan-v2.md` and `c4p-plan-v2-addendum.md` (owner decisions 14:52, 14:59, 15:00). Kept as historical evidence.

## CP8 C4p plan: reading-hint pills move to the browser only (read-only; no files changed)

I read `CLAUDE.md`, the C4p entry in §Q of `tests/project_files/CONDUCTOR-RESUME-PROGRAM.md` (lines 620–640; the file is not tracked by Git), LEDGER O8, P33 and Q4, and `REPEAT-JSON.md` §1–4. The code below was read at de319ef1e; HEAD is now 0f6c0f534. Nothing in this plan conflicts with the Git restrictions.

**One finding to see first.** The working tree has an uncommitted change to `manual/getting_started/configuration/defaults.rst`. It belongs to another agent and is not part of C4p. The owner forbids RST changes, so the Conductor should check it before any commit.

---

### 1. Current state

**1a. What the server writes into the HTML today**

| What | Where | Effect |
|---|---|---|
| Doctree marking at `doctree-read`, priority 350 | `repeatable_builder.py:266-267` → `reading_hint_metadata.mark_document` (`reading_hint_metadata.py:130-154`) | Wraps each marked node's children in a `nodes.inline` that carries `manual_reading_hint`, a dict of 4 attributes (`_mark`, :63-88). This runs before Sphinx collects the table of contents (priority 500), so **the markers are pickled into the doctrees and into `env.tocs`**. |
| Marking again at `doctree-resolved` | `repeatable_builder.py:294-307` | Calls `mark_document` when the doctree lacks the mark, then `mark_navigation` on references and titles. |
| Translator subclass | `reading_hint_metadata.install_navigation` :208-249 (`ReadingHintTranslator`, :230-245), installed from `repeatable_builder.on_builder_inited` :310-313 | Writes `<span data-reading-hint="[X]" data-reading-hint-offset data-reading-hint-side data-reading-hint-source>` around the node's children. It adds no class and no style, but it is a wrapper element. |
| `render_partial` interception | `reading_hint_metadata.py:251-263` | Deep-copies sidebar and title fragments and marks the copies. |
| Navigation-label cache | `navigation_hints` :157-183; reset from `repeatable_builder.py:266,280,291` | Builds `{normalized msgstr: msgid}` from title and toctree REPEAT records, keeping only labels with one msgid. |
| Same installation in MIHR and English renderers | `prewarmed_sphinx._install_reading_hints` :147-153; called at :625 and :919 | Same behaviour as the two rows above. |
| Sidebar cache key | `sidebar_cache.py:34-35, 176-178` | Adds `navigation_hints` to the cache key. |
| Legacy pill nodes | `repeatable_builder.py:175-213, 560-561` (`i18n_en_hint`, `i18n_native_hint`, `visit_legacy_hint`) | Keep old pickles loadable. They render as a `data-reading-hint` span plus literal brackets. |
| Dead constants | `constants.py:423-436` (`PILL_EN_CSS_CLASS`, `PILL_NATIVE_CSS_CLASS`, `PILL_CSS_CLASS`) | No readers. |
| No data island | `test_repeatable_serving.py:93` asserts `repeatable-pills-data` is absent | An earlier data-island design was already retired. |

**1b. What the JavaScript does today** (`build_files/theme/js/reading_hints.js`, 114 lines, loaded on every page from `conf.py:329`)

- It finds `[data-reading-hint]` markers and checks that the text at the given offset equals the group (lines 52-63).
- It creates `span.reading-hint-delimiter` and `span.i18n-en-hint` or `span.i18n-native-hint` with `data-reading-hint-styled`, `data-msgid` and `data-repeatable` (lines 65-95).
- **It calls `apply()` on load unconditionally** (lines 109-113). LiveHTML calls it again after each MIHR DOM replacement (`tools/live_dom.js:126`).
- **`setEnabled()` (lines 104-106) only toggles `html[data-reading-hints-off]`.** CSS then restyles the pills (`theme_overrides.css:517-531`), but the pill elements stay in the DOM. Nothing in production calls `setEnabled`; only a test does (`test_repeatable_serving.py:116`).
- `pill.dataset.msgid` and `dataset.repeatable` have no consumer in this repository or in find-replace.

**1c. Where the setting is resolved, and how the JavaScript learns it**

- The setting is `IS_PILLING_REPEATABLE`, an upstream variable that also exists on main ecb18838a. It is resolved in `build_config.py:938` into `BuildConfig.pilling_repeatable`, default False (:805, whose `# html` comment is stale).
- It is projected into Sphinx configuration at :1144, saved in the snapshot at :1185, and logged at :1285.
- It reaches `conf.py:365` as `is_pilling_repeatable`, registered with rebuild scope `""` (`repeatable_builder.py:557`).
- **Nothing reads it.** There are no server branches on it to remove. **The JavaScript never learns it.**
- **So the branch shows pills on every page, while the resolved default is off.** On main, the same variable switched server-side pills, default off. This is the actual defect.

**1d. What data places the pills today, and whether REPEAT JSON reaches the browser**

- Pills are placed only from the HTML marker attributes.
- REPEAT JSON is stored only inside the MIHR environment commit, and only when Git is on (`REPEAT-JSON.md` §4).
- Its fields are `id, source_path, source_line, node_tagname, msgid, page, section_id, is_glossary` plus `msgstr` and `ordinal`. It records no hint position.
- **It is not served to the browser.**
- **The MIHR gate:**
  - `mihr_authoritative.gains_reading_hint` :350-361 copies the node, runs `mark_document` on the copy, then checks `_has_marker`.
  - It is used at `mihr_english.py:453-454` and `mihr_multi_render.py:270-278`.
  - It exists only because the marker is baked into the doctree at read time, which MIHR never re-runs.
  - It protects nothing except the equality of MIHR and native marker output (LEDGER P33).

### 2. Target

**Owner's 14:40 points, one by one**

| Owner point | Action |
|---|---|
| Doctree marking | Remove it, at both read and resolve. |
| Navigation-label caching | Remove it. |
| Native translator subclassing | Remove it. |
| `render_partial` interception | Remove it. |
| `apply()` runs on load | It runs only after the resolved setting is known to be on. |
| `setEnabled` only toggles CSS | `setEnabled(false)` removes every pill element and restores the original text nodes, so pills are never created while disabled. The `[data-reading-hints-off]` CSS is retired. |
| Verify by DOM inspection | Tests count `[data-reading-hint-styled]`, `.reading-hint-delimiter` and `.i18n-*-hint` elements, and compare `innerHTML` with a snapshot of the server HTML. They do not check CSS. |
| No new parser, switch or presentation subsystem | Classification stays in `classify_terminal_hint`. `IS_PILLING_REPEATABLE` is reused. The extended `reading_hints.js` is the only presentation code. |
| Metadata versus presentation | Necessary metadata = REPEAT records plus their hint classification, computed server-side by the existing classifier. Presentation = everything listed in the 14:40 inspection, plus the MIHR gate. |

**Data the browser needs.** For each translated label: the label's text as the page shows it, the UTF-16 start and end of its delimiter group, and the side (English or native).

- All of this follows from `(msgid, msgstr)` of a REPEAT record through the existing `classify_terminal_hint`.
- That includes the `:kbd:` label and explicit-link fallbacks of today's `_message_hint`, and the `_is_reading_label` filter.
- It is the same derivation `collect_hint_mismatches` already performs for `repeatable_mismatch.txt`.
- The JavaScript only looks the text up and wraps the given range. It does no linguistic interpretation and has no bracket parser. It keeps the existing check that the text at the range equals the group.

**Choosing the carrier**

| Carrier | Verdict |
|---|---|
| REPEAT JSON as it is | **Rejected.** It is not served, exists only with Git on, and has no hint ranges. Adding them would change the frozen schema, and the browser would then need a duplicate classifier. |
| `data-*` attributes on the native elements | **Rejected.** It keeps doctree marking, a translator override, navigation marking and the MIHR gate, which are exactly what the owner listed at 14:40. Server HTML would still change with the translations. |
| **A derived per-language export, `build/<lang>/reading_hints.json`** | **Recommended.** Written at `build-finished` by `repeatable_builder` from the same record snapshot and REPEAT revision as `repeatable.po`. See below. |

The recommended export:

- **Contents:** `{"schema":1, "revision":…, "enabled":bool, "labels":{normalized msgstr:[start,end,side]}}`.
- **Not authoritative:** nothing on the server reads it back. It is regenerated when it does not name the current revision or setting, through `common.durability`.
- **Independent of `is_check_repeatable`:** pills are not QA.
- **Ambiguity:** a text that maps to different ranges is dropped, as `navigation_hints` does today.
- **`data-msgid` is dropped:** it has no consumer, which keeps the file small.
- **Labels only when enabled (recommended):** the default is off, so most pages fetch a tiny file. A setting change then rewrites only this file at `build-finished`. Sphinx reports 0 documents outdated, and REPEAT JSON and `repeatable.po` do not change.
- **No new store:** it is a derived export, like `repeatable.po`.
- **No new switch:** it delivers the existing `IS_PILLING_REPEATABLE`.
- **No new parser:** it reuses the classifier.

**How the browser gets it**

- `reading_hints.js` fetches `new URL("reading_hints.json", <html data-content_root>)` with `cache: "no-cache"`. Sphinx 9.1 writes `data-content_root="./"`.
- A missing file means disabled. That covers English pages, which have no export.
- **Native pages:** it reads the descriptor on load and on `pageshow`.
- **MIHR-updated pages:** `live_dom.js:126` already calls `apply(node)`. The descriptor stays valid there, because MIHR refuses any save that changes REPEAT records (`repeat_unchanged`, `mihr_multi_render.py:280`; `_check_repeat` in `mihr_english`).
- **Live mode:** it revalidates the descriptor after each generation event (a 304 response is cheap). If `enabled` turns false, it removes the pills.
- **Matching:** labels are matched on normalized element text, ignoring `a.headerlink`. The innermost match wins. Elements inside `code, kbd, pre, samp, script, style, textarea, abbr` are skipped, as today.
- **No duplicates or nesting:** matched elements are kept in a `WeakSet`, and any element already inside or holding `[data-reading-hint-styled]` is skipped.
- **Removal:** each span is unwrapped and only the touched parents are normalized.

**Persistence**

- Bump `env_version` from 5 to 6. Cached doctrees and `env.tocs` hold marker inlines, which the native translator would otherwise write as bare `<span>` wrappers.
- This costs one full re-read per language. MIHR Git pins recorded earlier are refused, so the first save renders natively. This is the same upgrade path the REPEAT-JSON upgrade note (`REPEAT-JSON.md` §4) describes.
- **REPEAT JSON blobs stay byte-identical,** because the records are unchanged.
- **`repeatable.po` messages stay identical,** but the `# REPEAT revision:` header and `POT-Creation-Date` change once, because a fresh environment gets a new revision. This is reported as an upgrade effect, not a setting effect.
- Keep the legacy classes `i18n_en_hint` and `i18n_native_hint` so old pickles still load. Their visit and depart now write only the literal brackets, with no data span.

### 3. What is retired

| Item | Callers | Lines |
|---|---|---|
| `build_files/extensions/reading_hint_metadata.py`, the whole module | `repeatable_builder`, `prewarmed_sphinx`, `sidebar_cache`, `mihr_authoritative`, tests | −264; about 35 lines of `_message_hint` and `_is_reading_label` move into `repeatable_extract` as one public function, for example `record_reading_hint(msgid, msgstr)` |
| `repeatable_builder`: hint imports :56-65, the mark call :267, three `reset_navigation_cache` calls, `on_doctree_resolved` :294-307, `on_builder_inited` :310-313, two `connect` calls; the legacy visit simplified | — | about −45, and about +40 for the export writer |
| `prewarmed_sphinx._install_reading_hints` and its 2 calls | — | −9 |
| `sidebar_cache` hint key | — | −6 |
| `mihr_authoritative.gains_reading_hint` | `mihr_english:453`, `mihr_multi_render:270-278` | −12, −3, −10 |
| Constants `PILL_*` :423-436; `IS_PILLING` docstring :361-363 updated | none | −14 |
| CSS `[data-reading-hints-off]` :517-531 and the legacy print `:not([data-reading-hint-styled])` rules :544-547 | — | about −20 |
| Stale comments: `conf.py:110-114, 263-265, 357-363`; `build_config.py:805` (`# html` becomes `# browser presentation`) | — | — |
| **Configuration branches** | none exist (1c) | 0. The work is to deliver the setting, not to remove branches. |

**MIHR gate.** It becomes obsolete. It protected only marker equality. After the change, MIHR and native HTML are both ordinary, and REPEAT equality is still enforced by `repeat_unchanged`.

- Coverage rises somewhat: short paragraphs that are not REPEAT records and gain a bracket no longer go native.
- Record nodes still go native when their records change.
- Measure with the P33 realized-coverage method on the Reduced Manual, for vi and fr.

### 4. Tests

| Test | Action |
|---|---|
| `test_repeatable_builder` classify tests :92-200 | Keep unchanged. |
| `test_repeatable_builder` provenance tests :366-416 (inline text kept, untranslated and unrelated parentheticals ignored, `:kbd:` labels) | Move to tests of `record_reading_hint` and of the export entries, then retire. |
| `test_repeatable_sphinx_build` :316-344 (attributes present) | Invert: the HTML has none of `data-reading-hint`, `i18n-`, `reading-hint-delimiter` or `data-reading-hint-styled`. Move the Node Wrangler, Mask, `(Child Page)` navigation, `(Stable Release)` external-link and native-glossary checks into assertions on the export. `:78` gets a test for each setting value. |
| `test_repeatable_serving` :45-120 | Port to the export: pills appear on `h1`, nav `a`, inline `em`, `li`, `td` and native `dt`; `href` and `abbr` survive; the stale and ordinary cases get no pill. |
| `test_mihr_markers` :129-144 (gate) | Retire after a replacement MIHR test: a translation that gains a hint publishes through MIHR, and its HTML is byte-identical to a native render. That keeps the gate's purpose, MIHR/native equality. |
| `test_build_config` :319, :580-591 and `test_sphinx_config_identity` :184-193 | Keep. They show the setting changes neither fingerprints nor environment and HTML hashes. |
| **New:** server HTML (Sphinx fixture) | With the setting True and with it False: identical HTML bytes, no pill markup, 0 documents outdated on toggle, identical `repeatable.po` bytes, identical REPEAT JSON from `repeatable_json` encode. |
| **New:** browser (Playwright) | Covers every case listed below. |

The browser tests cover:

- enabled;
- disabled, asserting 0 pill elements by DOM query;
- enabled → disabled → enabled, with `innerHTML` equal to the server snapshot after disabling;
- `apply()` called 3 times, and a `live_dom` replacement followed by `apply`, with exactly one pill per label and no nested `.i18n-*-hint`;
- reload;
- a JavaScript-disabled context (`java_script_enabled=False`): text readable with literal brackets, no pill elements;
- a missing or stale export: no pill;
- Find text fragments (`#:~:text=`) still highlight across a pill.

**Harness.** There is no JS unit harness. Use Python Playwright, which is installed, as today. The bundled Chromium (`ms-playwright/chromium-1200`) is present, but current tests use `channel="chrome"` and skip when Chrome is absent. The C6 browser-launch consolidation should use the bundled Chromium, so these tests never skip. Node is available but not needed.

**Negative controls**

- A planted `doctree-resolved` handler that inserts `span.i18n-en-hint` makes the server-HTML test fail.
- Forcing `enabled:true` in a "disabled" fixture makes the zero-count check fail.
- A planted nested pill is caught by the nesting detector.
- A DOM mutation left behind after disabling is caught by the snapshot comparison.
- A planted `from reading_hint_metadata import …` is caught by the architecture test's missing-module check.

### 5. Effects on the dependency walker and the catalogues

- I computed the graph read-only with `build_graph()`. Removing every edge to `ext.reading_hint_metadata` and `prewarmed_sphinx → mihr_authoritative` leaves the SCCs at [2, 4, 14]. **No cycle changes.**
- Remove the `PRIVATE_BASELINE` entry `(mihr_authoritative, ext.reading_hint_metadata, '_has_marker')` at `test_architecture.py:230` and lower the ceiling from 25 to 24.
- No switch catalogue changes: `IS_PILLING_REPEATABLE` is not a `BF_` name. Reclassify it in `report-switches.md` as "user presentation setting, delivered to the browser".
- Update LEDGER O8 and Q4. Q4's "VERIFIED" was inaccurate until now.
- Update `REPEAT-JSON.md` §2: the browser consumer row becomes "derived `reading_hints.json`".

### 6. Sub-increments (each committed separately)

- **C4p-0 (measure, no code):** build the Reduced Manual vi and fr at HEAD; record the set of (page, element path, group) pills after the current JavaScript runs, and the export size. This is the equivalence baseline and answers owner question 2.
- **C4p-1:** add `record_reading_hint` to `repeatable_extract`, plus the `reading_hints.json` writer in `repeatable_builder`. The setting becomes `enabled`. Add the export tests. Server markup stays untouched.
- **C4p-2:** update `reading_hints.js` to use the export, read the setting, really remove pills, and prevent duplicates. Clean up the CSS. Add the Playwright suite. Diff the pill set against C4p-0.
- **C4p-3:** retire the server side: `reading_hint_metadata.py`, the hooks, the translator, `render_partial`, the sidebar key, `prewarmed_sphinx` installation, the MIHR gate and constants. Bump `env_version` to 6. Make the legacy nodes plain. Do the test transfer and retirement from §4. Update the architecture catalogue.
- **C4p-4:** combined qualification on the Reduced Manual:
  - MIHR/native equality;
  - coverage before and after;
  - Git on and off;
  - REPEAT JSON and PO byte comparison across a setting toggle;
  - the upgrade re-read measured;
  - quiet-machine timing of `apply()` on the largest page.
  Then update docs and LEDGER, and add the 14:38 decision to the §Q code-retirement records.

### 7. Risks and owner questions

**Risks**

- Text matching and the old per-node marking may pill different sets. C4p-0 and the C4p-2 diff measure this.
- Headings include the "¶" link and other mixed inline content. The text is computed with `a.headerlink` excluded, and the range is mapped from normalized offsets to the raw DOM.
- Managed or atomic publication may not carry a new root file. Check that `reading_hints.json` follows `repeatable.po`'s publication path and is served as JSON. A gap only hides pills for a moment, because of the integrity check.
- The `env_version` bump costs one full re-read per language and one new `repeatable.po` header revision.
- Disabled is the default, so pills disappear by default. That is what the owner's text requires, but it is visible to users.

**Owner questions**

1. **Carrier.** The owner names "authoritative REPEAT JSON" as the browser's data. The stored JSON cannot reach the browser and has no hint ranges, so I recommend the derived per-language export `reading_hints.json`, built from the same records and revision. Do you accept that, rather than `data-*` attributes, which would keep server processing and the MIHR gate?
2. **Eligibility.** Today the server also pills short non-sentence paragraphs that are not REPEAT records (`mark_document`'s `is_short_paragraph`). On 14:18 you asked to preserve the existing eligibility rules. On 14:38 you asked for pills from authoritative occurrence information. Text matching keeps the paragraphs whose text equals a record's translation. If C4p-0 shows that others lose their pills, should they lose them, or should REPEAT extraction be extended? Extending it would change REPEAT JSON, which is currently forbidden.

### Critical Files for Implementation
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/build_files/extensions/repeatable_builder.py
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/build_files/extensions/reading_hint_metadata.py
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/build_files/theme/js/reading_hints.js
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/build_files/extensions/repeatable_extract.py
- /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/tools/translations/mihr_authoritative.py
