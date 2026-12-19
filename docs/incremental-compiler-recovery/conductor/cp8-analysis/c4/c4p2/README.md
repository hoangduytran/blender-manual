# CP8 C4p-2 evidence: browser-side reading-hint pills

| Commit | What | Exact-commit suite |
|---|---|---|
| a986a089f | C4p-2: manual_config.js, reading_hints.js lookup and wrapping | a986a089f-exact.txt: 1346 passed, 2 skipped |
| 7f06f88f1 | C4p-2c: review fixes B1, B2, S2, S3 | 7f06f88f1-exact.txt: 1389 passed, 2 skipped |
| ae30d2f26 | C4p-2d: hint partly inside an inline element (mutation j) | ae30d2f26-exact.txt: 1407 passed, 2 skipped |

Review: `../../../audits/review-cp8-c4p2.md` (initial review, then "Fix verification": accept).

## B1: Find highlighting and pills (owner decision 18:04, option 2)
- b1-proof.txt, scripts/proof.py, ops.py, detect.py: Chromium (143) keeps the text-fragment mark only on text
  left in the original text node, so any pill inside a match loses part of the highlight. The browser exposes no
  highlighted range (`document.fragmentDirective` has no members; `:target-text` is not a selector).
- Decision: a page view opened from Find (presence of `:~:` in the navigation entry, or `find-query`) gets no
  pills. The suppression is temporary and persists nothing; ordinary navigation restores pills. Custom Find
  highlighting is deferred to CP6.
- scripts/css.py: pills became `display: inline` and delimiters `font-size: 0`, so a Find match crossing a pill
  highlights. A pill can therefore wrap across lines.
- at_a986.txt: the reworked browser tests fail on a986a089f (19).

## B2: no HTTP 304 in the browser
- b2-cause.txt: the server answered HTTP/1.0, and Chromium sends `If-None-Match` only for HTTP/1.1 responses.
  The weak ETag was not the cause; Last-Modified alone is unsafe (same-second rewrites, restored files).
- Fix: revalidated assets and get_config answer HTTP/1.1 with `Connection: close`; pages, SSE, polling and
  errors stay HTTP/1.0. b2-prepared-check.txt checks it before the change.
- Regression proof: the browser wire test `test_the_browser_revalidates_the_hints_and_downloads_them_only_when_changed`
  (fails on a986a089f with 200 where 304 is expected). The 15 tests in `tests/livehtml/test_revalidated_http11.py`
  are qualification tests for the owner's 11 items (framing, close, pipelining, 304 without body, HTML and static
  files, get_config, SSE and polling, tabs, errors and interruption, socket/thread cleanup, HTTP/1.0 clients); many
  fail on a986a089f only because they check the HTTP/1.1 status line (at_a986_http_contract.txt).

## Measurements (supersede the a986a089f timings, which had no 304)
- fullcost_after_b2.json, fullcost_before_b2.json, network_log_*_b2.json, scripts/fullcost2.py: Full Manual vi
  hints (2,163,120 B decoded) with the Reduced vi pages, 6 pages x 5 reps, headless Chromium 143, one session on
  a non-quiet machine, main-checkout code.
  - Wire bytes: 2,163,390 on the first navigation, then 223 (304) for 29 of 30. Before the fix: 2,163,371 every time.
  - p50 / p90 ms after the fix: fetch 1.7 / 2.7, parse 5.0 / 5.2, lookup 14.7 / 15.8, rescan 2.3 / 4.4,
    first_apply_less_rescan (per-host verification plus wrapping; upper bound on styling) 7.0 / 23.0,
    ready 68.9 / 97.9.
  - Parse and lookup still run on every page view.
- fullcost_full.SUPERSEDED-no-304.json: the earlier a986a089f timings, superseded.

## Corrected pill record (supersedes "12 vi pills lost")
- tables2.py/.txt/.json classify by host tag plus text; the SUPERSEDED-text-membership files are the old
  method. vi: record nodes 1677 / 1677 kept, 0 lost; 25 pills reclassified out of the record category (12 short
  paragraphs, 10 body links, 3 spans), all kept; 176 non-record short paragraphs lose pills (owner 14:52).
  fr: 136 / 136 kept; 15 non-record lost; 40 empty-msgstr lost; 3 chrome navigation lost.
  Approximate: records carry no section ids, and `dt` matches both term and field_name.

## Tests and mutations
- mut.txt (17 mutations, all killed), mut-j.txt (reviewer's mutation j, killed by C4p-2d).
- browser-run1..4.txt, full2.txt (1426 passed, 2 skipped, working tree of ae30d2f26).
