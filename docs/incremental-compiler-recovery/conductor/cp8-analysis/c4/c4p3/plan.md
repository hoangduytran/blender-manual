# CP8 C4p-3 inventory and plan: retire the server-side reading-hint (pilling) mechanisms

HEAD fee3681b8, branch feature/new_make_for_foreign_languages, main checkout. No commit, stage or push.
Read: CLAUDE.md, .cursor/rules/*.mdc, skills code-retirement, architecture-review, pre-commit-review;
c4p-plan.md §1-§5, c4p-plan-v2.md §5-§7 (C4p-3), addendum; §Q 14:40, 14:52, 15:52, 16:19 item 6;
LEDGER P125-P128; c4p2/README.md; audits/review-cp8-c4p2.md §8.

## Architecture review record

```
Problem:            the server still annotates translated doctrees (read and resolve), subclasses the
                    translator, intercepts render_partial, caches navigation labels (also in the sidebar
                    cache key) and gates MIHR on "would be marked". Since C4p-2 the browser pills only from
                    reading_hints.json and ignores the server markers, so all of that is dead presentation.
Existing impl:      the survivor already exists: repeatable_extract.record_reading_hint (classification),
                    repeatable_json.encode_reading_hints/_utf16_length (export, UTF-16 ranges),
                    repeatable_builder._export_reading_hints (file), theme/js/reading_hints.js (presentation).
Authoritative owner: as above. Nothing new is added.
Callers/imports:    edges removed: repeatable_builder, sidebar_cache, prewarmed_sphinx, mihr_authoritative ->
                    ext.reading_hint_metadata; prewarmed_sphinx -> mihr_authoritative (has_repeat_extension
                    only for the install). No edge added.
Persisted format:   doctrees and env.tocs no longer contain marker inlines (manual_reading_hint) or the
                    manual_reading_hint_metadata flag -> env_version 5 -> 6 (see below).
                    reading_hints.json, REPEAT JSON, repeatable.po bytes unchanged (records unchanged).
Concurrency/recovery: none changed. Old Git pins carry env_version 5 -> Sphinx refuses them (fresh env),
                    prewarmed/MIHR refuse a non-current env -> native render (existing path).
New switch:         none.
New concepts:       none.
Tests:              see "Tests" below; each retained behaviour keeps a test with a protection-off proof.
```

## env_version decision: bump 5 -> 6 (justified)

`mark_document` runs at doctree-read (priority 350), before Sphinx's TOC collector (500), so every cached
doctree pickle and `env.tocs` holds `nodes.inline` markers carrying `manual_reading_hint`. Without the
translator subclass the native HTML5 writer renders such an inline as a bare `<span>` wrapper, so a warm
build after this change would write `<span>...</span>` where a fresh build writes nothing: the persisted
doctree content changes meaning. Bumping env_version makes Sphinx discard those environments (one full
re-read per language). REPEAT records are unchanged (same extraction), so REPEAT JSON blobs and
reading_hints.json bytes are identical; repeatable.po gets one new revision header (upgrade effect,
plan v1 §2 "Persistence").

## Inventory: symbol, callers, tests, replacement

| Symbol (file) | Callers | Tests | Replacement / action |
|---|---|---|---|
| `reading_hint_metadata.py` whole module (230 lines): `ReadingHintAttr`, `ReadingHintSide`, `NodeKey`, `_NAVIGATION_CACHE_ATTR`, `_INSTALLED_ATTR`, `_UTF16`, `_UTF16_UNIT_BYTES`, `_BRACKET_DELIMITERS`, `_NAVIGATION_TAGS`, `_OPENING_BRACKETS` | below | below | delete module |
| `reset_navigation_cache` | repeatable_builder on_doctree_read/on_env_purge_doc/on_env_merge_info | none direct | delete calls (no cache remains) |
| `_mark` (incl. UTF-16 offset) | mark_document, mark_navigation | test_repeatable_builder metadata tests | none: the browser wraps the exported range; UTF-16 offsets owned by `repeatable_json._utf16_length` (owner 15:52) |
| `_has_marker` | mark_document, _navigation_candidates, mihr_authoritative.gains_reading_hint | test_mihr_markers gate test | delete; PRIVATE_BASELINE entry removed, ceiling 25 -> 24 |
| `mark_document` (doctree marking) | repeatable_builder.on_doctree_read, on_doctree_resolved; gains_reading_hint | test_repeatable_builder 3 metadata tests | delete; classification coverage transferred to `record_reading_hint` tests |
| `navigation_hints` (navigation cache) | repeatable_builder.on_doctree_resolved; render_partial wrapper; sidebar_cache._settings | via sphinx_build HTML tests | delete; browser binds links to target titles/toc (C4p-2) |
| `_navigation_candidates`, `mark_navigation` | on_doctree_resolved, render_partial wrapper | via sphinx_build HTML tests | delete |
| `install_navigation` (translator subclass `ReadingHintTranslator` + `render_partial` interception) | repeatable_builder.on_builder_inited; prewarmed_sphinx._install_reading_hints | via sphinx_build HTML tests | delete |
| `repeatable_builder.on_doctree_resolved`, `on_builder_inited` + their `connect` calls | Sphinx events | sphinx_build HTML tests | delete |
| `repeatable_builder` import block from reading_hint_metadata | - | - | delete |
| `repeatable_builder.i18n_en_hint`, `i18n_native_hint`, `visit_legacy_hint`/`depart_legacy_hint`, `_LEGACY_MSGID_KEY`, their `add_node` | Sphinx node registry | none | **Revised after auditor R23-1: retired.** First kept "plain" per plan v2; but the former pill renderer wrote them only up to env_version 3 (ff8f5f38e..980247ac6), and versions 4, 5 and now 6 discard such environments. No concrete cache needs them: Sphinx's own load treats an unpickling failure as a fresh environment; MIHR pins go through `environment_authority` materialize, whose `except Exception` falls back to a fresh native build; bootstrap reads only the current native pickle. Test: a cached environment naming the retired class is read again (both env versions) |
| `prewarmed_sphinx._install_reading_hints` and calls (:625, :919) | prewarmed MIHR/English renderers | none | delete |
| `sidebar_cache._READING_HINTS_INSTALLED_ATTR` and the `hints` element of `_settings` | `_settings` | sidebar tests (tuple compared only with itself) | delete |
| `mihr_authoritative.gains_reading_hint` (the MIHR gate) | mihr_english.publish (:453), mihr_multi_render (:270-278, `verify_reading_hints` span) | test_mihr_markers::test_a_translation_the_reading_hint_annotation_would_mark_is_detected | delete; verified: it only asks whether mark_document would mark a node (protects MIHR == native marker output, LEDGER P33). With no doctree marking, MIHR and native HTML both have no markers; REPEAT equality stays enforced by `repeat_unchanged`/`_check_repeat`. Replacement test: a translated label with a reading hint published by MIHR equals a native build with repeatable_builder loaded |
| `has_repeat_extension` import in mihr_multi_render | gate only | - | drop the import there (function stays: mihr_authoritative uses it) |
| `PILL_EN_CSS_CLASS`, `PILL_NATIVE_CSS_CLASS`, `PILL_CSS_CLASS` (common/constants.py) | none (JS owns the class names in `PILL_CLASS`) | none | delete with their comment |
| `repeatable_extract.message_reading_hint` (public, imported by reading_hint_metadata) | record_reading_hint (has_reference=True always) | via record tests | fold into its final owner `record_reading_hint` (no forwarding wrapper, no `has_reference` parameter) |
| `repeatable_extract.is_reading_label` (public, imported by reading_hint_metadata) | record_reading_hint | none | fold into `record_reading_hint` |
| `repeatable_extract.is_sentence_like`, `is_repeatable_message`, `classify_terminal_hint`, `normalized` | extract internals, repeatable_json, tests/conductor harnesses | many | unchanged: they are still used across modules (their owners are already final) |
| `reading_hints.js` `legacyMarker` (skips server markers) | isEligible | browser fixture `neg-marker` | delete (the server emits no markers); remove the neg-marker fixture element |
| Stale comments: conf.py:112-115, repeatable_builder module docstring item 2 and setup docstring, constants.py READING_HINTS comment "(5)", sidebar_cache docstring | - | - | update |

## UTF-16 offset helper (owner 15:52)

Two computations today: `reading_hint_metadata._mark` (marker offset) and `repeatable_json._utf16_length`
(export ranges). After deletion the single owner is `repeatable_json._utf16_length`, used only by
`_hint_row`. Tests: `test_offsets_count_utf16_code_units` (astral, unit) and the browser test
`test_the_exporter_and_the_browser_agree_on_ranges_and_provenance` extended with the astral heading so the
Python offsets are proven correct in Chromium. Protection-off: count code points instead -> both fail.

## Tests

| Test | Action |
|---|---|
| test_repeatable_builder: 3 `mark_document` tests | transfer to `record_reading_hint`: inline-text label `[How Does It Work?:]`; untranslated/unrelated parentheticals give no hint; `:kbd:` labels use the label before the role; then delete |
| test_repeatable_sphinx_build: 4 HTML-attribute tests | invert: the built HTML carries no server pill markup; the same labels (Node Wrangler, Mask, Child Page toc, Stable Release external link, native glossary side) are in the built reading_hints.json |
| test_mihr_markers gate test | delete; replacement in test_mihr_english_translated: a re-wrapped short label whose translation carries a reading hint publishes through MIHR and equals native Sphinx with repeatable_builder loaded (formerly refused). Protection-off: plant a doctree-read marker annotation in the test project -> MIHR differs from native |
| test_architecture PRIVATE_BASELINE | remove `(mihr_authoritative, ext.reading_hint_metadata, '_has_marker')`, ceiling 25 -> 24; add `build_files.extensions.reading_hint_metadata` to the retired-module test |
| test_reading_hints_browser | drop the `neg-marker` fixture; add astral record to the encoder test |
| new: legacy nodes render plain | unit test on visit/depart |

## Qualification

- Reduced Manual copies: rmA = HEAD fee3681b8 implementation (git archive, synced by fixture.py sync), rmB =
  same plus this change; `make build local BF_LANGS="en vi fr"` in each.
- HTML: every page of rmA with server markers unwrapped must equal rmB byte for byte (other generated files
  compared too); reading_hints.json and repeatable.po messages identical.
- Browser: C4p-2's browse2/tables2 method: old pills (pre-C4p-2 JS on rmA's marker HTML) vs new pills on
  rmB, expecting C4p-2's table (only the accepted 14:52 losses); plus new JS on rmA vs new JS on rmB: identical.
- Full suite into $S/cp8/c4p3/full.txt; pyright and pyflakes before/after; mutations/protection-off.
- Line accounting with code_categories.py (six categories) plus an AST statement count, HEAD vs a temp-index
  tree of the working change.

## Revisions during implementation

- Auditor R23-1: legacy nodes retired (above), test `test_a_cached_environment_holding_a_retired_pill_node_is_read_again`.
- The MIHR replacement test is on the multi lane (`test_mihr_one_document_native`, `LabelDocument`): a new translation
  of a short label that gains a reading hint publishes and equals native. The mihr_english re-wrap test is kept as a
  second equality test (fails at HEAD with "gains a reading hint").
- env_version: added `test_the_extension_env_version_invalidates_marked_doctrees`.
