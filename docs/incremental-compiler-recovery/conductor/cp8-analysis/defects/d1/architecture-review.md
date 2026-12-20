# D-1 (mandatory): sphinx.mo freshness under the fuzzy setting. Architecture review (before code)

Base origin c1c7ef8c3. Ruling: Conductor, after the C6-h classification; the auditor cleared it with gate tests (a)–(c).
Lock check (G-L1..6): `read -r P MODE _ < S/cp8/suite.lock.d/owner` before every pytest run; MODE was `suite`
(29676), never `measure`, so the runs went ahead. Each run is recorded in focused.txt and the negative-control files.

Problem: `translations.sphinx_ui._prepare` reused `.sphinx-ui/<lang>/LC_MESSAGES/sphinx.mo` whenever its mtime
was not older than the source's mtime/ctime. A change of `gettext_allow_fuzzy_translations` alone therefore kept a
catalogue compiled under the previous setting, and `managed_ui_fingerprint` (a conf.py config value with rebuild
"html") was computed from those stale bytes, so Sphinx did not rebuild either. Done when toggling the setting
changes the MO and the fingerprint, while an unchanged source and setting leave the file untouched.
Existing implementation(s) found: `_prepare` itself (the only owner). Its replace-only-if-bytes-differ step
  (`replace_file`) already exists. Searched tools/, build_files/, manual/conf.py.
Authoritative owner: translations.sphinx_ui._prepare (unchanged).
Callers / new imports / direction: `_initialize` only. No import added. Private helper `_source_changed_ns` retired
  (sole caller was the removed check).
Persisted format change: none. The same MO bytes for the same inputs; the file is rewritten only when its bytes change.
Concurrency / recovery impact: none new. No lock, as before. The write is atomic and durable (`replace_file`). A crash
  leaves the old or new complete file; the next start compares bytes and rewrites if needed, so this is more robust
  than the time-based reuse.
New switch: none.
New concepts and why each is necessary: none. The change is a removal (the mtime reuse).
Cost: the PO is compiled at every managed Sphinx `_init_i18n`. INDICATIVE timing (not measure mode, load 6.0):
  vi sphinx.po 2,683 bytes, median 0.34 ms, max 0.55 ms (timing.txt). Negligible next to a Sphinx start.
Tests: existing `test_french_interface_uses_owned_build_catalog`. Its monkeypatch of `_source_version`, which only
  simulated a newer mtime, is removed: a content change is now detected without it. Added (a)
  `test_fuzzy_setting_change_recompiles_the_interface_catalog` and (b) `test_unchanged_interface_catalog_is_not_rewritten`.
  Negative controls: (c) restore the mtime reuse, and (a) fails; write unconditionally, and (b) fails.
Crossing: `tools/translations/sphinx_ui.py` is on M4's switch-reader list (STAGE5D/6 tag readers). M4 has not
  started and rebases onto D-1 (Conductor's ruling). The test file crosses no M-item.
RETIRED_SYMBOLS: no entry added. `_source_changed_ns` is a private helper, not a mechanism with a name to guard; test
  (a) guards the behaviour, and adding an entry would cross test_architecture.py (M1). The Conductor may add one at
  the reconcile if wanted.
