# Regression tests

`tests/incremental/test_navigation_sphinx.py`:
`test_full_compile_after_po_header_edit_rereads_only_changed_page` primes a
Vietnamese doctree cache, edits one paragraph and the PO revision date, and
forces the full compiler path. Before the fix four fixture shards were
rewritten and the one-reread assertion failed. After the fix only `b.mo`
changes, Sphinx reads one document, the new paragraph is present, and no
global navigation rewrite is announced.

The incremental suite passed: 72 tests.

Phase 2 adds runtime equivalence tests for all four ignored headers, context
and plural values, locale/plural rules, charset, additions, removals and corrupt
MO bytes; it also extends the warm full-path fixture to compare against clean
HTML. Fuzzy and cleared transitions assert the explicit routing-fingerprint
fallback, and missing-shard tests assert the reported validation reason.
The expanded incremental suite passed: 84 tests. Production-sized Make output
was checked for the new VR translation; clean byte comparison was at fixture
scale only.

Phase 3: 190 incremental and asset tests passed. Two candidate Sphinx
regressions (metadata churn and include-fragment routing) reproduced failure
when overlaid onto the clean deployed baseline. Candidate logs, baseline RED
logs and commands are packaged with the source files.

Phase 4 adds plural-rule-only and plural-plus-message changes and checks
gettext behavior across two shards. Controlled saves after hashing, after
parsing, and during full and partial publication check that the old state
is preserved or the next invocation compiles the newest version. Two rapid
saves are included. The include-race test checks the fallback diagnostic.
No xfails or skip exceptions were added.

Run with the production interpreter and Sphinx on PATH:

```sh
PYTHONPATH=tools PYTHONDONTWRITEBYTECODE=1 python -m pytest -q tests/incremental
```

Release follow-up: run the requested production-sized warm matrix plus clean
reference comparison, including orphan/override removal, Include/TOC edges,
server restart and same-content save. Measure actual writes and read reasons
separately from Sphinx's inventory.
