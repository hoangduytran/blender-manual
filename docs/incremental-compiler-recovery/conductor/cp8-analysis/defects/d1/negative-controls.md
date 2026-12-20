# D-1 negative controls (lock MODE `suite`, not `measure`, at each run)

(c) mtime reuse restored in `_prepare` (`if previous is not None and target.stat().st_mtime_ns >= max(mtime, ctime): return sha256(previous)`):
    1 failed, 3 passed. The failure is test (a): `assert 'Search' == 'Recherche floue'` (negative-control-run.txt).
(b') bytes comparison removed (`if payload != previous:` -> `if True:`):
    2 failed, 2 passed. The failures are test (b) and the existing mtime assertion in test_french_interface_uses_owned_build_catalog (negative-control-b-run.txt).
Fix restored from sphinx_ui.fixed.py afterwards: 4 passed.
