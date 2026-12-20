# CP8 C4p: code-retirement record for the server-side reading-hint (pill) mechanisms

Skill: `.cursor/skills/code-retirement` (§1 record, §3 retirement, §4 test reconciliation, §5 report).
Owner decisions: §Q 14:52, 15:00, 15:42–15:52, 16:19, 18:04, 21:32. Retired in 4f1512040 (C4p-3).
Review: `audits/review-cp8-c4p3.md` (accept; S3 asked for this record). Qualified in C4p-4.

## 1. Record

| Field | Entry |
|---|---|
| Surviving authoritative implementation | Python: `repeatable_extract.record_reading_hint` (classification), `repeatable_json.encode_reading_hints` / `_hint_row` / `_utf16_length` (the derived per-language `reading_hints.json`), written by `repeatable_builder` from `env.repeatable_records` and published with the REPEAT revision (C4p-2b). Browser: `theme/js/reading_hints.js` (lookup, validation, styling), configured by `ManualConfig` from `GET /api/get_config` or `manual_config.json`, both from `build_config.client_document` (one owner). |
| Replaced implementations | `build_files/extensions/reading_hint_metadata.py` (whole module: `mark_document` doctree marking, `navigation_hints` navigation cache, `ReadingHintTranslator` subclass and the `render_partial` interception, `ReadingHintAttr`, `ReadingHintSide`, `NodeKey`, its UTF-16 copy); `repeatable_builder` hooks (`on_doctree_resolved`, `on_builder_inited`, the doctree-read mark call, three `reset_navigation_cache` calls); legacy nodes `i18n_en_hint`, `i18n_native_hint` and their visitors; `prewarmed_sphinx._install_reading_hints`; the sidebar-cache hint key; the MIHR gate `mihr_authoritative.gains_reading_hint` and its callers in `mihr_english` and `mihr_multi_render`; `PILL_*` CSS-class constants; `message_reading_hint` and `is_reading_label` (folded into `record_reading_hint`); `legacyMarker` in the JS. No switch was retired: `IS_PILLING_REPEATABLE` survives as the client setting `pilling_repeatable`. |
| Compatibility / migration | Extension `env_version` 5 → 6: cached environments and doctrees of version ≤ 5 can hold marker inlines and are read again once per language. Older MIHR Git pins are kept (history is never deleted for its version); renderers refuse them and native recovery lets Sphinx discard them. Retired legacy-node classes: an environment that still names them fails to unpickle and is treated as fresh on every path (review N2). |
| Qualification | C4p-3: Reduced Manual HTML identical after unwrapping the old markers (vi 6,013, fr 483), `reading_hints.json` identical, browser pills identical (vi 5,705, fr 417), upgrade and v5 negative control. C4p-4: MIHR eligibility before and after the gate, upgrade/rollback with Git persistence, v5 pins through the prewarmed and English renderers, real cold `liveall`. |
| Tests transferred | 3 `mark_document` tests → 5 `record_reading_hint` tests (+ C4p-4: the `:kbd:` trailing-colon strip); 4 HTML-attribute tests → 1 inverted test (no server pill markup) + 1 export test; the gate test → 2 MIHR/native equality tests; navigation (`(Child Page)`) → the export's `toc` entry and the C4p-2 browser suite; + C4p-4: the `_hint_row` delimiter guard; v5 receipt pins through both renderers and native recovery (`test_mihr_older_env_version_pins.py`). |
| Retirement condition | Browser pills qualified (C4p-2, review B1/B2 fixed and verified), publication consistent with the REPEAT revision (C4p-2b), server and browser output equivalence proven (C4p-3). Met; retired in 4f1512040. |
| Owner of the retirement | Conductor, C4p-3 (done); records and qualification C4p-4. |

## 2. Decisions recorded

- **Auditor R23-1 supersedes plan v2's "keep the legacy nodes plain".** `c4p-plan-v2.md:259` and
  `c4p-plan.md` (Persistence) planned to keep `i18n_en_hint` / `i18n_native_hint` with visitors that write only
  the literal brackets, so that old pickles still load. R23-1 showed they were written only up to env_version 3
  (ff8f5f38e to 980247ac6) and that every reader of an older environment either discards it for its version
  (4, 5 and now 6) or treats an unpickling failure as a fresh environment. They were retired in 4f1512040,
  tested by `test_a_cached_environment_holding_a_retired_pill_node_is_read_again` (mutant M8 kills it).
  Review N2 adds that environment Git stores existed while version 3 was current, so a retained pin can
  name the classes; every unpickling path still falls back (`prepare_native`, `_materialize_edit`, Sphinx's
  own load); the prewarmed seed path refuses at start (C4p-4 test).
- **Helpers made module-private (review N1, C4p-4):** `is_sentence_like` → `_is_sentence_like`,
  `explicit_reference_label` → `_explicit_reference_label`; only `repeatable_extract` uses them (its unit tests
  name them directly). `is_repeatable_message`, `classify_terminal_hint` and `normalized` stay public
  (conductor harnesses and other modules use them). `PRIVATE_BASELINE` is unchanged at 24: the architecture
  check counts production cross-module use only, and none exists.

## 3. Recovery compatibility kept

- Sphinx's environment version check (env_version 6) and the unpickling fallbacks.
- Older receipt and completed pins and their commits in environment Git. LiveHTML startup deletes no completed
  receipt pin (owner 2026-12-19 23:25; the former 64-pin window is withdrawn in 202ff3c7a); retention policy is a
  C5 item.
- **Fixed in C4p-4b, corrected in C4p-4c (was the C4p-4 finding; review-c4p4 S1–S3):** a generation pending at
  the first LiveHTML start over an older receipt pin failed the durable native render (proof unavailable on a
  fresh environment, twice), and the start exited. C4p-4b acknowledged it natively but left a targeted render's
  other pages unwritten (S1). Now a render whose materialized seed Sphinx does not use, for any reason, stops at
  `builder-inited` (`render_acknowledgement.stop_if_seed_discarded`, called by `i18n_shards._start_render`), and
  `run_sphinx` runs the same fresh native build as `prepare_native`'s fresh branch (`_fresh_native_build`), then
  acknowledges natively; `environment_authority.guard_sphinx` records the reason. Retired:
  `mark_seed_discarded` and C4p-4b's native acknowledgement of the seeded render, and the
  `i18n_shards → environment_authority` import. Tests in `test_mihr_older_env_version_pins.py`: the pending
  generation, the targeted render over a discarded seed, the valid seed staying durable, the guard's refusal
  (whole pages compared byte for byte with an independent `-E -a` build).
