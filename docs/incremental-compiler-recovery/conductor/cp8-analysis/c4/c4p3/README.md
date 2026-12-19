# CP8 C4p-3 evidence: retirement of the server-side reading-hint mechanisms

Commit 4f1512040. Exact-commit suite: 4f1512040-exact.txt, 1446 passed, 2 skipped. Independent review: `../../../audits/review-cp8-c4p3.md`. Verdict: accept, nothing blocking, four should-fix items carried into C4p-4.

Selection policy (owner 21:32 item 6): only selected logs, reports, scripts and measurements are copied here, never build roots. The browser pill dump browse3.json is stored gzip-compressed.

## Identity claims
| Claim | Implementer | Reviewer (own scripts) |
|---|---|---|
| Reduced Manual HTML byte-identical once the old markers are unwrapped (vi 6,013, fr 483) and the reading_hints.js?v= checksum is normalised | compare_html.txt, scripts/compare_html.py | review/compare_html.txt, review/compare.py |
| reading_hints.json identical (vi, fr) | compare_html.txt | review/compare_html.txt |
| Other differences: searchindex.js envversion 5→6, repeatable.po revision line, en searchindex.pkl.gz order (equal once sorted; review N3: 3,901 of 3,938 positions move) | compare_extra.txt | review/compare_html.txt |
| Browser pills equal between the old and new JS (vi 5705, fr 417) | browse3.json.gz, tables/head_vs_new.txt, scripts/browse3.py | not repeated; the JS change removes only legacyMarker |
| Old server pills against new browser pills (vi 1885/1885 record nodes kept, fr 141/141; losses in the owner's 14:52 categories) | tables/old_vs_new.txt, scripts/tables3.py | |
| env_version 6 needed: with the bump all 56 documents are re-read per language and match a fresh build; at 5, 0 are re-read and bare spans remain | compare_upgrade.txt, compare_v5_negative.txt | review/compare_upgrade.txt, review/compare_v5_negative.txt |
| UTF-16 single owner (repeatable_json._utf16_length) | utf16_owner.txt | review/utf16_check.py, review/utf16_rows.json (7 cases checked against Node slice) |
| Retirement complete | retired_symbol_search.txt | review (git grep over 25 symbols) |

## Line accounting (C5a six-category method plus AST statements)
- measure/six_categories.txt: C4p-3 production Python is −388 physical and −129 executable lines (declarations −56, headers −25, documentation −118, blank −60).
- measure/c4p2b_six_categories.txt: C4p-2b is +231 physical and +73 executable. Combined: −157 physical and −56 executable.
- measure/ast_statements.txt: statements 2434 → 2298, a net of −136. Measured independently in review/measure/.
- numstat_reference.txt is for reference only. The cumulative accounting for the whole C4p programme is C4p-4 (owner 21:32 item 3).

## Carried into C4p-4 (review should-fix)
- S1: MIHR eligibility before and after removing gains_reading_hint (also owner 21:32 item 1).
- S2: a v5 receipt pin through the prewarmed and English renderers under authoritative Git (also owner 21:32 item 2).
- S3: live docs (REPEAT-JSON.md, report-switches.md), the code-retirement record, and the decision that R23-1 supersedes plan v2's "legacy nodes plain".
- S4: test gaps (the :kbd: trailing-colon strip, the _hint_row delimiter check). N1: is_sentence_like and explicit_reference_label are module-internal.
