# Regression tests

`tests/incremental/test_navigation_sphinx.py`:
`test_full_compile_after_po_header_edit_rereads_only_changed_page` primes a
Vietnamese doctree cache, edits one paragraph and the PO revision date, and
forces the full compiler path. Before the fix four fixture shards were
rewritten and the one-reread assertion failed. After the fix only `b.mo`
changes, Sphinx reads one document, the new paragraph is present, and no
global navigation rewrite is announced.

The incremental suite passed: 72 tests.

Run with the production interpreter and Sphinx on PATH:

```sh
PYTHONPATH=tools PYTHONDONTWRITEBYTECODE=1 python -m pytest -q tests/incremental
```

Release follow-up: run the requested production-sized warm matrix plus clean
reference comparison, including orphan/override removal, Include/TOC edges,
server restart and same-content save. Measure actual writes and read reasons
separately from Sphinx's inventory.
